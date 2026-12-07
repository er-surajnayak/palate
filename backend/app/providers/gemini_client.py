"""Multimodal menu extraction provider using the Google GenAI SDK."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import time
from pathlib import Path
from typing import Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from backend.app.schemas.extraction import PageExtractionResult

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT_VERSION = "v2"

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
   - Combo meals with selectable components (e.g., Rice or Noodles, Milkshake flavours) as `combo_components`.
4. Do NOT assume every dish is available: set `availability` to "unknown" unless explicitly marked unavailable/seasonal.
5. Do NOT assume tax is included or excluded: set `detected_tax_status` to "unknown" unless explicitly stated on the page.
6. Treat missing allergen info as `allergen_info.status = "unknown"`, NEVER "none_declared".
7. Set `source.image_filename` and `source.page_number` accurately on every extracted item and category.
8. If text is blurry, a price is ambiguous/cut off, or combo details are incomplete, leave the uncertain field null/unknown and add an entry in `ambiguities`.
9. Assign deterministic, slug-like `item_id`, `category_id`, `variant_id`, `group_id`, `addon_id`, and `option_id` values that are unique within the page.
"""


class RateLimitError(RuntimeError):
    """Raised when the upstream Gemini API rate-limits requests."""


class ExtractionError(RuntimeError):
    """Raised when extraction fails after bounded retries."""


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
                        response_schema=PageExtractionResult,
                        temperature=0.1,
                    ),
                )

                if response.parsed is not None and isinstance(response.parsed, PageExtractionResult):
                    result = response.parsed
                elif response.text:
                    result = PageExtractionResult.model_validate_json(response.text)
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
                            f"Gemini rate limit exceeded on page {page_number} after {attempt} attempt(s): {exc}"
                        ) from exc
                    raise ExtractionError(
                        f"Gemini API error on page {page_number} (attempt {attempt}): {exc}"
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
                        f"Failed to extract/validate page {page_number} after {attempt} attempt(s): {exc}"
                    ) from exc
                sleep_seconds = self.initial_backoff_seconds * (2 ** (attempt - 1))
                time.sleep(sleep_seconds)

        raise ExtractionError(f"Extraction failed on page {page_number}: {last_error}")
