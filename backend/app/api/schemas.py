"""API request and response schemas for Palate v1."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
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


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class RecoverPasswordRequest(BaseModel):
    email: str


class UserProfileResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None = None
    is_active: bool


# --- Restaurants ---


class RestaurantCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    slug: str = Field(..., min_length=2, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    currency: str = Field(default="INR", min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    branding_metadata: dict[str, Any] = Field(default_factory=dict)


class RestaurantUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    currency: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    branding_metadata: dict[str, Any] | None = None


class RestaurantResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    currency: str
    timezone: str
    status: str
    branding_metadata: dict[str, Any] = Field(default_factory=dict)
    role: str | None = None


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
    branding_metadata: dict[str, Any] = Field(default_factory=dict)


class PublicMenuResponse(BaseModel):
    restaurant: PublicRestaurantResponse
    menu_id: uuid.UUID
    menu_name: str
    currency: str
    revision_number: int = 1
    published_at: datetime | None = None
    categories: list[PublicCategoryResponse] = Field(default_factory=list)
