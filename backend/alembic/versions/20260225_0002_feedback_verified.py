"""add verified flag on feedback annotations

Revision ID: 20260225_0002
Revises: 20260220_0001
Create Date: 2026-02-25 14:35:00
"""
from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision = "20260225_0002"
down_revision = "20260220_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE feedback
        ADD COLUMN IF NOT EXISTS verified BOOLEAN NOT NULL DEFAULT FALSE
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE feedback
        DROP COLUMN IF EXISTS verified
        """
    )
