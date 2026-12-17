"""Add restaurant profile fields, restaurant_tables, and qr_visit_events.

Revision ID: 0005_r1_r2_workspace
Revises: 0004_phase5a_requests
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_r1_r2_workspace"
down_revision = "0004_phase5a_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("restaurants", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("restaurants", sa.Column("address", sa.Text(), nullable=True))
    op.add_column("restaurants", sa.Column("city", sa.String(120), nullable=True))
    op.add_column("restaurants", sa.Column("country", sa.String(120), nullable=True))
    op.add_column("restaurants", sa.Column("phone", sa.String(64), nullable=True))
    op.add_column("restaurants", sa.Column("email", sa.String(255), nullable=True))
    op.add_column("restaurants", sa.Column("website", sa.String(512), nullable=True))
    op.add_column(
        "restaurants",
        sa.Column("cuisine_types", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        "restaurants",
        sa.Column("operating_hours", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column("restaurants", sa.Column("logo_storage_key", sa.String(512), nullable=True))
    op.add_column("restaurants", sa.Column("cover_storage_key", sa.String(512), nullable=True))

    op.create_table(
        "restaurant_tables",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("public_code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("section", sa.String(80), nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_restaurant_tables_public_code", "restaurant_tables", ["public_code"], unique=True)
    op.create_index(
        "ix_restaurant_tables_rest_status",
        "restaurant_tables",
        ["restaurant_id", "is_archived", "status"],
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_restaurant_tables_active_name
        ON restaurant_tables (restaurant_id, COALESCE(LOWER(TRIM(section)), ''), LOWER(TRIM(name)))
        WHERE is_archived = false;
        """
    )
    op.execute("ALTER TABLE restaurant_tables ENABLE ROW LEVEL SECURITY;")

    op.create_table(
        "qr_visit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "table_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurant_tables.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("table_public_code", sa.String(32), nullable=True),
        sa.Column(
            "menu_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("menus.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("anonymous_session_id", sa.String(64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_qr_events_rest_occurred", "qr_visit_events", ["restaurant_id", "occurred_at"])
    op.create_index("ix_qr_events_rest_table", "qr_visit_events", ["restaurant_id", "table_id", "occurred_at"])
    op.create_index("ix_qr_events_session", "qr_visit_events", ["restaurant_id", "anonymous_session_id"])
    op.execute("ALTER TABLE qr_visit_events ENABLE ROW LEVEL SECURITY;")

    op.add_column(
        "conversation_sessions",
        sa.Column(
            "table_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurant_tables.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("conversation_sessions", "table_id")
    op.drop_table("qr_visit_events")
    op.drop_index("uq_restaurant_tables_active_name", table_name="restaurant_tables")
    op.drop_table("restaurant_tables")
    for col in (
        "cover_storage_key",
        "logo_storage_key",
        "operating_hours",
        "cuisine_types",
        "website",
        "email",
        "phone",
        "country",
        "city",
        "address",
        "description",
    ):
        op.drop_column("restaurants", col)
