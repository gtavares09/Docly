import re
import unicodedata
from collections.abc import Callable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Category, Page, Project, Version
from .schemas import TreeCategory, TreePage


def slugify(value: str, fallback: str = "pagina") -> str:
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return value[:120] or fallback


def version_slug(name: str) -> str:
    """Versões aceitam ponto: "2.0" → "2.0", "v2 beta" → "v2-beta"."""
    value = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    value = re.sub(r"[^a-zA-Z0-9.]+", "-", value).strip("-.").lower()
    return value[:60] or "v"


def unique_slug(base: str, exists: Callable[[str], bool]) -> str:
    slug = base
    n = 2
    while exists(slug):
        slug = f"{base}-{n}"
        n += 1
    return slug


def unique_page_slug(db: Session, version_id: int, section: str, title_or_slug: str, exclude_id: int | None = None) -> str:
    def exists(s: str) -> bool:
        q = select(Page.id).where(Page.version_id == version_id, Page.section == section, Page.slug == s)
        if exclude_id:
            q = q.where(Page.id != exclude_id)
        return db.scalar(q) is not None

    return unique_slug(slugify(title_or_slug), exists)


def resolve_version(project: Project, version: str | int | None = None, include_hidden: bool = False) -> Version:
    """Encontra a versão pelo id ou slug; sem parâmetro, usa a versão padrão."""
    candidates = [v for v in project.versions if include_hidden or not v.hidden or v.is_default]
    if version not in (None, ""):
        for v in candidates:
            if (isinstance(version, int) and v.id == version) or str(version) in (v.slug, str(v.id)):
                return v
        raise HTTPException(404, "Versão não encontrada")
    default = project.default_version
    if not default:
        raise HTTPException(404, "Projeto sem versões")
    return default


def version_categories(project: Project, version_id: int, section: str | None = None) -> list[Category]:
    return [c for c in project.categories if c.version_id == version_id and (section is None or c.section == section)]


def category_hidden(cat: Category | None) -> bool:
    """A pasta está oculta: ela mesma ou alguma pasta acima dela."""
    seen: set[int] = set()
    while cat is not None and cat.id not in seen:
        if cat.hidden:
            return True
        seen.add(cat.id)
        cat = cat.parent
    return False


def page_hidden(page: Page) -> bool:
    """Oculta para os leitores: a própria página ou a pasta dela (ou uma pasta acima) está oculta."""
    return page.hidden or category_hidden(page.category)


def build_tree(categories: list[Category], include_hidden: bool) -> list[TreeCategory]:
    """Monta a árvore pasta -> páginas -> subpáginas, respeitando a ordem.

    As pastas vêm numa lista só, em ordem de leitura: cada pasta seguida das suas subpastas,
    com parent_id e depth (0 na raiz). Assim, percorrer a lista dá a ordem da barra lateral.
    Sem include_hidden (leitores), páginas ocultas e pastas ocultas (com tudo o que há dentro) ficam de fora.
    """
    ids = {c.id for c in categories}
    by_parent: dict[int | None, list[Category]] = {}
    for c in categories:
        parent = c.parent_id if c.parent_id in ids and c.parent_id != c.id else None
        by_parent.setdefault(parent, []).append(c)
    result: list[TreeCategory] = []
    seen: set[int] = set()

    def skip(cat_id: int) -> None:
        """Subpastas de uma pasta oculta: ficam de fora junto (e não reaparecem na raiz)."""
        for child in by_parent.get(cat_id, []):
            if child.id not in seen:
                seen.add(child.id)
                skip(child.id)

    def visit(parent_id: int | None, depth: int, cats: list[Category]) -> None:
        for cat in sorted(cats, key=lambda c: (c.order, c.id)):
            if cat.id in seen:
                continue
            seen.add(cat.id)
            if cat.hidden and not include_hidden:
                skip(cat.id)
                continue
            result.append(_tree_category(cat, include_hidden, parent_id, depth))
            visit(cat.id, depth + 1, by_parent.get(cat.id, []))

    visit(None, 0, by_parent.get(None, []))
    # Pastas presas num ciclo (pai que aponta para o filho) aparecem na raiz em vez de sumir.
    visit(None, 0, [c for c in categories if c.id not in seen])
    return result


def _tree_category(cat: Category, include_hidden: bool, parent_id: int | None, depth: int) -> TreeCategory:
    pages = [p for p in cat.pages if include_hidden or not p.hidden]
    pages.sort(key=lambda p: (p.order, p.id))
    nodes = {p.id: TreePage.model_validate(p) for p in pages}
    roots: list[TreePage] = []
    for p in pages:
        node = nodes[p.id]
        if p.parent_id and p.parent_id in nodes and p.parent_id != p.id:
            nodes[p.parent_id].children.append(node)
        else:
            roots.append(node)
    return TreeCategory(
        id=cat.id, title=cat.title, slug=cat.slug, section=cat.section, order=cat.order,
        parent_id=parent_id, depth=depth, hidden=cat.hidden, pages=roots,
    )


def prune_empty(tree: list[TreeCategory]) -> list[TreeCategory]:
    """Tira as pastas sem nenhuma página, nem nelas nem nas subpastas (para os leitores)."""
    keep: set[int] = set()
    for cat in reversed(tree):  # subpastas vêm depois da pasta: de trás para frente, os filhos são vistos antes
        if cat.pages or cat.id in keep:
            keep.add(cat.id)
            if cat.parent_id is not None:
                keep.add(cat.parent_id)
    return [c for c in tree if c.id in keep]


# Número no começo do título: "01 · Conta", "1. Introdução", "2) Pedidos", "3 - Webhooks", "5.1 Criar cobrança".
# Precisa de um separador depois ("2FA", "3D Secure" não contam) e cada parte tem até 3 dígitos ("2024 · ..." não conta).
_TITLE_NUMBER = re.compile(r"^(\d{1,3}(?:\.\d{1,3})*)(?!\d)([.)]?\s*(?:[-–—·•|:]\s*)?)(?=\S)")

Numbering = dict[tuple[int, ...], tuple[int, ...]]


def _title_number(title: str) -> tuple[list[str], str] | None:
    """("05.1 · Criar") -> (["05", "1"], " · Criar"); None se o título não começa com número."""
    m = _TITLE_NUMBER.match(title)
    if not m or not m.group(2):
        return None
    return m.group(1).split("."), title[m.end(1):]


def _number_text(n: int, original: str, width: int = 0) -> str:
    """Escreve o número como o original: "07" -> "06", "7" -> "6"."""
    if original.startswith("0") and len(original) > 1:
        width = max(width, len(original))
    return str(n).zfill(width)


def _renumber_siblings[S: (Category, Page)](
    items: list[S], shown: dict[int, TreeCategory] | dict[int, TreePage], numbering: Numbering
) -> list[tuple[S, Numbering]]:
    """Renumera os irmãos (pastas ou páginas do mesmo nível, com as ocultas) que o leitor vê.

    `shown` tem os nós da árvore do leitor (por id): só eles mudam de título. `numbering` diz como os
    números dos níveis de cima mudaram, (5,) -> (4,), para "5.1" virar "4.1". Devolve cada item com a
    numeração que os filhos dele devem usar.
    """
    items = sorted(items, key=lambda x: (x.order, x.id))
    parsed = {x.id: _title_number(x.title) for x in items}
    numbers = [[int(s) for s in p[0]] for p in parsed.values() if p]
    # Só refaz quando quem escreveu numerou em sequência (1, 2, 3… ou 0, 1, 2…) no mesmo nível ("5.1", "5.2"…).
    in_sequence = bool(numbers) and numbers[0][-1] in (0, 1) and all(
        n[:-1] == numbers[0][:-1] and n[-1] == numbers[0][-1] + i for i, n in enumerate(numbers)
    )
    width = max((len(p[0][-1]) for p in parsed.values() if p and p[0][-1].startswith("0")), default=0)
    out: list[tuple[S, Numbering]] = []
    count = 0
    for x in items:
        node, num = shown.get(x.id), parsed[x.id]
        if node is None or num is None:
            out.append((x, numbering))
            continue
        raw, rest = num
        old = tuple(int(s) for s in raw)
        new = numbering.get(old[:-1], old[:-1]) + ((numbers[0][-1] + count) if in_sequence else old[-1],)
        count += 1
        if new == old:
            out.append((x, numbering))
            continue
        parts = [_number_text(n, r) for n, r in zip(new[:-1], raw[:-1], strict=True)]
        parts.append(_number_text(new[-1], raw[-1], width if in_sequence else 0))
        node.title = ".".join(parts) + rest
        out.append((x, {**numbering, old: new}))
    return out


def renumber_titles(tree: list[TreeCategory], categories: list[Category]) -> list[TreeCategory]:
    """Refaz a numeração dos títulos na árvore do leitor, para não pular números.

    Pastas e páginas numeradas de 1 a 10 com a 5 oculta: o leitor veria 1, 2, 3, 4, 6… Aqui os irmãos que
    ele vê voltam a ser seguidos (1 a 9). Muda só a resposta: o título salvo e a visão de quem pré-visualiza
    continuam com os números originais. `tree` é a árvore já sem ocultas e sem pastas vazias; `categories`
    são todas as pastas da seção, com as ocultas, para saber a sequência que quem escreveu montou.
    """
    shown_cats = {c.id: c for c in tree}
    shown_pages = {p.id: p for p in flatten_tree(tree)}
    ids = {c.id for c in categories}
    subfolders: dict[int | None, list[Category]] = {}
    for c in categories:
        parent = c.parent_id if c.parent_id in ids and c.parent_id != c.id else None
        subfolders.setdefault(parent, []).append(c)

    def walk_pages(by_parent: dict[int | None, list[Page]], parent_id: int | None, numbering: Numbering, seen: set[int]) -> None:
        for page, inner in _renumber_siblings(by_parent.get(parent_id, []), shown_pages, numbering):
            if page.id not in seen:
                seen.add(page.id)
                walk_pages(by_parent, page.id, inner, seen)

    def walk(parent_id: int | None, numbering: Numbering, seen: set[int]) -> None:
        for cat, inner in _renumber_siblings(subfolders.get(parent_id, []), shown_cats, numbering):
            # Pasta que o leitor não vê (oculta ou vazia): nada dentro dela aparece, não há o que renumerar.
            if cat.id in seen or cat.id not in shown_cats:
                continue
            seen.add(cat.id)
            page_ids = {p.id for p in cat.pages}
            by_parent: dict[int | None, list[Page]] = {}
            for p in cat.pages:
                by_parent.setdefault(p.parent_id if p.parent_id in page_ids and p.parent_id != p.id else None, []).append(p)
            walk_pages(by_parent, None, inner, set())
            walk(cat.id, inner, seen)

    walk(None, {}, set())
    return tree


def reader_tree(categories: list[Category]) -> list[TreeCategory]:
    """A árvore como o leitor vê: sem ocultas, sem pastas vazias e com a numeração dos títulos refeita."""
    return renumber_titles(prune_empty(build_tree(categories, include_hidden=False)), categories)


def reader_titles(categories: list[Category]) -> tuple[dict[int, str], dict[int, str]]:
    """Títulos que o leitor vê (já renumerados): (pastas por id, páginas por id)."""
    tree = reader_tree(categories)
    return {c.id: c.title for c in tree}, {p.id: p.title for p in flatten_tree(tree)}


def category_paths(categories: list[Category], titles: dict[int, str] | None = None) -> dict[int, tuple[str, ...]]:
    """Caminho de cada pasta, da raiz até ela: ("01 · Conta", "Usuários"). `titles` troca títulos por id."""
    titles = titles or {}
    by_id = {c.id: c for c in categories}
    out: dict[int, tuple[str, ...]] = {}
    for c in categories:
        names: list[str] = []
        cur: Category | None = c
        seen: set[int] = set()
        while cur is not None and cur.id not in seen:
            seen.add(cur.id)
            names.append(titles.get(cur.id, cur.title))
            cur = by_id.get(cur.parent_id) if cur.parent_id else None
        out[c.id] = tuple(reversed(names))
    return out


def flatten_tree(tree: list[TreeCategory]) -> list[TreePage]:
    out: list[TreePage] = []

    def walk(nodes: list[TreePage]) -> None:
        for n in nodes:
            out.append(n)
            walk(n.children)

    for cat in tree:
        walk(cat.pages)
    return out


def strip_markdown(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    text = re.sub(r"^(:::.*|@tab\s.*)$", " ", text, flags=re.M)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[#>*_|\-]+", " ", text)
    text = re.sub(r"\[!(NOTE|TIP|WARNING|DANGER|INFO|SUCCESS)\]", " ", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


def plain_summary(md: str, limit: int = 300) -> str:
    """Primeiro parágrafo de um markdown, em texto simples (para a descrição curta do projeto)."""
    for block in re.split(r"\n\s*\n", md or ""):
        block = block.strip()
        if not block or re.match(r"^(#|---|\*\*\*|\||```|<)", block):
            continue
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", block)
        text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
        text = re.sub(r"[*_`>#]", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > limit:
            text = text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        return text
    return ""


# Texto da página "Introdução" criada com o projeto. Enquanto ele estiver lá, a página ainda não foi escrita.
INTRO_PLACEHOLDER = "Edite esta página no painel para apresentar sua API"


def default_intro_content(project_name: str) -> str:
    return (
        f"Bem-vindo à documentação do **{project_name}**.\n\n"
        f"{INTRO_PLACEHOLDER}: o que ela faz, como obter credenciais "
        "e qual é o primeiro request que o desenvolvedor deve fazer.\n\n"
        "> [!TIP] Dica\n> Importe um arquivo OpenAPI ou uma coleção do Postman para gerar a referência de endpoints "
        "automaticamente. O texto de apresentação da coleção vem para esta página.\n"
    )


def score_page(page: Page, terms: list[str]) -> int:
    """Pontuação simples de relevância usada pela busca e pelo assistente de IA."""
    title = page.title.lower()
    path = (page.path or "").lower()
    body = strip_markdown(page.content).lower()
    score = 0
    for t in terms:
        if t in title:
            score += 10 + (5 if title.startswith(t) else 0)
        if t in path:
            score += 6
        if t == page.method:
            score += 4
        if t in body:
            score += 2 + min(body.count(t), 5)
    return score


def search_terms(q: str) -> list[str]:
    stop = {"o", "a", "os", "as", "de", "da", "do", "das", "dos", "e", "em", "um", "uma", "para", "com", "como", "que", "the", "to", "of", "how", "is", "eu", "posso"}
    return [t for t in re.split(r"[\s?!.,;:]+", q.lower().strip()) if t and t not in stop]
