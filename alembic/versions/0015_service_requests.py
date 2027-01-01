"""Service requests table (R52 + U74-U77). Renumber if another 0015 lands first."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = "0015_service_requests"
down_revision = "0014_direct_upi_payments"
branch_labels = None
depends_on = None
def upgrade() -> None:
    op.create_table("service_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("table_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("restaurant_tables.id", ondelete="SET NULL"), nullable=True),
        sa.Column("session_id", sa.String(128), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="new"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_service_requests_rest_status_created", "service_requests", ["restaurant_id", "status", "created_at"])
    op.create_index("ix_service_requests_rest_session", "service_requests", ["restaurant_id", "session_id"])
    op.execute("ALTER TABLE service_requests ENABLE ROW LEVEL SECURITY")
def downgrade() -> None:
    op.drop_table("service_requests")
