"""Phase 2A initial PostgreSQL schema.

Revision ID: 0001_phase2a_initial
Revises:
Create Date: 2026-12-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_phase2a_initial"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "restaurants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(120), nullable=False, unique=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_restaurants_slug", "restaurants", ["slug"], unique=True)

    op.create_table(
        "menus",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("current_draft_revision_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("current_published_revision_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("restaurant_id", "name", name="uq_menus_restaurant_name"),
    )
    op.create_index("ix_menus_restaurant_id", "menus", ["restaurant_id"])

    op.create_table(
        "menu_revisions",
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
        sa.Column("revision_number", sa.Integer, nullable=False),
        sa.Column(
            "parent_revision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("menu_revisions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("schema_version", sa.String(32), nullable=False, server_default="1.4"),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("change_reason", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("menu_id", "revision_number", name="uq_revisions_menu_rev_num"),
    )
    op.create_index("ix_revisions_tenant_menu", "menu_revisions", ["restaurant_id", "menu_id"])

    op.create_foreign_key(
        "fk_menus_draft_rev",
        "menus",
        "menu_revisions",
        ["current_draft_revision_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_menus_pub_rev",
        "menus",
        "menu_revisions",
        ["current_published_revision_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "menu_item_index",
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
        sa.Column("persistent_item_id", sa.String(128), nullable=False),
        sa.Column("item_name", sa.String(255), nullable=False),
        sa.Column("category_name", sa.String(255), nullable=False),
        sa.Column("subcategory_name", sa.String(255), nullable=True),
        sa.Column("dietary_type", sa.String(32), nullable=False, server_default="unknown"),
        sa.Column("availability", sa.String(32), nullable=False, server_default="unknown"),
        sa.Column("base_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("is_archived", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.UniqueConstraint("revision_id", "persistent_item_id", name="uq_item_index_rev_item"),
    )
    op.create_index("ix_item_index_tenant_rev", "menu_item_index", ["restaurant_id", "menu_id", "revision_id"])
    op.create_index("ix_item_index_dietary_avail", "menu_item_index", ["restaurant_id", "dietary_type", "availability"])

    op.create_table(
        "ingestion_jobs",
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
        sa.Column("mode", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("source_filenames", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("storage_refs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("extraction_metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("validation_results", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("warnings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_ingestion_jobs_tenant", "ingestion_jobs", ["restaurant_id", "menu_id"])

    op.create_table(
        "menu_change_sets",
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
        sa.Column("base_revision_number", sa.Integer, nullable=False),
        sa.Column("base_content_hash", sa.String(64), nullable=False),
        sa.Column("mode", sa.String(32), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("applied", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column(
            "resulting_revision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("menu_revisions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("menu_id", "idempotency_key", name="uq_changesets_menu_idempotency"),
    )
    op.create_index("ix_changesets_tenant_menu", "menu_change_sets", ["restaurant_id", "menu_id"])

    op.create_table(
        "audit_logs",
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
            "revision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("menu_revisions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(128), nullable=False, server_default="system"),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_logs_tenant_created", "audit_logs", ["restaurant_id", "created_at"])


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("menu_change_sets")
    op.drop_table("ingestion_jobs")
    op.drop_table("menu_item_index")
    op.drop_constraint("fk_menus_pub_rev", "menus", type_="foreignkey")
    op.drop_constraint("fk_menus_draft_rev", "menus", type_="foreignkey")
    op.drop_table("menu_revisions")
    op.drop_table("menus")
    op.drop_table("restaurants")
