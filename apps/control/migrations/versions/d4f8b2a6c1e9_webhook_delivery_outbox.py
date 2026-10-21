"""Durable delivery queue for alert webhooks (the outbox)

Revision ID: d4f8b2a6c1e9
Revises: c3e7a9d1f5b2
Create Date: 2026-10-21 09:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd4f8b2a6c1e9'
down_revision: str | None = 'c3e7a9d1f5b2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'webhook_outbox',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('destination_id', sa.String(length=40), nullable=False),
        sa.Column('event_id', sa.String(length=40), nullable=False),
        sa.Column('event_type', sa.String(length=30), nullable=False),
        sa.Column('alert_kind', sa.String(length=20), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('next_attempt_at', sa.DateTime(), nullable=False),
        sa.Column('lease_until', sa.DateTime(), nullable=True),
        sa.Column('lease_token', sa.String(length=40), nullable=True),
        sa.Column('last_error', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ['destination_id'], ['alert_destinations.id'],
            name=op.f('fk_webhook_outbox_destination_id_alert_destinations'),
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_webhook_outbox')),
        sa.UniqueConstraint('destination_id', 'event_id', name='uq_webhook_outbox_event'),
    )
    with op.batch_alter_table('webhook_outbox') as batch_op:
        batch_op.create_index(
            batch_op.f('ix_webhook_outbox_destination_id'), ['destination_id'], unique=False
        )
        batch_op.create_index(
            'ix_webhook_outbox_status_finished', ['status', 'finished_at'], unique=False
        )
        batch_op.create_index(
            'ix_webhook_outbox_status_next', ['status', 'next_attempt_at'], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table('webhook_outbox') as batch_op:
        batch_op.drop_index('ix_webhook_outbox_status_next')
        batch_op.drop_index('ix_webhook_outbox_status_finished')
        batch_op.drop_index(batch_op.f('ix_webhook_outbox_destination_id'))
    op.drop_table('webhook_outbox')
