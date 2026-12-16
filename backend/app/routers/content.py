"""CRUD de categorias, páginas, histórico de revisões, changelog e uploads (área autenticada)."""

import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from ..config import UPLOAD_DIR
from ..database import get_db
from ..middleware import rate_limit
from ..models import Category, ChangelogEntry, Page, PageRevision, User
from ..schemas import (
    CategoryCreate,
    CategoryUpdate,
    ChangelogCreate,
    ChangelogOut,
    ChangelogUpdate,
    PageCreate,
    PageOut,
    PageUpdate,
    RevisionOut,
    TreeCategory,
    normalize_api,
)
from ..security import get_current_user, has_role, project_role, require_project
from ..utils import category_paths, resolve_version, slugify, unique_page_slug, unique_slug, version_categories

router = APIRouter(prefix="/api", tags=["content"])

MAX_REVISIONS = 50
TRACKED_FIELDS = ("title", "excerpt", "content", "method", "path", "api")


def _check(project, user: User, min_role: str, what: str):
    role = project_role(project, user)
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{what} não encontrada")
    if not has_role(role, min_role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Você não tem permissão para editar este projeto.")


def _category(category_id: int, user: User, db: Session, min_role: str = "editor") -> Category:
    cat = db.get(Category, category_id)
    if not cat:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoria não encontrada")
    _check(cat.project, user, min_role, "Categoria")
    return cat


def _page(page_id: int, user: User, db: Session, min_role: str = "editor") -> Page:
    page = db.get(Page, page_id)
    if not page:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Página não encontrada")
    _check(page.project, user, min_role, "Página")
    return page


def _entry(entry_id: int, user: User, db: Session) -> ChangelogEntry:
    entry = db.get(ChangelogEntry, entry_id)
    if not entry:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entrada não encontrada")
    _check(entry.project, user, "editor", "Entrada")
    return entry


def page_out(page: Page, db: Session) -> PageOut:
    out = PageOut.model_validate(page)
    if page.updated_by_id:
        author = db.get(User, page.updated_by_id)
        out.updated_by = author.name if author else None
    return out


def _snapshot(page: Page, user: User, db: Session) -> None:
    db.add(PageRevision(
        page_id=page.id, author_id=page.updated_by_id or user.id, title=page.title, excerpt=page.excerpt,
        content=page.content, method=page.method, path=page.path, api=dict(page.api or {}),
    ))
    db.flush()
    extra = page.revisions[MAX_REVISIONS:]
    for rev in extra:
        db.delete(rev)


# ------------------------------------------------------------------ categorias
@router.post("/projects/{project_id}/categories", response_model=TreeCategory, status_code=201)
def create_category(project_id: int, data: CategoryCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "editor")
    version = resolve_version(project, data.version_id, include_hidden=True)
    in_section = version_categories(project, version.id, data.section)
    if data.parent_id is not None and not any(c.id == data.parent_id for c in in_section):
        raise HTTPException(400, "Pasta inválida: a subpasta precisa ficar numa pasta da mesma versão e seção.")
    siblings = [c for c in in_section if c.parent_id == data.parent_id]
    slug = unique_slug(slugify(data.title, "categoria"), lambda s: any(c.slug == s for c in in_section))
    cat = Category(
        project=project, version=version, section=data.section, title=data.title.strip(), slug=slug,
        parent_id=data.parent_id, order=max([c.order for c in siblings] or [-1]) + 1,
    )
    db.add(cat)
    db.commit()
    return _tree_category_out(cat)


@router.patch("/categories/{category_id}", response_model=TreeCategory)
def update_category(category_id: int, data: CategoryUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cat = _category(category_id, user, db)
    if data.title:
        cat.title = data.title.strip()
    if data.hidden is not None:
        cat.hidden = data.hidden
    db.commit()
    return _tree_category_out(cat)


def _tree_category_out(cat: Category) -> TreeCategory:
    depth = len(category_paths(version_categories(cat.project, cat.version_id, cat.section)).get(cat.id, ("",))) - 1
    return TreeCategory(
        id=cat.id, title=cat.title, slug=cat.slug, section=cat.section, order=cat.order, parent_id=cat.parent_id, depth=depth, hidden=cat.hidden,
    )


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cat = _category(category_id, user, db)
    db.delete(cat)
    db.commit()


# ------------------------------------------------------------------ páginas
@router.post("/projects/{project_id}/pages", response_model=PageOut, status_code=201)
def create_page(project_id: int, data: PageCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "editor")
    cat = db.get(Category, data.category_id)
    if not cat or cat.project_id != project.id:
        raise HTTPException(400, "Categoria inválida")
    parent_id = None
    if data.parent_id:
        parent = db.get(Page, data.parent_id)
        if parent and parent.category_id == cat.id:
            parent_id = parent.id
    api = {}
    if data.kind == "endpoint":
        api = normalize_api({"responses": [{"status": "200", "description": "Sucesso", "example": "{\n  \"success\": true\n}"}]})
    page = Page(
        project=project, version_id=cat.version_id, category=cat, parent_id=parent_id, section=cat.section,
        kind=data.kind, title=data.title.strip(), slug=unique_page_slug(db, cat.version_id, cat.section, data.title),
        content=data.content, method=data.method, path=data.path or ("/" if data.kind == "endpoint" else ""),
        api=api, order=max([p.order for p in cat.pages] or [-1]) + 1, updated_by_id=user.id,
    )
    db.add(page)
    db.commit()
    db.refresh(page)
    return page_out(page, db)


@router.get("/pages/{page_id}", response_model=PageOut)
def get_page(page_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return page_out(_page(page_id, user, db, "viewer"), db)


@router.patch("/pages/{page_id}", response_model=PageOut)
def update_page(page_id: int, data: PageUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    page = _page(page_id, user, db)
    payload = data.model_dump(exclude_unset=True)

    new_api = None
    if payload.get("api") is not None:
        try:
            new_api = normalize_api(payload["api"])
        except ValueError as exc:
            raise HTTPException(422, f"Estrutura do endpoint inválida: {exc}") from exc

    # Guarda a versão anterior no histórico se algum campo de conteúdo mudou.
    changes = {k: payload[k] for k in TRACKED_FIELDS if k in payload and payload[k] is not None}
    if new_api is not None:
        changes["api"] = new_api
    if any(getattr(page, k) != (v.strip() if k in ("title", "path") and isinstance(v, str) else v) for k, v in changes.items()):
        _snapshot(page, user, db)

    if payload.get("category_id") and payload["category_id"] != page.category_id:
        target = db.get(Category, payload["category_id"])
        if not target or target.project_id != page.project_id or target.version_id != page.version_id:
            raise HTTPException(400, "Categoria inválida")
        if target.section != page.section:
            raise HTTPException(400, "Não é possível mover páginas entre Guias e Referência.")
        page.category_id = target.id
        page.parent_id = None
        page.order = max([p.order for p in target.pages] or [-1]) + 1

    if payload.get("clear_parent"):
        page.parent_id = None
    elif payload.get("parent_id"):
        parent = db.get(Page, payload["parent_id"])
        if not parent or parent.id == page.id or parent.category_id != page.category_id or parent.parent_id:
            raise HTTPException(400, "Página pai inválida (use uma página raiz da mesma categoria).")
        page.parent_id = parent.id

    if payload.get("slug"):
        page.slug = unique_page_slug(db, page.version_id, page.section, payload["slug"], exclude_id=page.id)
    for key in ("title", "excerpt", "content", "hidden", "method", "path"):
        if key in payload and payload[key] is not None:
            setattr(page, key, payload[key].strip() if key in ("title", "path") else payload[key])
    if payload.get("hidden") is not None:
        # Decisão de quem edita vale mais que a sincronização: não volta a aparecer sozinho.
        page.hidden_by_sync = False
    if new_api is not None:
        page.api = new_api
    page.updated_by_id = user.id
    db.commit()
    db.refresh(page)
    return page_out(page, db)


@router.get("/pages/{page_id}/revisions", response_model=list[RevisionOut])
def list_revisions(page_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    page = _page(page_id, user, db, "viewer")
    return [
        RevisionOut(
            id=r.id, title=r.title, excerpt=r.excerpt, content=r.content, method=r.method, path=r.path, api=r.api or {},
            author=r.author.name if r.author else None, created_at=r.created_at,
        )
        for r in page.revisions
    ]


@router.post("/pages/{page_id}/revisions/{revision_id}/restore", response_model=PageOut)
def restore_revision(page_id: int, revision_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    page = _page(page_id, user, db)
    rev = next((r for r in page.revisions if r.id == revision_id), None)
    if not rev:
        raise HTTPException(404, "Revisão não encontrada")
    _snapshot(page, user, db)
    page.title, page.excerpt, page.content = rev.title, rev.excerpt, rev.content
    page.method, page.path, page.api = rev.method, rev.path, dict(rev.api or {})
    page.updated_by_id = user.id
    db.commit()
    db.refresh(page)
    return page_out(page, db)


@router.post("/pages/{page_id}/duplicate", response_model=PageOut, status_code=201)
def duplicate_page(page_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    src = _page(page_id, user, db)
    copy = Page(
        project_id=src.project_id, version_id=src.version_id, category_id=src.category_id, parent_id=src.parent_id,
        section=src.section, kind=src.kind, title=f"{src.title} (cópia)",
        slug=unique_page_slug(db, src.version_id, src.section, f"{src.slug}-copia"),
        excerpt=src.excerpt, content=src.content, hidden=True, method=src.method, path=src.path,
        api=dict(src.api or {}), order=src.order + 1, updated_by_id=user.id,
    )
    db.add(copy)
    db.commit()
    db.refresh(copy)
    return page_out(copy, db)


@router.delete("/pages/{page_id}", status_code=204)
def delete_page(page_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    page = _page(page_id, user, db)
    db.delete(page)
    db.commit()


# ------------------------------------------------------------------ changelog
@router.get("/projects/{project_id}/changelog", response_model=list[ChangelogOut])
def list_changelog(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return require_project(project_id, user, db, "viewer").changelog


@router.post("/projects/{project_id}/changelog", response_model=ChangelogOut, status_code=201)
def create_changelog(project_id: int, data: ChangelogCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = require_project(project_id, user, db, "editor")
    entry = ChangelogEntry(project=project, **data.model_dump())
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.patch("/changelog/{entry_id}", response_model=ChangelogOut)
def update_changelog(entry_id: int, data: ChangelogUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    entry = _entry(entry_id, user, db)
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(entry, key, value)
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/changelog/{entry_id}", status_code=204)
def delete_changelog(entry_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    entry = _entry(entry_id, user, db)
    db.delete(entry)
    db.commit()


# ------------------------------------------------------------------ uploads
ALLOWED_UPLOADS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".pdf"}
MAX_UPLOAD = 8 * 1024 * 1024
MAGIC = {
    ".png": [b"\x89PNG"], ".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"], ".gif": [b"GIF8"],
    ".webp": [b"RIFF"], ".pdf": [b"%PDF"], ".ico": [b"\x00\x00\x01\x00"],
}


@router.post("/uploads", dependencies=[Depends(rate_limit("upload"))])
async def upload(file: UploadFile = File(...), user: User = Depends(get_current_user)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_UPLOADS:
        raise HTTPException(400, f"Tipo de arquivo não permitido ({ext or 'sem extensão'}).")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, "Arquivo maior que 8 MB.")
    signatures: list[bytes] | None = MAGIC.get(ext)
    if signatures and not any(data.startswith(sig) for sig in signatures):
        raise HTTPException(400, "O conteúdo do arquivo não corresponde à extensão.")
    if ext == ".svg" and b"<svg" not in data[:2048].lower():
        raise HTTPException(400, "SVG inválido.")
    name = f"{user.id}-{secrets.token_hex(8)}{ext}"
    (UPLOAD_DIR / name).write_bytes(data)
    return {"url": f"/uploads/{name}", "name": file.filename}
