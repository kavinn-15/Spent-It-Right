"""Initial schema with RLS and approved-plan immutability.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

TABLES = [
    "campaigns",
    "messages",
    "creators",
    "model_runs",
    "predictions",
    "plans",
    "plan_items",
    "agent_findings",
    "approvals",
]


def upgrade() -> None:
    op.create_table(
        "campaigns",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("request_text", sa.Text(), nullable=False),
        sa.Column("brief_json", postgresql.JSONB(), nullable=False),
        sa.Column("sim_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "creators",
        sa.Column("code", sa.Text(), primary_key=True),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("subs_as_of", sa.BigInteger(), nullable=False),
        sa.Column("reliability", sa.Numeric(6, 4), nullable=False),
        sa.Column("sim_price", sa.BigInteger(), nullable=False),
    )

    op.create_table(
        "model_runs",
        sa.Column("version", sa.Text(), primary_key=True),
        sa.Column("data_hash", sa.Text(), nullable=False),
        sa.Column("metrics_json", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "predictions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("creator_code", sa.Text(), sa.ForeignKey("creators.code", ondelete="CASCADE"), nullable=False),
        sa.Column("model_version", sa.Text(), sa.ForeignKey("model_runs.version", ondelete="CASCADE"), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("p10", sa.BigInteger(), nullable=False),
        sa.Column("p50", sa.BigInteger(), nullable=False),
        sa.Column("p90", sa.BigInteger(), nullable=False),
        sa.Column("likes", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("p10 <= p50 AND p50 <= p90", name="ck_predictions_quantile_order"),
    )

    op.create_table(
        "plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("scenario", sa.Text(), nullable=False),
        sa.Column("budget", sa.BigInteger(), nullable=False),
        sa.Column("reserve", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("totals_json", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint("campaign_id", "version", name="uq_plans_campaign_version"),
    )

    op.create_table(
        "plan_items",
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("plans.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("creator_code", sa.Text(), sa.ForeignKey("creators.code", ondelete="CASCADE"), primary_key=True),
        sa.Column("prediction_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("predictions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("posts", sa.Integer(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("bucket", sa.Text(), nullable=False),
        sa.Column("check_done", sa.Boolean(), nullable=False),
        sa.CheckConstraint("posts IN (1, 2)", name="ck_plan_items_posts_1_or_2"),
    )

    op.create_table(
        "agent_findings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent", sa.Text(), nullable=False),
        sa.Column("creator_code", sa.Text(), sa.ForeignKey("creators.code", ondelete="SET NULL"), nullable=True),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("severity", sa.Text(), nullable=False),
        sa.Column("evidence_json", postgresql.JSONB(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
    )

    op.create_table(
        "approvals",
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("plans.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    for tbl in TABLES:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_approved_plan_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF OLD.status = 'approved' THEN
                RAISE EXCEPTION 'Approved plan % cannot be modified', OLD.id;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_prevent_approved_plan_mutation
        BEFORE UPDATE OR DELETE ON plans
        FOR EACH ROW
        EXECUTE FUNCTION prevent_approved_plan_mutation();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_approved_plan_item_mutation()
        RETURNS TRIGGER AS $$
        DECLARE
            plan_status TEXT;
        BEGIN
            SELECT status INTO plan_status FROM plans WHERE id = COALESCE(NEW.plan_id, OLD.plan_id);
            IF plan_status = 'approved' THEN
                RAISE EXCEPTION 'Items of approved plan % cannot be modified', COALESCE(NEW.plan_id, OLD.plan_id);
            END IF;
            RETURN COALESCE(NEW, OLD);
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_prevent_approved_plan_item_mutation
        BEFORE INSERT OR UPDATE OR DELETE ON plan_items
        FOR EACH ROW
        EXECUTE FUNCTION prevent_approved_plan_item_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_prevent_approved_plan_item_mutation ON plan_items;")
    op.execute("DROP FUNCTION IF EXISTS prevent_approved_plan_item_mutation();")
    op.execute("DROP TRIGGER IF EXISTS trg_prevent_approved_plan_mutation ON plans;")
    op.execute("DROP FUNCTION IF EXISTS prevent_approved_plan_mutation();")
    for tbl in reversed(TABLES):
        op.drop_table(tbl)
