import hashlib
import secrets
from collections import Counter
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import AI_ENABLED
from ..database import get_db
from ..models import Category, ChangelogEntry, Page, PageFeedback, Project, SearchQuery, User, Version
from ..schemas import (
    FeedbackOut,
    ImportResult,
    ProjectCreate,
    ProjectListItem,
    ProjectOut,
    ProjectStats,
    ProjectTree,
    ProjectUpdate,
    QualityReport,
    ReorderIn,
    SearchStat,
    SyncKeyOut,
    TopPage,
    VersionCreate,
    VersionOut,
    VersionUpdate,
)
from ..security import get_current_user, project_role, require_project
from ..services.openapi import SpecError, diff_markdown, export_postman, export_spec, import_spec, parse_spec, spec_yaml
from ..services.quality import check_quality
from ..services.versions import create_version, fork_version, set_default
from ..utils import build_tree, default_intro_content, page_hidden, resolve_version, slugify, unique_slug, version_categories

router = APIRouter(prefix="/api/projects", tags=["projects"])

RESERVED_SLUGS = {"api", "admin", "dashboard", "login", "register", "docs", "new", "account", "mcp", "uploads"}


def _slug_taken(db: Session, slug: str, exclude_id: int | None = None) -> bool:
    q = select(Project.id).where(Project.slug == slug)
    if exclude_id:
        q = q.where(Project.id != exclude_id)
    return slug in RESERVED_SLUGS or db.scalar(q) is not None


def project_out(project: Project, user: User, model=ProjectOut):
    out = model.model_validate(project)
    out.role = project_role(project, user) or "viewer"
    out.ai_available = AI_ENABLED
    return out


# ------------------------------------------------------------------ projetos
@router.get("", response_model=list[ProjectListItem])
def list_projects(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Conta única de administrador: quem está logado vê todos os projetos.
    projects = db.scalars(select(Project).order_by(Project.updated_at.desc())).all()
    out = []
    for p in projects:
        item = project_out(p, user, ProjectListItem)
        default = p.default_version
        pages = [pg for c in (version_categories(p, default.id) if default else []) for pg in c.pages]
        item.page_count = sum(1 for pg in pages if pg.kind == "doc")
        item.endpoint_count = sum(1 for pg in pages if pg.kind == "endpoint")
        item.version_count = len(p.versions)
        methods: dict[str, int] = {}
        for pg in pages:
            if pg.kind == "endpoint" and not page_hidden(pg):
                methods[pg.method] = methods.get(pg.method, 0) + 1
        item.method_counts = methods
        out.append(item)
    return out


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(data: ProjectCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    base = slugify(data.slug or data.name, "projeto")
    slug = unique_slug(base, lambda s: _slug_taken(db, s))
    project = Project(owner=user, name=data.name.strip(), slug=slug, description=data.description)
    db.add(project)
    db.flush()
    version = create_version(db, project, "1.0", is_default=True)
    intro = Category(project=project, version=version, section="guides", title="Primeiros passos", slug="primeiros-passos", order=0)
    db.add(intro)
    db.add(Category(project=project, version=version, section="reference", title="Endpoints", slug="endpoints", order=0))
    db.flush()
    db.add(Page(
        project=project, version_id=version.id, category=intro, section="guides", kind="doc",
        title="Introdução", slug="introducao", excerpt=f"Comece a usar a API do {project.name}.",
        content=default_intro_content(project.name),
        order=0,
    ))
    db.commit()
    db.refresh(project)
    return project_out(project, user)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return project_out(require_project(project_id, user, db, "viewer"), user)


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: int, data: ProjectUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "admin")
    payload = data.model_dump(exclude_unset=True)
    if payload.get("slug") is not None:
        new_slug = slugify(payload["slug"], "projeto")
        if _slug_taken(db, new_slug, exclude_id=project.id):
            raise HTTPException(status.HTTP_409_CONFLICT, f"O endereço '{new_slug}' já está em uso.")
        payload["slug"] = new_slug
    if payload.get("base_url"):
        payload["base_url"] = payload["base_url"].strip().rstrip("/")
    for key, value in payload.items():
        if value is not None:
            setattr(project, key, value)
    project.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(project)
    return project_out(project, user)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "owner")
    db.delete(project)
    db.commit()


@router.get("/{project_id}/tree", response_model=ProjectTree)
def project_tree(project_id: int, version_id: int | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "viewer")
    version = resolve_version(project, version_id, include_hidden=True)
    return ProjectTree(
        version_id=version.id,
        guides=build_tree(version_categories(project, version.id, "guides"), include_hidden=True),
        reference=build_tree(version_categories(project, version.id, "reference"), include_hidden=True),
    )


@router.post("/{project_id}/reorder", status_code=204)
def reorder(project_id: int, data: ReorderIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "editor")
    for item in data.items:
        if item.type == "category":
            cat = db.get(Category, item.id)
            if cat and cat.project_id == project.id:
                cat.order = item.order
        else:
            page = db.get(Page, item.id)
            if page and page.project_id == project.id:
                page.order = item.order
                if item.category_id and item.category_id != page.category_id:
                    target = db.get(Category, item.category_id)
                    if target and target.project_id == project.id and target.section == page.section and target.version_id == page.version_id:
                        page.category_id = target.id
                        page.parent_id = None
    db.commit()


# ------------------------------------------------------------------ versões
@router.get("/{project_id}/versions", response_model=list[VersionOut])
def list_versions(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return require_project(project_id, user, db, "viewer").versions


@router.post("/{project_id}/versions", response_model=VersionOut, status_code=201)
def add_version(project_id: int, data: VersionCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "admin")
    if len(project.versions) >= 30:
        raise HTTPException(400, "Limite de 30 versões por projeto.")
    version = create_version(db, project, data.name, is_beta=data.is_beta)
    if data.fork_from_id:
        source = next((v for v in project.versions if v.id == data.fork_from_id), None)
        if not source:
            raise HTTPException(400, "Versão de origem inválida.")
        db.refresh(project)
        fork_version(db, project, source, version)
    else:
        db.add(Category(project=project, version=version, section="guides", title="Primeiros passos", slug="primeiros-passos", order=0))
        db.add(Category(project=project, version=version, section="reference", title="Endpoints", slug="endpoints", order=0))
    db.commit()
    db.refresh(version)
    return version


@router.patch("/{project_id}/versions/{version_id}", response_model=VersionOut)
def update_version(project_id: int, version_id: int, data: VersionUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "admin")
    version = next((v for v in project.versions if v.id == version_id), None)
    if not version:
        raise HTTPException(404, "Versão não encontrada")
    if data.name:
        version.name = data.name.strip()
    if data.is_default:
        set_default(project, version)
    for key in ("is_beta", "is_deprecated", "hidden"):
        value = getattr(data, key)
        if value is not None:
            if key == "hidden" and value and version.is_default:
                raise HTTPException(400, "A versão padrão não pode ficar oculta.")
            setattr(version, key, value)
    db.commit()
    db.refresh(version)
    return version


@router.delete("/{project_id}/versions/{version_id}", status_code=204)
def delete_version(project_id: int, version_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "admin")
    version = next((v for v in project.versions if v.id == version_id), None)
    if not version:
        raise HTTPException(404, "Versão não encontrada")
    if version.is_default:
        raise HTTPException(400, "Defina outra versão como padrão antes de excluir esta.")
    db.delete(version)
    db.commit()


# ------------------------------------------------------------------ métricas e qualidade
@router.get("/{project_id}/stats", response_model=ProjectStats)
def stats(project_id: int, days: int = 30, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "viewer")
    pages = project.pages
    feedback_rows = db.execute(
        select(PageFeedback, Page.title)
        .join(Page, Page.id == PageFeedback.page_id)
        .where(Page.project_id == project.id)
        .order_by(PageFeedback.created_at.desc())
    ).all()
    top = sorted([p for p in pages if p.views > 0], key=lambda p: p.views, reverse=True)[:8]

    since = datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 365)))
    searches = db.execute(
        select(SearchQuery.query, SearchQuery.results, SearchQuery.source)
        .where(SearchQuery.project_id == project.id, SearchQuery.created_at >= since)
    ).all()
    counts: Counter[str] = Counter()
    last_results: dict[str, int] = {}
    for q, results, source in searches:
        if source != "search":
            continue
        counts[q] += 1
        last_results[q] = results
    top_searches = [SearchStat(query=q, count=c, results=last_results[q]) for q, c in counts.most_common(10)]
    failed = [SearchStat(query=q, count=c, results=0) for q, c in counts.most_common() if last_results[q] == 0][:10]

    default = project.default_version
    current = [pg for c in (version_categories(project, default.id) if default else []) for pg in c.pages]
    return ProjectStats(
        guides=sum(1 for p in current if p.kind == "doc"),
        endpoints=sum(1 for p in current if p.kind == "endpoint"),
        hidden=sum(1 for p in current if page_hidden(p)),
        changelog=db.scalar(select(func.count(ChangelogEntry.id)).where(ChangelogEntry.project_id == project.id)) or 0,
        views=sum(p.views for p in pages),
        helpful_yes=sum(1 for f, _ in feedback_rows if f.helpful),
        helpful_no=sum(1 for f, _ in feedback_rows if not f.helpful),
        top_pages=[TopPage(id=p.id, title=p.title, section=p.section, kind=p.kind, method=p.method, views=p.views) for p in top],
        recent_feedback=[
            FeedbackOut(id=f.id, page_id=f.page_id, page_title=title, helpful=f.helpful, comment=f.comment, created_at=f.created_at)
            for f, title in feedback_rows[:20]
        ],
        top_searches=top_searches,
        failed_searches=failed,
        ai_questions=sum(1 for _, _, source in searches if source == "ask"),
    )


@router.get("/{project_id}/quality", response_model=QualityReport)
def quality(project_id: int, version_id: int | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "viewer")
    return check_quality(project, resolve_version(project, version_id, include_hidden=True))


# ------------------------------------------------------------------ importação / exportação
MAX_SPEC_BYTES = 15 * 1024 * 1024


def hash_sync_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def run_import(
    db: Session,
    project: Project,
    version: Version,
    raw: str | bytes,
    *,
    mode: str = "sync",
    create_changelog: bool = True,
    dry_run: bool = False,
    new_hidden: bool | None = None,
) -> ImportResult:
    """Aplica uma especificação (OpenAPI, Swagger ou coleção do Postman). Usado pelo painel e pelo CI."""
    if mode not in ("sync", "merge", "replace"):
        raise HTTPException(400, "Modo inválido. Use sync, merge ou replace.")
    try:
        spec = parse_spec(raw)
        result = import_spec(db, project, spec, version, mode=mode, new_hidden=new_hidden)
    except SpecError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc

    if dry_run:
        # Pré-visualização: mostra o que mudaria sem gravar nada.
        db.rollback()
        return ImportResult(**{**result, "new_hidden_ids": []}, dry_run=True)

    entry_id = None
    diff = result["diff"]
    if diff is not None and create_changelog and not diff.empty:
        breaking = diff.breaking_count
        entry = ChangelogEntry(
            project=project,
            title=f"Atualização da API {version.name}" + (f" ({breaking} mudança(s) incompatível(is))" if breaking else ""),
            type="removed" if breaking else ("added" if diff.added else "improved"),
            content=diff_markdown(diff),
            hidden=True,  # rascunho: revise antes de publicar
        )
        db.add(entry)
        db.flush()
        entry_id = entry.id
    project.updated_at = datetime.now(timezone.utc)
    db.commit()
    return ImportResult(**result, changelog_entry_id=entry_id)


@router.post("/{project_id}/import", response_model=ImportResult)
async def import_openapi(
    project_id: int,
    file: UploadFile | None = File(default=None),
    url: str | None = Form(default=None),
    content: str | None = Form(default=None),
    mode: str = Form(default="sync"),
    replace: bool = Form(default=False),
    create_changelog: bool = Form(default=True),
    version_id: int | None = Form(default=None),
    dry_run: bool = Form(default=False),
    new_hidden: bool | None = Form(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = require_project(project_id, user, db, "editor")
    version = resolve_version(project, version_id, include_hidden=True)
    if replace:
        mode = "replace"
    raw: str | bytes | None = None
    if file is not None:
        raw = await file.read()
        if len(raw) > MAX_SPEC_BYTES:
            raise HTTPException(400, "Arquivo maior que 15 MB.")
    elif url:
        if not url.startswith(("http://", "https://")):
            raise HTTPException(400, "Informe uma URL http(s) válida.")
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                raw = resp.content
        except httpx.HTTPError as exc:
            raise HTTPException(400, f"Não foi possível baixar a especificação: {exc}") from exc
    elif content:
        raw = content
    if raw is None:
        raise HTTPException(400, "Envie um arquivo, uma URL ou o conteúdo da especificação.")
    return run_import(db, project, version, raw, mode=mode, create_changelog=create_changelog, dry_run=dry_run, new_hidden=new_hidden)


class VisibilityIn(BaseModel):
    page_ids: list[int] = Field(max_length=2000)
    hidden: bool


@router.post("/{project_id}/pages/visibility", status_code=204)
def set_visibility(project_id: int, data: VisibilityIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Publica ou oculta várias páginas de uma vez (ex.: os endpoints novos que chegaram para revisão)."""
    project = require_project(project_id, user, db, "editor")
    ids = set(data.page_ids)
    for page in project.pages:
        if page.id in ids:
            page.hidden = data.hidden
            page.hidden_by_sync = False
            page.updated_by_id = user.id
    db.commit()


@router.post("/{project_id}/sync-key", response_model=SyncKeyOut)
def create_sync_key(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Gera (ou troca) a chave que o CI usa para enviar a especificação. A chave só aparece nesta resposta."""
    project = require_project(project_id, user, db, "admin")
    key = "dsk_" + secrets.token_urlsafe(32)
    project.sync_key_hash = hash_sync_key(key)
    project.sync_key_hint = key[-4:]
    db.commit()
    return SyncKeyOut(key=key, hint=project.sync_key_hint)


@router.delete("/{project_id}/sync-key", status_code=204)
def revoke_sync_key(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "admin")
    project.sync_key_hash = ""
    project.sync_key_hint = ""
    db.commit()


@router.get("/{project_id}/export/openapi.json")
def export_openapi(project_id: int, version_id: int | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "viewer")
    return export_spec(project, resolve_version(project, version_id, include_hidden=True), include_hidden=True)


@router.get("/{project_id}/export/openapi.yaml", response_class=PlainTextResponse)
def export_openapi_yaml(project_id: int, version_id: int | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "viewer")
    spec = export_spec(project, resolve_version(project, version_id, include_hidden=True), include_hidden=True)
    return PlainTextResponse(spec_yaml(spec), media_type="application/yaml")


@router.get("/{project_id}/export/postman.json")
def export_postman_collection(project_id: int, version_id: int | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "viewer")
    return export_postman(project, resolve_version(project, version_id, include_hidden=True), include_hidden=True)
