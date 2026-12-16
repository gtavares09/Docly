"""pastas ocultas: categories.hidden

Uma pasta oculta some (com subpastas e páginas) para quem não está logado.
As pastas que já existem continuam publicadas.

Revision ID: f7b2d4e6a8c1
Revises: e5a7c3b9d1f4
Create Date: 2026-12-03 15:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f7b2d4e6a8c1"
down_revision: Union[str, Sequence[str], None] = "e5a7c3b9d1f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("categories", schema=None) as batch_op:
        batch_op.add_column(sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("categories", schema=None) as batch_op:
        batch_op.drop_column("hidden")
