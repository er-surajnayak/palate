"""Schemas for per-page AI extraction and structured extraction reporting."""

from __future__ import annotations

from datetime import datetime, timezone
from pydantic import BaseModel, Field, field_validator

from backend.app.schemas.menu import (
    AmbiguityFlag,
    DuplicateCandidate,
    MenuCategory,
    TaxStatus,
)


_CURRENCY_ALIASES: dict[str, str] = {
    "RS": "INR",
    "RS.": "INR",
    "₹": "INR",
    "INR": "INR",
    "USD": "USD",
    "$": "USD",
    "EUR": "EUR",
    "€": "EUR",
    "GBP": "GBP",
    "£": "GBP",
}


class PageExtractionResult(BaseModel):
    """Structured output schema expected from the multimodal extractor for a single menu page."""

    page_number: int = Field(..., ge=1)
    image_filename: str = Field(..., min_length=1)
    detected_currency: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    detected_tax_status: TaxStatus = TaxStatus.UNKNOWN
    categories: list[MenuCategory] = Field(default_factory=list)
    ambiguities: list[AmbiguityFlag] = Field(default_factory=list)
    page_notes: str | None = None

    @field_validator("detected_currency", mode="before")
    @classmethod
    def _normalise_currency(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip().upper()
            if not cleaned:
                return None
            return _CURRENCY_ALIASES.get(cleaned, cleaned)
        return value


class PageExtractionSummary(BaseModel):
    """Telemetry for a single processed menu page."""

    page_number: int = Field(..., ge=1)
    image_filename: str
    status: str  # "success" | "failed"
    cache_hit: bool = False
    attempts: int = Field(default=1, ge=1)
    categories_extracted: int = 0
    subcategories_extracted: int = 0
    items_extracted: int = 0
    ambiguities_flagged: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    error_message: str | None = None


class ExtractionReport(BaseModel):
    """Structured extraction and validation report for an ingestion run."""

    restaurant_id: str
    restaurant_name: str
    model_name: str
    prompt_version: str = "v2"
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None
    duration_seconds: float | None = None

    total_pages: int = 0
    pages_succeeded: int = 0
    pages_failed: int = 0
    extraction_complete: bool = True
    api_calls: int = 0
    cache_hits: int = 0

    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_tokens: int = 0

    total_categories: int = 0
    total_subcategories: int = 0
    total_items: int = 0
    total_price_variants: int = 0
    total_combo_meals: int = 0
    total_addon_options: int = 0
    total_ambiguities: int = 0
    total_potential_duplicates: int = 0
    items_missing_price: int = 0
    items_missing_allergens: int = 0

    page_summaries: list[PageExtractionSummary] = Field(default_factory=list)
    ambiguities: list[AmbiguityFlag] = Field(default_factory=list)
    potential_duplicates: list[DuplicateCandidate] = Field(default_factory=list)
    output_menu_path: str | None = None
    output_report_path: str | None = None
