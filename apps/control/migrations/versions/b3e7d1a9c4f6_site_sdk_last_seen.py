"""SDK heartbeat: sites.sdk_last_seen_at, written by decide's heartbeat flush

Revision ID: b3e7d1a9c4f6
Revises: f4b9c2d7e1a3
Create Date: 2026-10-20 18:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b3e7d1a9c4f6'
down_revision: str | None = 'f4b9c2d7e1a3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('sites') as batch_op:
        batch_op.add_column(sa.Column('sdk_last_seen_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('sites') as batch_op:
        batch_op.drop_column('sdk_last_seen_at')
