"""users.name + magic_link_redemptions (sign-up, single-use sign-in links)

Revision ID: b4e8c2a6d0f3
Revises: a9e4d7b3c1f5
Create Date: 2026-10-15 23:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b4e8c2a6d0f3'
down_revision: str | None = 'a9e4d7b3c1f5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('name', sa.String(length=200), nullable=True))
    op.create_table(
        'magic_link_redemptions',
        sa.Column('nonce', sa.String(length=64), nullable=False),
        sa.Column('email', sa.String(length=320), nullable=False),
        sa.Column('used_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('nonce', name=op.f('pk_magic_link_redemptions')),
    )
    with op.batch_alter_table('magic_link_redemptions', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_magic_link_redemptions_used_at'), ['used_at'], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table('magic_link_redemptions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_magic_link_redemptions_used_at'))
    op.drop_table('magic_link_redemptions')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('name')
