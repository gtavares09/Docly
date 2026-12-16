"""Representação em texto da documentação (llms-full.txt, assistente de IA e MCP)."""

import json

from ..models import Page, Project, Version
from ..utils import build_tree, flatten_tree, reader_titles, score_page, search_terms, version_categories


def published_pages(project: Project, version: Version) -> list[Page]:
    """Páginas publicadas na ordem da navegação (guias primeiro)."""
    by_id = {p.id: p for c in version_categories(project, version.id) for p in c.pages}
    out: list[Page] = []
    for section in ("guides", "reference"):
        tree = build_tree(version_categories(project, version.id, section), include_hidden=False)
        out.extend(by_id[n.id] for n in flatten_tree(tree) if n.id in by_id)
    return out


def reader_page_titles(project: Project, version: Version) -> dict[int, str]:
    """Título de cada página publicada como o leitor vê na barra lateral (numeração refeita sem as ocultas)."""
    titles: dict[int, str] = {}
    for section in ("guides", "reference"):
        titles |= reader_titles(version_categories(project, version.id, section))[1]
    return titles


def page_markdown(page: Page, base_url: str = "", heading: str = "#", title: str | None = None) -> str:
    lines = [f"{heading} {title or page.title}", ""]
    if page.kind == "endpoint":
        lines += [f"`{page.method.upper()} {base_url}{page.path}`", ""]
    if page.excerpt:
        lines += [page.excerpt, ""]
    if page.content:
        lines += [page.content.strip(), ""]
    if page.kind == "endpoint":
        api = page.api or {}
        params = api.get("parameters") or []
        if params:
            lines.append("Parâmetros:")
            for p in params:
                req = ", obrigatório" if p.get("required") else ""
                typ = (p.get("schema") or {}).get("type", "string")
                desc = f" — {p['description']}" if p.get("description") else ""
                lines.append(f"- `{p['name']}` ({p['in']}, {typ}{req}){desc}")
            lines.append("")
        body = api.get("requestBody")
        if body:
            schema = body.get("schema") or {}
            required = set(schema.get("required") or [])
            lines.append(f"Corpo ({body.get('contentType', 'application/json')}):")
            for name, prop in (schema.get("properties") or {}).items():
                prop = prop or {}
                req = ", obrigatório" if name in required else ""
                desc = f" — {prop['description']}" if prop.get("description") else ""
                lines.append(f"- `{name}` ({prop.get('type', 'object')}{req}){desc}")
            if body.get("example") not in (None, ""):
                ex = body["example"] if isinstance(body["example"], str) else json.dumps(body["example"], ensure_ascii=False, indent=2)
                lines += ["", "Exemplo de corpo:", "```json", ex, "```"]
            lines.append("")
        for r in api.get("responses") or []:
            lines.append(f"Resposta {r.get('status')}: {r.get('description') or ''}".strip())
            if r.get("example"):
                lines += ["```json", r["example"][:3000], "```"]
        lines.append("")
    return "\n".join(lines)


def page_url(project: Project, page: Page, version: Version | None = None) -> str:
    prefix = f"/docs/{project.slug}"
    if version and not version.is_default:
        prefix += f"/v/{version.slug}"
    return f"{prefix}/{page.section}/{page.slug}"


def full_corpus(project: Project, version: Version) -> str:
    parts = [f"# {project.name} — documentação ({version.name})", ""]
    if project.description:
        parts += [project.description, ""]
    titles = reader_page_titles(project, version)
    for page in published_pages(project, version):
        parts.append(f"<!-- página: {page.section}/{page.slug} -->")
        parts.append(page_markdown(page, project.base_url, heading="##", title=titles.get(page.id)))
    return "\n".join(parts)


def relevant_pages(project: Project, version: Version, question: str, limit: int = 12) -> list[Page]:
    terms = search_terms(question)
    scored = [(score_page(p, terms), p) for p in published_pages(project, version)]
    scored = [x for x in scored if x[0] > 0]
    scored.sort(key=lambda x: x[0], reverse=True)
    return [p for _, p in scored[:limit]]
