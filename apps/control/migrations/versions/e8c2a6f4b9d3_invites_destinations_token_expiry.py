"""org_invites, alert_destinations, mgmt_tokens.expires_at; system alert rules on

Revision ID: e8c2a6f4b9d3
Revises: a9e4d7b3c1f5
Create Date: 2026-10-15 23:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'e8c2a6f4b9d3'
down_revision: str | None = 'a9e4d7b3c1f5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SYSTEM_KINDS = ('low_confidence', 'weekly_digest', 'anomaly', 'content_theft')


def upgrade() -> None:
    op.create_table(
        'org_invites',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('org_id', sa.String(length=40), nullable=False),
        sa.Column('email', sa.String(length=320), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('invited_by', sa.String(length=320), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('sent_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('accepted_at', sa.DateTime(), nullable=True),
        sa.Column('accepted_by', sa.String(length=40), nullable=True),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ['org_id'], ['orgs.id'], name=op.f('fk_org_invites_org_id_orgs')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_org_invites')),
    )
    with op.batch_alter_table('org_invites', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_org_invites_org_id'), ['org_id'], unique=False)
        batch_op.create_index(
            batch_op.f('ix_org_invites_token_hash'), ['token_hash'], unique=True
        )

    op.create_table(
        'alert_destinations',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('site_id', sa.String(length=40), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('target', sa.String(length=500), nullable=False),
        sa.Column('label', sa.String(length=80), nullable=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ['site_id'], ['sites.id'], name=op.f('fk_alert_destinations_site_id_sites')
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_alert_destinations')),
    )
    with op.batch_alter_table('alert_destinations', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_alert_destinations_site_id'), ['site_id'], unique=False
        )

    # Nullable: NULL = never expires (every existing token keeps working).
    with op.batch_alter_table('mgmt_tokens', schema=None) as batch_op:
        batch_op.add_column(sa.Column('expires_at', sa.DateTime(), nullable=True))

    # System alert rules used to be created disabled as mere parents of their
    # events while the scans always ran; ``enabled`` now pauses the scan, so the
    # existing ones must be on to keep sending.
    rules = sa.table('alert_rules', sa.column('kind', sa.String), sa.column('enabled', sa.Boolean))
    op.execute(rules.update().where(rules.c.kind.in_(SYSTEM_KINDS)).values(enabled=True))


def downgrade() -> None:
    rules = sa.table('alert_rules', sa.column('kind', sa.String), sa.column('enabled', sa.Boolean))
    op.execute(rules.update().where(rules.c.kind.in_(SYSTEM_KINDS)).values(enabled=False))

    with op.batch_alter_table('mgmt_tokens', schema=None) as batch_op:
        batch_op.drop_column('expires_at')

    with op.batch_alter_table('alert_destinations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_alert_destinations_site_id'))
    op.drop_table('alert_destinations')

    with op.batch_alter_table('org_invites', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_org_invites_token_hash'))
        batch_op.drop_index(batch_op.f('ix_org_invites_org_id'))
    op.drop_table('org_invites')
