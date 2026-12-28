"""Add restaurant billing configs, bills, payment records, and refund records with tenant-safe FKs and RLS."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0010_billing_and_payments"
down_revision = "0009_order_session_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "restaurant_billing_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("legal_name", sa.String(length=255), nullable=True),
        sa.Column("gstin", sa.String(length=32), nullable=True),
        sa.Column("tax_inclusive", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "tax_components",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("service_charge_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("invoice_prefix", sa.String(length=16), nullable=False, server_default="INV"),
        sa.Column("receipt_header", sa.Text(), nullable=True),
        sa.Column("receipt_footer", sa.Text(), nullable=True),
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
        sa.UniqueConstraint("restaurant_id", name="uq_billing_config_restaurant"),
        sa.CheckConstraint(
            "service_charge_bps >= 0 AND service_charge_bps <= 5000",
            name="ck_billing_config_service_bps",
        ),
    )

    op.create_table(
        "bills",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("bill_number", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="finalized"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="INR"),
        sa.Column("subtotal_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("discount_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("discount_reason", sa.Text(), nullable=True),
        sa.Column("service_charge_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "tax_breakdown",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("tax_total_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("grand_total_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("paid_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("refunded_minor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "receipt_snapshot",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finalized_by", sa.String(length=255), nullable=True),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("voided_by", sa.String(length=255), nullable=True),
        sa.Column("void_reason", sa.Text(), nullable=True),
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
        sa.UniqueConstraint("restaurant_id", "id", name="uq_bills_rest_id"),
        sa.UniqueConstraint("restaurant_id", "bill_number", name="uq_bills_rest_bill_number"),
        sa.CheckConstraint("subtotal_minor >= 0", name="ck_bills_subtotal_nonneg"),
        sa.CheckConstraint("discount_minor >= 0", name="ck_bills_discount_nonneg"),
        sa.CheckConstraint("service_charge_minor >= 0", name="ck_bills_service_nonneg"),
        sa.CheckConstraint("tax_total_minor >= 0", name="ck_bills_tax_nonneg"),
        sa.CheckConstraint("grand_total_minor >= 0", name="ck_bills_grand_nonneg"),
        sa.CheckConstraint("paid_minor >= 0", name="ck_bills_paid_nonneg"),
        sa.CheckConstraint("refunded_minor >= 0", name="ck_bills_refunded_nonneg"),
    )
    op.create_index("ix_bills_rest_status_created", "bills", ["restaurant_id", "status", "created_at"])
    op.create_index(
        "uq_bills_active_order",
        "bills",
        ["restaurant_id", "order_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'void'"),
    )

    op.create_table(
        "payment_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("bill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("method", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="recorded"),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("reference_code", sa.String(length=128), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("client_request_id", sa.String(length=128), nullable=True),
        sa.Column(
            "recorded_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("recorded_by_email", sa.String(length=255), nullable=True),
        sa.Column(
            "recorded_at",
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
        sa.ForeignKeyConstraint(
            ["restaurant_id", "bill_id"],
            ["bills.restaurant_id", "bills.id"],
            name="fk_payment_records_rest_bill",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("restaurant_id", "id", name="uq_payment_records_rest_id"),
        sa.CheckConstraint("amount_minor > 0", name="ck_payment_records_amount_positive"),
        sa.CheckConstraint(
            "method IN ('cash', 'upi_offline', 'card_pos', 'other')",
            name="ck_payment_records_method",
        ),
        sa.CheckConstraint(
            "status IN ('recorded', 'refunded', 'voided')",
            name="ck_payment_records_status",
        ),
    )
    op.create_index(
        "ix_payment_records_rest_bill_recorded",
        "payment_records",
        ["restaurant_id", "bill_id", "recorded_at"],
    )
    op.create_index(
        "ix_payment_records_rest_method_recorded",
        "payment_records",
        ["restaurant_id", "method", "recorded_at"],
    )
    op.create_index(
        "uq_payment_records_rest_req",
        "payment_records",
        ["restaurant_id", "client_request_id"],
        unique=True,
        postgresql_where=sa.text("client_request_id IS NOT NULL"),
    )

    op.create_table(
        "refund_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("bill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payment_record_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("method", sa.String(length=32), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("client_request_id", sa.String(length=128), nullable=True),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("actor_email", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "bill_id"],
            ["bills.restaurant_id", "bills.id"],
            name="fk_refund_records_rest_bill",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "payment_record_id"],
            ["payment_records.restaurant_id", "payment_records.id"],
            name="fk_refund_records_rest_payment",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("amount_minor > 0", name="ck_refund_records_amount_positive"),
        sa.CheckConstraint(
            "method IN ('cash', 'upi_offline', 'card_pos', 'other')",
            name="ck_refund_records_method",
        ),
    )
    op.create_index(
        "ix_refund_records_rest_bill",
        "refund_records",
        ["restaurant_id", "bill_id", "created_at"],
    )
    op.create_index(
        "uq_refund_records_rest_req",
        "refund_records",
        ["restaurant_id", "client_request_id"],
        unique=True,
        postgresql_where=sa.text("client_request_id IS NOT NULL"),
    )

    op.execute("ALTER TABLE restaurant_billing_configs ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE bills ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE payment_records ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE refund_records ENABLE ROW LEVEL SECURITY;")


def downgrade() -> None:
    op.drop_index("uq_refund_records_rest_req", table_name="refund_records")
    op.drop_index("ix_refund_records_rest_bill", table_name="refund_records")
    op.drop_table("refund_records")

    op.drop_index("uq_payment_records_rest_req", table_name="payment_records")
    op.drop_index("ix_payment_records_rest_method_recorded", table_name="payment_records")
    op.drop_index("ix_payment_records_rest_bill_recorded", table_name="payment_records")
    op.drop_table("payment_records")

    op.drop_index("uq_bills_active_order", table_name="bills")
    op.drop_index("ix_bills_rest_status_created", table_name="bills")
    op.drop_table("bills")

    op.drop_table("restaurant_billing_configs")
