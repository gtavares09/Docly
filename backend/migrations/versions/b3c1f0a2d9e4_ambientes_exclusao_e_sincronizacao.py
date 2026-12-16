"""ambientes, regras de exclusão e sincronização pelo CI

Revision ID: b3c1f0a2d9e4
Revises: 88d7ce4f268a
Create Date: 2026-11-28 10:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b3c1f0a2d9e4"
down_revision: Union[str, Sequence[str], None] = "88d7ce4f268a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.add_column(sa.Column("servers", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))
        batch_op.add_column(sa.Column("import_exclude", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))
        batch_op.add_column(sa.Column("import_new_hidden", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("sync_key_hash", sa.String(length=128), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("sync_key_hint", sa.String(length=20), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("synced_at", sa.DateTime(), nullable=True))

    with op.batch_alter_table("pages", schema=None) as batch_op:
        batch_op.add_column(sa.Column("hidden_by_sync", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("pages", schema=None) as batch_op:
        batch_op.drop_column("hidden_by_sync")

    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.drop_column("synced_at")
        batch_op.drop_column("sync_key_hint")
        batch_op.drop_column("sync_key_hash")
        batch_op.drop_column("import_new_hidden")
        batch_op.drop_column("import_exclude")
        batch_op.drop_column("servers")
