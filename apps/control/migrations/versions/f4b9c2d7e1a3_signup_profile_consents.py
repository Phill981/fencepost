"""Two-step sign-up: user profile, company details, admin flag, email suppressions

Revision ID: f4b9c2d7e1a3
Revises: e5b1c8d2f7a3
Create Date: 2026-10-20 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'f4b9c2d7e1a3'
down_revision: str | None = 'e5b1c8d2f7a3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('first_name', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('last_name', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('job_role', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('heard_about', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('email_verified_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('marketing_opt_in', sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column('marketing_opt_in_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('is_admin', sa.Boolean(), server_default=sa.false(), nullable=False))
    # Every existing account signed in through a link or GitHub: proven already.
    op.execute('UPDATE users SET email_verified_at = created_at WHERE email_verified_at IS NULL')

    with op.batch_alter_table('orgs') as batch_op:
        batch_op.add_column(sa.Column('country', sa.String(length=2), nullable=True))
        batch_op.add_column(sa.Column('vat_id', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('website', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('company_size', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('primary_goals', sa.JSON(), nullable=True))

    # legal_consents comes from the admin-panel revision (e5b1c8d2f7a3).
    op.create_table(
        'email_suppressions',
        sa.Column('email', sa.String(length=320), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('email'),
    )


def downgrade() -> None:
    op.drop_table('email_suppressions')
    with op.batch_alter_table('orgs') as batch_op:
        for column in ('primary_goals', 'company_size', 'website', 'vat_id', 'country'):
            batch_op.drop_column(column)
    with op.batch_alter_table('users') as batch_op:
        for column in (
            'is_admin', 'marketing_opt_in_at', 'marketing_opt_in', 'email_verified_at',
            'heard_about', 'job_role', 'last_name', 'first_name',
        ):
            batch_op.drop_column(column)
