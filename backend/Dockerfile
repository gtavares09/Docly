# syntax=docker/dockerfile:1
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    DOCLY_ENV=production \
    DOCLY_DATA_DIR=/data \
    PATH="/app/.venv/bin:$PATH"

# Código e dependências ficam com o root (só leitura para a aplicação); só /data é gravável.
RUN useradd --create-home --uid 10001 docly && mkdir -p /data && chown docly /data
WORKDIR /app

# Dependências primeiro (melhor uso de cache). O uv e o cache dele não vão para a imagem final.
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.9,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

USER docly

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/ready').status==200 else 1)"

# As migrações rodam automaticamente na inicialização (DOCLY_AUTO_MIGRATE=true).
CMD ["/app/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--workers", "1"]
