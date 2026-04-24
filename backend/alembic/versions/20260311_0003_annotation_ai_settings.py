"""add annotation ai settings

Revision ID: 20260311_0003
Revises: 20260225_0002
Create Date: 2026-03-11 11:30:00
"""
from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision = "20260311_0003"
down_revision = "20260225_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS annotation_settings (
            id INTEGER PRIMARY KEY,
            categories JSON NOT NULL,
            glm_base_url VARCHAR NULL,
            glm_model VARCHAR NOT NULL DEFAULT 'glm-4.7-flash',
            glm_timeout_seconds INTEGER NOT NULL DEFAULT 60,
            created_at TIMESTAMP NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS annotation_settings
        """
    )
