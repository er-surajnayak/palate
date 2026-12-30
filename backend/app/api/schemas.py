"""API request and response schemas for Palate v1."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field

from backend.app.schemas.menu import (
    AddOnGroup,
    AllergenInfo,
    AvailabilityStatus,
    ComboComponentGroup,
    DietaryType,
    PriceVariant,
    RestaurantMenu,
)
from backend.app.schemas.updates import (
    ManualUpdateOp,
    MenuChangeSet,
    ResolutionAction,
)


class ErrorResponse(BaseModel):
    error: str
    detail: Any = None
    request_id: str | None = None


class HealthResponse(BaseModel):
    status: str
    service: str = "palate-api"
    database: str | None = None


# --- Auth ---


class SignUpRequest(BaseModel):
    email: str
    password: str = Field(..., min_length=8)
    full_name: str | None = None
    redirect_to: str | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class RecoverPasswordRequest(BaseModel):
    email: str
    redirect_to: str | None = None


class UserProfileResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None = None
    is_active: bool
    account_role: str = "standard"


class KitchenManagerCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=255)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)


class KitchenManagerResetPasswordRequest(BaseModel):
    password: str = Field(..., min_length=8, max_length=128)


class KitchenManagerResponse(BaseModel):
    user_id: uuid.UUID
    restaurant_id: uuid.UUID
    email: str
    full_name: str | None = None
    is_active: bool
    role: str = "chef"
    created_at: datetime
    updated_at: datetime


# --- Restaurants ---


class RestaurantCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    slug: str = Field(..., min_length=2, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    currency: str = Field(default="INR", min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=2000)
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=255)
    website: str | None = Field(default=None, max_length=512)
    cuisine_types: list[str] = Field(default_factory=list)
    operating_hours: dict[str, Any] = Field(default_factory=dict)
    branding_metadata: dict[str, Any] = Field(default_factory=dict)


class RestaurantUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    currency: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    status: Literal["active", "inactive", "archived"] | None = None
    description: str | None = Field(default=None, max_length=2000)
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=255)
    website: str | None = Field(default=None, max_length=512)
    cuisine_types: list[str] | None = None
    operating_hours: dict[str, Any] | None = None
    branding_metadata: dict[str, Any] | None = None


class RestaurantResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    currency: str
    timezone: str
    status: str
    description: str | None = None
    address: str | None = None
    city: str | None = None
    country: str | None = None
    phone: str | None = None
    email: str | None = None
    website: str | None = None
    cuisine_types: list[str] = Field(default_factory=list)
    operating_hours: dict[str, Any] = Field(default_factory=dict)
    logo_url: str | None = None
    cover_url: str | None = None
    branding_metadata: dict[str, Any] = Field(default_factory=dict)
    role: str | None = None
    menu_publication_status: str = "none"
    menu_item_count: int = 0
    table_count: int = 0
    active_qr_count: int = 0


class MembershipResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    user_id: uuid.UUID
    email: str | None = None
    role: str


# --- Menus & Revisions ---


class MenuCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)


class MenuResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    name: str
    current_draft_revision_id: uuid.UUID | None = None
    current_published_revision_id: uuid.UUID | None = None
    status: str


class RevisionSummaryResponse(BaseModel):
    id: uuid.UUID
    menu_id: uuid.UUID
    revision_number: int
    parent_revision_id: uuid.UUID | None = None
    content_hash: str
    review_status: str
    change_reason: str | None = None
    created_at: datetime


class RevisionDetailResponse(RevisionSummaryResponse):
    snapshot: RestaurantMenu


class ManualUpdateRequest(BaseModel):
    expected_revision_number: int = Field(..., ge=1)
    operations: list[ManualUpdateOp] = Field(..., min_length=1)
    change_reason: str = "Manual update"


class ReviewApproveRequest(BaseModel):
    allow_unresolved_ambiguities: bool = False


class RollbackRequest(BaseModel):
    target_revision_id: uuid.UUID
    publish: bool = True


class AvailabilityUpdateItem(BaseModel):
    item_id: str = Field(..., min_length=1)
    availability: AvailabilityStatus


class ScopedAvailabilityPublishRequest(BaseModel):
    updates: list[AvailabilityUpdateItem] = Field(..., min_length=1)


class ChefMenuItemResponse(BaseModel):
    """Price-free published-menu projection for Kitchen Manager sold-out (K17).

    Deliberately carries no price/cost fields, matching the chef order
    projection rule: kitchen sees dish identity and availability only.
    """

    menu_id: uuid.UUID
    item_id: str
    name: str
    category_name: str | None = None
    availability: AvailabilityStatus


class AuditLogResponse(BaseModel):
    id: uuid.UUID
    action: str
    actor: str
    revision_id: uuid.UUID | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class DevLoginRequest(BaseModel):
    email: str
    full_name: str | None = None


# --- Ingestion Jobs ---


class IngestionJobResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    menu_id: uuid.UUID | None = None
    mode: str
    status: str
    source_filenames: list[str]
    extraction_metrics: dict[str, Any] = Field(default_factory=dict)
    validation_results: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    error_message: str | None = None
    attempt_count: int
    resulting_revision_id: uuid.UUID | None = None
    resulting_change_set_id: uuid.UUID | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ColumnMappingResumeRequest(BaseModel):
    column_mappings: dict[str, dict[str, str]]


# --- Change Sets ---


class ChangeSetRecordResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    menu_id: uuid.UUID
    base_revision_number: int
    base_content_hash: str
    mode: str
    applied: bool
    resulting_revision_id: uuid.UUID | None = None
    change_set: MenuChangeSet


class ResolveConflictRequest(BaseModel):
    action: ResolutionAction
    selected_existing_item_id: str | None = None


# --- Public Customer Responses (strictly excludes drafts, audit logs, internal metadata) ---


class PublicMenuItemResponse(BaseModel):
    item_id: str
    name: str
    description: str | None = None
    base_price: Decimal | None = None
    price_variants: list[PriceVariant] = Field(default_factory=list)
    portion_size: str | None = None
    dietary_type: DietaryType
    is_combo: bool
    combo_components: list[ComboComponentGroup] = Field(default_factory=list)
    addon_groups: list[AddOnGroup] = Field(default_factory=list)
    ingredients: list[str] = Field(default_factory=list)
    allergen_info: AllergenInfo
    availability: AvailabilityStatus


class PublicSubcategoryResponse(BaseModel):
    subcategory_id: str
    name: str
    items: list[PublicMenuItemResponse] = Field(default_factory=list)


class PublicCategoryResponse(BaseModel):
    category_id: str
    name: str
    items: list[PublicMenuItemResponse] = Field(default_factory=list)
    subcategories: list[PublicSubcategoryResponse] = Field(default_factory=list)


class PublicRestaurantResponse(BaseModel):
    name: str
    slug: str
    currency: str
    timezone: str
    description: str | None = None
    address: str | None = None
    city: str | None = None
    country: str | None = None
    phone: str | None = None
    email: str | None = None
    website: str | None = None
    cuisine_types: list[str] = Field(default_factory=list)
    operating_hours: dict[str, Any] = Field(default_factory=dict)
    logo_url: str | None = None
    cover_url: str | None = None
    branding_metadata: dict[str, Any] = Field(default_factory=dict)


class PublicMenuResponse(BaseModel):
    restaurant: PublicRestaurantResponse
    menu_id: uuid.UUID
    menu_name: str
    currency: str
    revision_number: int = 1
    published_at: datetime | None = None
    categories: list[PublicCategoryResponse] = Field(default_factory=list)


# --- Tables & QR ---


class TableCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    section: str | None = Field(default=None, max_length=80)
    capacity: int | None = Field(default=None, ge=1, le=100)
    status: Literal["active", "inactive"] = "active"


class TableBulkCreateRequest(BaseModel):
    count: int = Field(..., ge=1, le=200)
    prefix: str = Field(default="Table", min_length=1, max_length=60)
    starting_number: int = Field(default=1, ge=1, le=9999)
    section: str | None = Field(default=None, max_length=80)
    capacity: int | None = Field(default=None, ge=1, le=100)


class TableUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    section: str | None = Field(default=None, max_length=80)
    capacity: int | None = Field(default=None, ge=1, le=100)
    status: Literal["active", "inactive"] | None = None


class TableBulkActionRequest(BaseModel):
    table_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=200)
    action: Literal["activate", "deactivate", "archive", "set_section"]
    section: str | None = Field(default=None, max_length=80)


class TableResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    public_code: str
    name: str
    section: str | None = None
    capacity: int | None = None
    status: str
    is_archived: bool
    archived_at: datetime | None = None
    sort_order: int
    created_at: datetime
    updated_at: datetime


class QrBulkExportRequest(BaseModel):
    table_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    include_general: bool = True
    format: Literal["png", "svg", "pdf"] = "png"
    fg_color: str = Field(default="#161616", pattern=r"^#[0-9A-Fa-f]{6}$")
    bg_color: str = Field(default="#FFFFFF", pattern=r"^#[0-9A-Fa-f]{6}$")
    show_logo: bool = True
    show_palate_brand: bool = True
    base_url: str | None = Field(default=None, max_length=512)


class PublicTableResolutionResponse(BaseModel):
    public_code: str
    table_id: uuid.UUID | None = None
    table_name: str | None = None
    section: str | None = None
    status: Literal["active", "inactive", "archived", "invalid"]


class PublicEventCreateRequest(BaseModel):
    event_type: Literal["qr_landing", "menu_view"]
    anonymous_session_id: str = Field(..., min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    table_public_code: str | None = Field(default=None, max_length=32)
    menu_id: uuid.UUID | None = None


class PublicEventResponse(BaseModel):
    recorded: bool = True
    event_id: uuid.UUID


class TableAnalyticsSummary(BaseModel):
    table_id: uuid.UUID | None = None
    table_name: str
    table_public_code: str | None = None
    section: str | None = None
    is_archived: bool = False
    qr_visits: int = 0
    menu_views: int = 0
    unique_sessions: int = 0
    last_visit_at: datetime | None = None


class DailyAnalyticsPoint(BaseModel):
    date: str
    qr_visits: int = 0
    menu_views: int = 0
    unique_sessions: int = 0


class RestaurantAnalyticsSummaryResponse(BaseModel):
    restaurant_id: uuid.UUID
    window_days: int
    total_qr_visits: int
    total_menu_views: int
    unique_sessions: int
    active_tables_count: int
    table_breakdown: list[TableAnalyticsSummary] = Field(default_factory=list)
    daily_series: list[DailyAnalyticsPoint] = Field(default_factory=list)
    disclaimer: str = (
        "Privacy-conscious QR engagement signals (visits and menu views). "
        "Does not represent completed orders, physical footfall, or revenue."
    )
