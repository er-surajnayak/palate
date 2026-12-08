"""Phase 2B auth profiles, memberships, branding, and async job queue columns.

Revision ID: 0002_phase2b_auth_and_jobs
Revises: 0001_phase2a_initial
Create Date: 2026-12-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_phase2b_auth_and_jobs"
down_revision: Union[str, Sequence[str], None] = "0001_phase2a_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "restaurants",
        sa.Column(
            "branding_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )

    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "column_mappings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("attempt_count", sa.Integer, nullable=False, server_default="0"),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("max_attempts", sa.Integer, nullable=False, server_default="3"),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("worker_id", sa.String(128), nullable=True),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "resulting_revision_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("menu_revisions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "resulting_change_set_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("menu_change_sets.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("idempotency_key", sa.String(128), nullable=True),
    )
    op.create_unique_constraint(
        "uq_ingestion_jobs_idempotency", "ingestion_jobs", ["restaurant_id", "idempotency_key"]
    )
    op.create_index(
        "ix_ingestion_jobs_queue", "ingestion_jobs", ["status", "locked_until", "created_at"]
    )

    op.create_table(
        "user_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("full_name", sa.String(255), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_user_profiles_email", "user_profiles", ["email"], unique=True)

    op.create_table(
        "restaurant_memberships",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "restaurant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(32), nullable=False, server_default="staff"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("restaurant_id", "user_id", name="uq_membership_rest_user"),
    )
    op.create_index("ix_memberships_user", "restaurant_memberships", ["user_id"])


def downgrade() -> None:
    op.drop_table("restaurant_memberships")
    op.drop_table("user_profiles")
    op.drop_index("ix_ingestion_jobs_queue", table_name="ingestion_jobs")
    op.drop_constraint("uq_ingestion_jobs_idempotency", "ingestion_jobs", type_="unique")
    for col in (
        "idempotency_key",
        "resulting_change_set_id",
        "resulting_revision_id",
        "heartbeat_at",
        "locked_until",
        "worker_id",
        "max_attempts",
        "attempt_count",
        "column_mappings",
    ):
        op.drop_column("ingestion_jobs", col)
    op.drop_column("restaurants", "branding_metadata")
