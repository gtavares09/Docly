"""Proteções para produção: SSRF no Try It, vazamento pelo mock server, MCP e request id."""

import httpx
import pytest

from app.routers import tryit


def _endpoint_project(client, auth, *, private: bool = False, hidden: bool = False) -> str:
    p = client.post("/api/projects", json={"name": "Mock Seguro"}, headers=auth).json()
    if private:
        client.patch(f"/api/projects/{p['id']}", json={"is_public": False}, headers=auth)
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    ref_cat = tree["reference"][0]["id"]
    ep = client.post(
        f"/api/projects/{p['id']}/pages",
        json={"category_id": ref_cat, "title": "Segredo", "kind": "endpoint", "method": "get", "path": "/segredos"},
        headers=auth,
    ).json()
    api = {"responses": [{"status": "200", "example": '{"token": "interno"}'}]}
    client.patch(f"/api/pages/{ep['id']}", json={"api": api, "hidden": hidden}, headers=auth)
    return p["slug"]


# ------------------------------------------------------------------ mock server
def test_mock_does_not_expose_private_project(client, auth):
    slug = _endpoint_project(client, auth, private=True)
    assert client.get(f"/api/mock/{slug}/segredos").status_code == 404
    assert client.get(f"/api/mock/{slug}/segredos", headers=auth).status_code == 200
    url = f"http://localhost:8000/api/mock/{slug}/segredos"
    anon = client.post("/api/tryit", json={"method": "get", "url": url}).json()
    assert anon["status"] == 404 and "interno" not in anon["body"]
    member = client.post("/api/tryit", json={"method": "get", "url": url}, headers=auth).json()
    assert member["status"] == 200


def test_mock_ignores_hidden_endpoints(client, auth):
    slug = _endpoint_project(client, auth, hidden=True)
    r = client.get(f"/api/mock/{slug}/segredos")
    assert r.status_code == 404 and "interno" not in r.text


# ------------------------------------------------------------------ Try It: SSRF
@pytest.mark.parametrize("url", [
    "http://127.0.0.1/",
    "http://localhost:5432/",
    "http://10.0.0.5/admin",
    "http://169.254.169.254/latest/meta-data/",
    "http://[::1]/",
    "http://[::ffff:127.0.0.1]/",
    "http://100.64.0.1/",
    "http://0.0.0.0/",
])
def test_tryit_blocks_internal_addresses(client, monkeypatch, url):
    monkeypatch.setattr(tryit, "TRYIT_BLOCK_PRIVATE", True)
    r = client.post("/api/tryit", json={"method": "get", "url": url})
    assert r.status_code == 400, r.text


def test_tryit_blocks_host_resolving_to_private_ip(client, monkeypatch):
    monkeypatch.setattr(tryit, "TRYIT_BLOCK_PRIVATE", True)

    async def resolve(_host):
        return ["93.184.215.14", "192.168.0.10"]

    monkeypatch.setattr(tryit, "_resolve_host", resolve)
    r = client.post("/api/tryit", json={"method": "get", "url": "https://api.exemplo.com/v1"})
    assert r.status_code == 400


def test_tryit_connects_to_the_validated_ip(client, monkeypatch):
    """DNS rebinding: a conexão usa o IP já validado, não uma nova consulta ao DNS."""
    monkeypatch.setattr(tryit, "TRYIT_BLOCK_PRIVATE", True)

    async def resolve(_host):
        return ["93.184.215.14"]

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["host"] = request.url.host
        seen["host_header"] = request.headers["host"]
        seen["sni"] = request.extensions.get("sni_hostname")
        seen["query"] = request.url.params.get("q")
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(tryit, "_resolve_host", resolve)
    monkeypatch.setattr(tryit, "_transport", httpx.MockTransport(handler))
    r = client.post("/api/tryit", json={"method": "get", "url": "https://api.exemplo.com:8443/v1/itens", "query": {"q": "x"}})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == 200
    assert seen == {"host": "93.184.215.14", "host_header": "api.exemplo.com:8443", "sni": "api.exemplo.com", "query": "x"}


def test_tryit_caps_response_size(client, monkeypatch):
    big = b"a" * (tryit.TRYIT_MAX_BODY_BYTES + 500_000)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=big, headers={"content-type": "text/plain"})

    monkeypatch.setattr(tryit, "_transport", httpx.MockTransport(handler))
    r = client.post("/api/tryit", json={"method": "get", "url": "https://api.exemplo.com/grande"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["truncated"] is True
    assert len(data["body"]) == tryit.TRYIT_MAX_BODY_BYTES


# ------------------------------------------------------------------ MCP
def test_mcp_rejects_huge_batches(client):
    batch = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(200)]
    r = client.post("/mcp/nimbus-crm", json=batch)
    assert r.status_code == 400


def test_mcp_invalid_params_do_not_crash(client):
    r = client.post("/mcp/nimbus-crm", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": ["x"]})
    assert r.status_code == 200
    assert r.json()["error"]["code"] == -32602
    r = client.post("/mcp/nimbus-crm", json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_page", "arguments": "x"}})
    assert r.status_code == 200
    assert r.json()["error"]["code"] == -32602


# ------------------------------------------------------------------ request id / uploads
def test_request_id_from_client_is_sanitized(client):
    r = client.get("/api/health", headers={"X-Request-ID": "a" * 500})
    assert len(r.headers["x-request-id"]) <= 64
    r = client.get("/api/health", headers={"X-Request-ID": "abc<script>"})
    assert "<" not in r.headers["x-request-id"]
    r = client.get("/api/health", headers={"X-Request-ID": "trace-123_ok"})
    assert r.headers["x-request-id"] == "trace-123_ok"


def test_uploads_are_rate_limited(client, auth, monkeypatch):
    from app import config

    monkeypatch.setitem(config.RATE_LIMITS, "upload", 2)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 10
    codes = [
        client.post("/api/uploads", files={"file": ("a.png", png, "image/png")}, headers=auth).status_code
        for _ in range(3)
    ]
    assert codes == [200, 200, 429]
