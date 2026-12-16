import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp(prefix="docly-test-")
os.environ["DOCLY_DATA_DIR"] = _tmp
# Os testes sempre usam um SQLite temporário, mesmo que o backend/.env aponte para outro banco.
os.environ["DOCLY_DATABASE_URL"] = f"sqlite:///{_tmp}/docly.db"
os.environ["DOCLY_SEED_DEMO"] = "true"
os.environ["DOCLY_RATE_LIMIT"] = "true"
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ["DOCLY_AI_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    from app.middleware import limiter

    limiter.reset()
    yield


@pytest.fixture()
def demo_auth(client):
    r = client.post("/api/auth/login", json={"email": "demo@docly.dev", "password": "docly123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def make_user(client, name="Teste"):
    """Cria uma conta direto no banco (como o `criar-admin` faz) e devolve o e-mail e o header de login."""
    import uuid

    from app.database import SessionLocal
    from app.manage import create_admin

    email = f"u{uuid.uuid4().hex[:8]}@teste.com"
    with SessionLocal() as db:
        create_admin(db, email, name, "segredo123")
    r = client.post("/api/auth/login", json={"email": email, "password": "segredo123"})
    assert r.status_code == 200, r.text
    return email, {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def auth(client):
    return make_user(client)[1]
