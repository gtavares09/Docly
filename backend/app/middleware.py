"""Middlewares e utilitários de produção: logs, request id, headers de segurança e rate limit."""

import json
import logging
import re
import sys
import threading
import time
import uuid
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware

from .config import LOG_JSON, LOG_LEVEL, RATE_LIMIT_ENABLED, RATE_LIMITS, TRUST_PROXY

logger = logging.getLogger("docly")
_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in ("request_id", "method", "path", "status", "duration_ms", "client"):
            if hasattr(record, key):
                data[key] = getattr(record, key)
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False)


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonFormatter() if LOG_JSON else logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("docly")
    root.handlers = [handler]
    root.setLevel(LOG_LEVEL)
    root.propagate = False


def client_ip(request: Request) -> str:
    if TRUST_PROXY:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "desconhecido"


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Gera/propaga X-Request-ID, registra cada requisição e aplica headers de segurança."""

    async def dispatch(self, request: Request, call_next):
        # Aceita o id de quem chama (proxy, CI) só se for curto e simples: ele vai para os logs e para a resposta.
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("erro não tratado", extra={"request_id": request_id, "method": request.method, "path": request.url.path})
            raise
        duration = int((time.perf_counter() - start) * 1000)
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.path.startswith("/uploads/"):
            response.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
        if request.url.path != "/api/health":
            logger.info(
                "%s %s %s %dms", request.method, request.url.path, response.status_code, duration,
                extra={"request_id": request_id, "method": request.method, "path": request.url.path,
                       "status": response.status_code, "duration_ms": duration, "client": client_ip(request)},
            )
        return response


class RateLimiter:
    """Janela deslizante em memória, por processo.

    Suficiente para uma instância. Com várias réplicas, troque por um backend compartilhado (ex.: Redis).
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window: float = 60.0) -> int | None:
        """Registra a tentativa. Retorna None se permitido ou os segundos até liberar."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return max(1, int(q[0] + window - now) + 1)
            q.append(now)
            if len(self._hits) > 50_000:  # evita crescimento indefinido
                for k in [k for k, v in self._hits.items() if not v][:10_000]:
                    del self._hits[k]
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def rate_limit(bucket: str):
    """Dependência FastAPI: limita requisições por IP no bucket informado."""

    def dependency(request: Request) -> None:
        if not RATE_LIMIT_ENABLED:
            return
        retry = limiter.check(f"{bucket}:{client_ip(request)}", RATE_LIMITS[bucket])
        if retry is not None:
            raise HTTPException(
                status_code=429,
                detail=f"Muitas requisições. Tente novamente em {retry}s.",
                headers={"Retry-After": str(retry)},
            )

    return dependency
