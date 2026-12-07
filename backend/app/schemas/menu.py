"""Universal, database-independent Pydantic schemas for Palate menus."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, model_validator


def _validate_non_negative_decimal(value: Decimal) -> Decimal:
    if not value.is_finite():
        raise ValueError("Price must be a finite decimal number.")
    if value < Decimal("0"):
        raise ValueError("Price cannot be negative.")
    return value


NonNegativePrice = Annotated[Decimal, AfterValidator(_validate_non_negative_decimal)]


class TaxStatus(str, Enum):
    UNKNOWN = "unknown"
    INCLUDED = "included"
    EXCLUDED = "excluded"


class DietaryType(str, Enum):
    VEG = "veg"
    NON_VEG = "non_veg"
    EGG = "egg"
    VEGAN = "vegan"
    JAIN = "jain"
    UNKNOWN = "unknown"


class AvailabilityStatus(str, Enum):
    UNKNOWN = "unknown"
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    SEASONAL = "seasonal"


class AllergenStatus(str, Enum):
    """Missing allergen info must always be 'unknown', never assumed allergen-free."""

    UNKNOWN = "unknown"
    STATED = "stated"
    NONE_DECLARED = "none_declared"


class VerificationStatus(str, Enum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    FLAGGED = "flagged"
    CORRECTED = "corrected"


class MenuReviewStatus(str, Enum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    REVIEWED = "reviewed"


class IdOrigin(str, Enum):
    PERSISTENT = "persistent"
    EXTRACTION_GENERATED = "extraction_generated"


class AmbiguityType(str, Enum):
    UNCLEAR_TEXT = "unclear_text"
    AMBIGUOUS_PRICE = "ambiguous_price"
    INCOMPLETE_INFO = "incomplete_info"
    POTENTIAL_DUPLICATE = "potential_duplicate"
    MISSING_ALLERGENS = "missing_allergens"
    FAILED_EXTRACTION = "failed_extraction"
    OTHER = "other"


class SourceReference(BaseModel):
    """Tracks where a menu element was observed on the source menu."""

    image_filename: str = Field(..., min_length=1)
    page_number: int = Field(..., ge=1)
    raw_text_snippet: str | None = None


class FieldProvenance(BaseModel):
    """Field-level provenance and verification state."""

    source: SourceReference | None = None
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    inferred_by_ai: bool = False
    notes: str | None = None


class AllergenInfo(BaseModel):
    """Explicitly separates unknown allergens from restaurant-declared allergens."""

    status: AllergenStatus = AllergenStatus.UNKNOWN
    declared_allergens: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_allergen_consistency(self) -> AllergenInfo:
        if self.declared_allergens and self.status == AllergenStatus.UNKNOWN:
            self.status = AllergenStatus.STATED
        return self


class AIInferredProfile(BaseModel):
    """AI-inferred culinary metadata kept strictly separate from verified menu facts."""

    taste_notes: list[str] = Field(default_factory=list)
    spice_level_guess: str | None = None
    dietary_guess: DietaryType | None = None
    disclaimer: str = "AI-inferred; not restaurant-verified"


class PriceVariant(BaseModel):
    """Represents a distinct priced option (portion, preparation, or dietary variant)."""

    variant_id: str = Field(..., min_length=1)
    label: str = Field(..., min_length=1)
    price: NonNegativePrice
    portion_size: str | None = None
    preparation: str | None = None
    dietary_type: DietaryType | None = None
    is_default: bool = False


class AddOnOption(BaseModel):
    """An optional or surchargeable modifier.

    `price_delta=None` indicates an unknown/unstated charge;
    `price_delta=Decimal("0")` indicates an explicitly free add-on.
    """

    addon_id: str = Field(..., min_length=1)
    original_name: str = Field(..., min_length=1)
    normalised_name: str = Field(..., min_length=1)
    price_delta: NonNegativePrice | None = None
    dietary_type: DietaryType = DietaryType.UNKNOWN
    availability: AvailabilityStatus = AvailabilityStatus.UNKNOWN


class AddOnGroup(BaseModel):
    """A group of add-on options with selection bounds and unique addon_ids."""

    group_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    min_selections: int = Field(default=0, ge=0)
    max_selections: int | None = Field(default=None, ge=1)
    options: list[AddOnOption] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_group(self) -> AddOnGroup:
        if self.max_selections is not None and self.max_selections < self.min_selections:
            raise ValueError("max_selections cannot be less than min_selections.")
        seen_addon_ids: set[str] = set()
        for opt in self.options:
            if opt.addon_id in seen_addon_ids:
                raise ValueError(f"Duplicate addon_id '{opt.addon_id}' in group '{self.group_id}'.")
            seen_addon_ids.add(opt.addon_id)
        return self


class ComboOption(BaseModel):
    """A selectable choice inside a combo component group (e.g., Rice vs Noodles, Milkshake flavour)."""

    option_id: str = Field(..., min_length=1)
    original_name: str = Field(..., min_length=1)
    normalised_name: str = Field(..., min_length=1)
    price_delta: NonNegativePrice | None = Decimal("0")
    dietary_type: DietaryType = DietaryType.UNKNOWN
    preparation: str | None = None


class ComboComponentGroup(BaseModel):
    """A selectable component slot in a combo meal with unique option_ids."""

    group_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    min_selections: int = Field(default=1, ge=0)
    max_selections: int | None = Field(default=1, ge=1)
    options: list[ComboOption] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _validate_group(self) -> ComboComponentGroup:
        if self.max_selections is not None and self.max_selections < self.min_selections:
            raise ValueError("max_selections cannot be less than min_selections.")
        seen_option_ids: set[str] = set()
        for opt in self.options:
            if opt.option_id in seen_option_ids:
                raise ValueError(f"Duplicate option_id '{opt.option_id}' in combo group '{self.group_id}'.")
            seen_option_ids.add(opt.option_id)
        return self


class MenuItem(BaseModel):
    """Universal menu item supporting variants, combos, add-ons, and provenance."""

    item_id: str = Field(..., min_length=1)
    id_origin: IdOrigin = IdOrigin.EXTRACTION_GENERATED
    original_name: str = Field(..., min_length=1)
    normalised_name: str = Field(..., min_length=1)
    description: str | None = None

    base_price: NonNegativePrice | None = None
    price_variants: list[PriceVariant] = Field(default_factory=list)
    portion_size: str | None = None

    dietary_type: DietaryType = DietaryType.UNKNOWN
    preparation_variants: list[str] = Field(default_factory=list)

    is_combo: bool = False
    combo_components: list[ComboComponentGroup] = Field(default_factory=list)
    addon_groups: list[AddOnGroup] = Field(default_factory=list)

    ingredients: list[str] = Field(default_factory=list)
    allergen_info: AllergenInfo = Field(default_factory=AllergenInfo)
    availability: AvailabilityStatus = AvailabilityStatus.UNKNOWN
    is_archived: bool = False

    source: SourceReference
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)
    explicitly_cleared_fields: list[str] = Field(default_factory=list)
    ai_inferred_profile: AIInferredProfile | None = None

    @model_validator(mode="after")
    def _validate_item(self) -> MenuItem:
        if self.combo_components and not self.is_combo:
            self.is_combo = True

        seen_variant_ids: set[str] = set()
        for variant in self.price_variants:
            if variant.variant_id in seen_variant_ids:
                raise ValueError(f"Duplicate variant_id '{variant.variant_id}' in item '{self.item_id}'.")
            seen_variant_ids.add(variant.variant_id)

        seen_addon_group_ids: set[str] = set()
        for grp in self.addon_groups:
            if grp.group_id in seen_addon_group_ids:
                raise ValueError(f"Duplicate addon group_id '{grp.group_id}' in item '{self.item_id}'.")
            seen_addon_group_ids.add(grp.group_id)

        seen_combo_group_ids: set[str] = set()
        for grp in self.combo_components:
            if grp.group_id in seen_combo_group_ids:
                raise ValueError(f"Duplicate combo group_id '{grp.group_id}' in item '{self.item_id}'.")
            seen_combo_group_ids.add(grp.group_id)

        return self


class MenuSubcategory(BaseModel):
    """Optional nested subcategory within a menu category."""

    subcategory_id: str = Field(..., min_length=1)
    original_name: str = Field(..., min_length=1)
    normalised_name: str = Field(..., min_length=1)
    display_order: int = Field(default=0, ge=0)
    items: list[MenuItem] = Field(default_factory=list)
    source: SourceReference | None = None


class MenuCategory(BaseModel):
    """Top-level menu category."""

    category_id: str = Field(..., min_length=1)
    original_name: str = Field(..., min_length=1)
    normalised_name: str = Field(..., min_length=1)
    display_order: int = Field(default=0, ge=0)
    items: list[MenuItem] = Field(default_factory=list)
    subcategories: list[MenuSubcategory] = Field(default_factory=list)
    source: SourceReference | None = None

    @model_validator(mode="after")
    def _validate_subcategories(self) -> MenuCategory:
        seen_sub_ids: set[str] = set()
        for sub in self.subcategories:
            if sub.subcategory_id in seen_sub_ids:
                raise ValueError(
                    f"Duplicate subcategory_id '{sub.subcategory_id}' in category '{self.category_id}'."
                )
            seen_sub_ids.add(sub.subcategory_id)
        return self


class AmbiguityFlag(BaseModel):
    """Flags unclear text, ambiguous prices, or incomplete information for manual review."""

    flag_id: str = Field(..., min_length=1)
    item_id: str | None = None
    field_path: str = Field(..., min_length=1)
    issue_type: AmbiguityType
    description: str = Field(..., min_length=1)
    source: SourceReference | None = None
    resolved: bool = False
    resolution_note: str | None = None


class DuplicateCandidate(BaseModel):
    """Records potential duplicate items across pages without auto-merging them."""

    item_id_a: str = Field(..., min_length=1)
    item_id_b: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)
    similarity_score: float | None = Field(default=None, ge=0.0, le=1.0)
    resolved: bool = False


class RestaurantMenu(BaseModel):
    """Root universal menu document."""

    restaurant_id: str = Field(..., min_length=1)
    restaurant_name: str = Field(..., min_length=1)
    currency: str = Field(default="INR", min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    tax_status: TaxStatus = TaxStatus.UNKNOWN
    review_status: MenuReviewStatus = MenuReviewStatus.DRAFT
    extraction_complete: bool = True
    failed_pages: list[int] = Field(default_factory=list)

    categories: list[MenuCategory] = Field(default_factory=list)
    ambiguities: list[AmbiguityFlag] = Field(default_factory=list)
    potential_duplicates: list[DuplicateCandidate] = Field(default_factory=list)

    extracted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reviewed_at: datetime | None = None
    reviewed_by: str | None = None
    revision: int = Field(default=1, ge=1)

    def compute_content_hash(self) -> str:
        """Compute deterministic SHA-256 content hash for stale change-set detection."""
        import hashlib

        payload = self.model_dump_json(exclude={"extracted_at", "reviewed_at"})
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @property
    def is_eligible_for_publication(self) -> bool:
        """A menu is only publishable when extraction succeeded completely, all ambiguities are resolved, and it is reviewed."""
        return (
            self.extraction_complete
            and not self.failed_pages
            and self.review_status == MenuReviewStatus.REVIEWED
            and all(flag.resolved for flag in self.ambiguities)
        )

    def all_items(self) -> list[MenuItem]:
        """Return a flat list of all items across categories and subcategories."""
        items: list[MenuItem] = []
        for cat in self.categories:
            items.extend(cat.items)
            for sub in cat.subcategories:
                items.extend(sub.items)
        return items

    @model_validator(mode="after")
    def _validate_unique_ids(self) -> RestaurantMenu:
        seen_category_ids: set[str] = set()
        seen_subcategory_ids: set[str] = set()
        seen_item_ids: set[str] = set()

        for cat in self.categories:
            if cat.category_id in seen_category_ids:
                raise ValueError(f"Duplicate category_id detected: '{cat.category_id}'")
            seen_category_ids.add(cat.category_id)

            for item in cat.items:
                if item.item_id in seen_item_ids:
                    raise ValueError(f"Duplicate item_id detected: '{item.item_id}'")
                seen_item_ids.add(item.item_id)

            for sub in cat.subcategories:
                if sub.subcategory_id in seen_subcategory_ids:
                    raise ValueError(f"Duplicate subcategory_id detected: '{sub.subcategory_id}'")
                seen_subcategory_ids.add(sub.subcategory_id)

                for item in sub.items:
                    if item.item_id in seen_item_ids:
                        raise ValueError(f"Duplicate item_id detected: '{item.item_id}'")
                    seen_item_ids.add(item.item_id)

        if self.failed_pages and self.extraction_complete:
            self.extraction_complete = False

        return self
