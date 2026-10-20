"""plan rename: scale -> agency (GTM pricing model, services/plans.py)

Revision ID: a9c4e7f2b1d0
Revises: d8f1a2b3c4e5
Create Date: 2026-10-20 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a9c4e7f2b1d0'
down_revision: str | None = 'd8f1a2b3c4e5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rename(old: str, new: str) -> None:
    for column in ('plan', 'intended_plan'):
        op.execute(
            sa.text(f"UPDATE orgs SET {column} = :new WHERE {column} = :old").bindparams(
                new=new, old=old
            )
        )


def upgrade() -> None:
    # services/plans.py also maps the legacy id on read (normalize_plan), so a
    # row written by an older control plane between deploys still resolves.
    _rename('scale', 'agency')


def downgrade() -> None:
    _rename('agency', 'scale')
