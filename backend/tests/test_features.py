from conftest import make_user

SPEC_V1 = {
    "openapi": "3.0.0",
    "info": {"title": "Loja", "version": "1"},
    "paths": {
        "/orders": {
            "get": {"tags": ["Pedidos"], "summary": "Listar pedidos", "parameters": [{"name": "page", "in": "query", "schema": {"type": "integer"}}], "responses": {"200": {"description": "ok"}}},
            "post": {"tags": ["Pedidos"], "summary": "Criar pedido", "requestBody": {"content": {"application/json": {"schema": {"type": "object", "required": ["sku"], "properties": {"sku": {"type": "string"}, "qty": {"type": "integer"}}}}}}, "responses": {"201": {"description": "criado"}}},
        },
        "/orders/{id}": {"delete": {"tags": ["Pedidos"], "summary": "Cancelar pedido", "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}], "responses": {"204": {"description": "ok"}}}},
    },
}

SPEC_V2 = {
    "openapi": "3.0.0",
    "info": {"title": "Loja", "version": "2"},
    "paths": {
        "/orders": {
            "get": {"tags": ["Pedidos"], "summary": "Listar pedidos", "parameters": [{"name": "page", "in": "query", "schema": {"type": "integer"}}, {"name": "store_id", "in": "query", "required": True, "schema": {"type": "integer"}}], "responses": {"200": {"description": "ok"}}},
            "post": {"tags": ["Pedidos"], "summary": "Criar pedido", "requestBody": {"content": {"application/json": {"schema": {"type": "object", "required": ["sku", "customer_id"], "properties": {"sku": {"type": "string"}, "customer_id": {"type": "integer"}}}}}}, "responses": {"201": {"description": "criado"}}},
        },
        "/refunds": {"post": {"tags": ["Reembolsos"], "summary": "Criar reembolso", "responses": {"201": {"description": "ok"}}}},
    },
}


def _project(client, auth, name="Loja"):
    return client.post("/api/projects", json={"name": name}, headers=auth).json()


def test_versions_fork_and_public_switch(client, demo_auth):
    nav = client.get("/api/public/projects/nimbus-crm").json()
    assert [v["slug"] for v in nav["versions"]] == ["1.0", "2.0"]
    assert nav["version"]["slug"] == "1.0"
    v2 = client.get("/api/public/projects/nimbus-crm", params={"version": "2.0"}).json()
    assert v2["version"]["is_beta"] is True
    assert sum(len(c["pages"]) for c in v2["reference"]) == 10
    # páginas das duas versões são independentes
    page_v1 = client.get("/api/public/projects/nimbus-crm/reference/criar-cliente").json()
    page_v2 = client.get("/api/public/projects/nimbus-crm/reference/criar-cliente", params={"version": "2.0"}).json()
    assert page_v1["id"] != page_v2["id"]
    assert client.get("/api/public/projects/nimbus-crm", params={"version": "9.9"}).status_code == 404


def test_version_crud_and_default(client, auth):
    p = _project(client, auth)
    versions = client.get(f"/api/projects/{p['id']}/versions", headers=auth).json()
    assert len(versions) == 1 and versions[0]["is_default"]
    v2 = client.post(f"/api/projects/{p['id']}/versions", json={"name": "2.0", "fork_from_id": versions[0]["id"]}, headers=auth).json()
    tree = client.get(f"/api/projects/{p['id']}/tree", params={"version_id": v2["id"]}, headers=auth).json()
    assert tree["version_id"] == v2["id"] and tree["guides"][0]["pages"][0]["slug"] == "introducao"
    assert client.delete(f"/api/projects/{p['id']}/versions/{versions[0]['id']}", headers=auth).status_code == 400
    client.patch(f"/api/projects/{p['id']}/versions/{v2['id']}", json={"is_default": True}, headers=auth)
    assert client.get(f"/api/public/projects/{p['slug']}").json()["version"]["slug"] == "2.0"
    assert client.delete(f"/api/projects/{p['id']}/versions/{versions[0]['id']}", headers=auth).status_code == 204


def test_no_signup_team_or_members(client, auth):
    """Não há cadastro pelo site, convites, equipe nem membros por projeto: só a conta de administrador."""
    p = client.post("/api/projects", json={"name": "Sem equipe"}, headers=auth).json()
    assert client.post("/api/auth/register", json={"name": "X", "email": "x@teste.com", "password": "segredo123"}).status_code in (404, 405)
    assert client.get("/api/team", headers=auth).status_code == 404
    assert client.get(f"/api/projects/{p['id']}/members", headers=auth).status_code == 404
    assert client.get("/api/auth/config").json() == {"demo_login": True}


def test_create_admin_creates_account_and_resets_password(client):
    import uuid

    from app.database import SessionLocal
    from app.manage import create_admin

    email = f"adm{uuid.uuid4().hex[:8]}@teste.com"
    with SessionLocal() as db:
        _, created = create_admin(db, email, "Admin", "123456")
    assert created
    assert client.post("/api/auth/login", json={"email": email, "password": "123456"}).status_code == 200

    with SessionLocal() as db:
        user, created = create_admin(db, email.upper(), "Ignorado", "outra-senha")
    assert not created and user.name == "Admin"
    assert client.post("/api/auth/login", json={"email": email, "password": "123456"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": email, "password": "outra-senha"}).status_code == 200

def test_revisions_and_restore(client, auth):
    p = _project(client, auth, "Historico")
    page_id = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()["guides"][0]["pages"][0]["id"]
    client.patch(f"/api/pages/{page_id}", json={"content": "versão 2"}, headers=auth)
    client.patch(f"/api/pages/{page_id}", json={"content": "versão 3"}, headers=auth)
    client.patch(f"/api/pages/{page_id}", json={"hidden": True}, headers=auth)  # não gera revisão
    revs = client.get(f"/api/pages/{page_id}/revisions", headers=auth).json()
    assert [r["content"] for r in revs][:1] == ["versão 2"] and len(revs) == 2
    restored = client.post(f"/api/pages/{page_id}/revisions/{revs[0]['id']}/restore", headers=auth).json()
    assert restored["content"] == "versão 2" and restored["updated_by"] == "Teste"
    assert len(client.get(f"/api/pages/{page_id}/revisions", headers=auth).json()) == 3


def test_sync_import_diff_and_changelog(client, auth):
    p = _project(client, auth, "Sync")
    import json

    r1 = client.post(f"/api/projects/{p['id']}/import", data={"content": json.dumps(SPEC_V1)}, headers=auth).json()
    assert r1["endpoints"] == 3
    page = client.get(f"/api/public/projects/{p['slug']}/reference/criar-pedido").json()
    r2 = client.post(f"/api/projects/{p['id']}/import", data={"content": json.dumps(SPEC_V2), "mode": "sync"}, headers=auth).json()
    assert (r2["endpoints"], r2["updated"], r2["hidden"]) == (1, 2, 1)
    diff = r2["diff"]
    assert [c["path"] for c in diff["added"]] == ["/refunds"]
    assert [c["path"] for c in diff["removed"]] == ["/orders/{id}"]
    changed = {(c["method"], c["path"]): c for c in diff["changed"]}
    assert changed[("get", "/orders")]["breaking"] is True
    assert any("customer_id" in d for d in changed[("post", "/orders")]["details"])
    # a página foi atualizada no lugar (mesmo id), não duplicada
    assert client.get(f"/api/public/projects/{p['slug']}/reference/criar-pedido").json()["id"] == page["id"]
    entries = client.get(f"/api/projects/{p['id']}/changelog", headers=auth).json()
    entry = next(e for e in entries if e["id"] == r2["changelog_entry_id"])
    assert entry["hidden"] is True and "incompatíveis" in entry["content"]


def test_quality_report(client, auth):
    p = _project(client, auth, "Qualidade")
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    intro = tree["guides"][0]["pages"][0]["id"]
    client.patch(f"/api/pages/{intro}", json={"content": "Veja [inexistente](/guides/nao-existe) e mais texto para não ser considerado vazio pela checagem."}, headers=auth)
    ep = client.post(f"/api/projects/{p['id']}/pages", json={"category_id": tree["reference"][0]["id"], "title": "Ver item", "kind": "endpoint", "path": "/items/{id}"}, headers=auth).json()
    report = client.get(f"/api/projects/{p['id']}/quality", headers=auth).json()
    codes = {(i["page_id"], i["code"]) for i in report["issues"]}
    assert (intro, "broken_link") in codes
    assert (ep["id"], "undocumented_path_param") in codes and (ep["id"], "no_description") in codes
    assert 0 <= report["score"] < 100


def test_postman_and_llms_full(client):
    col = client.get("/api/public/projects/nimbus-crm/postman.json").json()
    assert col["info"]["schema"].endswith("v2.1.0/collection.json")
    folders = {f["name"]: f for f in col["item"]}
    criar = next(i for i in folders["Clientes"]["item"] if i["name"] == "Criar cliente")
    assert criar["request"]["method"] == "POST" and '"name"' in criar["request"]["body"]["raw"]
    assert col["auth"]["type"] == "apikey"
    full = client.get("/api/public/projects/nimbus-crm/llms-full.txt").text
    assert "<!-- página: reference/criar-cliente -->" in full and "`document`" in full


def test_mcp_server(client):
    init = client.post("/mcp/nimbus-crm", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}).json()
    assert init["result"]["protocolVersion"] == "2025-06-18" and "tools" in init["result"]["capabilities"]
    assert client.post("/mcp/nimbus-crm", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    tools = client.post("/mcp/nimbus-crm", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()["result"]["tools"]
    assert {t["name"] for t in tools} == {"search_docs", "get_page", "list_pages"}
    found = client.post("/mcp/nimbus-crm", json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "search_docs", "arguments": {"query": "criar cliente"}}}).json()
    assert "slug=criar-cliente" in found["result"]["content"][0]["text"]
    page = client.post("/mcp/nimbus-crm", json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "get_page", "arguments": {"section": "reference", "slug": "criar-cliente"}}}).json()
    assert "POST" in page["result"]["content"][0]["text"] and page["result"]["isError"] is False
    bad = client.post("/mcp/nimbus-crm", json={"jsonrpc": "2.0", "id": 5, "method": "nada"}).json()
    assert bad["error"]["code"] == -32601


def test_search_tracking_and_stats(client, demo_auth):
    for q in ("webhook", "webhook", "boleto"):
        client.get("/api/public/projects/nimbus-crm/search", params={"q": q, "track": True})
    pid = next(p["id"] for p in client.get("/api/projects", headers=demo_auth).json() if p["slug"] == "nimbus-crm")
    stats = client.get(f"/api/projects/{pid}/stats", headers=demo_auth).json()
    assert any(s["query"] == "webhook" and s["count"] >= 2 for s in stats["top_searches"])
    assert any(s["query"] == "boleto" for s in stats["failed_searches"])


def test_ask_disabled_without_key(client):
    nav = client.get("/api/public/projects/nimbus-crm").json()
    assert nav["project"]["ai_enabled"] is False
    r = client.post("/api/public/projects/nimbus-crm/ask", json={"question": "Como autentico?"})
    assert r.status_code == 503


def test_rate_limit_login(client):
    for _ in range(10):
        client.post("/api/auth/login", json={"email": "x@y.com", "password": "errada"})
    r = client.post("/api/auth/login", json={"email": "x@y.com", "password": "errada"})
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_account_password_change(client):
    email, h = make_user(client)
    assert client.post("/api/auth/password", json={"current_password": "errada", "new_password": "novasenha123"}, headers=h).status_code == 400
    assert client.post("/api/auth/password", json={"current_password": "segredo123", "new_password": "novasenha123"}, headers=h).status_code == 204
    assert client.post("/api/auth/login", json={"email": email, "password": "novasenha123"}).status_code == 200
    assert client.patch("/api/auth/me", json={"name": "Novo Nome"}, headers=h).json()["name"] == "Novo Nome"


def test_security_headers_and_ready(client):
    r = client.get("/api/ready")
    assert r.status_code == 200 and r.json()["status"] == "ready"
    assert r.headers["x-content-type-options"] == "nosniff" and "x-request-id" in r.headers


def test_tryit_mock_shortcut(client):
    r = client.post("/api/tryit", json={"method": "get", "url": "http://localhost:8000/api/mock/nimbus-crm/v1/customers/1"})
    assert r.status_code == 200 and r.json()["status"] == 200 and r.json()["headers"]["x-docly-mock"] == "true"


def test_robots_and_sitemap(client):
    robots = client.get("/robots.txt").text
    assert "sitemap.xml" in robots and "Disallow: /dashboard" in robots
    sm = client.get("/api/public/projects/nimbus-crm/sitemap.xml")
    assert sm.status_code == 200 and "/docs/nimbus-crm/v/2.0/reference/criar-cliente" in sm.text
