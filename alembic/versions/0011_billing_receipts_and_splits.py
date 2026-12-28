"""Extend billing configs and bills for full POS receipts, drafts, discounts, rounding, and splits."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0011_billing_receipts_and_splits"
down_revision = "0010_billing_and_payments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("restaurant_billing_configs", sa.Column("state", sa.String(length=120), nullable=True))
    op.add_column("restaurant_billing_configs", sa.Column("pin_code", sa.String(length=32), nullable=True))
    op.add_column("restaurant_billing_configs", sa.Column("tagline", sa.String(length=255), nullable=True))
    op.add_column(
        "restaurant_billing_configs",
        sa.Column("show_gstin", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "restaurant_billing_configs",
        sa.Column("rounding_mode", sa.String(length=32), nullable=False, server_default="none"),
    )
    op.add_column("restaurant_billing_configs", sa.Column("kot_header", sa.Text(), nullable=True))
    op.add_column("restaurant_billing_configs", sa.Column("receipt_terms", sa.Text(), nullable=True))
    op.add_column(
        "restaurant_billing_configs",
        sa.Column("receipt_return_message", sa.Text(), nullable=True),
    )
    op.add_column(
        "restaurant_billing_configs",
        sa.Column("show_receipt_qr", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "restaurant_billing_configs",
        sa.Column("paper_width_mm", sa.Integer(), nullable=False, server_default="80"),
    )
    op.create_check_constraint(
        "ck_billing_config_rounding_mode",
        "restaurant_billing_configs",
        "rounding_mode IN ('none', 'nearest_rupee', 'floor_rupee', 'ceil_rupee')",
    )
    op.create_check_constraint(
        "ck_billing_config_paper_width",
        "restaurant_billing_configs",
        "paper_width_mm IN (58, 80, 210)",
    )

    op.add_column(
        "bills",
        sa.Column("discount_type", sa.String(length=16), nullable=False, server_default="flat"),
    )
    op.add_column(
        "bills",
        sa.Column("discount_bps", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "bills",
        sa.Column("round_off_minor", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("bills", sa.Column("customer_name", sa.String(length=120), nullable=True))
    op.add_column("bills", sa.Column("split_config", postgresql.JSONB(), nullable=True))
    op.create_check_constraint(
        "ck_bills_discount_type",
        "bills",
        "discount_type IN ('flat', 'percent')",
    )
    op.create_check_constraint(
        "ck_bills_discount_bps_range",
        "bills",
        "discount_bps >= 0 AND discount_bps <= 10000",
    )


def downgrade() -> None:
    op.drop_constraint("ck_bills_discount_bps_range", "bills", type_="check")
    op.drop_constraint("ck_bills_discount_type", "bills", type_="check")
    op.drop_column("bills", "split_config")
    op.drop_column("bills", "customer_name")
    op.drop_column("bills", "round_off_minor")
    op.drop_column("bills", "discount_bps")
    op.drop_column("bills", "discount_type")

    op.drop_constraint("ck_billing_config_paper_width", "restaurant_billing_configs", type_="check")
    op.drop_constraint("ck_billing_config_rounding_mode", "restaurant_billing_configs", type_="check")
    op.drop_column("restaurant_billing_configs", "paper_width_mm")
    op.drop_column("restaurant_billing_configs", "show_receipt_qr")
    op.drop_column("restaurant_billing_configs", "receipt_return_message")
    op.drop_column("restaurant_billing_configs", "receipt_terms")
    op.drop_column("restaurant_billing_configs", "kot_header")
    op.drop_column("restaurant_billing_configs", "rounding_mode")
    op.drop_column("restaurant_billing_configs", "show_gstin")
    op.drop_column("restaurant_billing_configs", "tagline")
    op.drop_column("restaurant_billing_configs", "pin_code")
    op.drop_column("restaurant_billing_configs", "state")
