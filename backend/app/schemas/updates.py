"""Schemas for universal multi-format ingestion, identity matching, menu comparison, and change application."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field

from backend.app.schemas.extraction import ExtractionReport
from backend.app.schemas.menu import (
    AddOnGroup,
    AllergenInfo,
    AvailabilityStatus,
    ComboComponentGroup,
    DietaryType,
    MenuItem,
    NonNegativePrice,
    PriceVariant,
    RestaurantMenu,
    SourceReference,
)


class IngestionMode(str, Enum):
    CREATE_NEW = "create_new"
    MERGE_UPDATE = "merge_update"
    FULL_REPLACEMENT = "full_replacement"


class ColumnMappingPreview(BaseModel):
    """Returned when spreadsheet/CSV columns are ambiguous and need user confirmation."""

    filename: str
    headers: list[str]
    suggested_mapping: dict[str, str] = Field(default_factory=dict)
    ambiguous_fields: dict[str, list[str]] = Field(default_factory=dict)
    unmapped_columns: list[str] = Field(default_factory=list)
    sample_rows: list[dict[str, str]] = Field(default_factory=list)
    requires_confirmation: bool = False


class UniversalIngestionResult(BaseModel):
    """Output of a format-independent ingestion run across one or more inputs."""

    mode: IngestionMode
    draft_menu: RestaurantMenu
    report: ExtractionReport
    mapping_previews: list[ColumnMappingPreview] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    rejected_files: dict[str, str] = Field(default_factory=dict)


class ChangeType(str, Enum):
    NEW_ITEM = "new_item"
    MODIFIED_ITEM = "modified_item"
    UNCHANGED_ITEM = "unchanged_item"
    REMOVAL_CANDIDATE = "removal_candidate"
    AMBIGUOUS_MATCH = "ambiguous_match"
    CONFLICT = "conflict"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ResolutionAction(str, Enum):
    SELECT_EXISTING = "select_existing"
    CREATE_DISTINCT = "create_distinct"
    REJECT = "reject"


class FieldChange(BaseModel):
    """Represents a single field-level diff with provenance."""

    field_path: str
    previous_value: Any = None
    proposed_value: Any = None
    affected_item_id: str
    source: SourceReference | None = None
    explicitly_cleared: bool = False


class MenuChangeItem(BaseModel):
    """A single proposed change in a MenuChangeSet."""

    change_id: str = Field(..., min_length=1)
    change_type: ChangeType
    item_id: str | None = None
    existing_item_id: str | None = None
    proposed_item: MenuItem | None = None
    target_category_name: str | None = None
    target_subcategory_name: str | None = None
    field_changes: list[FieldChange] = Field(default_factory=list)
    candidate_item_ids: list[str] = Field(default_factory=list)
    reason: str = ""
    source: SourceReference | None = None
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    resolution_action: ResolutionAction | None = None
    resolved_existing_item_id: str | None = None


class MenuChangeSet(BaseModel):
    """Structured diff between an existing RestaurantMenu and an incoming draft."""

    change_set_id: str = Field(..., min_length=1)
    restaurant_id: str = Field(..., min_length=1)
    base_currency: str = Field(default="INR", min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    mode: IngestionMode
    base_revision: int = Field(..., ge=1)
    base_content_hash: str = Field(..., min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    changes: list[MenuChangeItem] = Field(default_factory=list)
    applied: bool = False
    applied_at: datetime | None = None
    applied_result_hash: str | None = None


class ChangeApplicationResult(BaseModel):
    """Result of previewing or applying a MenuChangeSet."""

    success: bool
    preview_only: bool = False
    already_applied: bool = False
    applied_count: int = 0
    rejected_count: int = 0
    skipped_count: int = 0
    new_menu: RestaurantMenu | None = None
    error: str | None = None


# --- Typed Manual Update Operations (zero LLM calls) ---


class CreateItemOp(BaseModel):
    op_type: Literal["create_item"] = "create_item"
    category_name: str = Field(..., min_length=1)
    subcategory_name: str | None = None
    item: MenuItem


class UpdatePriceOp(BaseModel):
    op_type: Literal["update_price"] = "update_price"
    item_id: str = Field(..., min_length=1)
    new_price: NonNegativePrice
    variant_id: str | None = None
    note: str | None = None


class ChangeAvailabilityOp(BaseModel):
    op_type: Literal["change_availability"] = "change_availability"
    item_id: str = Field(..., min_length=1)
    availability: AvailabilityStatus
    note: str | None = None


class RenameItemOp(BaseModel):
    op_type: Literal["rename_item"] = "rename_item"
    item_id: str = Field(..., min_length=1)
    new_original_name: str = Field(..., min_length=1)
    new_normalised_name: str | None = None
    note: str | None = None


class MoveCategoryOp(BaseModel):
    op_type: Literal["move_category"] = "move_category"
    item_id: str = Field(..., min_length=1)
    target_category_name: str = Field(..., min_length=1)
    target_subcategory_name: str | None = None
    note: str | None = None


class EditVariantsOp(BaseModel):
    op_type: Literal["edit_variants"] = "edit_variants"
    item_id: str = Field(..., min_length=1)
    price_variants: list[PriceVariant]
    note: str | None = None


class EditAddOnsOp(BaseModel):
    op_type: Literal["edit_addons"] = "edit_addons"
    item_id: str = Field(..., min_length=1)
    addon_groups: list[AddOnGroup]
    note: str | None = None


class EditCombosOp(BaseModel):
    op_type: Literal["edit_combos"] = "edit_combos"
    item_id: str = Field(..., min_length=1)
    is_combo: bool = True
    combo_components: list[ComboComponentGroup]
    note: str | None = None


class ArchiveItemOp(BaseModel):
    op_type: Literal["archive_item"] = "archive_item"
    item_id: str = Field(..., min_length=1)
    note: str | None = None


class RestoreItemOp(BaseModel):
    op_type: Literal["restore_item"] = "restore_item"
    item_id: str = Field(..., min_length=1)
    availability: AvailabilityStatus | None = None
    note: str | None = None


class UpdateItemDetailsOp(BaseModel):
    op_type: Literal["update_item_details"] = "update_item_details"
    item_id: str = Field(..., min_length=1)
    description: str | None = None
    portion_size: str | None = None
    dietary_type: DietaryType | None = None
    ingredients: list[str] | None = None
    allergen_info: AllergenInfo | None = None
    explicitly_cleared_fields: list[str] = Field(default_factory=list)
    note: str | None = None


ManualUpdateOp = Annotated[
    Union[
        CreateItemOp,
        UpdatePriceOp,
        ChangeAvailabilityOp,
        RenameItemOp,
        MoveCategoryOp,
        EditVariantsOp,
        EditAddOnsOp,
        EditCombosOp,
        ArchiveItemOp,
        RestoreItemOp,
        UpdateItemDetailsOp,
    ],
    Field(discriminator="op_type"),
]
