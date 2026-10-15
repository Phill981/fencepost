"""report_shares (public shareable bot report links)

Revision ID: c3d9e5f1a7b2
Revises: b7c41d2a9e10
Create Date: 2026-10-15 18:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c3d9e5f1a7b2'
down_revision: str | None = 'b7c41d2a9e10'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'report_shares',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('site_id', sa.String(length=40), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('prefix', sa.String(length=12), nullable=False),
        sa.Column('range', sa.String(length=8), nullable=False),
        sa.Column('show_name', sa.Boolean(), nullable=False),
        sa.Column('created_by', sa.String(length=320), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ['site_id'], ['sites.id'], name=op.f('fk_report_shares_site_id_sites')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_report_shares')),
    )
    with op.batch_alter_table('report_shares', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_report_shares_site_id'), ['site_id'], unique=False
        )
        batch_op.create_index(
            batch_op.f('ix_report_shares_token_hash'), ['token_hash'], unique=True
        )


def downgrade() -> None:
    with op.batch_alter_table('report_shares', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_report_shares_token_hash'))
        batch_op.drop_index(batch_op.f('ix_report_shares_site_id'))
    op.drop_table('report_shares')
