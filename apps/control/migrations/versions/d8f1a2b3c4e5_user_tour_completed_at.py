"""users.tour_completed_at: the dashboard tour was finished or dismissed

Revision ID: d8f1a2b3c4e5
Revises: c7d2e9f4a1b6
Create Date: 2026-10-19 09:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd8f1a2b3c4e5'
down_revision: str | None = 'c7d2e9f4a1b6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('tour_completed_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('tour_completed_at')
