"""Org-wide "require two-factor authentication" with a grace period

Revision ID: c3e7a9d1f5b2
Revises: c3e7a9d2f5b8
Create Date: 2026-10-20 20:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c3e7a9d1f5b2'
down_revision: str | None = 'c3e7a9d2f5b8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('orgs') as batch_op:
        batch_op.add_column(sa.Column('mfa_required_at', sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column('mfa_grace_days', sa.Integer(), server_default='0', nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table('orgs') as batch_op:
        batch_op.drop_column('mfa_grace_days')
        batch_op.drop_column('mfa_required_at')
