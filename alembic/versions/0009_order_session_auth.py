"""Add table-scoped customer order session token hash and expiration columns."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0009_order_session_auth"
down_revision = "0008_running_table_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("customer_session_token_hash", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("customer_session_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_orders_rest_session_hash",
        "orders",
        ["restaurant_id", "customer_session_token_hash"],
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_orders_rest_session_hash
        ON orders (restaurant_id, customer_session_token_hash)
        WHERE customer_session_token_hash IS NOT NULL;
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_orders_rest_session_hash;")
    op.drop_index("ix_orders_rest_session_hash", table_name="orders")
    op.drop_column("orders", "customer_session_expires_at")
    op.drop_column("orders", "customer_session_token_hash")
