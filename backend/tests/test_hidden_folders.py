"""Pastas ocultas: somem (com subpastas e páginas) para quem não está logado, em todo lugar público."""

PUB = "/api/public/projects"


def _setup(client, auth):
    """Projeto com uma pasta pública e uma pasta "Interno" (com subpasta), nos endpoints e nos guias."""
    p = client.post("/api/projects", json={"name": "Pastas Ocultas"}, headers=auth).json()
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    public_cat = tree["reference"][0]["id"]
    version = tree["version_id"]

    def cat(title, section="reference", parent=None):
        body = {"title": title, "section": section, "version_id": version, "parent_id": parent}
        return client.post(f"/api/projects/{p['id']}/categories", json=body, headers=auth).json()["id"]

    def page(category, title, path="", kind="endpoint", content=""):
        body = {"category_id": category, "title": title, "kind": kind, "method": "get", "path": path, "content": content}
        created = client.post(f"/api/projects/{p['id']}/pages", json=body, headers=auth).json()
        if kind == "endpoint":
            api = {"responses": [{"status": "200", "example": '{"segredo": "interno"}'}]}
            client.patch(f"/api/pages/{created['id']}", json={"api": api}, headers=auth)
        return created

    internal = cat("Interno")
    sub = cat("Grupo interno", parent=internal)
    guides_internal = cat("Manual da equipe", section="guides")
    pages = {
        "public": page(public_cat, "Listar pedidos", "/pedidos"),
        "internal": page(internal, "Listar segredos", "/segredos"),
        "sub": page(sub, "Rotacionar chaves", "/chaves/rotacionar"),
        "guide": page(guides_internal, "Procedimento interno", kind="doc", content="Texto do procedimento interno da equipe."),
    }
    return p, {"internal": internal, "sub": sub, "guides": guides_internal}, pages


def _nav_titles(client, slug, headers=None, preview=False):
    nav = client.get(f"{PUB}/{slug}" + ("?preview=1" if preview else ""), headers=headers or {}).json()
    return {c["title"]: c for c in nav["guides"] + nav["reference"]}


def test_hidden_folder_hides_everything_inside_for_readers(client, auth):
    p, cats, pages = _setup(client, auth)
    slug = p["slug"]
    r = client.patch(f"/api/categories/{cats['internal']}", json={"hidden": True}, headers=auth)
    assert r.status_code == 200 and r.json()["hidden"] is True
    client.patch(f"/api/categories/{cats['guides']}", json={"hidden": True}, headers=auth)

    # navegação: a pasta e a subpasta somem; a pasta pública continua
    titles = _nav_titles(client, slug)
    assert "Endpoints" in titles
    assert not {"Interno", "Grupo interno", "Manual da equipe"} & set(titles)

    # página, markdown, busca
    for key, section in (("internal", "reference"), ("sub", "reference"), ("guide", "guides")):
        s = pages[key]["slug"]
        assert client.get(f"{PUB}/{slug}/{section}/{s}").status_code == 404
        assert client.get(f"{PUB}/{slug}/{section}/{s}/markdown").status_code == 404
    assert client.get(f"{PUB}/{slug}/reference/{pages['public']['slug']}").status_code == 200
    assert client.get(f"{PUB}/{slug}/search", params={"q": "segredos"}).json() == []
    assert client.get(f"{PUB}/{slug}/search", params={"q": "procedimento"}).json() == []

    # exportações e textos para IA
    paths = client.get(f"{PUB}/{slug}/openapi.json").json()["paths"]
    assert "/pedidos" in paths and "/segredos" not in paths and "/chaves/rotacionar" not in paths
    postman = client.get(f"{PUB}/{slug}/postman.json").text
    assert "segredos" not in postman and "Interno" not in postman
    for doc in ("llms.txt", "llms-full.txt", "sitemap.xml"):
        text = client.get(f"{PUB}/{slug}/{doc}").text
        assert "segredos" not in text and "procedimento" not in text.lower(), doc

    # mock server: só quem está logado
    assert client.get(f"/api/mock/{slug}/chaves/rotacionar").status_code == 404
    assert client.get(f"/api/mock/{slug}/chaves/rotacionar", headers=auth).status_code == 200

    # quem está logado vê tudo na pré-visualização, com a pasta marcada
    titles = _nav_titles(client, slug, auth, preview=True)
    assert titles["Interno"]["hidden"] is True and titles["Grupo interno"]["hidden"] is False
    assert client.get(f"{PUB}/{slug}/reference/{pages['sub']['slug']}?preview=1", headers=auth).status_code == 200

    # painel: a marca é da pasta; o "oculta" de cada página não muda
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    assert {c["title"]: c["hidden"] for c in tree["reference"]}["Interno"] is True
    assert not any(pg["hidden"] for c in tree["reference"] for pg in c["pages"])
    assert client.get(f"/api/projects/{p['id']}/stats", headers=auth).json()["hidden"] == 3


def test_new_page_in_hidden_folder_stays_hidden_and_publishing_restores_pages(client, auth):
    p, cats, pages = _setup(client, auth)
    slug = p["slug"]
    # uma página já oculta por conta própria continua oculta depois de publicar a pasta
    client.patch(f"/api/pages/{pages['internal']['id']}", json={"hidden": True}, headers=auth)
    client.patch(f"/api/categories/{cats['internal']}", json={"hidden": True}, headers=auth)

    new = client.post(
        f"/api/projects/{p['id']}/pages",
        json={"category_id": cats["sub"], "title": "Endpoint novo", "kind": "endpoint", "method": "post", "path": "/novo"},
        headers=auth,
    ).json()
    assert client.get(f"{PUB}/{slug}/reference/{new['slug']}").status_code == 404

    r = client.patch(f"/api/categories/{cats['internal']}", json={"hidden": False}, headers=auth)
    assert r.json()["hidden"] is False
    assert client.get(f"{PUB}/{slug}/reference/{new['slug']}").status_code == 200
    assert client.get(f"{PUB}/{slug}/reference/{pages['sub']['slug']}").status_code == 200
    assert client.get(f"{PUB}/{slug}/reference/{pages['internal']['slug']}").status_code == 404
    assert {"Interno", "Grupo interno"} <= set(_nav_titles(client, slug))


def test_hidden_subfolder_only_hides_itself(client, auth):
    p, cats, pages = _setup(client, auth)
    slug = p["slug"]
    client.patch(f"/api/categories/{cats['sub']}", json={"hidden": True}, headers=auth)
    titles = _nav_titles(client, slug)
    assert "Grupo interno" not in titles and "Interno" in titles
    assert client.get(f"{PUB}/{slug}/reference/{pages['internal']['slug']}").status_code == 200
    assert client.get(f"{PUB}/{slug}/reference/{pages['sub']['slug']}").status_code == 404
    # renomear não mexe na marca
    r = client.patch(f"/api/categories/{cats['sub']}", json={"title": "Grupo interno (equipe)"}, headers=auth)
    assert r.json()["hidden"] is True
