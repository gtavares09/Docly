"""Numeração nos títulos: com itens ocultos, o leitor vê a sequência sem buracos (1, 2, 3…, não 1, 2, 4…)."""

PUB = "/api/public/projects"


def _project(client, auth, name):
    p = client.post("/api/projects", json={"name": name}, headers=auth).json()
    tree = client.get(f"/api/projects/{p['id']}/tree", headers=auth).json()
    version = tree["version_id"]

    def cat(title, section="guides", parent=None):
        body = {"title": title, "section": section, "version_id": version, "parent_id": parent}
        r = client.post(f"/api/projects/{p['id']}/categories", json=body, headers=auth)
        assert r.status_code in (200, 201), r.text
        return r.json()["id"]

    def page(category, title, kind="doc", path="", parent=None, content="Texto de exemplo."):
        body = {"category_id": category, "title": title, "kind": kind, "method": "get", "path": path, "content": content}
        if parent:
            body["parent_id"] = parent
        r = client.post(f"/api/projects/{p['id']}/pages", json=body, headers=auth)
        assert r.status_code in (200, 201), r.text
        return r.json()

    return p, cat, page


def _hide_page(client, auth, page):
    assert client.patch(f"/api/pages/{page['id']}", json={"hidden": True}, headers=auth).status_code == 200


def _hide_cat(client, auth, cat_id):
    assert client.patch(f"/api/categories/{cat_id}", json={"hidden": True}, headers=auth).status_code == 200


def _nav(client, slug, section="guides", headers=None, preview=False):
    nav = client.get(f"{PUB}/{slug}" + ("?preview=1" if preview else ""), headers=headers or {}).json()
    return nav[section]


def _titles(cats):
    return [c["title"] for c in cats]


def _page_titles(cat):
    def walk(pages):
        return [x for p in pages for x in (p["title"], *walk(p["children"]))]

    return walk(cat["pages"])


def test_hidden_folders_and_pages_keep_numbers_in_sequence(client, auth):
    p, cat, page = _project(client, auth, "Numeracao Pastas")
    slug = p["slug"]
    folders = {}
    for n, name in enumerate(["Conta", "Pedidos", "Interno", "Pagamentos", "Rascunhos", "Webhooks"], start=1):
        folders[n] = cat(f"{n:02d} · {name}")
    pages = {n: page(folders[n], f"Visão geral {n}") for n in folders}
    steps = [page(folders[1], f"{n}. Passo {n}") for n in range(1, 5)]

    _hide_cat(client, auth, folders[3])  # pasta oculta
    _hide_page(client, auth, pages[5])  # pasta 05 fica vazia para o leitor
    _hide_page(client, auth, steps[1])  # "2. Passo 2"

    nav = _nav(client, slug)
    numbered = [t for t in _titles(nav) if t[:1].isdigit()]
    assert numbered == ["01 · Conta", "02 · Pedidos", "03 · Pagamentos", "04 · Webhooks"]
    conta = next(c for c in nav if c["title"] == "01 · Conta")
    assert [t for t in _page_titles(conta) if t[:1].isdigit()] == ["1. Passo 1", "2. Passo 3", "3. Passo 4"]

    # página, migalha e anterior/próxima com os mesmos números da barra lateral
    body = client.get(f"{PUB}/{slug}/guides/{steps[2]['slug']}").json()
    assert body["title"] == "2. Passo 3"
    assert body["category"] == "01 · Conta"
    assert body["prev"]["title"] == "1. Passo 1" and body["next"]["title"] == "3. Passo 4"
    webhooks = client.get(f"{PUB}/{slug}/guides/{pages[6]['slug']}").json()
    assert webhooks["category"] == "04 · Webhooks"

    # busca, markdown e textos para IA
    hits = client.get(f"{PUB}/{slug}/search", params={"q": "Passo 4"}).json()
    assert hits and hits[0]["title"] == "3. Passo 4" and hits[0]["category"] == "01 · Conta"
    md = client.get(f"{PUB}/{slug}/guides/{steps[3]['slug']}/markdown").text
    assert md.startswith("# 3. Passo 4")
    llms = client.get(f"{PUB}/{slug}/llms.txt").text
    assert "Guias: 04 · Webhooks" in llms and "06 · Webhooks" not in llms
    assert "# 3. Passo 4" in client.get(f"{PUB}/{slug}/llms-full.txt").text

    # pré-visualização de quem está logado: números originais, com as ocultas
    preview = _nav(client, slug, headers=auth, preview=True)
    assert [t for t in _titles(preview) if t[:1].isdigit()] == [f"{n:02d} · {x}" for n, x in enumerate(["Conta", "Pedidos", "Interno", "Pagamentos", "Rascunhos", "Webhooks"], start=1)]
    prev_page = client.get(f"{PUB}/{slug}/guides/{steps[2]['slug']}?preview=1", headers=auth).json()
    assert prev_page["title"] == "3. Passo 3" and prev_page["prev"]["title"] == "2. Passo 2"

    # o título salvo não muda
    saved = client.get(f"/api/pages/{steps[3]['id']}", headers=auth).json()
    assert saved["title"] == "4. Passo 4"


def test_sub_numbers_follow_the_parent(client, auth):
    """"5.1" acompanha a pasta "05": se ela vira "04", a página vira "4.x"."""
    p, cat, page = _project(client, auth, "Numeracao Subniveis")
    slug = p["slug"]
    folders = [cat(f"{n} - Pasta {n}") for n in range(1, 6)]
    pages = [page(folders[4], f"5.{n} Item {n}") for n in range(1, 4)]
    sub = page(folders[4], "5.3.1 Detalhe", parent=pages[2]["id"])
    for f in folders[:4]:
        page(f, "Conteúdo")
    _hide_cat(client, auth, folders[1])
    _hide_page(client, auth, pages[0])

    nav = _nav(client, slug)
    last = next(c for c in nav if c["id"] == folders[4])
    assert last["title"] == "4 - Pasta 5"
    assert _page_titles(last) == ["4.1 Item 2", "4.2 Item 3", "4.2.1 Detalhe"]
    assert client.get(f"{PUB}/{slug}/guides/{sub['slug']}").json()["title"] == "4.2.1 Detalhe"


def test_titles_that_are_not_a_sequence_stay_as_written(client, auth):
    p, cat, page = _project(client, auth, "Numeracao Livre")
    slug = p["slug"]
    years = [cat("2023 - Mudanças"), cat("2024 - Mudanças")]
    tips = cat("Dicas")
    pages = [page(tips, t) for t in ("2FA no login", "3D Secure", "10 dicas rápidas", "20 erros comuns")]
    gapped = cat("Fora de ordem")
    odd = [page(gapped, t) for t in ("1. Começo", "3. Meio", "4. Fim")]
    for y in years:
        page(y, "Notas")
    _hide_cat(client, auth, years[0])
    _hide_page(client, auth, pages[2])
    _hide_page(client, auth, odd[0])

    nav = _nav(client, slug)
    assert "2024 - Mudanças" in _titles(nav)
    by_id = {c["id"]: c for c in nav}
    assert _page_titles(by_id[tips]) == ["2FA no login", "3D Secure", "20 erros comuns"]
    assert _page_titles(by_id[gapped]) == ["3. Meio", "4. Fim"]


def test_reference_exports_use_reader_numbers(client, auth):
    p, cat, page = _project(client, auth, "Numeracao Exportacao")
    slug = p["slug"]
    folders = [cat(f"{n}. Grupo {n}", section="reference") for n in range(1, 4)]
    for n, f in enumerate(folders, start=1):
        page(f, f"{n}.1 Listar", kind="endpoint", path=f"/grupo{n}")
    _hide_cat(client, auth, folders[0])

    postman = client.get(f"{PUB}/{slug}/postman.json").json()
    names = [f["name"] for f in postman["item"]]
    assert "1. Grupo 2" in names and "2. Grupo 3" in names and "3. Grupo 3" not in names
    grupo3 = next(f for f in postman["item"] if f["name"] == "2. Grupo 3")
    assert grupo3["item"][0]["name"] == "2.1 Listar"
    spec = client.get(f"{PUB}/{slug}/openapi.json").json()
    assert spec["paths"]["/grupo3"]["get"]["summary"] == "2.1 Listar"
    assert spec["paths"]["/grupo3"]["get"]["tags"] == ["2. Grupo 3"]

    # a exportação do painel (com as ocultas) continua com os títulos salvos
    admin = client.get(f"/api/projects/{p['id']}/export/postman.json", headers=auth)
    assert admin.status_code == 200
    assert [f["name"] for f in admin.json()["item"] if f["name"][:1].isdigit()] == ["1. Grupo 1", "2. Grupo 2", "3. Grupo 3"]


def test_reader_tree_does_not_query_per_folder(client, auth):
    """A árvore do leitor carrega as páginas de todas as pastas de uma vez, não uma consulta por pasta."""
    from sqlalchemy import event

    from app.database import engine

    p, cat, page = _project(client, auth, "Numeracao Consultas")
    slug = p["slug"]
    folders = [cat(f"{n:02d} · Pasta {n}", section="reference") for n in range(1, 31)]
    first = None
    for f in folders:
        for i in range(1, 3):
            created = page(f, f"{i}. Item", kind="endpoint", path=f"/p{f}/{i}")
            first = first or created
    for f in folders[5:20]:
        _hide_cat(client, auth, f)

    count = {"n": 0}

    def on_query(*_args, **_kwargs):
        count["n"] += 1

    event.listen(engine, "before_cursor_execute", on_query)
    try:
        assert client.get(f"{PUB}/{slug}").status_code == 200
        nav_queries = count["n"]
        count["n"] = 0
        assert client.get(f"{PUB}/{slug}/reference/{first['slug']}").status_code == 200
        page_queries = count["n"]
    finally:
        event.remove(engine, "before_cursor_execute", on_query)
    assert nav_queries < 20, nav_queries
    assert page_queries < 20, page_queries
