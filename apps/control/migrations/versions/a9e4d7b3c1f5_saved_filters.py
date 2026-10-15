"""saved_filters (named Traffic filter sets per site)

Revision ID: a9e4d7b3c1f5
Revises: f1c6a3e8b2d4
Create Date: 2026-10-15 21:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a9e4d7b3c1f5'
down_revision: str | None = 'f1c6a3e8b2d4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'saved_filters',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('site_id', sa.String(length=40), nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column('query', sa.String(length=2000), nullable=False),
        sa.Column('created_by', sa.String(length=320), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ['site_id'], ['sites.id'], name=op.f('fk_saved_filters_site_id_sites')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_saved_filters')),
        sa.UniqueConstraint('site_id', 'name', name='uq_saved_filters_site_name'),
    )
    with op.batch_alter_table('saved_filters', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_saved_filters_site_id'), ['site_id'], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table('saved_filters', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_saved_filters_site_id'))
    op.drop_table('saved_filters')
