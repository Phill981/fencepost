"""Per-user language for the app and emails

Revision ID: a8c4e2f9d6b1
Revises: b9d3e6a1c4f7
Create Date: 2026-10-20 18:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a8c4e2f9d6b1'
down_revision: str | None = 'b9d3e6a1c4f7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('locale', sa.String(length=5), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('locale')
