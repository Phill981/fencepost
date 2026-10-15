"""orgs.share_benchmarks (opt-in benchmarks + policy recommendations)

Revision ID: d5a8f2c4e6b1
Revises: c3d9e5f1a7b2
Create Date: 2026-10-15 20:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd5a8f2c4e6b1'
down_revision: str | None = 'c3d9e5f1a7b2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Default OFF: existing orgs neither contribute to nor see benchmarks.
    with op.batch_alter_table('orgs', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'share_benchmarks', sa.Boolean(), nullable=False, server_default=sa.false()
            )
        )


def downgrade() -> None:
    with op.batch_alter_table('orgs', schema=None) as batch_op:
        batch_op.drop_column('share_benchmarks')
