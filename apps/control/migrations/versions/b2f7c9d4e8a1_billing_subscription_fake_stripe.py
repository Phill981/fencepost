"""org subscription mirror + fake_stripe_objects (offline Stripe)

Revision ID: b2f7c9d4e8a1
Revises: a9e4d7b3c1f5
Create Date: 2026-10-15 23:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b2f7c9d4e8a1'
down_revision: str | None = 'a9e4d7b3c1f5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('orgs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('subscription_status', sa.String(length=30), nullable=True))
        batch_op.add_column(
            sa.Column(
                'cancel_at_period_end', sa.Boolean(), nullable=False, server_default=sa.false()
            )
        )
        batch_op.add_column(sa.Column('current_period_end', sa.DateTime(), nullable=True))
    op.create_table(
        'fake_stripe_objects',
        sa.Column('id', sa.String(length=80), nullable=False),
        sa.Column('object', sa.String(length=40), nullable=False),
        sa.Column('customer', sa.String(length=80), nullable=True),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_fake_stripe_objects_object_customer',
        'fake_stripe_objects',
        ['object', 'customer'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_fake_stripe_objects_object_customer', table_name='fake_stripe_objects')
    op.drop_table('fake_stripe_objects')
    with op.batch_alter_table('orgs', schema=None) as batch_op:
        batch_op.drop_column('current_period_end')
        batch_op.drop_column('cancel_at_period_end')
        batch_op.drop_column('subscription_status')
