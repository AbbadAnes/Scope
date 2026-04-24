"""add lead generator mode

Revision ID: 20260321_0005
Revises: 20260312_0004
Create Date: 2026-03-21 00:00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "20260321_0005"
down_revision = "20260312_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. lead_runs
    op.create_table(
        "lead_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("submode", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("niche", sa.Text(), nullable=False),
        sa.Column("country", sa.Text(), nullable=True),
        sa.Column("target", sa.Integer(), nullable=False, server_default="300"),
        sa.Column("score_min", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("segment", sa.Text(), nullable=True),
        sa.Column("leads_found", sa.Integer(), server_default="0"),
        sa.Column("leads_qualified", sa.Integer(), server_default="0"),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )

    # 2. leads_b2b
    op.create_table(
        "leads_b2b",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("lead_runs.id", ondelete="CASCADE"), nullable=True),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("shop_name", sa.Text(), nullable=True),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("email_status", sa.String(10), nullable=True),
        sa.Column("products_count", sa.Integer(), nullable=True),
        sa.Column("has_ads", sa.Boolean(), server_default=sa.text("false")),
        sa.Column("tech_stack", sa.JSON(), nullable=True),
        sa.Column("pagespeed_score", sa.Integer(), nullable=True),
        sa.Column("social_profiles", sa.JSON(), nullable=True),
        sa.Column("payment_signals", sa.JSON(), nullable=True),
        sa.Column("niche", sa.Text(), nullable=True),
        sa.Column("sub_niche", sa.Text(), nullable=True),
        sa.Column("niche_confidence", sa.Float(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("delta_flag", sa.String(20), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("idx_leads_b2b_run_id", "leads_b2b", ["run_id"])
    op.create_index("idx_leads_b2b_domain", "leads_b2b", ["domain"])
    op.create_index("idx_leads_b2b_score", "leads_b2b", ["score"])

    # 3. leads_b2c
    op.create_table(
        "leads_b2c",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("lead_runs.id", ondelete="CASCADE"), nullable=True),
        sa.Column("social_handle", sa.Text(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=True),
        sa.Column("platform", sa.String(20), nullable=False),
        sa.Column("profile_url", sa.Text(), nullable=True),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("email_status", sa.String(10), nullable=True),
        sa.Column("rgpd_basis", sa.String(30), nullable=False),
        sa.Column("opt_in_source", sa.Text(), nullable=True),
        sa.Column("opt_in_date", sa.Date(), nullable=True),
        sa.Column("followers_count", sa.Integer(), nullable=True),
        sa.Column("engagement_rate", sa.Float(), nullable=True),
        sa.Column("platform_list", sa.JSON(), nullable=True),
        sa.Column("niche", sa.Text(), nullable=True),
        sa.Column("sub_niche", sa.Text(), nullable=True),
        sa.Column("niche_confidence", sa.Float(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("delta_flag", sa.String(20), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("idx_leads_b2c_run_id", "leads_b2c", ["run_id"])
    op.create_index("idx_leads_b2c_platform", "leads_b2c", ["platform"])
    op.create_index("idx_leads_b2c_score", "leads_b2c", ["score"])

    # 4. lead_delta
    op.create_table(
        "lead_delta",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("lead_runs.id", ondelete="CASCADE"), nullable=True),
        sa.Column("submode", sa.String(10), nullable=False),
        sa.Column("lead_id_b2b", sa.Integer(), sa.ForeignKey("leads_b2b.id", ondelete="SET NULL"), nullable=True),
        sa.Column("lead_id_b2c", sa.Integer(), sa.ForeignKey("leads_b2c.id", ondelete="SET NULL"), nullable=True),
        sa.Column("change_type", sa.String(30), nullable=False),
        sa.Column("previous_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column("recommended_action", sa.Text(), nullable=True),
        sa.Column("detected_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("idx_lead_delta_run_id", "lead_delta", ["run_id"])

    # 5. lead_groups
    op.create_table(
        "lead_groups",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("lead_runs.id", ondelete="CASCADE"), nullable=True),
        sa.Column("submode", sa.String(10), nullable=False),
        sa.Column("group_key", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("main_signal", sa.Text(), nullable=True),
        sa.Column("secondary_signals", sa.JSON(), nullable=True),
        sa.Column("lead_count", sa.Integer(), nullable=True),
        sa.Column("avg_score", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )

    # 6. lead_angles
    op.create_table(
        "lead_angles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("group_id", sa.Integer(), sa.ForeignKey("lead_groups.id", ondelete="CASCADE"), nullable=True),
        sa.Column("context", sa.Text(), nullable=True),
        sa.Column("visible_problem", sa.Text(), nullable=True),
        sa.Column("opening_angle", sa.Text(), nullable=True),
        sa.Column("email_subject", sa.Text(), nullable=True),
        sa.Column("best_timing", sa.Text(), nullable=True),
        sa.Column("raw_response", sa.JSON(), nullable=True),
        sa.Column("generated_at", sa.DateTime(), server_default=sa.func.now()),
    )

    # 7. lead_generator_settings
    op.create_table(
        "lead_generator_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("score_min", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("delay_min", sa.Float(), nullable=False, server_default="2.0"),
        sa.Column("delay_max", sa.Float(), nullable=False, server_default="5.0"),
        sa.Column("rgpd_mode", sa.String(15), nullable=False, server_default="strict"),
        sa.Column("sources_b2b", sa.JSON(), nullable=False),
        sa.Column("sources_b2c", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.execute(
        """
        INSERT INTO lead_generator_settings
            (score_min, delay_min, delay_max, rgpd_mode, sources_b2b, sources_b2c)
        VALUES
            (60, 2.0, 5.0, 'strict',
             '["bing","reddit","appstore","builtwith"]',
             '["reddit","pinterest","amazon"]')
        """
    )


def downgrade() -> None:
    op.drop_table("lead_angles")
    op.drop_table("lead_groups")
    op.drop_table("lead_delta")
    op.drop_table("leads_b2c")
    op.drop_table("leads_b2b")
    op.drop_table("lead_runs")
    op.drop_table("lead_generator_settings")
