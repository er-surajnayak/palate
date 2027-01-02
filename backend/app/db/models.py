"""PostgreSQL-backed SQLAlchemy 2.0 ORM models for Palate Phase 2A."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        Index("ix_restaurants_subscription_status", "account_subscription_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("account_subscriptions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    website: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cuisine_types: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    operating_hours: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    logo_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cover_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    branding_metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    account_subscription: Mapped[AccountSubscription | None] = relationship(
        back_populates="restaurants"
    )
    menus: Mapped[list[Menu]] = relationship(back_populates="restaurant")
    tables: Mapped[list[RestaurantTable]] = relationship(back_populates="restaurant")


class Menu(Base):
    __tablename__ = "menus"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "name", name="uq_menus_restaurant_name"),
        Index("ix_menus_restaurant_id", "restaurant_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    current_draft_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("menu_revisions.id", ondelete="SET NULL", use_alter=True, name="fk_menus_draft_rev"),
        nullable=True,
    )
    current_published_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("menu_revisions.id", ondelete="SET NULL", use_alter=True, name="fk_menus_pub_rev"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    restaurant: Mapped[Restaurant] = relationship(back_populates="menus")
    revisions: Mapped[list[MenuRevision]] = relationship(
        back_populates="menu",
        foreign_keys="MenuRevision.menu_id",
        order_by="MenuRevision.revision_number",
    )


class MenuRevision(Base):
    """Immutable point-in-time menu snapshot in JSONB."""

    __tablename__ = "menu_revisions"
    __table_args__ = (
        UniqueConstraint("menu_id", "revision_number", name="uq_revisions_menu_rev_num"),
        Index("ix_revisions_tenant_menu", "restaurant_id", "menu_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="CASCADE"), nullable=False
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menu_revisions.id", ondelete="SET NULL"), nullable=True
    )
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.4")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    change_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    menu: Mapped[Menu] = relationship(back_populates="revisions", foreign_keys=[menu_id])
    indexed_items: Mapped[list[MenuItemIndex]] = relationship(
        back_populates="revision", cascade="all, delete-orphan"
    )


class MenuItemIndex(Base):
    """Derived transactional relational projection of MenuItem for filtering & AI retrieval."""

    __tablename__ = "menu_item_index"
    __table_args__ = (
        UniqueConstraint("revision_id", "persistent_item_id", name="uq_item_index_rev_item"),
        Index("ix_item_index_tenant_rev", "restaurant_id", "menu_id", "revision_id"),
        Index("ix_item_index_dietary_avail", "restaurant_id", "dietary_type", "availability"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="CASCADE"), nullable=False
    )
    revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menu_revisions.id", ondelete="CASCADE"), nullable=False
    )
    persistent_item_id: Mapped[str] = mapped_column(String(128), nullable=False)
    item_name: Mapped[str] = mapped_column(String(255), nullable=False)
    category_name: Mapped[str] = mapped_column(String(255), nullable=False)
    subcategory_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    dietary_type: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    availability: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    base_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    revision: Mapped[MenuRevision] = relationship(back_populates="indexed_items")


class IngestionJob(Base):
    """Metadata, storage references, metrics, and async worker lease state for ingestion runs."""

    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "idempotency_key", name="uq_ingestion_jobs_idempotency"),
        Index("ix_ingestion_jobs_tenant", "restaurant_id", "menu_id"),
        Index("ix_ingestion_jobs_queue", "status", "locked_until", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="SET NULL"), nullable=True
    )
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    source_filenames: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    storage_refs: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    column_mappings: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    extraction_metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    validation_results: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    warnings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resulting_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menu_revisions.id", ondelete="SET NULL"), nullable=True
    )
    resulting_change_set_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menu_change_sets.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MenuChangeSetRecord(Base):
    """Persisted MenuChangeSet with approvals, conflict resolutions, and idempotency."""

    __tablename__ = "menu_change_sets"
    __table_args__ = (
        UniqueConstraint("menu_id", "idempotency_key", name="uq_changesets_menu_idempotency"),
        Index("ix_changesets_tenant_menu", "restaurant_id", "menu_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="CASCADE"), nullable=False
    )
    base_revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    base_content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    applied: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    resulting_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menu_revisions.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLog(Base):
    """Append-only audit trail for menu lifecycle actions."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_tenant_created", "restaurant_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="SET NULL"), nullable=True
    )
    revision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menu_revisions.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class UserProfile(Base):
    """Authenticated user profile synchronized from Supabase Auth subject UUID."""

    __tablename__ = "user_profiles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    account_role: Mapped[str] = mapped_column(String(32), nullable=False, default="standard")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class RestaurantMembership(Base):
    """Role-based access control linking users to restaurants (owner | manager | staff)."""

    __tablename__ = "restaurant_memberships"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "user_id", name="uq_membership_rest_user"),
        Index("ix_memberships_user", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="staff")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ConversationSession(Base):
    """Anonymous customer conversation session scoped to a restaurant and menu."""

    __tablename__ = "conversation_sessions"
    __table_args__ = (
        Index("ix_conv_sessions_rest_menu", "restaurant_id", "menu_id"),
        Index("ix_conv_sessions_expires", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="CASCADE"), nullable=False
    )
    published_revision_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    published_revision_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    table_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurant_tables.id", ondelete="SET NULL"), nullable=True
    )
    table_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    messages: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    preferences: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    last_recommendations: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ConversationRequest(Base):
    """Durable request replay state, deleted with its parent session."""

    __tablename__ = "conversation_requests"
    __table_args__ = (UniqueConstraint("session_id", "request_id", name="uq_conv_request_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    revision_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    response: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class MenuItemEmbedding(Base):
    """Cached dish-level semantic embedding keyed by semantic content fingerprint."""

    __tablename__ = "menu_item_embeddings"
    __table_args__ = (
        UniqueConstraint("menu_id", "item_id", "embedding_model", name="uq_item_embedding_model"),
        Index("ix_item_embeddings_rest_menu", "restaurant_id", "menu_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[str] = mapped_column(String(128), nullable=False)
    content_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(64), nullable=False)
    vector: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class RestaurantTable(Base):
    """Physical or logical dining table with an immutable public QR identifier."""

    __tablename__ = "restaurant_tables"
    __table_args__ = (
        Index("ix_restaurant_tables_rest_status", "restaurant_id", "is_archived", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    public_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    section: Mapped[str | None] = mapped_column(String(80), nullable=True)
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Reversible Slice D downgrade excess marker. Plan-held tables are never
    # deleted/archived by subscription changes; clearing this restores them.
    plan_hold_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    plan_hold_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    restaurant: Mapped[Restaurant] = relationship(back_populates="tables")


class QrVisitEvent(Base):
    """Privacy-conscious QR landing and menu view event for analytics foundation."""

    __tablename__ = "qr_visit_events"
    __table_args__ = (
        Index("ix_qr_events_rest_occurred", "restaurant_id", "occurred_at"),
        Index("ix_qr_events_rest_table", "restaurant_id", "table_id", "occurred_at"),
        Index("ix_qr_events_session", "restaurant_id", "anonymous_session_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    table_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurant_tables.id", ondelete="SET NULL"), nullable=True
    )
    table_public_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    menu_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    anonymous_session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class EmbeddingSyncJob(Base):
    """Durable PostgreSQL-backed embedding synchronization job with lease & observability."""

    __tablename__ = "embedding_sync_jobs"
    __table_args__ = (
        Index("ix_emb_sync_jobs_queue", "status", "next_retry_at", "locked_until", "created_at"),
        Index("ix_emb_sync_jobs_menu", "restaurant_id", "menu_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="CASCADE"), nullable=False
    )
    revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menu_revisions.id", ondelete="CASCADE"), nullable=False
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(64), nullable=False, default="gemini-embedding-001")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    total_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    synced_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stale_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    api_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MenuStudioSession(Base):
    """Restaurant-scoped AI Menu Studio session with conversation history & staged proposal."""

    __tablename__ = "menu_studio_sessions"
    __table_args__ = (
        Index("ix_studio_sessions_rest_user", "restaurant_id", "user_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="Menu Studio Session")
    messages: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    pending_proposal: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class Order(Base):
    """Single source of truth for customer orders shared between Owner Dashboard & Kitchen Display."""

    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_rest_status_created", "restaurant_id", "status", "created_at"),
        Index("ix_orders_rest_created", "restaurant_id", "created_at"),
        Index("ix_orders_rest_table_active", "restaurant_id", "table_key", "closed_at"),
        Index("ix_orders_rest_session_hash", "restaurant_id", "customer_session_token_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="SET NULL"), nullable=True
    )
    table_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurant_tables.id", ondelete="SET NULL"), nullable=True
    )
    table_number: Mapped[str] = mapped_column(String(64), nullable=False)
    table_key: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    order_number: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="placed")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    total_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    customer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
    preparing_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    customer_session_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    customer_session_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="OrderItem.sort_order",
    )


class OrderItem(Base):
    """Line item belonging to an Order with independent kitchen status and timestamp."""

    __tablename__ = "order_items"
    __table_args__ = (
        Index("ix_order_items_order", "order_id", "sort_order"),
        Index("ix_order_items_rest_created", "restaurant_id", "created_at"),
        Index("ix_order_items_rest_item", "restaurant_id", "item_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[str] = mapped_column(String(128), nullable=False)
    item_name: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    line_total_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    variant_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    addon_labels: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    combo_labels: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    specifications: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
    preparing_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    order: Mapped[Order] = relationship(back_populates="items")


class OrderSubmission(Base):
    """Idempotency ledger mapping each customer client_request_id to its target Order."""

    __tablename__ = "order_submissions"
    __table_args__ = (
        Index("uq_order_submissions_rest_req", "restaurant_id", "client_request_id", unique=True),
        Index("ix_order_submissions_order", "order_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    client_request_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class RestaurantBillingConfig(Base):
    """Per-restaurant offline billing, tax, and receipt template settings."""

    __tablename__ = "restaurant_billing_configs"
    __table_args__ = (
        UniqueConstraint("restaurant_id", name="uq_billing_config_restaurant"),
        CheckConstraint(
            "service_charge_bps >= 0 AND service_charge_bps <= 5000",
            name="ck_billing_config_service_bps",
        ),
        CheckConstraint(
            "rounding_mode IN ('none', 'nearest_rupee', 'floor_rupee', 'ceil_rupee')",
            name="ck_billing_config_rounding_mode",
        ),
        CheckConstraint(
            "paper_width_mm IN (58, 80, 210)",
            name="ck_billing_config_paper_width",
        ),
        CheckConstraint(
            "accept_upi_payments = false OR upi_id IS NOT NULL",
            name="ck_billing_config_upi_requires_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    legal_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pin_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    tagline: Mapped[str | None] = mapped_column(String(255), nullable=True)
    show_gstin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    tax_inclusive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tax_components: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    service_charge_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rounding_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    invoice_prefix: Mapped[str] = mapped_column(String(16), nullable=False, default="INV")
    receipt_header: Mapped[str | None] = mapped_column(Text, nullable=True)
    receipt_footer: Mapped[str | None] = mapped_column(Text, nullable=True)
    receipt_terms: Mapped[str | None] = mapped_column(Text, nullable=True)
    receipt_return_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    kot_header: Mapped[str | None] = mapped_column(Text, nullable=True)
    show_receipt_qr: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    paper_width_mm: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    # Direct-to-owner UPI: guests pay this UPI ID directly; Palate never
    # processes or verifies the payment. No bank account details stored.
    upi_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    upi_payee_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    accept_upi_payments: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class Bill(Base):
    """Immutable-snapshot bill linked to an Order; tracks offline payments and refunds in minor units."""

    __tablename__ = "bills"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id", name="uq_bills_rest_id"),
        UniqueConstraint("restaurant_id", "bill_number", name="uq_bills_rest_bill_number"),
        Index("ix_bills_rest_status_created", "restaurant_id", "status", "created_at"),
        CheckConstraint("subtotal_minor >= 0", name="ck_bills_subtotal_nonneg"),
        CheckConstraint("discount_minor >= 0", name="ck_bills_discount_nonneg"),
        CheckConstraint("service_charge_minor >= 0", name="ck_bills_service_nonneg"),
        CheckConstraint("tax_total_minor >= 0", name="ck_bills_tax_nonneg"),
        CheckConstraint("grand_total_minor >= 0", name="ck_bills_grand_nonneg"),
        CheckConstraint("paid_minor >= 0", name="ck_bills_paid_nonneg"),
        CheckConstraint("refunded_minor >= 0", name="ck_bills_refunded_nonneg"),
        CheckConstraint("discount_type IN ('flat', 'percent')", name="ck_bills_discount_type"),
        CheckConstraint(
            "discount_bps >= 0 AND discount_bps <= 10000", name="ck_bills_discount_bps_range"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    bill_number: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="finalized")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    subtotal_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    discount_type: Mapped[str] = mapped_column(String(16), nullable=False, default="flat")
    discount_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    discount_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    discount_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    service_charge_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    round_off_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tax_breakdown: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    tax_total_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    grand_total_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    paid_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    refunded_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    customer_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    split_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    receipt_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finalized_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    payments: Mapped[list["PaymentRecord"]] = relationship(
        back_populates="bill",
        cascade="all, delete-orphan",
        order_by="PaymentRecord.recorded_at",
    )
    refunds: Mapped[list["RefundRecord"]] = relationship(
        back_populates="bill",
        cascade="all, delete-orphan",
        order_by="RefundRecord.created_at",
    )


class PaymentRecord(Base):
    """Individual offline payment entry (Cash, UPI, Card POS, Other) tied to a Bill in the same restaurant."""

    __tablename__ = "payment_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "bill_id"],
            ["bills.restaurant_id", "bills.id"],
            name="fk_payment_records_rest_bill",
            ondelete="CASCADE",
        ),
        UniqueConstraint("restaurant_id", "id", name="uq_payment_records_rest_id"),
        Index("ix_payment_records_rest_bill_recorded", "restaurant_id", "bill_id", "recorded_at"),
        Index("ix_payment_records_rest_method_recorded", "restaurant_id", "method", "recorded_at"),
        CheckConstraint("amount_minor > 0", name="ck_payment_records_amount_positive"),
        CheckConstraint(
            "method IN ('cash', 'upi_offline', 'card_pos', 'other')",
            name="ck_payment_records_method",
        ),
        CheckConstraint(
            "status IN ('recorded', 'refunded', 'voided')",
            name="ck_payment_records_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    bill_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="recorded")
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    recorded_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    bill: Mapped[Bill] = relationship(back_populates="payments")


class RefundRecord(Base):
    """Immutable audit record of a full or partial refund against a PaymentRecord."""

    __tablename__ = "refund_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "bill_id"],
            ["bills.restaurant_id", "bills.id"],
            name="fk_refund_records_rest_bill",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "payment_record_id"],
            ["payment_records.restaurant_id", "payment_records.id"],
            name="fk_refund_records_rest_payment",
            ondelete="CASCADE",
        ),
        Index("ix_refund_records_rest_bill", "restaurant_id", "bill_id", "created_at"),
        CheckConstraint("amount_minor > 0", name="ck_refund_records_amount_positive"),
        CheckConstraint(
            "method IN ('cash', 'upi_offline', 'card_pos', 'other')",
            name="ck_refund_records_method",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    bill_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    payment_record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    client_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    actor_email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    bill: Mapped[Bill] = relationship(back_populates="refunds")


class AiInteractionEvent(Base):
    """Privacy-conscious append-only telemetry event for Ask Palate conversations and conversions."""

    __tablename__ = "ai_interaction_events"
    __table_args__ = (
        Index("ix_ai_events_rest_created", "restaurant_id", "created_at"),
        Index("ix_ai_events_rest_type_created", "restaurant_id", "event_type", "created_at"),
        Index("ix_ai_events_session", "session_id"),
        CheckConstraint(
            "event_type IN ('conversation_turn', 'recommendation_served', 'recommendation_click', "
            "'shortlist_add', 'order_conversion', 'unfulfilled_request')",
            name="ck_ai_events_type",
        ),
        CheckConstraint("prompt_tokens >= 0", name="ck_ai_events_prompt_tokens_nonneg"),
        CheckConstraint("completion_tokens >= 0", name="ck_ai_events_completion_tokens_nonneg"),
        CheckConstraint("embedding_calls >= 0", name="ck_ai_events_embedding_calls_nonneg"),
        CheckConstraint("estimated_cost_micros >= 0", name="ck_ai_events_cost_nonneg"),
        CheckConstraint("latency_ms >= 0", name="ck_ai_events_latency_nonneg"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    menu_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("menus.id", ondelete="SET NULL"), nullable=True
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversation_sessions.id", ondelete="SET NULL"), nullable=True
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    intent_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scrubbed_query: Mapped[str | None] = mapped_column(String(240), nullable=True)
    recommended_item_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    accepted_item_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    dietary_preferences: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    taste_preferences: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    unfulfilled_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedding_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_micros: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class DishCostProfile(Base):
    """Per-dish ingredient cost configuration for menu engineering and margin analysis."""

    __tablename__ = "dish_cost_profiles"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "item_id", name="uq_dish_cost_rest_item"),
        Index("ix_dish_cost_rest", "restaurant_id"),
        CheckConstraint("ingredient_cost_minor >= 0", name="ck_dish_cost_nonneg"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[str] = mapped_column(String(128), nullable=False)
    item_name: Mapped[str] = mapped_column(String(255), nullable=False)
    ingredient_cost_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class ScheduledReportConfig(Base):
    """Restaurant-scoped recurring analytics export configuration (in-app archive by default)."""

    __tablename__ = "scheduled_report_configs"
    __table_args__ = (
        Index("ix_sched_report_rest", "restaurant_id"),
        CheckConstraint(
            "report_category IN ('revenue', 'items', 'tables', 'bills')",
            name="ck_sched_report_category",
        ),
        CheckConstraint(
            "export_format IN ('csv', 'xlsx', 'pdf')",
            name="ck_sched_report_format",
        ),
        CheckConstraint(
            "cadence IN ('daily', 'weekly', 'monthly')",
            name="ck_sched_report_cadence",
        ),
        CheckConstraint(
            "window_days >= 1 AND window_days <= 365",
            name="ck_sched_report_window_days",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    report_category: Mapped[str] = mapped_column(String(32), nullable=False)
    export_format: Mapped[str] = mapped_column(String(16), nullable=False)
    cadence: Mapped[str] = mapped_column(String(16), nullable=False)
    window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    delivery_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="in_app_archive")
    recipient_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class ScheduledReportRun(Base):
    """Execution audit row for a scheduled report run."""

    __tablename__ = "scheduled_report_runs"
    __table_args__ = (
        Index("ix_sched_runs_rest_config", "restaurant_id", "config_id", "created_at"),
        CheckConstraint(
            "status IN ('queued', 'completed', 'failed')",
            name="ck_sched_run_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scheduled_report_configs.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    report_category: Mapped[str] = mapped_column(String(32), nullable=False)
    export_format: Mapped[str] = mapped_column(String(16), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class AccountSubscription(Base):
    """Account-level Palate SaaS subscription governing 1..N restaurants (paid plans only; pricing TBD)."""

    __tablename__ = "account_subscriptions"
    __table_args__ = (
        UniqueConstraint("owner_user_id", name="uq_account_subs_owner_user"),
        Index("ix_account_subs_status_trial_ends", "status", "trial_ends_at"),
        CheckConstraint(
            "plan_code IN ('starter', 'professional', 'enterprise')",
            name="ck_account_subs_plan_code",
        ),
        CheckConstraint(
            "status IN ('trialing', 'active', 'past_due', 'trial_expired', 'canceled', 'suspended')",
            name="ck_account_subs_status",
        ),
        CheckConstraint(
            "trial_ends_at IS NULL OR trial_started_at IS NULL OR trial_ends_at > trial_started_at",
            name="ck_account_subs_trial_window",
        ),
        CheckConstraint(
            "current_period_ends_at IS NULL OR current_period_starts_at IS NULL "
            "OR current_period_ends_at > current_period_starts_at",
            name="ck_account_subs_period_window",
        ),
        CheckConstraint(
            "pricing_status IN ('tbd', 'custom_quote', 'active_rate_card')",
            name="ck_account_subs_pricing_status",
        ),
        CheckConstraint("version >= 1", name="ck_account_subs_version_pos"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="RESTRICT"), nullable=False
    )
    plan_code: Mapped[str] = mapped_column(String(32), nullable=False, default="starter")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="trialing")
    trial_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    current_period_starts_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    current_period_ends_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    grace_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    canceled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pricing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="tbd")
    billing_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    restaurants: Mapped[list[Restaurant]] = relationship(back_populates="account_subscription")
    overrides: Mapped[list[SubscriptionEntitlementOverride]] = relationship(
        back_populates="subscription", cascade="all, delete-orphan"
    )
    events: Mapped[list[SubscriptionEvent]] = relationship(
        back_populates="subscription", cascade="all, delete-orphan"
    )


class SubscriptionEntitlementOverride(Base):
    """Per-subscription entitlement override (grandfathering, enterprise custom caps)."""

    __tablename__ = "subscription_entitlement_overrides"
    __table_args__ = (
        UniqueConstraint("subscription_id", "feature_key", name="uq_sub_override_sub_feature"),
        Index("ix_sub_override_sub_expires", "subscription_id", "expires_at"),
        CheckConstraint("length(trim(reason)) > 0", name="ck_sub_override_reason_nonempty"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("account_subscriptions.id", ondelete="CASCADE"), nullable=False
    )
    feature_key: Mapped[str] = mapped_column(String(64), nullable=False)
    value_json: Mapped[bool | int | None] = mapped_column(JSONB(none_as_null=False), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_by_email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    subscription: Mapped[AccountSubscription] = relationship(back_populates="overrides")


class SubscriptionEvent(Base):
    """Append-only audit ledger for subscription lifecycle, overrides, and quota denials."""

    __tablename__ = "subscription_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('trial_started', 'trial_extended', 'trial_expired', 'plan_changed', "
            "'status_changed', 'override_set', 'override_removed', 'grandfathered', 'limit_denied')",
            name="ck_sub_events_type",
        ),
        Index(
            "uq_sub_events_sub_idem",
            "subscription_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_sub_events_sub_created", "subscription_id", text("created_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("account_subscriptions.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    actor_email: Mapped[str] = mapped_column(String(255), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    previous_state: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    new_state: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    subscription: Mapped[AccountSubscription] = relationship(back_populates="events")


class SubscriptionPlanChange(Base):
    __tablename__ = "subscription_plan_changes"
    __table_args__ = (
        Index("ix_sub_plan_change_rest_status", "restaurant_id", "status", "created_at"),
        UniqueConstraint(
            "restaurant_id", "client_request_id", name="uq_sub_plan_change_client_request"
        ),
        CheckConstraint(
            "from_plan IN ('starter', 'professional', 'enterprise')",
            name="ck_sub_plan_change_from",
        ),
        CheckConstraint(
            "to_plan IN ('starter', 'professional', 'enterprise')",
            name="ck_sub_plan_change_to",
        ),
        CheckConstraint(
            "status IN ('scheduled', 'blocked_excess', 'applied', 'cancelled')",
            name="ck_sub_plan_change_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("account_subscriptions.id", ondelete="CASCADE"), nullable=False
    )
    from_plan: Mapped[str] = mapped_column(String(32), nullable=False)
    to_plan: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="scheduled")
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    excess_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    resolution: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    actor_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    client_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class SubscriptionAddOnCatalog(Base):
    """Paid subscription add-ons; distinct from menu-item add-ons."""

    __tablename__ = "subscription_add_on_catalog"
    __table_args__ = (
        UniqueConstraint("code", name="uq_sub_addon_catalog_code"),
        CheckConstraint("extra_tables >= 0", name="ck_sub_addon_tables_nonneg"),
        CheckConstraint("extra_outlets >= 0", name="ck_sub_addon_outlets_nonneg"),
        CheckConstraint(
            "price_minor IS NULL OR price_minor >= 0", name="ck_sub_addon_price_nonneg"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    extra_tables: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extra_outlets: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    features: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    price_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class RestaurantSubscriptionAddOn(Base):
    __tablename__ = "restaurant_subscription_add_ons"
    __table_args__ = (
        Index("ix_rest_sub_addon_rest_status", "restaurant_id", "status", "created_at"),
        UniqueConstraint(
            "restaurant_id", "client_request_id", name="uq_rest_sub_addon_client_request"
        ),
        CheckConstraint("quantity > 0", name="ck_rest_sub_addon_quantity_positive"),
        CheckConstraint(
            "status IN ('requested', 'active', 'rejected', 'cancelled', 'expired')",
            name="ck_rest_sub_addon_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("account_subscriptions.id", ondelete="CASCADE"), nullable=False
    )
    catalog_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subscription_add_on_catalog.id", ondelete="RESTRICT"),
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="requested")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    requested_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    activated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    activated_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    activation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    catalog: Mapped[SubscriptionAddOnCatalog] = relationship()


class SubscriptionInvoice(Base):
    """Manual/offline subscription invoice, distinct from guest-order Bill."""

    __tablename__ = "subscription_invoices"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id", name="uq_sub_invoice_rest_id"),
        UniqueConstraint("restaurant_id", "invoice_number", name="uq_sub_invoice_rest_number"),
        UniqueConstraint(
            "restaurant_id", "client_request_id", name="uq_sub_invoice_client_request"
        ),
        Index("ix_sub_invoice_rest_status", "restaurant_id", "status", "created_at"),
        CheckConstraint(
            "status IN ('draft', 'issued', 'partially_paid', 'paid', 'void', 'overdue')",
            name="ck_sub_invoice_status",
        ),
        CheckConstraint("subtotal_minor >= 0", name="ck_sub_invoice_subtotal_nonneg"),
        CheckConstraint("tax_total_minor >= 0", name="ck_sub_invoice_tax_nonneg"),
        CheckConstraint("total_minor >= 0", name="ck_sub_invoice_total_nonneg"),
        CheckConstraint("paid_minor >= 0", name="ck_sub_invoice_paid_nonneg"),
        CheckConstraint("paid_minor <= total_minor", name="ck_sub_invoice_paid_lte_total"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("account_subscriptions.id", ondelete="CASCADE"), nullable=False
    )
    invoice_number: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    subtotal_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tax_total_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    paid_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    period_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    period_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    client_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    line_items: Mapped[list["SubscriptionInvoiceLineItem"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="SubscriptionInvoiceLineItem.created_at"
    )
    payments: Mapped[list["SubscriptionInvoicePayment"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="SubscriptionInvoicePayment.recorded_at"
    )


class SubscriptionInvoiceLineItem(Base):
    __tablename__ = "subscription_invoice_line_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "invoice_id"],
            ["subscription_invoices.restaurant_id", "subscription_invoices.id"],
            name="fk_sub_invoice_item_rest_invoice",
            ondelete="CASCADE",
        ),
        Index("ix_sub_invoice_item_rest_invoice", "restaurant_id", "invoice_id"),
        CheckConstraint("quantity > 0", name="ck_sub_invoice_item_quantity_positive"),
        CheckConstraint("unit_amount_minor >= 0", name="ck_sub_invoice_item_unit_nonneg"),
        CheckConstraint(
            "tax_bps >= 0 AND tax_bps <= 10000", name="ck_sub_invoice_item_tax_bps"
        ),
        CheckConstraint("tax_minor >= 0", name="ck_sub_invoice_item_tax_nonneg"),
        CheckConstraint("total_minor >= 0", name="ck_sub_invoice_item_total_nonneg"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    tax_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tax_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_minor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    invoice: Mapped[SubscriptionInvoice] = relationship(back_populates="line_items")


class SubscriptionInvoicePayment(Base):
    __tablename__ = "subscription_invoice_payments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "invoice_id"],
            ["subscription_invoices.restaurant_id", "subscription_invoices.id"],
            name="fk_sub_invoice_payment_rest_invoice",
            ondelete="CASCADE",
        ),
        Index("ix_sub_invoice_payment_rest_invoice", "restaurant_id", "invoice_id", "recorded_at"),
        UniqueConstraint(
            "restaurant_id", "client_request_id", name="uq_sub_invoice_payment_client_request"
        ),
        CheckConstraint("amount_minor > 0", name="ck_sub_invoice_payment_amount_positive"),
        CheckConstraint(
            "method IN ('cash', 'upi_offline', 'card_pos', 'other')",
            name="ck_sub_invoice_payment_method",
        ),
        CheckConstraint(
            "status IN ('recorded', 'voided')", name="ck_sub_invoice_payment_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="recorded")
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    recorded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    recorded_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    invoice: Mapped[SubscriptionInvoice] = relationship(back_populates="payments")
