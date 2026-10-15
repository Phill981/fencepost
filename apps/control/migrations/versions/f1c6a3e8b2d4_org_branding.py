"""org_branding (white-label client reports)

Revision ID: f1c6a3e8b2d4
Revises: d5a8f2c4e6b1
Create Date: 2026-10-15 22:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'f1c6a3e8b2d4'
down_revision: str | None = 'd5a8f2c4e6b1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'org_branding',
        sa.Column('org_id', sa.String(length=40), nullable=False),
        sa.Column('display_name', sa.String(length=80), nullable=True),
        sa.Column('logo_url', sa.String(length=500), nullable=True),
        sa.Column('accent_color', sa.String(length=7), nullable=True),
        sa.Column('footer_text', sa.String(length=140), nullable=True),
        # Default OFF: the "Powered by Fencepost" badge shows unless a scale org hides it.
        sa.Column('hide_badge', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('updated_by', sa.String(length=320), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['org_id'], ['orgs.id'], ),
        sa.PrimaryKeyConstraint('org_id'),
    )


def downgrade() -> None:
    op.drop_table('org_branding')
