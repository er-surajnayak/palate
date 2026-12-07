"""End-to-end reusable multimodal menu ingestion pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import time

from backend.app.providers.gemini_client import MenuExtractorProvider
from backend.app.schemas.extraction import (
    ExtractionReport,
    PageExtractionResult,
    PageExtractionSummary,
)
from backend.app.schemas.menu import (
    AllergenStatus,
    MenuItem,
    RestaurantMenu,
    SourceReference,
)
from backend.app.services.ingestion.cache import ExtractionCache
from backend.app.services.ingestion.image_validator import (
    SUPPORTED_IMAGE_EXTENSIONS,
    validate_menu_image,
)
from backend.app.services.ingestion.merger import merge_page_results


def discover_menu_images(input_dir: Path) -> list[Path]:
    """Return sorted list of supported menu image paths in a directory."""
    if not input_dir.exists() or not input_dir.is_dir():
        return []
    return sorted(
        path
        for path in input_dir.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS
    )


def rebind_page_sources(
    result: PageExtractionResult,
    page_number: int,
    image_filename: str,
) -> PageExtractionResult:
    """Update top-level and all nested SourceReferences when page metadata changes (e.g. cache hit)."""

    def _rebind_source(src: SourceReference | None) -> SourceReference | None:
        if src is None:
            return None
        return src.model_copy(
            update={"page_number": page_number, "image_filename": image_filename}
        )

    def _rebind_item(item: MenuItem) -> MenuItem:
        updated_prov = {
            k: v.model_copy(update={"source": _rebind_source(v.source)})
            for k, v in item.field_provenance.items()
        }
        return item.model_copy(
            update={
                "source": _rebind_source(item.source),
                "field_provenance": updated_prov,
            }
        )

    updated_categories = []
    for cat in result.categories:
        updated_subs = [
            sub.model_copy(
                update={
                    "source": _rebind_source(sub.source),
                    "items": [_rebind_item(i) for i in sub.items],
                }
            )
            for sub in cat.subcategories
        ]
        updated_categories.append(
            cat.model_copy(
                update={
                    "source": _rebind_source(cat.source),
                    "items": [_rebind_item(i) for i in cat.items],
                    "subcategories": updated_subs,
                }
            )
        )

    updated_ambiguities = [
        flag.model_copy(update={"source": _rebind_source(flag.source)})
        for flag in result.ambiguities
    ]

    return result.model_copy(
        update={
            "page_number": page_number,
            "image_filename": image_filename,
            "categories": updated_categories,
            "ambiguities": updated_ambiguities,
        }
    )


class MenuIngestionPipeline:
    """Orchestrates image validation, per-page extraction, caching, merging, and reporting."""

    def __init__(
        self,
        extractor: MenuExtractorProvider,
        cache: ExtractionCache | None = None,
        max_image_size_mb: int = 20,
    ) -> None:
        self.extractor = extractor
        self.cache = cache
        self.max_image_size_mb = max_image_size_mb

    def run(
        self,
        restaurant_id: str,
        restaurant_name: str,
        image_paths: list[Path],
        output_dir: Path,
        default_currency: str = "INR",
    ) -> tuple[RestaurantMenu, ExtractionReport]:
        """Run the full ingestion pipeline on a list of menu images and save outputs locally."""
        if not image_paths:
            raise ValueError("At least one menu image path is required.")

        t_start = time.monotonic()
        prompt_version = getattr(self.extractor, "prompt_version", "v2")

        report = ExtractionReport(
            restaurant_id=restaurant_id,
            restaurant_name=restaurant_name,
            model_name=self.extractor.model_name,
            prompt_version=prompt_version,
            total_pages=len(image_paths),
        )

        # Validate all images upfront before making external API calls
        validated_images = [
            validate_menu_image(path, max_size_mb=self.max_image_size_mb)
            for path in image_paths
        ]

        page_results: list[PageExtractionResult] = []
        failed_pages: list[int] = []

        for page_number, img in enumerate(validated_images, start=1):
            cached = (
                self.cache.get(
                    img.sha256,
                    self.extractor.model_name,
                    prompt_version=prompt_version,
                )
                if self.cache is not None
                else None
            )

            if cached is not None:
                cached = rebind_page_sources(cached, page_number, img.path.name)
                page_results.append(cached)
                report.cache_hits += 1
                report.pages_succeeded += 1
                item_count = sum(
                    len(c.items) + sum(len(s.items) for s in c.subcategories)
                    for c in cached.categories
                )
                sub_count = sum(len(c.subcategories) for c in cached.categories)
                report.page_summaries.append(
                    PageExtractionSummary(
                        page_number=page_number,
                        image_filename=img.path.name,
                        status="success",
                        cache_hit=True,
                        attempts=1,
                        categories_extracted=len(cached.categories),
                        subcategories_extracted=sub_count,
                        items_extracted=item_count,
                        ambiguities_flagged=len(cached.ambiguities),
                    )
                )
                continue

            try:
                output = self.extractor.extract_page(
                    image_path=img.path,
                    page_number=page_number,
                    mime_type=img.mime_type,
                )
                result = rebind_page_sources(output.result, page_number, img.path.name)
                if self.cache is not None:
                    self.cache.set(
                        img.sha256,
                        self.extractor.model_name,
                        result,
                        prompt_version=prompt_version,
                    )
                page_results.append(result)
                report.pages_succeeded += 1
                report.api_calls += output.attempts

                if output.input_tokens:
                    report.total_input_tokens += output.input_tokens
                if output.output_tokens:
                    report.total_output_tokens += output.output_tokens
                if output.total_tokens:
                    report.total_tokens += output.total_tokens

                item_count = sum(
                    len(c.items) + sum(len(s.items) for s in c.subcategories)
                    for c in result.categories
                )
                sub_count = sum(len(c.subcategories) for c in result.categories)
                report.page_summaries.append(
                    PageExtractionSummary(
                        page_number=page_number,
                        image_filename=img.path.name,
                        status="success",
                        cache_hit=False,
                        attempts=output.attempts,
                        categories_extracted=len(result.categories),
                        subcategories_extracted=sub_count,
                        items_extracted=item_count,
                        ambiguities_flagged=len(result.ambiguities),
                        input_tokens=output.input_tokens,
                        output_tokens=output.output_tokens,
                        total_tokens=output.total_tokens,
                    )
                )
            except Exception as exc:
                attempts_used = getattr(exc, "attempts", 1)
                report.pages_failed += 1
                report.api_calls += attempts_used
                failed_pages.append(page_number)
                report.page_summaries.append(
                    PageExtractionSummary(
                        page_number=page_number,
                        image_filename=img.path.name,
                        status="failed",
                        cache_hit=False,
                        attempts=attempts_used,
                        error_message=str(exc),
                    )
                )

        menu = merge_page_results(
            restaurant_id=restaurant_id,
            restaurant_name=restaurant_name,
            page_results=page_results,
            default_currency=default_currency,
            failed_pages=failed_pages,
        )

        all_items = menu.all_items()
        report.extraction_complete = menu.extraction_complete
        report.total_categories = len(menu.categories)
        report.total_subcategories = sum(len(c.subcategories) for c in menu.categories)
        report.total_items = len(all_items)
        report.total_price_variants = sum(len(i.price_variants) for i in all_items)
        report.total_combo_meals = sum(1 for i in all_items if i.is_combo)
        report.total_addon_options = sum(
            len(opt) for i in all_items for grp in i.addon_groups for opt in [grp.options]
        )
        report.total_ambiguities = len(menu.ambiguities)
        report.total_potential_duplicates = len(menu.potential_duplicates)
        report.items_missing_price = sum(
            1 for item in all_items if item.base_price is None and not item.price_variants
        )
        report.items_missing_allergens = sum(
            1 for item in all_items if item.allergen_info.status == AllergenStatus.UNKNOWN
        )
        report.ambiguities = menu.ambiguities
        report.potential_duplicates = menu.potential_duplicates
        report.completed_at = datetime.now(timezone.utc)
        report.duration_seconds = round(time.monotonic() - t_start, 3)

        output_dir.mkdir(parents=True, exist_ok=True)
        menu_path = output_dir / "menu.json"
        report_path = output_dir / "extraction_report.json"

        report.output_menu_path = str(menu_path)
        report.output_report_path = str(report_path)

        menu_path.write_text(menu.model_dump_json(indent=2), encoding="utf-8")
        report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

        return menu, report
