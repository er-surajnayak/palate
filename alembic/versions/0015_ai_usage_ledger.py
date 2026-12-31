"""Add account-pooled ai_usage_ledger table with deny-all PostgREST RLS.

NOTE: Revision 0014 is already claimed on main by ``0014_direct_upi_payments``
and on Slice D (PR #29) by ``0014_slice_d_lifecycle``. This migration uses
``0015_ai_usage_ledger`` chained onto ``0014_direct_upi_payments`` to avoid
colliding with 0014.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0015_ai_usage_ledger"
down_revision = "0014_direct_upi_payments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_usage_ledger",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_subscription_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("account_subscriptions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("feature", sa.String(length=48), nullable=False),
        sa.Column("action_type", sa.String(length=48), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("embedding_items", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stt_seconds", sa.Numeric(12, 3), nullable=False, server_default="0"),
        sa.Column("extraction_pages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("credits_charged", sa.Numeric(14, 4), nullable=False, server_default="0"),
        sa.Column("config_version", sa.String(length=64), nullable=False),
        sa.Column("charge_reason", sa.String(length=48), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=True),
        sa.Column("period_key", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("idempotency_key", name="uq_ai_usage_ledger_idempotency_key"),
        sa.CheckConstraint(
            "feature IN ('ask_palate', 'menu_studio', 'voice_stt', 'extraction', "
            "'embeddings', 'ai_insights', 'palate_agent')",
            name="ck_ai_usage_ledger_feature",
        ),
        sa.CheckConstraint(
            "action_type IS NULL OR action_type IN ('chat', 'voice_chat', 'insight', 'action_execute')",
            name="ck_ai_usage_ledger_action_type",
        ),
        sa.CheckConstraint(
            "charge_reason IN ('actual', 'zero_deterministic', 'zero_cache_hit', "
            "'zero_idempotent_replay', 'failed_no_charge')",
            name="ck_ai_usage_ledger_charge_reason",
        ),
        sa.CheckConstraint("input_tokens >= 0", name="ck_ai_usage_ledger_input_tokens_nonneg"),
        sa.CheckConstraint("output_tokens >= 0", name="ck_ai_usage_ledger_output_tokens_nonneg"),
        sa.CheckConstraint("embedding_items >= 0", name="ck_ai_usage_ledger_embedding_items_nonneg"),
        sa.CheckConstraint("stt_seconds >= 0", name="ck_ai_usage_ledger_stt_seconds_nonneg"),
        sa.CheckConstraint("extraction_pages >= 0", name="ck_ai_usage_ledger_extraction_pages_nonneg"),
        sa.CheckConstraint("credits_charged >= 0", name="ck_ai_usage_ledger_credits_nonneg"),
        sa.CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="ck_ai_usage_ledger_latency_nonneg"),
        sa.CheckConstraint("attempts IS NULL OR attempts >= 0", name="ck_ai_usage_ledger_attempts_nonneg"),
    )
    op.create_index(
        "ix_ai_usage_ledger_sub_period",
        "ai_usage_ledger",
        ["account_subscription_id", "period_key"],
    )
    op.create_index(
        "ix_ai_usage_ledger_rest_created",
        "ai_usage_ledger",
        ["restaurant_id", "created_at"],
    )

    # Deny-all PostgREST RLS (same pattern as A1 subscription tables: service writes, owner read own via backend).
    op.execute("ALTER TABLE ai_usage_ledger ENABLE ROW LEVEL SECURITY;")


def downgrade() -> None:
    op.drop_index("ix_ai_usage_ledger_rest_created", table_name="ai_usage_ledger")
    op.drop_index("ix_ai_usage_ledger_sub_period", table_name="ai_usage_ledger")
    op.drop_table("ai_usage_ledger")
