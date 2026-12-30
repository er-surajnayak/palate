"""Add direct-to-owner UPI payment settings to restaurant billing configs.

Guests pay the restaurant owner's UPI ID directly; Palate never processes,
holds, or verifies the payment (staff record it via the existing
``upi_offline`` manual payment flow). No bank account details are stored.

NOTE: Slice D (PR #29) also carries a pending ``0014`` migration
(``0014_slice_d_lifecycle``). Whichever slice merges second must renumber
its migration to the next free revision and update ``down_revision``
accordingly before the hosted migration run.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0014_direct_upi_payments"
down_revision = "0013_subscriptions_entitlements"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "restaurant_billing_configs",
        sa.Column("upi_id", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "restaurant_billing_configs",
        sa.Column("upi_payee_name", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "restaurant_billing_configs",
        sa.Column(
            "accept_upi_payments",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_check_constraint(
        "ck_billing_config_upi_requires_id",
        "restaurant_billing_configs",
        "accept_upi_payments = false OR upi_id IS NOT NULL",
    )
    # RLS deny-all already enabled on restaurant_billing_configs (0010);
    # no new table, so no new policy is required.


def downgrade() -> None:
    op.drop_constraint(
        "ck_billing_config_upi_requires_id",
        "restaurant_billing_configs",
        type_="check",
    )
    op.drop_column("restaurant_billing_configs", "accept_upi_payments")
    op.drop_column("restaurant_billing_configs", "upi_payee_name")
    op.drop_column("restaurant_billing_configs", "upi_id")
