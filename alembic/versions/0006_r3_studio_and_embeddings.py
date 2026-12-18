"""Add embedding_sync_jobs and menu_studio_sessions tables.

Revision ID: 0006_r3_studio_emb
Revises: 0005_r1_r2_workspace
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0006_r3_studio_emb"
down_revision = "0005_r1_r2_workspace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "embedding_sync_jobs",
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
        sa.Column(
            "revision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("menu_revisions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("embedding_model", sa.String(64), nullable=False, server_default="gemini-embedding-001"),
        sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("total_items", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("valid_items", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("synced_items", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("missing_items", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stale_items", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("api_calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("worker_id", sa.String(128), nullable=True),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_emb_sync_jobs_queue",
        "embedding_sync_jobs",
        ["status", "next_retry_at", "locked_until", "created_at"],
    )
    op.create_index(
        "ix_emb_sync_jobs_menu",
        "embedding_sync_jobs",
        ["restaurant_id", "menu_id", "created_at"],
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_emb_sync_active_menu
        ON embedding_sync_jobs (menu_id, revision_id, embedding_model)
        WHERE status IN ('queued', 'running');
        """
    )
    op.execute("ALTER TABLE embedding_sync_jobs ENABLE ROW LEVEL SECURITY;")

    op.create_table(
        "menu_studio_sessions",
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
            sa.ForeignKey("menus.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(255), nullable=False, server_default="Menu Studio Session"),
        sa.Column("messages", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("pending_proposal", postgresql.JSONB(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_studio_sessions_rest_user",
        "menu_studio_sessions",
        ["restaurant_id", "user_id", "updated_at"],
    )
    op.execute("ALTER TABLE menu_studio_sessions ENABLE ROW LEVEL SECURITY;")


def downgrade() -> None:
    op.drop_table("menu_studio_sessions")
    op.drop_index("uq_emb_sync_active_menu", table_name="embedding_sync_jobs")
    op.drop_table("embedding_sync_jobs")
