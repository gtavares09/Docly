SWAGGER2_YAML = """
swagger: "2.0"
info: {title: Pet API, version: "1"}
host: pets.example.com
basePath: /v2
schemes: [https]
securityDefinitions:
  key: {type: apiKey, in: header, name: X-Key}
definitions:
  Pet:
    type: object
    properties:
      id: {type: integer}
      name: {type: string}
paths:
  /pets/{petId}:
    get:
      tags: [Pets]
      summary: Buscar pet
      parameters:
        - {name: petId, in: path, required: true, type: integer}
      responses:
        "200":
          description: ok
          schema: {$ref: "#/definitions/Pet"}
    post:
      tags: [Pets]
      summary: Atualizar pet
      parameters:
        - {name: petId, in: path, required: true, type: integer}
        - name: body
          in: body
          schema: {$ref: "#/definitions/Pet"}
      responses:
        "200": {description: ok}
"""


def test_demo_seed_and_login(client):
    r = client.post("/api/auth/login", json={"email": "demo@docly.dev", "password": "docly123"})
    assert r.status_code == 200
    token = r.json()["token"]
    projects = client.get("/api/projects", headers={"Authorization": f"Bearer {token}"}).json()
    assert projects[0]["slug"] == "nimbus-crm"
    assert projects[0]["endpoint_count"] == 10
    assert projects[0]["page_count"] == 6


def test_login_wrong_password(client):
    r = client.post("/api/auth/login", json={"email": "demo@docly.dev", "password": "errada"})
    assert r.status_code == 401


def test_public_nav_page_search(client):
    nav = client.get("/api/public/projects/nimbus-crm").json()
    assert [c["title"] for c in nav["reference"]] == ["Clientes", "Negócios", "Webhooks"]
    assert nav["project"]["auth_type"] == "apiKey" and nav["project"]["auth_name"] == "token"
    page = client.get("/api/public/projects/nimbus-crm/reference/criar-cliente").json()
    assert page["method"] == "post" and page["path"] == "/customers"
    body = page["api"]["requestBody"]
    assert body["required"] is True and "address" in body["schema"]["properties"]
    assert {r["status"] for r in page["api"]["responses"]} == {"201", "401", "422"}
    assert page["prev"]["slug"] == "listar-clientes"
    hits = client.get("/api/public/projects/nimbus-crm/search", params={"q": "token"}).json()
    assert hits and hits[0]["title"] in ("Validar token", "Autenticação")


def test_path_params_merged_from_path_item(client):
    page = client.get("/api/public/projects/nimbus-crm/reference/ver-cliente").json()
    names = {(p["name"], p["in"]) for p in page["api"]["parameters"]}
    assert names == {("id", "path"), ("with", "query")}


def test_mock_server_and_tryit(client):
    r = client.get("/api/mock/nimbus-crm/v1/customers/55")
    assert r.status_code == 200 and r.json()["data"]["id"] == 1842
    r = client.post("/api/mock/nimbus-crm/v1/customers", json={})
    assert r.status_code == 201
    r = client.get("/api/mock/nimbus-crm/v1/nao-existe")
    assert r.status_code == 404
    bad = client.post("/api/tryit", json={"method": "get", "url": "ftp://x"})
    assert bad.status_code == 400


def test_project_crud_pages_and_reorder(client, auth):
    p = client.post("/api/projects", json={"name": "Minha API Ação"}, headers=auth).json()
    assert p["slug"] == "minha-api-acao"
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    ref_cat = tree["reference"][0]["id"]
    ep = client.post(f"/api/projects/{p['id']}/pages", json={"category_id": ref_cat, "title": "Criar pedido", "kind": "endpoint", "method": "post", "path": "/orders"}, headers=auth).json()
    api = {"parameters": [{"name": "X-Trace", "in": "header", "schema": {"type": "string"}}], "requestBody": {"schema": {"type": "object", "properties": {"sku": {"type": "string"}}}}, "responses": [{"status": "201", "example": "{}"}]}
    upd = client.patch(f"/api/pages/{ep['id']}", json={"api": api, "hidden": True}, headers=auth).json()
    assert upd["api"]["parameters"][0]["in"] == "header" and upd["hidden"] is True
    # escondida não aparece no público, mas aparece no preview do dono
    assert client.get(f"/api/public/projects/{p['slug']}/reference/criar-pedido").status_code == 404
    assert client.get(f"/api/public/projects/{p['slug']}/reference/criar-pedido", params={"preview": True}, headers=auth).status_code == 200
    second = client.post(f"/api/projects/{p['id']}/pages", json={"category_id": ref_cat, "title": "Criar pedido", "kind": "endpoint"}, headers=auth).json()
    assert second["slug"] == "criar-pedido-2"
    r = client.post(f"/api/projects/{p['id']}/reorder", json={"items": [{"id": second["id"], "type": "page", "order": 0}, {"id": ep["id"], "type": "page", "order": 1}]}, headers=auth)
    assert r.status_code == 204
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    assert [x["id"] for x in tree["reference"][0]["pages"]] == [second["id"], ep["id"]]


def test_logged_in_account_sees_and_edits_every_project(client, auth):
    """Conta única de administrador: quem está logado vê e edita tudo, inclusive projetos privados."""
    demo = client.post("/api/auth/login", json={"email": "demo@docly.dev", "password": "docly123"}).json()["token"]
    other = client.post("/api/projects", json={"name": "Privado da demo"}, headers={"Authorization": f"Bearer {demo}"}).json()
    client.patch(f"/api/projects/{other['id']}", json={"is_public": False}, headers={"Authorization": f"Bearer {demo}"})

    assert any(p["id"] == other["id"] for p in client.get("/api/projects", headers=auth).json())
    assert client.get(f"/api/projects/{other['id']}", headers=auth).json()["role"] == "owner"
    assert client.patch(f"/api/projects/{other['id']}", json={"description": "editado"}, headers=auth).status_code == 200
    assert client.get(f"/api/public/projects/{other['slug']}", headers=auth).status_code == 200
    # Visitante não vê o privado nem a lista de projetos.
    assert client.get(f"/api/public/projects/{other['slug']}").status_code == 404
    assert client.get("/api/projects").status_code == 401


def test_private_project_hidden(client, auth):
    p = client.post("/api/projects", json={"name": "Privado"}, headers=auth).json()
    client.patch(f"/api/projects/{p['id']}", json={"is_public": False}, headers=auth)
    assert client.get(f"/api/public/projects/{p['slug']}").status_code == 404
    assert client.get(f"/api/public/projects/{p['slug']}", headers=auth).status_code == 200


def test_import_swagger2_yaml_and_export(client, auth):
    p = client.post("/api/projects", json={"name": "Pets"}, headers=auth).json()
    r = client.post(f"/api/projects/{p['id']}/import", data={"content": SWAGGER2_YAML}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["endpoints"] == 2
    proj = client.get(f"/api/projects/{p['id']}", headers=auth).json()
    assert proj["base_url"] == "https://pets.example.com/v2" and proj["auth_name"] == "X-Key"
    page = client.get(f"/api/public/projects/{p['slug']}/reference/atualizar-pet").json()
    assert page["api"]["requestBody"]["schema"]["properties"]["name"]["type"] == "string"
    spec = client.get(f"/api/projects/{p['id']}/export/openapi.json", headers=auth).json()
    assert spec["openapi"] == "3.1.0" and "/pets/{petId}" in spec["paths"]
    assert set(spec["paths"]["/pets/{petId}"]) == {"get", "post"}


def test_import_rejects_garbage(client, auth):
    p = client.post("/api/projects", json={"name": "Lixo"}, headers=auth).json()
    r = client.post(f"/api/projects/{p['id']}/import", data={"content": "isto não é openapi"}, headers=auth)
    assert r.status_code == 400


def test_feedback_and_stats(client, auth):
    demo = client.post("/api/auth/login", json={"email": "demo@docly.dev", "password": "docly123"}).json()["token"]
    h = {"Authorization": f"Bearer {demo}"}
    pid = next(p["id"] for p in client.get("/api/projects", headers=h).json() if p["slug"] == "nimbus-crm")
    page = client.get("/api/public/projects/nimbus-crm/guides/introducao").json()
    assert client.post("/api/public/projects/nimbus-crm/feedback", json={"page_id": page["id"], "helpful": False, "comment": "Faltou exemplo em PHP"}).status_code == 204
    stats = client.get(f"/api/projects/{pid}/stats", headers=h).json()
    assert stats["helpful_no"] >= 1 and stats["recent_feedback"][0]["comment"] == "Faltou exemplo em PHP"
    assert stats["views"] >= 1


def test_llms_txt(client):
    r = client.get("/api/public/projects/nimbus-crm/llms.txt")
    assert r.status_code == 200 and "POST /customers" in r.text


def test_datetimes_are_timezone_aware(client):
    page = client.get("/api/public/projects/nimbus-crm/guides/introducao").json()
    assert page["updated_at"].endswith(("Z", "+00:00"))


def test_delete_category_and_project_cascade(client, auth):
    p = client.post("/api/projects", json={"name": "Apagar"}, headers=auth).json()
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    cat = tree["guides"][0]
    parent = cat["pages"][0]
    child = client.post(f"/api/projects/{p['id']}/pages", json={"category_id": cat["id"], "title": "Filha", "parent_id": parent["id"]}, headers=auth).json()
    assert child["parent_id"] == parent["id"]
    client.post("/api/public/projects/apagar/feedback", json={"page_id": parent["id"], "helpful": True})
    assert client.delete(f"/api/pages/{parent['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/pages/{child['id']}", headers=auth).json()["parent_id"] is None
    assert client.delete(f"/api/categories/{cat['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/pages/{child['id']}", headers=auth).status_code == 404
    assert client.delete(f"/api/projects/{p['id']}", headers=auth).status_code == 204
    assert client.get("/api/public/projects/apagar").status_code == 404


def test_upload_rejects_unknown_types(client, auth):
    r = client.post("/api/uploads", files={"file": ("x.exe", b"MZ", "application/octet-stream")}, headers=auth)
    assert r.status_code == 400
    r = client.post("/api/uploads", files={"file": ("logo.png", b"\x89PNG\r\n", "image/png")}, headers=auth)
    assert r.status_code == 200 and r.json()["url"].startswith("/uploads/")
    served = client.get(r.json()["url"])
    assert served.status_code == 200 and "sandbox" in served.headers["content-security-policy"]


def test_public_projects_list_for_visitors(client, auth):
    """A página inicial do site lista só as documentações públicas, sem login."""
    pub = client.post("/api/projects", json={"name": "Lista Pública"}, headers=auth).json()
    priv = client.post("/api/projects", json={"name": "Lista Privada"}, headers=auth).json()
    client.patch(f"/api/projects/{priv['id']}", json={"is_public": False}, headers=auth)

    r = client.get("/api/public/projects")
    assert r.status_code == 200
    slugs = [p["slug"] for p in r.json()]
    assert pub["slug"] in slugs and priv["slug"] not in slugs
    item = next(p for p in r.json() if p["slug"] == pub["slug"])
    assert set(item) == {"slug", "name", "description", "logo_url", "primary_color"}
