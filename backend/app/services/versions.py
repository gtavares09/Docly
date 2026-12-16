"""Criação e cópia (fork) de versões da documentação."""

import copy

from sqlalchemy.orm import Session

from ..models import Category, Page, Project, Version
from ..utils import unique_slug, version_categories, version_slug


def create_version(db: Session, project: Project, name: str, is_default: bool = False, is_beta: bool = False) -> Version:
    used = {v.slug for v in project.versions}
    version = Version(
        project=project, name=name.strip(), slug=unique_slug(version_slug(name), lambda s: s in used),
        is_default=is_default, is_beta=is_beta, order=max([v.order for v in project.versions] or [-1]) + 1,
    )
    db.add(version)
    db.flush()
    return version


def fork_version(db: Session, project: Project, source: Version, target: Version) -> None:
    """Copia categorias e páginas (com a hierarquia de subpáginas) de uma versão para outra."""
    page_map: dict[int, Page] = {}
    pending_parents: list[tuple[Page, int]] = []
    cat_map: dict[int, Category] = {}
    for cat in sorted(version_categories(project, source.id), key=lambda c: (c.section, c.order)):
        new_cat = Category(
            project=project, version=target, section=cat.section, title=cat.title, slug=cat.slug, order=cat.order, hidden=cat.hidden,
        )
        db.add(new_cat)
        db.flush()
        cat_map[cat.id] = new_cat
        for page in sorted(cat.pages, key=lambda p: p.order):
            clone = Page(
                project=project, version_id=target.id, category=new_cat, section=page.section, kind=page.kind,
                title=page.title, slug=page.slug, excerpt=page.excerpt, content=page.content, hidden=page.hidden,
                order=page.order, method=page.method, path=page.path, api=copy.deepcopy(page.api or {}),
            )
            db.add(clone)
            page_map[page.id] = clone
            if page.parent_id:
                pending_parents.append((clone, page.parent_id))
    db.flush()
    # Subpastas: a cópia fica dentro da cópia da pasta original.
    parents = {c.id: c.parent_id for c in version_categories(project, source.id)}
    for old_id, new_cat in cat_map.items():
        if parents.get(old_id) in cat_map:
            new_cat.parent_id = cat_map[parents[old_id]].id
    for clone, old_parent in pending_parents:
        parent = page_map.get(old_parent)
        if parent:
            clone.parent_id = parent.id
    db.flush()


def set_default(project: Project, version: Version) -> None:
    for v in project.versions:
        v.is_default = v.id == version.id
    version.hidden = False
