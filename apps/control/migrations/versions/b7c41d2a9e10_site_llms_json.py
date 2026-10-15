"""site llms_json (managed llms.txt)

Revision ID: b7c41d2a9e10
Revises: e0b2988dec95
Create Date: 2026-10-15 16:50:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b7c41d2a9e10'
down_revision: str | None = 'e0b2988dec95'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('sites', schema=None) as batch_op:
        batch_op.add_column(sa.Column('llms_json', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('sites', schema=None) as batch_op:
        batch_op.drop_column('llms_json')
