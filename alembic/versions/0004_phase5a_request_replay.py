"""Persist conversation request replay records.

Revision ID: 0004_phase5a_requests
Revises: 0003_phase4b_ai
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_phase5a_requests"
down_revision = "0003_phase4b_ai"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("conversation_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_id", sa.String(64), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("revision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("session_id", "request_id", name="uq_conv_request_id"),
    )
    op.execute("ALTER TABLE conversation_requests ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("conversation_requests")
