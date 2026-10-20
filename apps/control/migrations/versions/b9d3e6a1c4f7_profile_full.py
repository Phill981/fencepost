"""Account area: timezone, session IP prefix, notification preferences, email changes

Revision ID: b9d3e6a1c4f7
Revises: f4b9c2d7e1a3
Create Date: 2026-10-20 18:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b9d3e6a1c4f7'
down_revision: str | None = 'f4b9c2d7e1a3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('timezone', sa.String(length=64), nullable=True))
    with op.batch_alter_table('user_sessions') as batch_op:
        batch_op.add_column(sa.Column('ip_prefix', sa.String(length=64), nullable=True))

    op.create_table(
        'notification_preferences',
        sa.Column('user_id', sa.String(length=40), nullable=False),
        sa.Column('kind', sa.String(length=30), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('user_id', 'kind'),
    )
    op.create_table(
        'pending_email_changes',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('user_id', sa.String(length=40), nullable=False),
        sa.Column('new_email', sa.String(length=320), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('used_at', sa.DateTime(), nullable=True),
        sa.Column('cancelled_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_pending_email_changes_user_id', 'pending_email_changes', ['user_id'], unique=False
    )
    op.create_index(
        'ix_pending_email_changes_token_hash', 'pending_email_changes', ['token_hash'], unique=True
    )


def downgrade() -> None:
    op.drop_index('ix_pending_email_changes_token_hash', table_name='pending_email_changes')
    op.drop_index('ix_pending_email_changes_user_id', table_name='pending_email_changes')
    op.drop_table('pending_email_changes')
    op.drop_table('notification_preferences')
    with op.batch_alter_table('user_sessions') as batch_op:
        batch_op.drop_column('ip_prefix')
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('timezone')
