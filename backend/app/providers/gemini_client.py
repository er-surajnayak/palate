"""Multimodal menu extraction provider using the Google GenAI SDK."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
import logging
import time
from pathlib import Path
from typing import Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field

from backend.app.schemas.extraction import PageExtractionResult
from backend.app.schemas.menu import (
    AllergenInfo,
    AmbiguityFlag,
    AvailabilityStatus,
    DietaryType,
    SourceReference,
    TaxStatus,
)

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT_VERSION = "v3"


class _WirePriceVariant(BaseModel):
    variant_id: str
    label: str
    price: float
    portion_size: str | None = None
    preparation: str | None = None
    dietary_type: DietaryType | None = None
    is_default: bool = False


class _WireAddOnOption(BaseModel):
    addon_id: str
    original_name: str
    normalised_name: str
    price_delta: float | None = None
    dietary_type: DietaryType = DietaryType.UNKNOWN
    availability: AvailabilityStatus = AvailabilityStatus.UNKNOWN


class _WireAddOnGroup(BaseModel):
    group_id: str
    name: str
    min_selections: int = 0
    max_selections: int | None = None
    options: list[_WireAddOnOption] = Field(default_factory=list)


class _WireComboOption(BaseModel):
    option_id: str
    original_name: str
    normalised_name: str
    price_delta: float | None = 0.0
    dietary_type: DietaryType = DietaryType.UNKNOWN
    preparation: str | None = None


class _WireComboComponentGroup(BaseModel):
    group_id: str
    name: str
    min_selections: int = 1
    max_selections: int | None = 1
    options: list[_WireComboOption] = Field(default_factory=list)


class _WireMenuItem(BaseModel):
    item_id: str
    original_name: str
    normalised_name: str
    description: str | None = None
    base_price: float | None = None
    price_variants: list[_WirePriceVariant] = Field(default_factory=list)
    portion_size: str | None = None
    dietary_type: DietaryType = DietaryType.UNKNOWN
    preparation_variants: list[str] = Field(default_factory=list)
    is_combo: bool = False
    combo_components: list[_WireComboComponentGroup] = Field(default_factory=list)
    addon_groups: list[_WireAddOnGroup] = Field(default_factory=list)
    ingredients: list[str] = Field(default_factory=list)
    allergen_info: AllergenInfo = Field(default_factory=AllergenInfo)
    availability: AvailabilityStatus = AvailabilityStatus.UNKNOWN
    source: SourceReference
    extraction_confidence: float | None = None


class _WireMenuSubcategory(BaseModel):
    subcategory_id: str
    original_name: str
    normalised_name: str
    display_order: int = 0
    items: list[_WireMenuItem] = Field(default_factory=list)
    source: SourceReference | None = None


class _WireMenuCategory(BaseModel):
    category_id: str
    original_name: str
    normalised_name: str
    display_order: int = 0
    items: list[_WireMenuItem] = Field(default_factory=list)
    subcategories: list[_WireMenuSubcategory] = Field(default_factory=list)
    source: SourceReference | None = None


class _WirePageExtractionResult(BaseModel):
    """Gemini Developer API-compatible schema (no dict/additionalProperties or anyOf Decimal)."""

    page_number: int
    image_filename: str
    detected_currency: str | None = None
    detected_tax_status: TaxStatus = TaxStatus.UNKNOWN
    categories: list[_WireMenuCategory] = Field(default_factory=list)
    ambiguities: list[AmbiguityFlag] = Field(default_factory=list)
    page_notes: str | None = None


def _convert_floats_to_decimal_strings(obj: object) -> object:
    if isinstance(obj, float):
        return str(Decimal(str(obj)))
    if isinstance(obj, list):
        return [_convert_floats_to_decimal_strings(v) for v in obj]
    if isinstance(obj, dict):
        return {k: _convert_floats_to_decimal_strings(v) for k, v in obj.items()}
    return obj

EXTRACTION_SYSTEM_PROMPT = """You are a precision menu data extraction engine for Palate.
Extract structured menu data from the provided restaurant menu image.

STRICT DATA INTEGRITY RULES:
1. The menu image is the sole authoritative source. NEVER invent dishes, prices, portions, ingredients, allergens, or customization charges.
2. Preserve exact original spelling in `original_name` and provide a clean `normalised_name`.
3. Do NOT flatten meaningful variants into descriptions. Represent:
   - Portion/size/piece variants (e.g., 3 pcs vs 6 pcs, Regular vs Large) as `price_variants`.
   - Preparation variants (e.g., Bone vs Boneless, Regular vs Schezwan) as `price_variants` (when priced differently) or `preparation_variants`.
   - Dietary variants (e.g., Veg vs Non-Veg pasta) as `price_variants` with `dietary_type` set.
   - Add-ons & surcharges (e.g., Extra Cheese, Flavoured Iced Tea surcharge, 1/2 or 1x2 soup surcharge) as `addon_groups`.
   - For add-ons: set `price_delta` to `0` ONLY if explicitly free/complimentary; set `price_delta` to `null` if the charge is unstated or unclear.
   - Combo meals with selectable components (e.g., Rice or Noodles, Vanilla/Pista/Strawberry Milkshake flavours) MUST set `is_combo=true` and represent selectable/slash-separated options in `combo_components`. All items under a Combo category must set `is_combo=true`.
4. Do NOT assume every dish is available: set `availability` to "unknown" unless explicitly marked unavailable/seasonal.
5. Do NOT assume tax is included or excluded: set `detected_tax_status` to "unknown" unless explicitly stated on the page. Always output 3-letter ISO 4217 currency codes (e.g., "INR" for Rs/₹) in `detected_currency`.
6. Treat missing allergen info as `allergen_info.status = "unknown"`, NEVER "none_declared".
7. Set `source.image_filename` and `source.page_number` accurately on every extracted item and category.
8. If text is blurry, a price is ambiguous/cut off, or combo details are incomplete, leave the uncertain field null/unknown and add an entry in `ambiguities`.
9. Assign deterministic, slug-like `item_id`, `category_id`, `variant_id`, `group_id`, `addon_id`, and `option_id` values that are unique within the page.
"""


class RateLimitError(RuntimeError):
    """Raised when the upstream Gemini API rate-limits requests."""

    def __init__(self, message: str, attempts: int = 1) -> None:
        super().__init__(message)
        self.attempts = attempts


class ExtractionError(RuntimeError):
    """Raised when extraction fails after bounded retries."""

    def __init__(self, message: str, attempts: int = 1) -> None:
        super().__init__(message)
        self.attempts = attempts


@dataclass(frozen=True)
class PageExtractionOutput:
    """Result and telemetry from a single provider extraction call."""

    result: PageExtractionResult
    attempts: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class MenuExtractorProvider(Protocol):
    """Protocol for multimodal page-level menu extractors (enables clean mocking in tests)."""

    model_name: str
    prompt_version: str

    def extract_page(
        self,
        image_path: Path,
        page_number: int,
        mime_type: str,
    ) -> PageExtractionOutput:
        """Extract a single menu page and return PageExtractionOutput."""
        ...


class GeminiMenuExtractor:
    """Google Gemini multimodal menu extractor with structured outputs and bounded retries."""

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-2.5-flash",
        max_retries: int = 3,
        initial_backoff_seconds: float = 2.0,
        prompt_version: str = EXTRACTION_PROMPT_VERSION,
    ) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is required to initialize GeminiMenuExtractor.")
        self.model_name = model_name
        self.max_retries = max(1, max_retries)
        self.initial_backoff_seconds = initial_backoff_seconds
        self.prompt_version = prompt_version
        self._client = genai.Client(api_key=api_key)

    def extract_page(
        self,
        image_path: Path,
        page_number: int,
        mime_type: str,
    ) -> PageExtractionOutput:
        """Call Gemini with structured output and bounded exponential-backoff retries."""
        image_bytes = image_path.read_bytes()
        prompt = (
            f"Extract all menu categories, subcategories, items, variants, combos, add-ons, "
            f"and ambiguities from page {page_number} (filename: '{image_path.name}')."
        )

        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                response = self._client.models.generate_content(
                    model=self.model_name,
                    contents=[
                        types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                        prompt,
                    ],
                    config=types.GenerateContentConfig(
                        system_instruction=EXTRACTION_SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        response_schema=_WirePageExtractionResult,
                        temperature=0.1,
                    ),
                )

                if response.parsed is not None and isinstance(response.parsed, PageExtractionResult):
                    result = response.parsed
                elif response.parsed is not None and isinstance(response.parsed, _WirePageExtractionResult):
                    raw_dict = _convert_floats_to_decimal_strings(response.parsed.model_dump())
                    result = PageExtractionResult.model_validate(raw_dict)
                elif response.text:
                    raw_dict = _convert_floats_to_decimal_strings(json.loads(response.text))
                    result = PageExtractionResult.model_validate(raw_dict)
                else:
                    raise ExtractionError("Gemini returned an empty response.")

                usage = getattr(response, "usage_metadata", None)
                input_tokens = getattr(usage, "prompt_token_count", None) if usage else None
                output_tokens = getattr(usage, "candidates_token_count", None) if usage else None
                total_tokens = getattr(usage, "total_token_count", None) if usage else None

                result.page_number = page_number
                result.image_filename = image_path.name
                return PageExtractionOutput(
                    result=result,
                    attempts=attempt,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    total_tokens=total_tokens,
                )

            except genai_errors.APIError as exc:
                last_error = exc
                status_code = getattr(exc, "code", None)
                is_rate_limit = status_code == 429 or "RESOURCE_EXHAUSTED" in str(exc).upper()
                is_transient = status_code in {500, 502, 503, 504} or is_rate_limit

                if not is_transient or attempt >= self.max_retries:
                    if is_rate_limit:
                        raise RateLimitError(
                            f"Gemini rate limit exceeded on page {page_number} after {attempt} attempt(s): {exc}",
                            attempts=attempt,
                        ) from exc
                    raise ExtractionError(
                        f"Gemini API error on page {page_number} (attempt {attempt}): {exc}",
                        attempts=attempt,
                    ) from exc

                sleep_seconds = self.initial_backoff_seconds * (2 ** (attempt - 1))
                logger.warning(
                    "Transient Gemini error on page %s (attempt %s/%s). Retrying in %.1fs: %s",
                    page_number,
                    attempt,
                    self.max_retries,
                    sleep_seconds,
                    exc,
                )
                time.sleep(sleep_seconds)

            except Exception as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    raise ExtractionError(
                        f"Failed to extract/validate page {page_number} after {attempt} attempt(s): {exc}",
                        attempts=attempt,
                    ) from exc
                sleep_seconds = self.initial_backoff_seconds * (2 ** (attempt - 1))
                time.sleep(sleep_seconds)

        raise ExtractionError(f"Extraction failed on page {page_number}: {last_error}")
