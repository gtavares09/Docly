"""Proxy do "Try It" e servidor de mock baseado nos exemplos de resposta."""

import asyncio
import ipaddress
import json
import re
import socket
import time
from http import HTTPStatus
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import PUBLIC_API_URL, TRYIT_BLOCK_PRIVATE, TRYIT_MAX_BODY_BYTES, TRYIT_TIMEOUT_SECONDS
from ..database import get_db
from ..middleware import rate_limit
from ..models import Page, Project, User
from ..schemas import TryItIn, TryItOut
from ..security import get_optional_user, has_role, project_role
from ..utils import page_hidden

router = APIRouter(prefix="/api", tags=["try-it"])

HOP_BY_HOP = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "upgrade", "te", "trailer"}
_PRIVATE_BLOCKED = "Requisições para redes privadas estão bloqueadas neste servidor."
# Transporte HTTP usado pelo proxy (os testes trocam por um httpx.MockTransport).
_transport: httpx.AsyncBaseTransport | None = None


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    # is_global já exclui redes privadas, loopback, link-local (metadados da nuvem), CGNAT e reservadas.
    return ip.is_global and not ip.is_multicast


async def _resolve_host(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise HTTPException(400, f"Não foi possível resolver o host '{host}'.") from exc
    return [str(info[4][0]).split("%", 1)[0] for info in infos]


async def _public_ip_for(host: str) -> str:
    """Resolve o host uma única vez e exige que todos os endereços sejam públicos.

    A conexão é feita no IP devolvido aqui. Assim uma segunda consulta ao DNS (DNS rebinding)
    não consegue trocar o destino por um endereço interno depois da checagem.
    """
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    addresses = [str(literal)] if literal else await _resolve_host(host)
    if not addresses:
        raise HTTPException(400, f"Não foi possível resolver o host '{host}'.")
    for addr in addresses:
        if not _is_public_ip(ipaddress.ip_address(addr)):
            raise HTTPException(400, _PRIVATE_BLOCKED)
    return addresses[0]


def _pinned_request(url: str, ip: str) -> tuple[str, str, dict]:
    """(URL apontando para o IP, header Host original, extensões com o SNI para validar o certificado)."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    host_in_url = f"[{host}]" if ":" in host else host
    host_header = host_in_url + (f":{parsed.port}" if parsed.port else "")
    ip_in_url = f"[{ip}]" if ":" in ip else ip
    pinned = parsed._replace(netloc=ip_in_url + (f":{parsed.port}" if parsed.port else "")).geturl()
    extensions = {"sni_hostname": host} if parsed.scheme == "https" else {}
    return pinned, host_header, extensions


async def _read_capped(resp: httpx.Response) -> tuple[bytes, int, bool]:
    """Lê no máximo TRYIT_MAX_BODY_BYTES sem carregar respostas enormes na memória."""
    kept = bytearray()
    received = 0
    async for chunk in resp.aiter_bytes():
        received += len(chunk)
        room = TRYIT_MAX_BODY_BYTES - len(kept)
        if room > 0:
            kept += chunk[:room]
        if received > TRYIT_MAX_BODY_BYTES:
            declared = resp.headers.get("content-length", "")
            return bytes(kept), int(declared) if declared.isdigit() else received, True
    return bytes(kept), received, False


@router.post("/tryit", response_model=TryItOut, dependencies=[Depends(rate_limit("tryit"))])
async def try_it(data: TryItIn, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    parsed = urlparse(data.url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(400, "A URL precisa começar com http:// ou https:// (configure a URL base da API).")
    # Chamadas ao próprio mock server são respondidas aqui mesmo, sem sair para a rede.
    mock_prefix = f"{PUBLIC_API_URL}/api/mock/"
    if data.url.startswith(mock_prefix):
        start = time.perf_counter()
        slug, _, rest = data.url[len(mock_prefix):].partition("/")
        status, body, content_type = mock_response(slug, data.method, rest, db, user)
        return TryItOut(
            status=status, status_text=HTTPStatus(status).phrase if status in HTTPStatus._value2member_map_ else "",
            headers={"content-type": content_type, "x-docly-mock": "true"}, body=body,
            elapsed_ms=int((time.perf_counter() - start) * 1000), size=len(body.encode()),
        )

    url = data.url
    headers = {k: v for k, v in data.headers.items() if k and k.lower() not in HOP_BY_HOP}
    extensions: dict = {}
    if TRYIT_BLOCK_PRIVATE:
        ip = await _public_ip_for(parsed.hostname)
        url, headers["Host"], extensions = _pinned_request(data.url, ip)

    query = {k: v for k, v in data.query.items() if k}
    content = data.body.encode() if data.body else None
    start = time.perf_counter()
    try:
        # Limite total (além dos limites por etapa do httpx), para servidores que respondem devagar de propósito.
        async with asyncio.timeout(TRYIT_TIMEOUT_SECONDS + 5):
            async with httpx.AsyncClient(timeout=TRYIT_TIMEOUT_SECONDS, follow_redirects=False, transport=_transport) as client:
                request = client.build_request(
                    data.method.upper(), url, headers=headers, params=query or None, content=content, extensions=extensions,
                )
                resp = await client.send(request, stream=True)
                try:
                    raw, size, truncated = await _read_capped(resp)
                finally:
                    await resp.aclose()
    except (httpx.TimeoutException, TimeoutError) as exc:
        raise HTTPException(504, f"A API não respondeu em {int(TRYIT_TIMEOUT_SECONDS)}s.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Falha ao conectar na API: {exc}") from exc
    elapsed = int((time.perf_counter() - start) * 1000)
    body = raw.decode(resp.encoding or "utf-8", errors="replace")
    return TryItOut(
        status=resp.status_code,
        status_text=resp.reason_phrase,
        headers=dict(resp.headers),
        body=body,
        elapsed_ms=elapsed,
        size=size,
        truncated=truncated,
    )


# ------------------------------------------------------------------ mock server
def _path_regex(template: str) -> re.Pattern[str]:
    parts = re.split(r"(\{[^}]+\})", template.strip("/"))
    pattern = "".join("[^/]+" if p.startswith("{") and p.endswith("}") else re.escape(p) for p in parts)
    return re.compile(f"^/?{pattern}/?$")


def _match_endpoint(project: Project, method: str, path: str, db: Session, include_hidden: bool = False) -> Page | None:
    version = project.default_version
    query = select(Page).where(
        Page.project_id == project.id, Page.version_id == (version.id if version else -1),
        Page.kind == "endpoint", Page.method == method,
    )
    if not include_hidden:
        query = query.where(Page.hidden.is_(False))
    pages = [p for p in db.scalars(query).all() if include_hidden or not page_hidden(p)]  # pasta oculta também
    # Rotas sem parâmetros têm prioridade sobre rotas com {param}
    pages = sorted(pages, key=lambda p: p.path.count("{"))
    segments = [s for s in path.strip("/").split("/") if s]
    # A URL base pode ter um prefixo (ex.: /v1); tenta casar removendo segmentos iniciais.
    for start in range(len(segments) + 1):
        candidate = "/" + "/".join(segments[start:])
        for page in pages:
            if _path_regex(page.path).match(candidate):
                return page
    return None


def mock_response(slug: str, method: str, path: str, db: Session, user: User | None = None) -> tuple[int, str, str]:
    """(status, corpo, content-type) do exemplo documentado (primeiro 2xx) do endpoint correspondente.

    Segue as mesmas regras do portal: projeto privado e endpoints ocultos só para quem está logado.
    """
    project = db.scalar(select(Project).where(Project.slug == slug))
    role = project_role(project, user) if project else None
    if not project or (not project.is_public and role is None):
        return 404, json.dumps({"error": "Projeto não encontrado no mock server"}), "application/json"
    page = _match_endpoint(project, method.lower(), path, db, include_hidden=has_role(role, "viewer"))
    if not page:
        body = {"error": "Nenhum endpoint documentado corresponde a esta rota", "method": method.upper(), "path": "/" + path.strip("/")}
        return 404, json.dumps(body, ensure_ascii=False), "application/json"
    responses = (page.api or {}).get("responses") or []
    chosen = next((r for r in responses if str(r.get("status", "")).startswith("2")), responses[0] if responses else None)
    if not chosen:
        return 204, "", "application/json"
    status = int(chosen["status"]) if str(chosen.get("status", "")).isdigit() else 200
    return status, chosen.get("example") or "", chosen.get("contentType") or "application/json"


@router.api_route("/mock/{slug}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"], include_in_schema=False)
async def mock(slug: str, path: str, request: Request, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    status, body, content_type = mock_response(slug, request.method, path, db, user)
    if status == 204 or not body:
        return Response(status_code=status, headers={"X-Docly-Mock": "true"})
    return Response(body, status_code=status, media_type=content_type, headers={"X-Docly-Mock": "true"})
