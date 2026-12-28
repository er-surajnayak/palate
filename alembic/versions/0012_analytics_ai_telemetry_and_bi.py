"""Add AI interaction telemetry, dish cost profiles, scheduled reports, and analytics indexes with RLS."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0012_analytics_ai_telemetry_and_bi"
down_revision = "0011_billing_receipts_and_splits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_interaction_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "menu_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("menus.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversation_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("intent_category", sa.String(length=64), nullable=True),
        sa.Column("scrubbed_query", sa.String(length=240), nullable=True),
        sa.Column(
            "recommended_item_ids",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("accepted_item_id", sa.String(length=128), nullable=True),
        sa.Column(
            "dietary_preferences",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "taste_preferences",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("unfulfilled_reason", sa.String(length=128), nullable=True),
        sa.Column("model_name", sa.String(length=128), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("embedding_calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_micros", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "event_type IN ('conversation_turn', 'recommendation_served', 'recommendation_click', "
            "'shortlist_add', 'order_conversion', 'unfulfilled_request')",
            name="ck_ai_events_type",
        ),
        sa.CheckConstraint("prompt_tokens >= 0", name="ck_ai_events_prompt_tokens_nonneg"),
        sa.CheckConstraint("completion_tokens >= 0", name="ck_ai_events_completion_tokens_nonneg"),
        sa.CheckConstraint("embedding_calls >= 0", name="ck_ai_events_embedding_calls_nonneg"),
        sa.CheckConstraint("estimated_cost_micros >= 0", name="ck_ai_events_cost_nonneg"),
        sa.CheckConstraint("latency_ms >= 0", name="ck_ai_events_latency_nonneg"),
    )
    op.create_index(
        "ix_ai_events_rest_created",
        "ai_interaction_events",
        ["restaurant_id", "created_at"],
    )
    op.create_index(
        "ix_ai_events_rest_type_created",
        "ai_interaction_events",
        ["restaurant_id", "event_type", "created_at"],
    )
    op.create_index("ix_ai_events_session", "ai_interaction_events", ["session_id"])

    op.create_table(
        "dish_cost_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item_id", sa.String(length=128), nullable=False),
        sa.Column("item_name", sa.String(length=255), nullable=False),
        sa.Column("ingredient_cost_minor", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="INR"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("restaurant_id", "item_id", name="uq_dish_cost_rest_item"),
        sa.CheckConstraint("ingredient_cost_minor >= 0", name="ck_dish_cost_nonneg"),
    )
    op.create_index("ix_dish_cost_rest", "dish_cost_profiles", ["restaurant_id"])

    op.create_table(
        "scheduled_report_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("report_category", sa.String(length=32), nullable=False),
        sa.Column("export_format", sa.String(length=16), nullable=False),
        sa.Column("cadence", sa.String(length=16), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column(
            "delivery_mode",
            sa.String(length=32),
            nullable=False,
            server_default="in_app_archive",
        ),
        sa.Column("recipient_label", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "report_category IN ('revenue', 'items', 'tables', 'bills')",
            name="ck_sched_report_category",
        ),
        sa.CheckConstraint(
            "export_format IN ('csv', 'xlsx', 'pdf')",
            name="ck_sched_report_format",
        ),
        sa.CheckConstraint(
            "cadence IN ('daily', 'weekly', 'monthly')",
            name="ck_sched_report_cadence",
        ),
        sa.CheckConstraint(
            "window_days >= 1 AND window_days <= 365",
            name="ck_sched_report_window_days",
        ),
    )
    op.create_index("ix_sched_report_rest", "scheduled_report_configs", ["restaurant_id"])

    op.create_table(
        "scheduled_report_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "config_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("scheduled_report_configs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("report_category", sa.String(length=32), nullable=False),
        sa.Column("export_format", sa.String(length=16), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "summary_payload",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'completed', 'failed')",
            name="ck_sched_run_status",
        ),
    )
    op.create_index(
        "ix_sched_runs_rest_config",
        "scheduled_report_runs",
        ["restaurant_id", "config_id", "created_at"],
    )

    op.create_index("ix_orders_rest_created", "orders", ["restaurant_id", "created_at"])
    op.create_index("ix_order_items_rest_created", "order_items", ["restaurant_id", "created_at"])
    op.create_index("ix_order_items_rest_item", "order_items", ["restaurant_id", "item_id"])

    op.execute("ALTER TABLE ai_interaction_events ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE dish_cost_profiles ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE scheduled_report_configs ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE scheduled_report_runs ENABLE ROW LEVEL SECURITY;")


def downgrade() -> None:
    op.drop_index("ix_order_items_rest_item", table_name="order_items")
    op.drop_index("ix_order_items_rest_created", table_name="order_items")
    op.drop_index("ix_orders_rest_created", table_name="orders")

    op.drop_index("ix_sched_runs_rest_config", table_name="scheduled_report_runs")
    op.drop_table("scheduled_report_runs")

    op.drop_index("ix_sched_report_rest", table_name="scheduled_report_configs")
    op.drop_table("scheduled_report_configs")

    op.drop_index("ix_dish_cost_rest", table_name="dish_cost_profiles")
    op.drop_table("dish_cost_profiles")

    op.drop_index("ix_ai_events_session", table_name="ai_interaction_events")
    op.drop_index("ix_ai_events_rest_type_created", table_name="ai_interaction_events")
    op.drop_index("ix_ai_events_rest_created", table_name="ai_interaction_events")
    op.drop_table("ai_interaction_events")
