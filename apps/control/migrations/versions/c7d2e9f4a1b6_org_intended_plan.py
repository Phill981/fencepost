"""orgs.intended_plan: the plan picked on the pricing page, carried through sign-up

Revision ID: c7d2e9f4a1b6
Revises: 7c2e4a9d1f03
Create Date: 2026-10-16 09:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c7d2e9f4a1b6'
down_revision: str | None = '7c2e4a9d1f03'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('orgs') as batch_op:
        batch_op.add_column(sa.Column('intended_plan', sa.String(length=20), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('orgs') as batch_op:
        batch_op.drop_column('intended_plan')
