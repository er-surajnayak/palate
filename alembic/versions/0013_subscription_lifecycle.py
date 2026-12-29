"""Add Slice D subscription lifecycle tables and reversible table plan-hold.

Revision ID: 0013_subscription
Revises: 0012_analytics_ai_bi
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0013_subscription"
down_revision = "0012_analytics_ai_bi"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB()
NOW = sa.text("now()")


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    ]


def upgrade() -> None:
    op.add_column("restaurant_tables", sa.Column("plan_hold_at", sa.DateTime(timezone=True)))
    op.add_column("restaurant_tables", sa.Column("plan_hold_reason", sa.String(length=120)))

    op.create_table(
        "subscription_entitlement_configs",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("plan_code", sa.String(32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True)),
        sa.Column("effective_until", sa.DateTime(timezone=True)),
        sa.Column("included_tables", sa.Integer()),
        sa.Column("included_outlets", sa.Integer()),
        sa.Column("features", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("commission_bps", sa.Integer()),
        sa.Column("price_minor", sa.Integer()),
        sa.Column("currency", sa.String(8)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_timestamps(),
        sa.UniqueConstraint("plan_code", "version", name="uq_sub_config_plan_version"),
        sa.CheckConstraint(
            "plan_code IN ('starter', 'professional', 'enterprise')",
            name="ck_sub_config_plan_code",
        ),
        sa.CheckConstraint("version > 0", name="ck_sub_config_version_positive"),
        sa.CheckConstraint(
            "included_tables IS NULL OR included_tables >= 0",
            name="ck_sub_config_tables_nonneg",
        ),
        sa.CheckConstraint(
            "included_outlets IS NULL OR included_outlets >= 0",
            name="ck_sub_config_outlets_nonneg",
        ),
        sa.CheckConstraint(
            "commission_bps IS NULL OR (commission_bps >= 0 AND commission_bps <= 10000)",
            name="ck_sub_config_commission_bps",
        ),
        sa.CheckConstraint(
            "price_minor IS NULL OR price_minor >= 0", name="ck_sub_config_price_nonneg"
        ),
    )
    op.create_index(
        "ix_sub_config_plan_active",
        "subscription_entitlement_configs",
        ["plan_code", "is_active", "effective_from"],
    )

    op.create_table(
        "restaurant_subscriptions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "restaurant_id", UUID, sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("plan_code", sa.String(32), nullable=False),
        sa.Column("state", sa.String(32), nullable=False, server_default="trial"),
        sa.Column(
            "entitlement_config_id",
            UUID,
            sa.ForeignKey("subscription_entitlement_configs.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "entitlement_snapshot", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("trial_started_at", sa.DateTime(timezone=True)),
        sa.Column("trial_ends_at", sa.DateTime(timezone=True)),
        sa.Column("current_period_started_at", sa.DateTime(timezone=True)),
        sa.Column("current_period_ends_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancellation_reason", sa.Text()),
        *_timestamps(),
        sa.UniqueConstraint("restaurant_id", "id", name="uq_rest_sub_rest_id"),
        sa.CheckConstraint(
            "plan_code IN ('starter', 'professional', 'enterprise')",
            name="ck_rest_sub_plan_code",
        ),
        sa.CheckConstraint(
            "state IN ('trial', 'active', 'past_due', 'cancelled')", name="ck_rest_sub_state"
        ),
    )
    op.create_index(
        "ix_rest_sub_rest_state", "restaurant_subscriptions", ["restaurant_id", "state"]
    )
    op.create_index(
        "uq_rest_sub_current_per_restaurant",
        "restaurant_subscriptions",
        ["restaurant_id"],
        unique=True,
        postgresql_where=sa.text("state IN ('trial', 'active', 'past_due')"),
    )

    op.create_table(
        "subscription_plan_changes",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "restaurant_id", UUID, sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("subscription_id", UUID, nullable=False),
        sa.Column("from_plan", sa.String(32), nullable=False),
        sa.Column("to_plan", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="scheduled"),
        sa.Column("effective_at", sa.DateTime(timezone=True)),
        sa.Column("excess_snapshot", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("resolution", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column(
            "actor_user_id", UUID, sa.ForeignKey("user_profiles.id", ondelete="SET NULL")
        ),
        sa.Column("actor_email", sa.String(255)),
        sa.Column("client_request_id", sa.String(128)),
        sa.Column("applied_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "subscription_id"],
            ["restaurant_subscriptions.restaurant_id", "restaurant_subscriptions.id"],
            name="fk_sub_plan_change_rest_sub",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "restaurant_id", "client_request_id", name="uq_sub_plan_change_client_request"
        ),
        sa.CheckConstraint(
            "from_plan IN ('starter', 'professional', 'enterprise')",
            name="ck_sub_plan_change_from",
        ),
        sa.CheckConstraint(
            "to_plan IN ('starter', 'professional', 'enterprise')",
            name="ck_sub_plan_change_to",
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'blocked_excess', 'applied', 'cancelled')",
            name="ck_sub_plan_change_status",
        ),
    )
    op.create_index(
        "ix_sub_plan_change_rest_status",
        "subscription_plan_changes",
        ["restaurant_id", "status", "created_at"],
    )

    op.create_table(
        "subscription_add_on_catalog",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("extra_tables", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extra_outlets", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("features", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("price_minor", sa.Integer()),
        sa.Column("currency", sa.String(8)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_timestamps(),
        sa.UniqueConstraint("code", name="uq_sub_addon_catalog_code"),
        sa.CheckConstraint("extra_tables >= 0", name="ck_sub_addon_tables_nonneg"),
        sa.CheckConstraint("extra_outlets >= 0", name="ck_sub_addon_outlets_nonneg"),
        sa.CheckConstraint(
            "price_minor IS NULL OR price_minor >= 0", name="ck_sub_addon_price_nonneg"
        ),
    )

    op.create_table(
        "restaurant_subscription_add_ons",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "restaurant_id", UUID, sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("subscription_id", UUID, nullable=False),
        sa.Column(
            "catalog_id",
            UUID,
            sa.ForeignKey("subscription_add_on_catalog.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(32), nullable=False, server_default="requested"),
        sa.Column("note", sa.Text()),
        sa.Column(
            "requested_by_user_id", UUID, sa.ForeignKey("user_profiles.id", ondelete="SET NULL")
        ),
        sa.Column("requested_by_email", sa.String(255)),
        sa.Column(
            "activated_by_user_id", UUID, sa.ForeignKey("user_profiles.id", ondelete="SET NULL")
        ),
        sa.Column("activated_by_email", sa.String(255)),
        sa.Column("activation_reason", sa.Text()),
        sa.Column("client_request_id", sa.String(128)),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("activated_at", sa.DateTime(timezone=True)),
        sa.Column("starts_at", sa.DateTime(timezone=True)),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "subscription_id"],
            ["restaurant_subscriptions.restaurant_id", "restaurant_subscriptions.id"],
            name="fk_rest_sub_addon_rest_sub",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "restaurant_id", "client_request_id", name="uq_rest_sub_addon_client_request"
        ),
        sa.CheckConstraint("quantity > 0", name="ck_rest_sub_addon_quantity_positive"),
        sa.CheckConstraint(
            "status IN ('requested', 'active', 'rejected', 'cancelled', 'expired')",
            name="ck_rest_sub_addon_status",
        ),
    )
    op.create_index(
        "ix_rest_sub_addon_rest_status",
        "restaurant_subscription_add_ons",
        ["restaurant_id", "status", "created_at"],
    )

    op.create_table(
        "subscription_invoices",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "restaurant_id", UUID, sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("subscription_id", UUID, nullable=False),
        sa.Column("invoice_number", sa.String(40), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("currency", sa.String(8), nullable=False, server_default="INR"),
        sa.Column("subtotal_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tax_total_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("paid_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("period_started_at", sa.DateTime(timezone=True)),
        sa.Column("period_ends_at", sa.DateTime(timezone=True)),
        sa.Column("issued_at", sa.DateTime(timezone=True)),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("voided_at", sa.DateTime(timezone=True)),
        sa.Column("void_reason", sa.Text()),
        sa.Column("notes", sa.Text()),
        sa.Column("snapshot", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("client_request_id", sa.String(128)),
        sa.Column(
            "created_by_user_id", UUID, sa.ForeignKey("user_profiles.id", ondelete="SET NULL")
        ),
        sa.Column("created_by_email", sa.String(255)),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "subscription_id"],
            ["restaurant_subscriptions.restaurant_id", "restaurant_subscriptions.id"],
            name="fk_sub_invoice_rest_sub",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("restaurant_id", "id", name="uq_sub_invoice_rest_id"),
        sa.UniqueConstraint("restaurant_id", "invoice_number", name="uq_sub_invoice_rest_number"),
        sa.UniqueConstraint(
            "restaurant_id", "client_request_id", name="uq_sub_invoice_client_request"
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'issued', 'partially_paid', 'paid', 'void', 'overdue')",
            name="ck_sub_invoice_status",
        ),
        sa.CheckConstraint("subtotal_minor >= 0", name="ck_sub_invoice_subtotal_nonneg"),
        sa.CheckConstraint("tax_total_minor >= 0", name="ck_sub_invoice_tax_nonneg"),
        sa.CheckConstraint("total_minor >= 0", name="ck_sub_invoice_total_nonneg"),
        sa.CheckConstraint("paid_minor >= 0", name="ck_sub_invoice_paid_nonneg"),
        sa.CheckConstraint("paid_minor <= total_minor", name="ck_sub_invoice_paid_lte_total"),
    )
    op.create_index(
        "ix_sub_invoice_rest_status",
        "subscription_invoices",
        ["restaurant_id", "status", "created_at"],
    )

    op.create_table(
        "subscription_invoice_line_items",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "restaurant_id", UUID, sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("invoice_id", UUID, nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("unit_amount_minor", sa.Integer(), nullable=False),
        sa.Column("tax_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tax_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "invoice_id"],
            ["subscription_invoices.restaurant_id", "subscription_invoices.id"],
            name="fk_sub_invoice_item_rest_invoice",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_sub_invoice_item_quantity_positive"),
        sa.CheckConstraint("unit_amount_minor >= 0", name="ck_sub_invoice_item_unit_nonneg"),
        sa.CheckConstraint(
            "tax_bps >= 0 AND tax_bps <= 10000", name="ck_sub_invoice_item_tax_bps"
        ),
        sa.CheckConstraint("tax_minor >= 0", name="ck_sub_invoice_item_tax_nonneg"),
        sa.CheckConstraint("total_minor >= 0", name="ck_sub_invoice_item_total_nonneg"),
    )
    op.create_index(
        "ix_sub_invoice_item_rest_invoice",
        "subscription_invoice_line_items",
        ["restaurant_id", "invoice_id"],
    )

    op.create_table(
        "subscription_invoice_payments",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "restaurant_id", UUID, sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("invoice_id", UUID, nullable=False),
        sa.Column("method", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="recorded"),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("reference_code", sa.String(128)),
        sa.Column("notes", sa.Text()),
        sa.Column("client_request_id", sa.String(128)),
        sa.Column(
            "recorded_by_user_id", UUID, sa.ForeignKey("user_profiles.id", ondelete="SET NULL")
        ),
        sa.Column("recorded_by_email", sa.String(255)),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("voided_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "invoice_id"],
            ["subscription_invoices.restaurant_id", "subscription_invoices.id"],
            name="fk_sub_invoice_payment_rest_invoice",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "restaurant_id", "client_request_id", name="uq_sub_invoice_payment_client_request"
        ),
        sa.CheckConstraint(
            "amount_minor > 0", name="ck_sub_invoice_payment_amount_positive"
        ),
        sa.CheckConstraint(
            "method IN ('cash', 'upi_offline', 'card_pos', 'other')",
            name="ck_sub_invoice_payment_method",
        ),
        sa.CheckConstraint(
            "status IN ('recorded', 'voided')", name="ck_sub_invoice_payment_status"
        ),
    )
    op.create_index(
        "ix_sub_invoice_payment_rest_invoice",
        "subscription_invoice_payments",
        ["restaurant_id", "invoice_id", "recorded_at"],
    )

    for table in (
        "subscription_entitlement_configs",
        "restaurant_subscriptions",
        "subscription_plan_changes",
        "subscription_add_on_catalog",
        "restaurant_subscription_add_ons",
        "subscription_invoices",
        "subscription_invoice_line_items",
        "subscription_invoice_payments",
    ):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")


def downgrade() -> None:
    op.drop_index(
        "ix_sub_invoice_payment_rest_invoice", table_name="subscription_invoice_payments"
    )
    op.drop_table("subscription_invoice_payments")
    op.drop_index("ix_sub_invoice_item_rest_invoice", table_name="subscription_invoice_line_items")
    op.drop_table("subscription_invoice_line_items")
    op.drop_index("ix_sub_invoice_rest_status", table_name="subscription_invoices")
    op.drop_table("subscription_invoices")
    op.drop_index("ix_rest_sub_addon_rest_status", table_name="restaurant_subscription_add_ons")
    op.drop_table("restaurant_subscription_add_ons")
    op.drop_table("subscription_add_on_catalog")
    op.drop_index("ix_sub_plan_change_rest_status", table_name="subscription_plan_changes")
    op.drop_table("subscription_plan_changes")
    op.drop_index(
        "uq_rest_sub_current_per_restaurant", table_name="restaurant_subscriptions"
    )
    op.drop_index("ix_rest_sub_rest_state", table_name="restaurant_subscriptions")
    op.drop_table("restaurant_subscriptions")
    op.drop_index("ix_sub_config_plan_active", table_name="subscription_entitlement_configs")
    op.drop_table("subscription_entitlement_configs")
    op.drop_column("restaurant_tables", "plan_hold_reason")
    op.drop_column("restaurant_tables", "plan_hold_at")
