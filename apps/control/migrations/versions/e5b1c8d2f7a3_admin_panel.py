"""admin panel: legal documents, consents, broadcasts, admin audit, suspension

legal_consents follows the shape agreed with the registration work (auth-pro);
whichever branch merges second drops its own create_table for it.

Revision ID: e5b1c8d2f7a3
Revises: a9c4e7f2b1d0
Create Date: 2026-10-20 17:13:58.373810

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'e5b1c8d2f7a3'
down_revision: str | None = 'a9c4e7f2b1d0'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('admin_audit',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('actor_id', sa.String(length=40), nullable=False),
    sa.Column('actor_email', sa.String(length=320), nullable=False),
    sa.Column('action', sa.String(length=100), nullable=False),
    sa.Column('target_type', sa.String(length=40), nullable=False),
    sa.Column('target_id', sa.String(length=80), nullable=False),
    sa.Column('before_json', sa.JSON(), nullable=True),
    sa.Column('after_json', sa.JSON(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_admin_audit'))
    )
    with op.batch_alter_table('admin_audit', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_admin_audit_at'), ['at'], unique=False)
        batch_op.create_index('ix_admin_audit_target', ['target_type', 'target_id'], unique=False)

    op.create_table('company_profile',
    sa.Column('id', sa.String(length=20), nullable=False),
    sa.Column('data', sa.JSON(), nullable=False),
    sa.Column('updated_by', sa.String(length=320), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_company_profile'))
    )
    op.create_table('legal_broadcasts',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('document', sa.String(length=20), nullable=False),
    sa.Column('version', sa.String(length=40), nullable=False),
    sa.Column('audience', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('created_by', sa.String(length=320), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('started_at', sa.DateTime(), nullable=True),
    sa.Column('finished_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_legal_broadcasts'))
    )
    op.create_table('legal_documents',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('document', sa.String(length=20), nullable=False),
    sa.Column('locale', sa.String(length=5), nullable=False),
    sa.Column('version', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('body', sa.JSON(), nullable=False),
    sa.Column('summary_of_changes', sa.Text(), nullable=True),
    sa.Column('material_change', sa.Boolean(), server_default=sa.text('0'), nullable=False),
    sa.Column('effective_at', sa.DateTime(), nullable=True),
    sa.Column('published_at', sa.DateTime(), nullable=True),
    sa.Column('published_by', sa.String(length=40), nullable=True),
    sa.Column('updated_by', sa.String(length=320), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_legal_documents')),
    sa.UniqueConstraint('document', 'locale', 'version', name='uq_legal_documents_version')
    )
    with op.batch_alter_table('legal_documents', schema=None) as batch_op:
        batch_op.create_index('ix_legal_documents_document_status', ['document', 'status'], unique=False)

    op.create_table('legal_broadcast_recipients',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('broadcast_id', sa.String(length=40), nullable=False),
    sa.Column('user_id', sa.String(length=40), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('locale', sa.String(length=5), nullable=False),
    sa.Column('document', sa.String(length=20), nullable=False),
    sa.Column('version', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('claimed_at', sa.DateTime(), nullable=True),
    sa.Column('sent_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['broadcast_id'], ['legal_broadcasts.id'], name=op.f('fk_legal_broadcast_recipients_broadcast_id_legal_broadcasts')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_legal_broadcast_recipients_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_legal_broadcast_recipients')),
    sa.UniqueConstraint('user_id', 'document', 'version', name='uq_legal_broadcast_recipients_user_version')
    )
    with op.batch_alter_table('legal_broadcast_recipients', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_legal_broadcast_recipients_broadcast_id'), ['broadcast_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_legal_broadcast_recipients_user_id'), ['user_id'], unique=False)

    op.create_table('legal_consents',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('user_id', sa.String(length=40), nullable=False),
    sa.Column('document', sa.String(length=20), nullable=False),
    sa.Column('version', sa.String(length=40), nullable=False),
    sa.Column('accepted_at', sa.DateTime(), nullable=False),
    sa.Column('ip_prefix', sa.String(length=64), nullable=True),
    sa.Column('user_agent_hash', sa.String(length=64), nullable=True),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_legal_consents_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_legal_consents'))
    )
    with op.batch_alter_table('legal_consents', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_legal_consents_user_id'), ['user_id'], unique=False)

    with op.batch_alter_table('orgs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('suspended_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('plan_override_at', sa.DateTime(), nullable=True))

    with op.batch_alter_table('user_sessions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('mfa_verified_at', sa.DateTime(), nullable=True))

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('suspended_at', sa.DateTime(), nullable=True))



def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('suspended_at')

    with op.batch_alter_table('user_sessions', schema=None) as batch_op:
        batch_op.drop_column('mfa_verified_at')

    with op.batch_alter_table('orgs', schema=None) as batch_op:
        batch_op.drop_column('plan_override_at')
        batch_op.drop_column('suspended_at')

    with op.batch_alter_table('legal_consents', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_legal_consents_user_id'))

    op.drop_table('legal_consents')
    with op.batch_alter_table('legal_broadcast_recipients', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_legal_broadcast_recipients_user_id'))
        batch_op.drop_index(batch_op.f('ix_legal_broadcast_recipients_broadcast_id'))

    op.drop_table('legal_broadcast_recipients')
    with op.batch_alter_table('legal_documents', schema=None) as batch_op:
        batch_op.drop_index('ix_legal_documents_document_status')

    op.drop_table('legal_documents')
    op.drop_table('legal_broadcasts')
    op.drop_table('company_profile')
    with op.batch_alter_table('admin_audit', schema=None) as batch_op:
        batch_op.drop_index('ix_admin_audit_target')
        batch_op.drop_index(batch_op.f('ix_admin_audit_at'))

    op.drop_table('admin_audit')
