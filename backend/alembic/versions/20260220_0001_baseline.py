"""baseline schema

Revision ID: 20260220_0001
Revises:
Create Date: 2026-02-20 23:35:00
"""
from __future__ import annotations

from alembic import op

from app.db import models  # noqa: F401
from app.db.base import Base

# revision identifiers, used by Alembic.
revision = "20260220_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS frontier_urls_new_priority_idx
        ON frontier_urls (priority DESC, discovered_at ASC)
        WHERE status = 'NEW'
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS seed_aliases_kind_value_norm_idx
        ON seed_aliases (kind, value_norm)
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
