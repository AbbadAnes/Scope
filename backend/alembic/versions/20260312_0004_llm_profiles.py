"""add llm profiles to annotation settings

Revision ID: 20260312_0004
Revises: 20260311_0003
Create Date: 2026-03-12 15:10:00
"""
from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision = "20260312_0004"
down_revision = "20260311_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE annotation_settings
        ADD COLUMN IF NOT EXISTS llm_active_model_key VARCHAR NULL
        """
    )
    op.execute(
        """
        ALTER TABLE annotation_settings
        ADD COLUMN IF NOT EXISTS llm_profiles JSON NULL
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE annotation_settings
        DROP COLUMN IF EXISTS llm_profiles
        """
    )
    op.execute(
        """
        ALTER TABLE annotation_settings
        DROP COLUMN IF EXISTS llm_active_model_key
        """
    )
