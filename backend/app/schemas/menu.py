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


class AmbiguityType(str, Enum):
    UNCLEAR_TEXT = "unclear_text"
    AMBIGUOUS_PRICE = "ambiguous_price"
    INCOMPLETE_INFO = "incomplete_info"
    POTENTIAL_DUPLICATE = "potential_duplicate"
    MISSING_ALLERGENS = "missing_allergens"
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
    """An optional or surchargeable modifier (e.g., extra cheese, flavoured iced tea)."""

    addon_id: str = Field(..., min_length=1)
    original_name: str = Field(..., min_length=1)
    normalised_name: str = Field(..., min_length=1)
    price_delta: NonNegativePrice = Decimal("0")
    dietary_type: DietaryType = DietaryType.UNKNOWN
    availability: AvailabilityStatus = AvailabilityStatus.UNKNOWN


class AddOnGroup(BaseModel):
    """A group of add-on options with selection bounds."""

    group_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    min_selections: int = Field(default=0, ge=0)
    max_selections: int | None = Field(default=None, ge=1)
    options: list[AddOnOption] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_bounds(self) -> AddOnGroup:
        if self.max_selections is not None and self.max_selections < self.min_selections:
            raise ValueError("max_selections cannot be less than min_selections.")
        return self


class ComboOption(BaseModel):
    """A selectable choice inside a combo component group (e.g., Rice vs Noodles, Milkshake flavour)."""

    option_id: str = Field(..., min_length=1)
    original_name: str = Field(..., min_length=1)
    normalised_name: str = Field(..., min_length=1)
    price_delta: NonNegativePrice = Decimal("0")
    dietary_type: DietaryType = DietaryType.UNKNOWN
    preparation: str | None = None


class ComboComponentGroup(BaseModel):
    """A selectable component slot in a combo meal."""

    group_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    min_selections: int = Field(default=1, ge=0)
    max_selections: int | None = Field(default=1, ge=1)
    options: list[ComboOption] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _validate_bounds(self) -> ComboComponentGroup:
        if self.max_selections is not None and self.max_selections < self.min_selections:
            raise ValueError("max_selections cannot be less than min_selections.")
        return self


class MenuItem(BaseModel):
    """Universal menu item supporting variants, combos, add-ons, and provenance."""

    item_id: str = Field(..., min_length=1)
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

    source: SourceReference
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)
    ai_inferred_profile: AIInferredProfile | None = None

    @model_validator(mode="after")
    def _validate_combo_structure(self) -> MenuItem:
        if self.combo_components and not self.is_combo:
            self.is_combo = True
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

    categories: list[MenuCategory] = Field(default_factory=list)
    ambiguities: list[AmbiguityFlag] = Field(default_factory=list)
    potential_duplicates: list[DuplicateCandidate] = Field(default_factory=list)

    extracted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reviewed_at: datetime | None = None
    reviewed_by: str | None = None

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
                for item in sub.items:
                    if item.item_id in seen_item_ids:
                        raise ValueError(f"Duplicate item_id detected: '{item.item_id}'")
                    seen_item_ids.add(item.item_id)

        return self
