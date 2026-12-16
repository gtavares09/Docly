"""Endpoints públicos: o que o leitor da documentação consome (sem login)."""

from typing import Literal
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import AI_ENABLED, PUBLIC_APP_URL
from ..database import get_db
from ..middleware import rate_limit
from ..models import Page, PageFeedback, Project, SearchQuery, User, Version
from ..schemas import (
    AskIn,
    ChangelogOut,
    FeedbackIn,
    NavLink,
    PublicNav,
    PublicPage,
    PublicProject,
    PublicProjectItem,
    PublicVersion,
    SearchHit,
)
from ..security import get_optional_user, has_role, project_role
from ..services import ai, mcp
from ..services.corpus import full_corpus, page_markdown, page_url, published_pages, reader_page_titles
from ..services.openapi import export_postman, export_spec, spec_yaml
from ..utils import (
    build_tree,
    flatten_tree,
    page_hidden,
    prune_empty,
    reader_titles,
    reader_tree,
    resolve_version,
    score_page,
    search_terms,
    strip_markdown,
    version_categories,
)

router = APIRouter(tags=["public"])
PREFIX = "/api/public/projects"


def _visible_project(slug: str, user: User | None, db: Session) -> Project:
    project = db.scalar(select(Project).where(Project.slug == slug))
    if not project or (not project.is_public and project_role(project, user) is None):
        raise HTTPException(404, "Documentação não encontrada")
    return project


def _can_preview(project: Project, user: User | None) -> bool:
    return has_role(project_role(project, user), "viewer")


def _public_version(v: Version) -> PublicVersion:
    return PublicVersion(name=v.name, slug=v.slug, is_default=v.is_default, is_beta=v.is_beta, is_deprecated=v.is_deprecated)


def _public_project(project: Project, user: User | None) -> PublicProject:
    role = project_role(project, user)
    return PublicProject(
        id=project.id, name=project.name, slug=project.slug, description=project.description,
        logo_url=project.logo_url, primary_color=project.primary_color, base_url=project.base_url,
        auth_type=project.auth_type, auth_name=project.auth_name, auth_in=project.auth_in,
        languages=project.languages or [], has_changelog=any(not e.hidden for e in project.changelog),
        is_owner=role == "owner", can_edit=has_role(role, "editor"),
        announcement=project.announcement, announcement_link=project.announcement_link,
        landing_enabled=project.landing_enabled, landing_content=project.landing_content,
        custom_css=project.custom_css, support_url=project.support_url, footer_links=project.footer_links or [],
        ai_enabled=AI_ENABLED and project.ai_enabled, servers=project.servers or [],
    )


def _version(project: Project, version: str | None, user: User | None) -> Version:
    return resolve_version(project, version, include_hidden=_can_preview(project, user))


@router.get(PREFIX, response_model=list[PublicProjectItem])
def list_public_projects(db: Session = Depends(get_db)):
    """Documentações públicas, para a página inicial do site (visitantes não precisam de login)."""
    return db.scalars(select(Project).where(Project.is_public.is_(True)).order_by(Project.name)).all()


@router.get(PREFIX + "/{slug}", response_model=PublicNav)
def project_nav(
    slug: str, version: str | None = None, preview: bool = False,
    user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
):
    project = _visible_project(slug, user, db)
    v = _version(project, version, user)
    show_hidden = preview and _can_preview(project, user)

    def tree(section: str):
        cats = version_categories(project, v.id, section)
        # Na pré-visualização, tudo com os títulos originais; para o leitor, a numeração segue sem buracos.
        return prune_empty(build_tree(cats, True)) if show_hidden else reader_tree(cats)

    guides, reference = tree("guides"), tree("reference")
    versions = [_public_version(x) for x in project.versions if not x.hidden or x.id == v.id]
    return PublicNav(project=_public_project(project, user), versions=versions, version=_public_version(v), guides=guides, reference=reference)


@router.get(PREFIX + "/{slug}/search", response_model=list[SearchHit], dependencies=[Depends(rate_limit("search"))])
def search(
    slug: str, q: str = Query(min_length=1, max_length=200), version: str | None = None, track: bool = False,
    user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
):
    project = _visible_project(slug, user, db)
    v = _version(project, version, user)
    terms = search_terms(q) or [q.lower().strip()]
    cat_titles: dict[int, str] = {}
    page_titles: dict[int, str] = {}
    for section in ("guides", "reference"):
        cats, pages = reader_titles(version_categories(project, v.id, section))
        cat_titles |= cats
        page_titles |= pages
    hits: list[tuple[int, SearchHit]] = []
    for page in published_pages(project, v):
        haystack = f"{page.title} {page.path} {strip_markdown(page.content)} {page.method}".lower()
        if not all(t in haystack for t in terms):
            continue
        score = score_page(page, terms)
        if not score:
            continue
        body = strip_markdown(page.content)
        idx = body.lower().find(terms[0])
        if idx >= 0:
            start = max(0, idx - 60)
            snippet = ("…" if start else "") + body[start:idx + 120].strip() + ("…" if idx + 120 < len(body) else "")
        else:
            snippet = body[:160] + ("…" if len(body) > 160 else "")
        hits.append((score, SearchHit(
            section=page.section, slug=page.slug, title=page_titles.get(page.id, page.title), kind=page.kind,
            method=page.method, path=page.path, category=cat_titles.get(page.category_id, page.category.title), snippet=snippet,
        )))
    hits.sort(key=lambda h: h[0], reverse=True)
    results = [h for _, h in hits[:20]]
    if track and len(q.strip()) >= 2 and project_role(project, user) is None:
        db.add(SearchQuery(project_id=project.id, query=q.strip().lower()[:200], results=len(hits)))
        db.commit()
    return results


@router.get(PREFIX + "/{slug}/changelog", response_model=list[ChangelogOut])
def changelog(slug: str, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    project = _visible_project(slug, user, db)
    return [e for e in project.changelog if not e.hidden]


@router.post(PREFIX + "/{slug}/feedback", status_code=204, dependencies=[Depends(rate_limit("public_write"))])
def feedback(slug: str, data: FeedbackIn, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    project = _visible_project(slug, user, db)
    page = db.get(Page, data.page_id)
    if not page or page.project_id != project.id:
        raise HTTPException(404, "Página não encontrada")
    db.add(PageFeedback(page_id=page.id, helpful=data.helpful, comment=data.comment.strip()))
    db.commit()


@router.post(PREFIX + "/{slug}/ask", dependencies=[Depends(rate_limit("ask"))])
async def ask(slug: str, data: AskIn, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    project = _visible_project(slug, user, db)
    if not (AI_ENABLED and project.ai_enabled):
        raise HTTPException(503, "O assistente de IA não está disponível nesta documentação.")
    v = _version(project, data.version, user)
    if project_role(project, user) is None:
        db.add(SearchQuery(project_id=project.id, query=data.question.strip().lower()[:200], results=0, source="ask"))
        db.commit()
    return StreamingResponse(
        ai.stream_answer(project, v, data.question.strip(), data.history),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(PREFIX + "/{slug}/openapi.json")
def openapi(slug: str, version: str | None = None, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    project = _visible_project(slug, user, db)
    return export_spec(project, _version(project, version, user))


@router.get(PREFIX + "/{slug}/openapi.yaml", response_class=PlainTextResponse)
def openapi_yaml(slug: str, version: str | None = None, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    project = _visible_project(slug, user, db)
    return PlainTextResponse(spec_yaml(export_spec(project, _version(project, version, user))), media_type="application/yaml")


@router.get(PREFIX + "/{slug}/postman.json")
def postman(slug: str, version: str | None = None, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    project = _visible_project(slug, user, db)
    v = _version(project, version, user)
    return JSONResponse(
        export_postman(project, v),
        headers={"Content-Disposition": f'attachment; filename="{project.slug}-{v.slug}.postman_collection.json"'},
    )


@router.get(PREFIX + "/{slug}/llms.txt", response_class=PlainTextResponse)
def llms_txt(slug: str, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    """Índice em texto para ferramentas de IA (padrão llms.txt)."""
    project = _visible_project(slug, user, db)
    v = _version(project, None, user)
    lines = [f"# {project.name}", ""]
    if project.description:
        lines += [f"> {project.description}", ""]
    lines += [f"Conteúdo completo: {PUBLIC_APP_URL}/api/public/projects/{project.slug}/llms-full.txt", ""]
    for section, label in (("guides", "Guias"), ("reference", "Referência da API")):
        for cat in reader_tree(version_categories(project, v.id, section)):
            if not cat.pages:
                continue
            lines.append(f"## {label}: {cat.title}")
            for p in flatten_tree([cat]):
                prefix = f"{p.method.upper()} {p.path} — " if p.kind == "endpoint" else ""
                md = f"{PUBLIC_APP_URL}/api/public/projects/{project.slug}/{section}/{p.slug}/markdown"
                lines.append(f"- [{p.title}]({md}): {prefix}{p.title}")
            lines.append("")
    return "\n".join(lines)


@router.get(PREFIX + "/{slug}/llms-full.txt", response_class=PlainTextResponse)
def llms_full(slug: str, version: str | None = None, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    project = _visible_project(slug, user, db)
    return full_corpus(project, _version(project, version, user))


@router.get(PREFIX + "/{slug}/sitemap.xml")
def sitemap(slug: str, db: Session = Depends(get_db)):
    project = _visible_project(slug, None, db)
    urls = [f"{PUBLIC_APP_URL}/docs/{project.slug}"]
    for v in project.versions:
        if v.hidden:
            continue
        urls += [PUBLIC_APP_URL + page_url(project, p, v) for p in published_pages(project, v)]
    if any(not e.hidden for e in project.changelog):
        urls.append(f"{PUBLIC_APP_URL}/docs/{project.slug}/changelog")
    body = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    body += [f"  <url><loc>{escape(u)}</loc></url>" for u in urls]
    body.append("</urlset>")
    return Response("\n".join(body), media_type="application/xml")


@router.get(PREFIX + "/{slug}/{section}/{page_slug}", response_model=PublicPage)
def page(
    slug: str, section: Literal["guides", "reference"], page_slug: str, version: str | None = None, preview: bool = False,
    user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
):
    project = _visible_project(slug, user, db)
    v = _version(project, version, user)
    show_hidden = preview and _can_preview(project, user)
    page = db.scalar(select(Page).where(Page.version_id == v.id, Page.section == section, Page.slug == page_slug))
    if not page or (page_hidden(page) and not show_hidden):
        raise HTTPException(404, "Página não encontrada")
    if project_role(project, user) is None:
        page.views += 1
        db.commit()

    cats = version_categories(project, v.id, section)
    tree = build_tree(cats, True) if show_hidden else reader_tree(cats)
    order = flatten_tree(tree)
    idx = next((i for i, p in enumerate(order) if p.id == page.id), -1)
    # Títulos como o leitor vê (numeração refeita sem as ocultas); na pré-visualização, os originais.
    title = order[idx].title if idx >= 0 else page.title
    category = next((c.title for c in tree if c.id == page.category_id), page.category.title)

    def link(i: int) -> NavLink | None:
        if 0 <= i < len(order) and idx >= 0:
            p = order[i]
            return NavLink(section=p.section, slug=p.slug, title=p.title, kind=p.kind, method=p.method)
        return None

    return PublicPage(
        id=page.id, section=page.section, kind=page.kind, title=title, slug=page.slug,
        excerpt=page.excerpt, content=page.content, method=page.method, path=page.path,
        api=page.api or {}, category=category, updated_at=page.updated_at,
        prev=link(idx - 1), next=link(idx + 1),
    )


@router.get(PREFIX + "/{slug}/{section}/{page_slug}/markdown", response_class=PlainTextResponse)
def page_md(
    slug: str, section: Literal["guides", "reference"], page_slug: str, version: str | None = None,
    user: User | None = Depends(get_optional_user), db: Session = Depends(get_db),
):
    project = _visible_project(slug, user, db)
    v = _version(project, version, user)
    page = db.scalar(select(Page).where(Page.version_id == v.id, Page.section == section, Page.slug == page_slug))
    if not page or page_hidden(page):
        raise HTTPException(404, "Página não encontrada")
    return page_markdown(page, project.base_url, title=reader_page_titles(project, v).get(page.id))


# ------------------------------------------------------------------ MCP
MCP_MAX_BATCH = 50  # cada mensagem pode disparar uma busca: o rate limit conta só a requisição


@router.post("/mcp/{slug}", include_in_schema=False, dependencies=[Depends(rate_limit("search"))])
async def mcp_endpoint(slug: str, request: Request, db: Session = Depends(get_db)):
    project = _visible_project(slug, None, db)
    v = resolve_version(project, request.query_params.get("version"))
    try:
        payload = await request.json()
    except ValueError:
        return JSONResponse(mcp._error(None, -32700, "JSON inválido"), status_code=400)
    if isinstance(payload, list):
        if len(payload) > MCP_MAX_BATCH:
            return JSONResponse(mcp._error(None, -32600, f"Lote com mais de {MCP_MAX_BATCH} mensagens"), status_code=400)
        replies = [r for r in (mcp.handle_message(project, v, m) for m in payload) if r is not None]
        return JSONResponse(replies) if replies else Response(status_code=202)
    reply = mcp.handle_message(project, v, payload)
    return JSONResponse(reply) if reply is not None else Response(status_code=202)


@router.get("/mcp/{slug}", include_in_schema=False)
def mcp_get(slug: str):
    # Este servidor não abre stream SSE iniciado pelo servidor (permitido pela especificação).
    return Response(status_code=405, headers={"Allow": "POST"})


# ------------------------------------------------------------------ SEO global
@router.get("/robots.txt", response_class=PlainTextResponse, include_in_schema=False)
def robots(db: Session = Depends(get_db)):
    lines = ["User-agent: *", "Disallow: /dashboard", "Disallow: /account", "Disallow: /api/", "Allow: /api/public/", ""]
    for slug in db.scalars(select(Project.slug).where(Project.is_public.is_(True))):
        lines.append(f"Sitemap: {PUBLIC_APP_URL}/api/public/projects/{slug}/sitemap.xml")
    return "\n".join(lines) + "\n"

