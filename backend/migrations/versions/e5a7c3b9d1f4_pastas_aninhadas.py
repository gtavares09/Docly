"""pastas aninhadas: categoria dentro de categoria

Até aqui, a importação do Postman achatava as subpastas em categorias chamadas "Pai / Filho".
Esta migração cria a coluna parent_id e transforma essas categorias em pastas de verdade:
"Pai / Filho" vira a pasta "Filho" dentro da pasta "Pai" (criada se ainda não existir).

Revision ID: e5a7c3b9d1f4
Revises: d4f6b9a1c2e8
Create Date: 2026-12-02 21:00:00

"""
import re
import unicodedata
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5a7c3b9d1f4"
down_revision: Union[str, Sequence[str], None] = "d4f6b9a1c2e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SEP = " / "

categories = sa.table(
    "categories",
    sa.column("id", sa.Integer),
    sa.column("project_id", sa.Integer),
    sa.column("version_id", sa.Integer),
    sa.column("parent_id", sa.Integer),
    sa.column("section", sa.String),
    sa.column("title", sa.String),
    sa.column("slug", sa.String),
    sa.column("order", sa.Integer),
)
pages = sa.table("pages", sa.column("id", sa.Integer), sa.column("category_id", sa.Integer))


def _slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:180] or "categoria"


def upgrade() -> None:
    with op.batch_alter_table("categories", schema=None) as batch_op:
        batch_op.add_column(sa.Column("parent_id", sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f("ix_categories_parent_id"), ["parent_id"], unique=False)
        batch_op.create_foreign_key("fk_categories_parent_id", "categories", ["parent_id"], ["id"], ondelete="CASCADE")

    conn = op.get_bind()
    rows = conn.execute(
        sa.select(categories.c.id, categories.c.project_id, categories.c.version_id, categories.c.section, categories.c.title, categories.c.slug, categories.c.order)
        .order_by(categories.c.order, categories.c.id)
    ).mappings().all()
    # Pastas existentes por (versão, seção, pai, título) e slugs em uso por (versão, seção)
    folders: dict[tuple, int] = {}
    used: dict[tuple, set[str]] = {}
    for r in rows:
        used.setdefault((r["version_id"], r["section"]), set()).add(r["slug"])
        if SEP not in r["title"]:
            folders[(r["version_id"], r["section"], None, r["title"])] = r["id"]

    nested = [(r, [p.strip() for p in r["title"].split(SEP)]) for r in rows if SEP in r["title"]]
    # Caminhos curtos primeiro: "A / B" vira a pasta B, e "A / B / C" entra nela em vez de criar outra B.
    nested.sort(key=lambda item: (len(item[1]), item[0]["order"], item[0]["id"]))
    for r, parts in nested:
        if not all(parts):
            continue
        scope = (r["version_id"], r["section"])
        parent_id = None
        for title in parts[:-1]:
            key = (*scope, parent_id, title)
            if key not in folders:
                base = slug = _slugify(title)
                n = 2
                while slug in used[scope]:
                    slug, n = f"{base}-{n}", n + 1
                used[scope].add(slug)
                # A pasta nova fica no lugar da primeira subpasta dela (as categorias são lidas em ordem).
                result = conn.execute(categories.insert().values(
                    project_id=r["project_id"], version_id=r["version_id"], parent_id=parent_id,
                    section=r["section"], title=title[:200], slug=slug, order=r["order"],
                ).returning(categories.c.id))
                folders[key] = result.scalar_one()
            parent_id = folders[key]
        conn.execute(categories.update().where(categories.c.id == r["id"]).values(title=parts[-1][:200], parent_id=parent_id))
        folders.setdefault((*scope, parent_id, parts[-1]), r["id"])


def downgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(sa.select(categories.c.id, categories.c.parent_id, categories.c.title)).mappings().all()
    by_id = {r["id"]: r for r in rows}

    def full_title(r) -> str:
        titles, seen = [], set()
        while r and r["id"] not in seen:
            seen.add(r["id"])
            titles.append(r["title"])
            r = by_id.get(r["parent_id"])
        return SEP.join(reversed(titles))[:200]

    parents = {r["parent_id"] for r in rows if r["parent_id"]}
    with_pages = {cid for (cid,) in conn.execute(sa.select(pages.c.category_id).distinct())}
    for r in rows:
        if r["parent_id"]:
            conn.execute(categories.update().where(categories.c.id == r["id"]).values(title=full_title(r)))
    conn.execute(categories.update().values(parent_id=None))
    # Pastas que só existiam para agrupar subpastas (sem páginas próprias) somem, como era antes.
    empty_parents = [cid for cid in parents if cid not in with_pages]
    if empty_parents:
        conn.execute(categories.delete().where(categories.c.id.in_(empty_parents)))

    with op.batch_alter_table("categories", schema=None) as batch_op:
        batch_op.drop_constraint("fk_categories_parent_id", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_categories_parent_id"))
        batch_op.drop_column("parent_id")
