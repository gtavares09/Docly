"""Configuração da aplicação via variáveis de ambiente.

Em desenvolvimento tudo funciona sem configurar nada. Em produção (DOCLY_ENV=production)
os padrões ficam mais restritivos e algumas variáveis passam a ser obrigatórias.
"""

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

# Em desenvolvimento, lê backend/.env (se existir). Variáveis já definidas no ambiente têm prioridade.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


ENV = os.getenv("DOCLY_ENV", "development").lower()
IS_PRODUCTION = ENV == "production"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DOCLY_DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR = Path(os.getenv("DOCLY_UPLOAD_DIR", DATA_DIR / "uploads"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("DOCLY_DATABASE_URL", f"sqlite:///{DATA_DIR / 'docly.db'}")
if DATABASE_URL.startswith("postgres://"):  # formato antigo usado por alguns provedores
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgres://"):]
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://"):]

AUTO_MIGRATE = _bool("DOCLY_AUTO_MIGRATE", True)


def _load_secret_key() -> str:
    env_key = os.getenv("DOCLY_SECRET_KEY")
    if env_key:
        if IS_PRODUCTION and len(env_key) < 32:
            raise RuntimeError("DOCLY_SECRET_KEY precisa ter pelo menos 32 caracteres em produção.")
        return env_key
    if IS_PRODUCTION:
        raise RuntimeError("Defina DOCLY_SECRET_KEY em produção (ex.: python -c \"import secrets; print(secrets.token_urlsafe(48))\").")
    key_file = DATA_DIR / ".secret_key"
    if key_file.exists():
        return key_file.read_text().strip()
    key = secrets.token_urlsafe(48)
    key_file.write_text(key)
    return key


SECRET_KEY = _load_secret_key()
TOKEN_EXPIRE_HOURS = int(os.getenv("DOCLY_TOKEN_EXPIRE_HOURS", "168"))

# Endereço público do frontend (usado em sitemap, links do llms.txt e e-mails futuros)
PUBLIC_APP_URL = os.getenv("DOCLY_PUBLIC_APP_URL", "http://localhost:4200").rstrip("/")
# Endereço público da API (usado para montar a URL do mock server)
PUBLIC_API_URL = os.getenv("DOCLY_PUBLIC_API_URL", "http://localhost:8000").rstrip("/")

CORS_ORIGINS = [o.strip() for o in os.getenv("DOCLY_CORS_ORIGINS", PUBLIC_APP_URL).split(",") if o.strip()]
# Atrás de um proxy reverso (nginx, load balancer) confia no X-Forwarded-For para o IP do cliente
TRUST_PROXY = _bool("DOCLY_TRUST_PROXY", IS_PRODUCTION)

# "Try It": o backend faz a requisição em nome do navegador (evita CORS).
# Em produção o bloqueio de redes privadas vem ligado para evitar SSRF.
TRYIT_BLOCK_PRIVATE = _bool("DOCLY_TRYIT_BLOCK_PRIVATE", IS_PRODUCTION)
TRYIT_TIMEOUT_SECONDS = float(os.getenv("DOCLY_TRYIT_TIMEOUT", "30"))
TRYIT_MAX_BODY_BYTES = 2 * 1024 * 1024

SEED_DEMO = _bool("DOCLY_SEED_DEMO", not IS_PRODUCTION)
ENABLE_API_DOCS = _bool("DOCLY_ENABLE_API_DOCS", not IS_PRODUCTION)

# Limites de requisição (por IP, janela de 60s)
RATE_LIMITS = {
    "auth": int(os.getenv("DOCLY_RATE_AUTH", "10")),
    "tryit": int(os.getenv("DOCLY_RATE_TRYIT", "60")),
    "public_write": int(os.getenv("DOCLY_RATE_PUBLIC_WRITE", "20")),
    "search": int(os.getenv("DOCLY_RATE_SEARCH", "120")),
    "ask": int(os.getenv("DOCLY_RATE_ASK", "10")),
    "upload": int(os.getenv("DOCLY_RATE_UPLOAD", "30")),
}
RATE_LIMIT_ENABLED = _bool("DOCLY_RATE_LIMIT", True)

# Assistente de IA ("Pergunte à documentação") com Claude.
# Fica disponível quando há credencial da Anthropic configurada.
AI_MODEL = os.getenv("DOCLY_AI_MODEL", "claude-opus-5-5")
AI_EFFORT = os.getenv("DOCLY_AI_EFFORT", "low")
AI_ENABLED = _bool("DOCLY_AI_ENABLED", bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")))
AI_MAX_CONTEXT_CHARS = int(os.getenv("DOCLY_AI_MAX_CONTEXT_CHARS", "350000"))

LOG_LEVEL = os.getenv("DOCLY_LOG_LEVEL", "INFO").upper()
LOG_JSON = _bool("DOCLY_LOG_JSON", IS_PRODUCTION)
