"""Phase 4B anonymous conversation sessions and dish-level embeddings.

Revision ID: 0003_phase4b_ai
Revises: 0002_phase2b_auth_and_jobs
Create Date: 2026-12-09
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_phase4b_ai"
down_revision = "0002_phase2b_auth_and_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("session_token", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "menu_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("menus.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("published_revision_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("published_revision_number", sa.Integer(), nullable=True),
        sa.Column("table_number", sa.String(length=32), nullable=True),
        sa.Column("messages", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("preferences", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column(
            "last_recommendations",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_conversation_sessions_session_token", "conversation_sessions", ["session_token"], unique=True)
    op.create_index("ix_conv_sessions_rest_menu", "conversation_sessions", ["restaurant_id", "menu_id"])
    op.create_index("ix_conv_sessions_expires", "conversation_sessions", ["expires_at"])

    op.create_table(
        "menu_item_embeddings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "menu_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("menus.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item_id", sa.String(length=128), nullable=False),
        sa.Column("content_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("embedding_model", sa.String(length=64), nullable=False),
        sa.Column("vector", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("menu_id", "item_id", "embedding_model", name="uq_item_embedding_model"),
    )
    op.create_index("ix_item_embeddings_rest_menu", "menu_item_embeddings", ["restaurant_id", "menu_id"])


def downgrade() -> None:
    op.drop_index("ix_item_embeddings_rest_menu", table_name="menu_item_embeddings")
    op.drop_table("menu_item_embeddings")
    op.drop_index("ix_conv_sessions_expires", table_name="conversation_sessions")
    op.drop_index("ix_conv_sessions_rest_menu", table_name="conversation_sessions")
    op.drop_index("ix_conversation_sessions_session_token", table_name="conversation_sessions")
    op.drop_table("conversation_sessions")
