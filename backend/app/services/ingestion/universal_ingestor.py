"""Universal format-independent menu ingestion router supporting mixed inputs and modes."""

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
    IdOrigin,
    MenuCategory,
    MenuItem,
    SourceReference,
)
from backend.app.schemas.updates import (
    ColumnMappingPreview,
    IngestionMode,
    UniversalIngestionResult,
)
from backend.app.services.ingestion.adapters import (
    FileSecurityError,
    ImageMenuAdapter,
    JsonMenuAdapter,
    MenuFormatAdapter,
    PdfMenuAdapter,
    TabularMenuAdapter,
    sanitize_filename,
)
from backend.app.services.ingestion.cache import ExtractionCache
from backend.app.services.ingestion.image_validator import ImageValidationError
from backend.app.services.ingestion.merger import merge_page_results


class UniversalMenuIngestor:
    """Routes mixed-format menu inputs (images, PDFs, CSV, XLSX, JSON, manual items) to a unified draft menu."""

    def __init__(
        self,
        extractor: MenuExtractorProvider | None = None,
        cache: ExtractionCache | None = None,
        max_file_size_mb: int = 20,
        max_pdf_pages: int = 50,
        max_spreadsheet_rows: int = 5000,
    ) -> None:
        self.extractor = extractor
        self.cache = cache
        self.adapters: list[MenuFormatAdapter] = [
            ImageMenuAdapter(extractor=extractor, cache=cache, max_image_size_mb=max_file_size_mb),
            PdfMenuAdapter(
                extractor=extractor,
                cache=cache,
                max_file_size_mb=max_file_size_mb,
                max_pages=max_pdf_pages,
            ),
            TabularMenuAdapter(max_file_size_mb=max_file_size_mb, max_rows=max_spreadsheet_rows),
            JsonMenuAdapter(max_file_size_mb=max_file_size_mb),
        ]

    def _find_adapter(self, path: Path) -> MenuFormatAdapter | None:
        for adapter in self.adapters:
            if adapter.supports(path):
                return adapter
        return None

    def ingest(
        self,
        restaurant_id: str,
        restaurant_name: str,
        *,
        file_paths: list[Path] | None = None,
        manual_items: list[tuple[str, MenuItem]] | None = None,
        mode: IngestionMode = IngestionMode.CREATE_NEW,
        default_currency: str = "INR",
        column_mappings: dict[str, dict[str, str]] | None = None,
    ) -> UniversalIngestionResult:
        """Ingest one or more files (of mixed formats) and/or manual structured items."""
        files = file_paths or []
        manual = manual_items or []
        if not files and not manual:
            raise ValueError("At least one file path or manual item is required.")

        t_start = time.monotonic()
        model_name = self.extractor.model_name if self.extractor else "deterministic-only"
        prompt_version = getattr(self.extractor, "prompt_version", "v3")

        all_pages: list[PageExtractionResult] = []
        mapping_previews: list[ColumnMappingPreview] = []
        warnings: list[str] = []
        rejected_files: dict[str, str] = {}
        page_summaries: list[PageExtractionSummary] = []
        failed_pages: list[int] = []

        api_calls = 0
        cache_hits = 0
        total_input_tokens = 0
        total_output_tokens = 0
        total_tokens = 0

        next_page = 1
        for path in files:
            safe_name = sanitize_filename(path.name)
            adapter = self._find_adapter(path)
            if adapter is None:
                rejected_files[safe_name] = f"Unsupported file format '{path.suffix.lower()}'."
                failed_pages.append(next_page)
                page_summaries.append(
                    PageExtractionSummary(
                        page_number=next_page,
                        image_filename=safe_name,
                        status="failed",
                        error_message=rejected_files[safe_name],
                    )
                )
                next_page += 1
                continue

            col_map = (column_mappings or {}).get(path.name) or (column_mappings or {}).get(safe_name)
            try:
                res = adapter.ingest(path, start_page=next_page, column_mapping=col_map)
            except (FileSecurityError, ImageValidationError, ValueError) as exc:
                rejected_files[safe_name] = str(exc)
                failed_pages.append(next_page)
                page_summaries.append(
                    PageExtractionSummary(
                        page_number=next_page,
                        image_filename=safe_name,
                        status="failed",
                        error_message=str(exc),
                    )
                )
                next_page += 1
                continue

            all_pages.extend(res.pages)
            mapping_previews.extend(res.mapping_previews)
            warnings.extend(res.warnings)
            api_calls += res.api_calls
            cache_hits += res.cache_hits
            total_input_tokens += res.input_tokens
            total_output_tokens += res.output_tokens
            total_tokens += res.total_tokens
            failed_pages.extend(res.failed_pages)
            page_summaries.extend(res.page_summaries)

            consumed = max(1, len(res.page_summaries))
            next_page += consumed

        if manual:
            cats_by_name: dict[str, MenuCategory] = {}
            for cat_name, item in manual:
                key = cat_name.strip().lower() or "uncategorised"
                if key not in cats_by_name:
                    cats_by_name[key] = MenuCategory(
                        category_id=f"cat_{key.replace(' ', '_')}",
                        original_name=cat_name,
                        normalised_name=cat_name,
                        display_order=len(cats_by_name),
                        source=SourceReference(image_filename="manual_input", page_number=next_page),
                    )
                cats_by_name[key].items.append(item)

            manual_page = PageExtractionResult(
                page_number=next_page,
                image_filename="manual_input",
                categories=list(cats_by_name.values()),
            )
            all_pages.append(manual_page)
            page_summaries.append(
                PageExtractionSummary(
                    page_number=next_page,
                    image_filename="manual_input",
                    status="success",
                    categories_extracted=len(manual_page.categories),
                    items_extracted=len(manual),
                )
            )

        draft_menu = merge_page_results(
            restaurant_id=restaurant_id,
            restaurant_name=restaurant_name,
            page_results=all_pages,
            default_currency=default_currency,
            failed_pages=failed_pages,
        )

        # External/uploaded inputs cannot self-assert persistent server IDs without server verification
        for item in draft_menu.all_items():
            item.id_origin = IdOrigin.EXTRACTION_GENERATED

        has_unresolved_mappings = any(p.requires_confirmation for p in mapping_previews)
        if has_unresolved_mappings or rejected_files:
            draft_menu.extraction_complete = False

        if mode == IngestionMode.FULL_REPLACEMENT and not draft_menu.extraction_complete:
            raise ValueError(
                "Cannot use FULL_REPLACEMENT mode with incomplete extraction, rejected files, or unresolved column mappings."
            )

        all_items = draft_menu.all_items()
        report = ExtractionReport(
            restaurant_id=restaurant_id,
            restaurant_name=restaurant_name,
            model_name=model_name,
            prompt_version=prompt_version,
            completed_at=datetime.now(timezone.utc),
            duration_seconds=round(time.monotonic() - t_start, 3),
            total_pages=len(page_summaries),
            pages_succeeded=sum(1 for s in page_summaries if s.status == "success"),
            pages_failed=len(failed_pages),
            extraction_complete=draft_menu.extraction_complete,
            api_calls=api_calls,
            cache_hits=cache_hits,
            total_input_tokens=total_input_tokens,
            total_output_tokens=total_output_tokens,
            total_tokens=total_tokens,
            total_categories=len(draft_menu.categories),
            total_subcategories=sum(len(c.subcategories) for c in draft_menu.categories),
            total_items=len(all_items),
            total_price_variants=sum(len(i.price_variants) for i in all_items),
            total_combo_meals=sum(1 for i in all_items if i.is_combo),
            total_addon_options=sum(len(o) for i in all_items for g in i.addon_groups for o in [g.options]),
            total_ambiguities=len(draft_menu.ambiguities),
            total_potential_duplicates=len(draft_menu.potential_duplicates),
            items_missing_price=sum(1 for i in all_items if i.base_price is None and not i.price_variants),
            items_missing_allergens=sum(1 for i in all_items if i.allergen_info.status == AllergenStatus.UNKNOWN),
            page_summaries=page_summaries,
            ambiguities=draft_menu.ambiguities,
            potential_duplicates=draft_menu.potential_duplicates,
        )

        return UniversalIngestionResult(
            mode=mode,
            draft_menu=draft_menu,
            report=report,
            mapping_previews=mapping_previews,
            warnings=warnings,
            rejected_files=rejected_files,
        )
