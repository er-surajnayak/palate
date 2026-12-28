"""Support running table orders, per-item timestamps/statuses, order closure, and submission idempotency."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0008_running_table_orders"
down_revision = "0007_chef_auth_and_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Orders: normalized table_key + closure metadata
    op.add_column("orders", sa.Column("table_key", sa.String(length=64), nullable=True))
    op.add_column("orders", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("closed_by", sa.String(length=128), nullable=True))

    op.execute(
        """
        UPDATE orders
        SET table_key = lower(regexp_replace(trim(table_number), '\\s+', ' ', 'g'));
        """
    )
    op.alter_column("orders", "table_key", nullable=False, server_default="")

    # Backfill legacy terminal orders as closed so historical tables can accept new running orders
    op.execute(
        """
        UPDATE orders
        SET closed_at = COALESCE(completed_at, rejected_at, updated_at),
            closed_by = 'migration'
        WHERE status IN ('kitchen_completed', 'rejected')
          AND closed_at IS NULL;
        """
    )

    # Guard against any legacy duplicate open rows per table: keep only the newest open
    op.execute(
        """
        WITH ranked AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY restaurant_id, table_key
                       ORDER BY created_at DESC, id DESC
                   ) AS rn,
                   updated_at
            FROM orders
            WHERE closed_at IS NULL AND status <> 'rejected'
        )
        UPDATE orders o
        SET closed_at = r.updated_at,
            closed_by = 'migration'
        FROM ranked r
        WHERE o.id = r.id AND r.rn > 1;
        """
    )

    op.create_index(
        "ix_orders_rest_table_active",
        "orders",
        ["restaurant_id", "table_key", "closed_at"],
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_orders_active_table
        ON orders (restaurant_id, table_key)
        WHERE closed_at IS NULL AND status <> 'rejected';
        """
    )

    # 2. OrderItems: independent kitchen status and timestamps
    op.add_column(
        "order_items",
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
    )
    op.add_column(
        "order_items",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.add_column(
        "order_items",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.add_column("order_items", sa.Column("preparing_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("order_items", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("order_items", sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("order_items", sa.Column("rejection_reason", sa.Text(), nullable=True))

    op.execute(
        """
        UPDATE order_items oi
        SET created_at = o.created_at,
            updated_at = o.updated_at,
            preparing_at = o.preparing_at,
            completed_at = o.completed_at,
            rejected_at = o.rejected_at,
            rejection_reason = CASE WHEN o.status = 'rejected' THEN o.rejection_reason ELSE NULL END,
            status = CASE o.status
                WHEN 'preparing' THEN 'preparing'
                WHEN 'kitchen_completed' THEN 'completed'
                WHEN 'rejected' THEN 'rejected'
                ELSE 'pending'
            END
        FROM orders o
        WHERE oi.order_id = o.id;
        """
    )

    # 3. OrderSubmissions: idempotency ledger across both initial order creation and item appends
    op.create_table(
        "order_submissions",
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
        sa.Column("client_request_id", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "uq_order_submissions_rest_req",
        "order_submissions",
        ["restaurant_id", "client_request_id"],
        unique=True,
    )
    op.create_index("ix_order_submissions_order", "order_submissions", ["order_id"])

    op.execute(
        """
        INSERT INTO order_submissions (id, restaurant_id, order_id, client_request_id, created_at)
        SELECT gen_random_uuid(), restaurant_id, id, client_request_id, created_at
        FROM orders
        WHERE client_request_id IS NOT NULL
        ON CONFLICT (restaurant_id, client_request_id) DO NOTHING;
        """
    )

    op.execute("ALTER TABLE order_submissions ENABLE ROW LEVEL SECURITY;")


def downgrade() -> None:
    op.drop_index("ix_order_submissions_order", table_name="order_submissions")
    op.drop_index("uq_order_submissions_rest_req", table_name="order_submissions")
    op.drop_table("order_submissions")

    op.drop_column("order_items", "rejection_reason")
    op.drop_column("order_items", "rejected_at")
    op.drop_column("order_items", "completed_at")
    op.drop_column("order_items", "preparing_at")
    op.drop_column("order_items", "updated_at")
    op.drop_column("order_items", "created_at")
    op.drop_column("order_items", "status")

    op.execute("DROP INDEX IF EXISTS uq_orders_active_table;")
    op.drop_index("ix_orders_rest_table_active", table_name="orders")
    op.drop_column("orders", "closed_by")
    op.drop_column("orders", "closed_at")
    op.drop_column("orders", "table_key")
