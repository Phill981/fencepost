"""Generic webhook destinations: signing secrets and the delivery log

Revision ID: c3e7a9d2f5b8
Revises: a8c4e2f9d6b1
Create Date: 2026-10-20 20:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c3e7a9d2f5b8'
down_revision: str | None = 'a8c4e2f9d6b1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('alert_destinations') as batch_op:
        batch_op.add_column(sa.Column('secret_enc', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('previous_secret_enc', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('previous_secret_until', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('secret_rotated_at', sa.DateTime(), nullable=True))
    op.create_table(
        'webhook_deliveries',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('destination_id', sa.String(length=40), nullable=False),
        sa.Column('event_id', sa.String(length=40), nullable=False),
        sa.Column('event_type', sa.String(length=30), nullable=False),
        sa.Column('alert_kind', sa.String(length=20), nullable=False),
        sa.Column('attempt', sa.Integer(), nullable=False),
        sa.Column('ok', sa.Boolean(), nullable=False),
        sa.Column('status_code', sa.Integer(), nullable=True),
        sa.Column('error', sa.String(length=300), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['destination_id'], ['alert_destinations.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('webhook_deliveries') as batch_op:
        batch_op.create_index(
            batch_op.f('ix_webhook_deliveries_destination_id'), ['destination_id'], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table('webhook_deliveries') as batch_op:
        batch_op.drop_index(batch_op.f('ix_webhook_deliveries_destination_id'))
    op.drop_table('webhook_deliveries')
    with op.batch_alter_table('alert_destinations') as batch_op:
        batch_op.drop_column('secret_rotated_at')
        batch_op.drop_column('previous_secret_until')
        batch_op.drop_column('previous_secret_enc')
        batch_op.drop_column('secret_enc')
