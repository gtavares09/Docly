"""Importação segura (regras de exclusão, ocultos à mão), Postman, pré-visualização e sincronização pelo CI."""

import json

import yaml

from app.services.openapi import _path_matches, compile_exclusions, is_excluded
from app.services.postman import postman_to_openapi, schema_from_example

CRM_SPEC = {
    "openapi": "3.0.3",
    "info": {"title": "CRM API", "version": "1.0.0"},
    "servers": [{"url": "https://api.exemplo.com"}, {"url": "https://sandbox.exemplo.com"}],
    "components": {"securitySchemes": {"key": {"type": "apiKey", "in": "header", "name": "Authorization"}}},
    "paths": {
        "/v1/crm/deals/": {
            "get": {"tags": ["Oportunidades"], "summary": "Listar oportunidades", "parameters": [{"name": "status", "in": "query", "schema": {"type": "integer"}}], "responses": {"200": {"description": "ok"}}},
            "post": {"tags": ["Oportunidades"], "summary": "Criar oportunidade", "responses": {"201": {"description": "ok"}}},
        },
        "/v1/crm/deals/{id}/": {"get": {"tags": ["Oportunidades"], "summary": "Ver oportunidade", "responses": {"200": {"description": "ok"}}}},
        "/v1/super-admin/accounts/": {"get": {"tags": ["Super Admin"], "summary": "Listar contas (super admin)", "responses": {"200": {"description": "ok"}}}},
        "/v1/super-admin/accounts/{id}/impersonate/": {"post": {"tags": ["Super Admin"], "summary": "Personificar", "responses": {"200": {"description": "ok"}}}},
        "/v1/service/token/": {"post": {"tags": ["Auth"], "summary": "Emitir token de serviço", "responses": {"200": {"description": "ok"}}}},
        "/v1/login/": {"post": {"tags": ["Auth"], "summary": "Login", "responses": {"200": {"description": "ok"}}}},
        "/v1/crm/debug/": {"get": {"tags": ["Oportunidades"], "summary": "Debug", "x-internal": True, "responses": {"200": {"description": "ok"}}}},
    },
}

POSTMAN = {
    "info": {"_postman_id": "abc", "name": "CRM Exemplo", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json", "description": "Coleção do CRM"},
    "variable": [{"key": "baseUrl", "value": "https://api.exemplo.com"}, {"key": "token", "value": ""}],
    "item": [
        {
            "name": "Oportunidades",
            "description": "Deals do CRM",
            "item": [
                {
                    "name": "Listar oportunidades abertas",
                    "request": {
                        "method": "GET",
                        "header": [{"key": "Authorization", "value": "{{token}}"}, {"key": "X-Client-Id", "value": "42", "description": "Conta gerenciada"}],
                        "url": {
                            "raw": "{{baseUrl}}/v1/crm/deals/?status=0&page_size=50",
                            "host": ["{{baseUrl}}"], "path": ["v1", "crm", "deals", ""],
                            "query": [{"key": "status", "value": "0", "description": "0=Aberta"}, {"key": "page_size", "value": "50"}],
                        },
                    },
                    "response": [{
                        "name": "Lista paginada", "code": 200, "header": [{"key": "Content-Type", "value": "application/json"}],
                        "body": json.dumps({"count": 2, "results": [{"id": 1, "title": "Consórcio", "created_at": "2026-11-01T10:00:00Z"}]}),
                    }],
                },
                {
                    "name": "Listar oportunidades ganhas",
                    "request": {"method": "GET", "header": [{"key": "Authorization", "value": "{{token}}"}], "url": {"raw": "{{baseUrl}}/v1/crm/deals/?status=1&owner_id=7", "query": [{"key": "status", "value": "1"}, {"key": "owner_id", "value": "7"}]}},
                },
                {
                    "name": "Ver oportunidade",
                    "request": {"method": "GET", "header": [{"key": "Authorization", "value": "{{token}}"}], "url": {"raw": "{{baseUrl}}/v1/crm/deals/:id/", "variable": [{"key": "id", "value": "123", "description": "ID do deal"}]}},
                },
                {
                    "name": "Notas",
                    "item": [{
                        "name": "Criar nota",
                        "request": {
                            "method": "POST",
                            "header": [{"key": "Authorization", "value": "{{token}}"}, {"key": "Content-Type", "value": "application/json"}],
                            "body": {"mode": "raw", "raw": "{\n  \"deal\": {{dealId}},\n  \"text\": \"Cliente pediu retorno\"\n}", "options": {"raw": {"language": "json"}}},
                            "url": "{{baseUrl}}/v1/crm/deals/{{dealId}}/notes/",
                        },
                    }],
                },
            ],
        },
        {
            "name": "Login",
            "request": {"method": "POST", "body": {"mode": "urlencoded", "urlencoded": [{"key": "email", "value": "eu@empresa.com"}, {"key": "password", "value": "{{senha}}"}]}, "url": "{{baseUrl}}/v1/login/"},
        },
    ],
}


def _project(client, auth, name):
    return client.post("/api/projects", json={"name": name}, headers=auth).json()


def _import(client, auth, project_id, spec, **data):
    payload = {"content": json.dumps(spec) if isinstance(spec, dict) else spec, **{k: str(v).lower() if isinstance(v, bool) else v for k, v in data.items()}}
    return client.post(f"/api/projects/{project_id}/import", data=payload, headers=auth)


def _endpoints(client, auth, project_id):
    tree = client.get(f"/api/projects/{project_id}/tree", headers=auth).json()
    return {(p["method"], p["path"]): p for c in tree["reference"] for p in c["pages"]}


# ------------------------------------------------------------------ regras (unitário)
def test_exclusion_patterns():
    rules = compile_exclusions(["/v1/super-admin", "POST /v1/service/token/", "tag:Interno", "# comentário", "/v1/*/debug/"])
    assert is_excluded("get", "/v1/super-admin/accounts/", [], rules)
    assert is_excluded("get", "/v1/super-admin", [], rules)
    assert not is_excluded("get", "/v1/super-administrators/", [], rules)  # prefixo por segmento, não por texto
    assert is_excluded("post", "/v1/service/token/", [], rules)
    assert not is_excluded("get", "/v1/service/token/", [], rules)  # a regra tem método
    assert is_excluded("get", "/x", ["interno"], rules)
    assert is_excluded("get", "/v1/crm/debug/", [], rules)
    assert not is_excluded("get", "/v1/crm/deals/", ["Oportunidades"], rules)
    assert _path_matches("/v1/a/b/c", "/v1/*") and not _path_matches("/v2/a", "/v1/*")


def test_manually_hidden_endpoint_stays_hidden_after_sync(client, auth):
    p = _project(client, auth, "Oculto à mão")
    assert _import(client, auth, p["id"], CRM_SPEC).status_code == 200
    admin = _endpoints(client, auth, p["id"])[("get", "/v1/super-admin/accounts/")]
    client.patch(f"/api/pages/{admin['id']}", json={"hidden": True}, headers=auth)
    _import(client, auth, p["id"], CRM_SPEC, mode="sync")
    assert _endpoints(client, auth, p["id"])[("get", "/v1/super-admin/accounts/")]["hidden"] is True
    assert client.get(f"/api/public/projects/{p['slug']}/reference/{admin['slug']}").status_code == 404


def test_sync_hidden_endpoint_comes_back_when_it_returns(client, auth):
    p = _project(client, auth, "Volta")
    _import(client, auth, p["id"], CRM_SPEC)
    without_login = json.loads(json.dumps(CRM_SPEC))
    del without_login["paths"]["/v1/login/"]
    assert _import(client, auth, p["id"], without_login).json()["hidden"] == 1
    assert _endpoints(client, auth, p["id"])[("post", "/v1/login/")]["hidden"] is True
    _import(client, auth, p["id"], CRM_SPEC)
    assert _endpoints(client, auth, p["id"])[("post", "/v1/login/")]["hidden"] is False


def test_exclusion_rules_keep_internal_routes_out(client, auth):
    p = _project(client, auth, "Exclusao")
    client.patch(f"/api/projects/{p['id']}", json={"import_exclude": ["/v1/super-admin", "POST /v1/service/token/", "  ", "/v1/super-admin"]}, headers=auth)
    assert client.get(f"/api/projects/{p['id']}", headers=auth).json()["import_exclude"] == ["/v1/super-admin", "POST /v1/service/token/"]
    r = _import(client, auth, p["id"], CRM_SPEC).json()
    assert r["endpoints"] == 4  # deals x3 + login; super-admin x2, service token e x-internal ficam de fora
    assert {(c["method"], c["path"]) for c in r["excluded"]} == {
        ("get", "/v1/super-admin/accounts/"), ("post", "/v1/super-admin/accounts/{id}/impersonate/"),
        ("post", "/v1/service/token/"), ("get", "/v1/crm/debug/"),
    }
    eps = _endpoints(client, auth, p["id"])
    assert ("get", "/v1/super-admin/accounts/") not in eps and ("post", "/v1/service/token/") not in eps
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    assert "Super Admin" not in [c["title"] for c in tree["reference"]]
    # nada vaza pelos arquivos públicos
    public = json.dumps(client.get(f"/api/public/projects/{p['slug']}/openapi.json").json())
    assert "super-admin" not in public and "service/token" not in public
    assert "super-admin" not in client.get(f"/api/public/projects/{p['slug']}/postman.json").text


def test_new_rule_hides_already_published_endpoint_without_listing_it_as_removed(client, auth):
    p = _project(client, auth, "Regra depois")
    _import(client, auth, p["id"], CRM_SPEC)
    assert _endpoints(client, auth, p["id"])[("get", "/v1/super-admin/accounts/")]["hidden"] is False
    client.patch(f"/api/projects/{p['id']}", json={"import_exclude": ["tag:super admin"]}, headers=auth)
    r = _import(client, auth, p["id"], CRM_SPEC, mode="sync").json()
    eps = _endpoints(client, auth, p["id"])
    assert eps[("get", "/v1/super-admin/accounts/")]["hidden"] is True
    assert eps[("post", "/v1/super-admin/accounts/{id}/impersonate/")]["hidden"] is True
    assert not any("super-admin" in c["path"] for c in r["diff"]["removed"])  # o changelog não cita rotas internas
    # se a regra sair, os endpoints ocultados pela regra voltam
    client.patch(f"/api/projects/{p['id']}", json={"import_exclude": []}, headers=auth)
    _import(client, auth, p["id"], CRM_SPEC, mode="sync")
    assert _endpoints(client, auth, p["id"])[("get", "/v1/super-admin/accounts/")]["hidden"] is False


def test_new_endpoints_arrive_hidden_and_can_be_published_in_bulk(client, auth):
    p = _project(client, auth, "Revisao")
    client.patch(f"/api/projects/{p['id']}", json={"import_new_hidden": True}, headers=auth)
    r = _import(client, auth, p["id"], CRM_SPEC).json()
    assert r["new_hidden"] == r["endpoints"] == len(r["new_hidden_ids"]) == 7
    assert all(e["hidden"] for e in _endpoints(client, auth, p["id"]).values())
    deals = [e["id"] for (m, path), e in _endpoints(client, auth, p["id"]).items() if path.startswith("/v1/crm/deals")]
    assert client.post(f"/api/projects/{p['id']}/pages/visibility", json={"page_ids": deals, "hidden": False}, headers=auth).status_code == 204
    visible = [k for k, e in _endpoints(client, auth, p["id"]).items() if not e["hidden"]]
    assert len(visible) == 3
    # quem publicou à mão decide: a próxima sincronização não esconde de novo
    _import(client, auth, p["id"], CRM_SPEC)
    assert len([k for k, e in _endpoints(client, auth, p["id"]).items() if not e["hidden"]]) == 3


def test_dry_run_changes_nothing(client, auth):
    p = _project(client, auth, "Previa")
    r = _import(client, auth, p["id"], CRM_SPEC, dry_run=True).json()
    assert r["dry_run"] is True and r["endpoints"] == 7 and r["diff"]["added"]
    assert _endpoints(client, auth, p["id"]) == {}
    assert client.get(f"/api/projects/{p['id']}", headers=auth).json()["base_url"] == ""


def test_import_fills_base_url_servers_and_auth(client, auth):
    p = _project(client, auth, "Servidores")
    _import(client, auth, p["id"], CRM_SPEC)
    proj = client.get(f"/api/projects/{p['id']}", headers=auth).json()
    assert proj["base_url"] == "https://api.exemplo.com"
    assert proj["servers"] == [{"name": "Sandbox", "url": "https://sandbox.exemplo.com"}]
    assert (proj["auth_type"], proj["auth_name"]) == ("apiKey", "Authorization")
    nav = client.get(f"/api/public/projects/{p['slug']}").json()
    assert nav["project"]["servers"][0]["name"] == "Sandbox"
    bad = client.patch(f"/api/projects/{p['id']}", json={"servers": [{"name": "Local", "url": "localhost:8000"}]}, headers=auth)
    assert bad.status_code == 422


# ------------------------------------------------------------------ Postman
def test_postman_conversion_unit():
    spec = postman_to_openapi(POSTMAN)
    assert spec["servers"] == [{"url": "https://api.exemplo.com"}]
    assert spec["components"]["securitySchemes"]["auth"] == {"type": "apiKey", "name": "Authorization", "in": "header"}
    deals = spec["paths"]["/v1/crm/deals/"]["get"]
    names = {(p["name"], p["in"]) for p in deals["parameters"]}
    # as duas listagens viraram um endpoint só, com os filtros das duas
    assert {("status", "query"), ("page_size", "query"), ("owner_id", "query"), ("X-Client-Id", "header")} <= names
    assert ("Authorization", "header") not in names
    example = deals["responses"]["200"]["content"]["application/json"]["example"]
    assert example["count"] == 2
    schema = deals["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema["properties"]["results"]["items"]["properties"]["created_at"]["format"] == "date-time"
    detail = spec["paths"]["/v1/crm/deals/{id}/"]["get"]
    assert detail["parameters"][0] == {"name": "id", "in": "path", "required": True, "description": "ID do deal", "schema": {"type": "integer", "example": 123}}
    note = spec["paths"]["/v1/crm/deals/{dealId}/notes/"]["post"]
    assert note["tags"] == ["Oportunidades / Notas"]
    # o lugar da subpasta na árvore vai junto da tag
    assert {"name": "Oportunidades / Notas", "x-docly-path": ["Oportunidades", "Notas"]} in spec["tags"]
    assert note["requestBody"]["content"]["application/json"]["example"]["text"] == "Cliente pediu retorno"
    login = spec["paths"]["/v1/login/"]["post"]
    assert set(login["requestBody"]["content"]["application/x-www-form-urlencoded"]["schema"]["properties"]) == {"email", "password"}
    assert any("unidas" in w for w in spec["x-docly-warnings"])
    assert schema_from_example({"a": [1]})["properties"]["a"] == {"type": "array", "items": {"type": "integer", "example": 1}}


USERS_OPTIONS_DOC = """Lista enxuta de usuários para seletores.

**Permissão:** qualquer usuário autenticado.

**Resposta** `200` (array puro, ordenado por nome)

```json
[
  {"id": 12, "name": "Ana Souza", "email": "ana.souza@empresa.com.br", "avatar": null, "is_active": true}
]
```

**Resposta** `404`

```json
{"detail": "Não encontrado", "items": [...]}
```

Resposta de erro (sem status, fica de fora)

```json
{"detail": "x"}
```

### Observações

- Honra o header `X-Client-Id`.
"""


def _postman_with(item):
    return {"info": {"_postman_id": "x", "name": "C", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"}, "item": [item]}


def test_postman_response_written_in_description_becomes_example():
    request = {"method": "GET", "description": USERS_OPTIONS_DOC.replace("\n", "\r\n"), "url": "https://api.x.com/v1/crm/users/options/"}
    op = postman_to_openapi(_postman_with({"name": "Listar opções", "request": request}))["paths"]["/v1/crm/users/options/"]["get"]
    ok = op["responses"]["200"]
    assert ok["description"] == "Array puro, ordenado por nome"
    media = ok["content"]["application/json"]
    assert media["example"][0]["name"] == "Ana Souza"
    assert media["schema"]["items"]["properties"]["email"]["format"] == "email"
    # JSON com "..." não vira schema, mas o exemplo fica
    assert op["responses"]["404"]["content"]["application/json"] == {"example": '{"detail": "Não encontrado", "items": [...]}'}
    assert set(op["responses"]) == {"200", "404"}  # sem o "200 OK" vazio de quando não há exemplo
    assert op["description"].startswith("Lista enxuta")  # o texto continua na documentação

    # exemplo salvo no Postman tem prioridade sobre o texto
    saved = {"name": "Salvo", "code": 200, "header": [], "body": '[{"id": 1}]'}
    op = postman_to_openapi(_postman_with({"name": "Listar", "request": request, "response": [saved]}))["paths"]["/v1/crm/users/options/"]["get"]
    assert op["responses"]["200"]["content"]["application/json"]["example"] == [{"id": 1}]

    # sem status na linha ("**Resposta:**"), vale como 200; descrição sem resposta mantém o 200 OK
    plain = {"method": "GET", "description": "**Resposta:**\n\n```\n{\"ok\": true}\n```", "url": "https://api.x.com/a/"}
    assert postman_to_openapi(_postman_with({"name": "A", "request": plain}))["paths"]["/a/"]["get"]["responses"]["200"]["content"]["application/json"]["example"] == {"ok": True}
    none = {"method": "GET", "description": "Só texto.\n\n```json\n{}\n```", "url": "https://api.x.com/b/"}
    assert postman_to_openapi(_postman_with({"name": "B", "request": none}))["paths"]["/b/"]["get"]["responses"] == {"200": {"description": "OK"}}


def test_postman_import_creates_docs(client, auth):
    p = _project(client, auth, "Do Postman")
    r = _import(client, auth, p["id"], POSTMAN).json()
    assert r["source"] == "postman" and r["endpoints"] == 4 and r["title"] == "CRM Exemplo"
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    assert {"Oportunidades", "Notas", "Endpoints"} <= {c["title"] for c in tree["reference"]}
    proj = client.get(f"/api/projects/{p['id']}", headers=auth).json()
    assert proj["base_url"] == "https://api.exemplo.com" and proj["auth_type"] == "apiKey"
    # exportar de volta para o Postman mantém as rotas
    col = client.get(f"/api/projects/{p['id']}/export/postman.json", headers=auth).json()
    def walk(items):
        for i in items:
            yield from walk(i["item"]) if "item" in i else [i["request"]["url"]["raw"]]

    raws = set(walk(col["item"]))
    assert "{{baseUrl}}/v1/crm/deals/:dealId/notes/" in raws  # dentro da subpasta Notas
    assert "{{baseUrl}}/v1/crm/deals/:id/" in raws


def test_postman_wrapped_and_environment_files(client, auth):
    p = _project(client, auth, "Postman API")
    assert _import(client, auth, p["id"], {"collection": POSTMAN}).json()["source"] == "postman"
    env = {"id": "x", "name": "Produção", "values": [{"key": "baseUrl", "value": "https://x"}], "_postman_variable_scope": "environment"}
    r = _import(client, auth, p["id"], env)
    assert r.status_code == 400 and "ambiente do Postman" in r.json()["detail"]


def test_export_yaml_round_trip(client, auth):
    p = _project(client, auth, "Yaml")
    _import(client, auth, p["id"], CRM_SPEC)
    text = client.get(f"/api/projects/{p['id']}/export/openapi.yaml", headers=auth).text
    spec = yaml.safe_load(text)
    assert spec["openapi"] == "3.1.0" and "/v1/crm/deals/{id}/" in spec["paths"]
    public = client.get(f"/api/public/projects/{p['slug']}/openapi.yaml")
    assert public.status_code == 200 and "application/yaml" in public.headers["content-type"]
    # o YAML exportado pode ser importado de novo em outro projeto
    other = _project(client, auth, "Yaml 2")
    assert _import(client, auth, other["id"], text).json()["endpoints"] == 7


# ------------------------------------------------------------------ CI
def test_ci_sync_with_key(client, auth):
    p = _project(client, auth, "CI")
    assert client.post(f"/api/sync/{p['slug']}", content=json.dumps(CRM_SPEC), headers={"Authorization": "Bearer dsk_nada"}).status_code == 401
    key = client.post(f"/api/projects/{p['id']}/sync-key", headers=auth).json()
    assert key["key"].startswith("dsk_") and key["key"].endswith(key["hint"])
    proj = client.get(f"/api/projects/{p['id']}", headers=auth).json()
    assert proj["sync_key_hint"] == key["hint"] and "sync_key_hash" not in proj
    client.patch(f"/api/projects/{p['id']}", json={"import_exclude": ["/v1/super-admin", "/v1/service"]}, headers=auth)

    yaml_body = yaml.safe_dump(CRM_SPEC)
    r = client.post(f"/api/sync/{p['slug']}", content=yaml_body, headers={"Authorization": f"Bearer {key['key']}", "Content-Type": "application/yaml"})
    assert r.status_code == 200, r.text
    assert r.json()["endpoints"] == 4 and len(r.json()["excluded"]) == 4
    assert client.get(f"/api/projects/{p['id']}", headers=auth).json()["synced_at"]
    # segunda execução: nada novo, sem changelog
    again = client.post(f"/api/sync/{p['slug']}", content=yaml_body, headers={"X-Docly-Key": key["key"]}).json()
    assert again["endpoints"] == 0 and again["updated"] == 4 and again["changelog_entry_id"] is None
    assert client.post(f"/api/sync/{p['slug']}", content="", headers={"X-Docly-Key": key["key"]}).status_code == 400
    # chave revogada deixa de funcionar
    client.delete(f"/api/projects/{p['id']}/sync-key", headers=auth)
    assert client.post(f"/api/sync/{p['slug']}", content=yaml_body, headers={"X-Docly-Key": key["key"]}).status_code == 401


def test_sync_key_requires_login(client, auth):
    p = _project(client, auth, "CI login")
    assert client.post(f"/api/projects/{p['id']}/sync-key").status_code == 401
    assert client.post(f"/api/projects/{p['id']}/sync-key", headers=auth).status_code == 200


# ------------------------------------------------------------------ nomes e categorias (specs do drf-spectacular)
def test_human_titles_for_operations_without_summary():
    from app.services.openapi import human_title

    assert human_title("get", "/v1/crm/deals/") == "Listar deals"
    assert human_title("get", "/v1/crm/deals/{id}/") == "Ver deal"
    assert human_title("post", "/v1/crm/deals/") == "Criar deals"
    assert human_title("patch", "/v1/crm/deals/{id}/") == "Atualizar deal"
    assert human_title("delete", "/v1/crm/persons/{id}/") == "Excluir person"
    assert human_title("post", "/v1/crm/deals/{id}/notes/") == "Criar notes de deal"
    assert human_title("post", "/v1/crm/deals/{id}/mark-won/") == "Mark won (deal)"
    assert human_title("get", "/v1/crm/support-tickets/") == "Listar support tickets"
    assert human_title("get", "/{id}") == "GET /{id}"


def _spectacular_like(n_resources=8):
    """Como o drf-spectacular gera: sem summary e com a tag igual ao 1º segmento do caminho."""
    paths = {}
    for i in range(n_resources):
        res = f"recurso{i}s"
        paths[f"/v1/crm/{res}/"] = {
            "get": {"operationId": f"crm_{res}_list", "tags": ["crm"], "responses": {"200": {"description": "ok"}}},
            "post": {"operationId": f"crm_{res}_create", "tags": ["crm"], "responses": {"201": {"description": "ok"}}},
        }
        paths[f"/v1/crm/{res}/{{id}}/"] = {
            "get": {"operationId": f"crm_{res}_retrieve", "tags": ["crm"], "responses": {"200": {"description": "ok"}}},
            "delete": {"operationId": f"crm_{res}_destroy", "tags": ["crm"], "responses": {"204": {"description": "ok"}}},
        }
    paths["/v1/me/"] = {"get": {"operationId": "me_retrieve", "tags": ["me"], "responses": {"200": {"description": "ok"}}}}
    return {"openapi": "3.0.3", "info": {"title": "CRM", "version": "1"}, "paths": paths}


def test_large_tag_is_split_by_resource_and_renamed_titles_survive_sync(client, auth):
    p = _project(client, auth, "Spectacular")
    spec = _spectacular_like()
    r = _import(client, auth, p["id"], spec).json()
    assert r["endpoints"] == 33
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    titles = {c["title"]: len(c["pages"]) for c in tree["reference"] if c["pages"]}
    assert "crm" not in titles and titles["Recurso0s"] == 4 and titles["me"] == 1
    page = _endpoints(client, auth, p["id"])[("get", "/v1/crm/recurso0s/")]
    assert page["title"] == "Listar recurso0s" and page["slug"] == "crm-recurso0s-list"
    # a equipe renomeia; a sincronização (sem summary na spec) não desfaz
    client.patch(f"/api/pages/{page['id']}", json={"title": "Listar oportunidades"}, headers=auth)
    _import(client, auth, p["id"], spec, mode="sync")
    assert _endpoints(client, auth, p["id"])[("get", "/v1/crm/recurso0s/")]["title"] == "Listar oportunidades"
    # se a spec passar a ter summary, ele vale
    spec["paths"]["/v1/crm/recurso0s/"]["get"]["summary"] = "Oportunidades"
    _import(client, auth, p["id"], spec, mode="sync")
    assert _endpoints(client, auth, p["id"])[("get", "/v1/crm/recurso0s/")]["title"] == "Oportunidades"


def test_small_tags_are_kept():
    from app.services.openapi import split_large_tags

    ops = [{"tag": "Pedidos", "path": f"/orders/{i}"} for i in range(5)]
    split_large_tags(ops)
    assert {o["tag"] for o in ops} == {"Pedidos"}


# ------------------------------------------------------------------ pastas (categorias dentro de categorias)
NESTED = {
    "info": {
        "_postman_id": "pastas", "name": "CRM", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        "description": (
            "# CRM — API v1\n\nColeção para **testar** a [API](https://x.com).\n\n---\n\n## Início rápido\n\n"
            "1. Importe\n2. Rode\n\n| Variável | Uso |\n|---|---|\n| `token` | acesso |\n"
        ),
    },
    "variable": [{"key": "baseUrl", "value": "https://api.exemplo.com"}],
    "item": [
        {"name": "00 · Comece aqui", "item": [{"name": "Verificar conexão", "request": {"method": "GET", "url": "{{baseUrl}}/v1/me/"}}]},
        {"name": "01 · Conta", "item": [
            {"name": "Usuários", "item": [{"name": "Listar usuários", "request": {"method": "GET", "url": "{{baseUrl}}/v1/users/"}}]},
            {"name": "Configurações", "item": [
                {"name": "Quadro", "item": [{"name": "Ver quadro", "request": {"method": "GET", "url": "{{baseUrl}}/v1/board/"}}]},
            ]},
        ]},
    ],
}
NESTED_SHAPE = [("00 · Comece aqui", 0), ("01 · Conta", 0), ("Usuários", 1), ("Configurações", 1), ("Quadro", 2)]


def _ref(client, auth, project_id, version_id=None):
    q = f"?version_id={version_id}" if version_id else ""
    return client.get(f"/api/projects/{project_id}/tree{q}", headers=auth).json()["reference"]


def _shape(cats):
    return [(c["title"], c["depth"]) for c in cats if c["title"] != "Endpoints"]


def test_postman_folders_become_nested_categories(client, auth):
    p = _project(client, auth, "Pastas")
    _import(client, auth, p["id"], NESTED)
    ref = _ref(client, auth, p["id"])
    # em ordem de leitura: cada pasta seguida das suas subpastas
    assert _shape(ref) == NESTED_SHAPE
    by = {c["title"]: c for c in ref}
    assert by["01 · Conta"]["parent_id"] is None and by["01 · Conta"]["pages"] == []
    assert by["Configurações"]["parent_id"] == by["01 · Conta"]["id"]
    assert by["Quadro"]["parent_id"] == by["Configurações"]["id"]
    assert [x["title"] for x in by["Quadro"]["pages"]] == ["Ver quadro"]

    # na documentação pública, as pastas que só têm subpastas continuam lá (as vazias de verdade, não)
    nav = client.get(f"/api/public/projects/{p['slug']}").json()["reference"]
    assert _shape(nav) == NESTED_SHAPE
    assert all(c["title"] != "Endpoints" for c in nav)
    # "próxima página" segue a ordem da barra lateral
    users = by["Usuários"]["pages"][0]["slug"]
    assert client.get(f"/api/public/projects/{p['slug']}/reference/{users}").json()["next"]["title"] == "Ver quadro"

    # sincronizar de novo não duplica as pastas
    _import(client, auth, p["id"], NESTED)
    assert _shape(_ref(client, auth, p["id"])) == NESTED_SHAPE


def test_folders_survive_export_and_reimport(client, auth):
    p = _project(client, auth, "Pastas export")
    _import(client, auth, p["id"], NESTED)
    col = client.get(f"/api/projects/{p['id']}/export/postman.json", headers=auth).json()
    conta = next(f for f in col["item"] if f["name"] == "01 · Conta")
    assert [f["name"] for f in conta["item"]] == ["Usuários", "Configurações"]
    assert conta["item"][1]["item"][0]["name"] == "Quadro"
    again = _project(client, auth, "Pastas reimport")
    _import(client, auth, again["id"], col)
    assert _shape(_ref(client, auth, again["id"])) == NESTED_SHAPE
    # o OpenAPI exportado também guarda as pastas
    spec = client.get(f"/api/projects/{p['id']}/export/openapi.json", headers=auth).json()
    from_spec = _project(client, auth, "Pastas openapi")
    _import(client, auth, from_spec["id"], spec)
    assert _shape(_ref(client, auth, from_spec["id"])) == NESTED_SHAPE


def test_forked_version_keeps_folders(client, auth):
    p = _project(client, auth, "Pastas versão")
    _import(client, auth, p["id"], NESTED)
    v1 = client.get(f"/api/projects/{p['id']}/versions", headers=auth).json()[0]
    v2 = client.post(f"/api/projects/{p['id']}/versions", json={"name": "2.0", "fork_from_id": v1["id"]}, headers=auth).json()
    cats = _ref(client, auth, p["id"], v2["id"])
    assert _shape(cats) == NESTED_SHAPE
    original = {c["id"] for c in _ref(client, auth, p["id"], v1["id"])}
    assert not original & {c["id"] for c in cats}


def test_large_postman_folder_is_not_split(client, auth):
    """Pastas do Postman foram organizadas por alguém: não são divididas por recurso como tags enormes do OpenAPI."""
    items = [{"name": f"Item {i}", "request": {"method": "GET", "url": f"{{{{baseUrl}}}}/v1/{'deals' if i % 2 else 'persons'}/{i}/"}} for i in range(32)]
    col = {"info": {"_postman_id": "big", "name": "Big", "schema": NESTED["info"]["schema"]}, "variable": NESTED["variable"], "item": [{"name": "Tudo", "item": items}]}
    p = _project(client, auth, "Pasta grande")
    _import(client, auth, p["id"], col)
    ref = [c for c in _ref(client, auth, p["id"]) if c["pages"]]
    assert [(c["title"], len(c["pages"])) for c in ref] == [("Tudo", 32)]


def test_create_subcategory_and_delete_folder(client, auth):
    p = _project(client, auth, "Subpastas")
    url = f"/api/projects/{p['id']}/categories"
    parent = client.post(url, json={"title": "Conta", "section": "reference"}, headers=auth).json()
    child = client.post(url, json={"title": "Usuários", "section": "reference", "parent_id": parent["id"]}, headers=auth)
    assert child.status_code == 201, child.text
    child = child.json()
    assert (child["parent_id"], child["depth"]) == (parent["id"], 1)
    # a subpasta fica na mesma seção da pasta
    assert client.post(url, json={"title": "X", "section": "guides", "parent_id": parent["id"]}, headers=auth).status_code == 400
    assert client.post(url, json={"title": "X", "section": "reference", "parent_id": 999999}, headers=auth).status_code == 400
    page = client.post(f"/api/projects/{p['id']}/pages", json={"category_id": child["id"], "title": "Listar", "kind": "endpoint", "method": "get", "path": "/users"}, headers=auth).json()
    nav = client.get(f"/api/public/projects/{p['slug']}").json()["reference"]
    assert [(c["title"], c["depth"]) for c in nav] == [("Conta", 0), ("Usuários", 1)]

    # excluir a pasta leva junto as subpastas e as páginas delas
    assert client.delete(f"/api/categories/{parent['id']}", headers=auth).status_code == 204
    assert not {"Conta", "Usuários"} & {c["title"] for c in _ref(client, auth, p["id"])}
    assert client.get(f"/api/pages/{page['id']}", headers=auth).status_code == 404


def test_collection_overview_goes_to_intro_page(client, auth):
    p = _project(client, auth, "Visão geral")
    _import(client, auth, p["id"], NESTED)
    proj = client.get(f"/api/projects/{p['id']}", headers=auth).json()
    # a descrição curta do projeto é só o primeiro parágrafo, em texto simples
    assert proj["description"] == "Coleção para testar a API."
    intro = client.get(f"/api/public/projects/{p['slug']}/guides/introducao").json()
    # o texto completo vira a Introdução, em markdown (sem repetir o título, a página já tem um)
    assert intro["content"].startswith("Coleção para **testar** a [API](https://x.com).")
    assert "## Início rápido" in intro["content"] and "| `token` | acesso |" in intro["content"]
    assert "Edite esta página" not in intro["content"]

    # Introdução editada no painel não é sobrescrita por uma nova importação
    client.patch(f"/api/pages/{intro['id']}", json={"content": "Texto meu"}, headers=auth)
    _import(client, auth, p["id"], {**NESTED, "info": {**NESTED["info"], "description": "Outra coisa"}})
    assert client.get(f"/api/public/projects/{p['slug']}/guides/introducao").json()["content"] == "Texto meu"
    assert client.get(f"/api/projects/{p['id']}", headers=auth).json()["description"] == "Coleção para testar a API."


def test_old_full_description_is_replaced_by_summary(client, auth):
    """Importações antigas copiavam a visão geral inteira (cortada em 2000 caracteres) para a descrição do projeto."""
    p = _project(client, auth, "Descrição antiga")
    client.patch(f"/api/projects/{p['id']}", json={"description": NESTED["info"]["description"][:2000]}, headers=auth)
    _import(client, auth, p["id"], NESTED)
    assert client.get(f"/api/projects/{p['id']}", headers=auth).json()["description"] == "Coleção para testar a API."
    # uma descrição escrita à mão continua
    client.patch(f"/api/projects/{p['id']}", json={"description": "Minha descrição"}, headers=auth)
    _import(client, auth, p["id"], NESTED)
    assert client.get(f"/api/projects/{p['id']}", headers=auth).json()["description"] == "Minha descrição"
