"""Deterministic JSON import adapter validating against universal Palate schemas."""

from __future__ import annotations

import json
from pathlib import Path

from backend.app.schemas.extraction import PageExtractionResult, PageExtractionSummary
from backend.app.schemas.menu import RestaurantMenu
from backend.app.services.ingestion.adapters.base import (
    AdapterResult,
    FileSecurityError,
    sanitize_filename,
    validate_file_basics,
)


class JsonMenuAdapter:
    """Imports validated RestaurantMenu or PageExtractionResult JSON with zero LLM calls."""

    def __init__(self, max_file_size_mb: int = 20) -> None:
        self.max_file_size_mb = max_file_size_mb

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() == ".json"

    def ingest(
        self,
        path: Path,
        start_page: int = 1,
        column_mapping: dict[str, str] | None = None,
    ) -> AdapterResult:
        validate_file_basics(path, max_size_mb=self.max_file_size_mb)
        safe_name = sanitize_filename(path.name)
        try:
            raw_data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise FileSecurityError(f"Malformed JSON in '{safe_name}': {exc}") from exc

        if isinstance(raw_data, dict) and "categories" in raw_data and "restaurant_id" in raw_data:
            menu = RestaurantMenu.model_validate(raw_data)
            page = PageExtractionResult(
                page_number=start_page,
                image_filename=safe_name,
                detected_currency=menu.currency,
                detected_tax_status=menu.tax_status,
                categories=menu.categories,
                ambiguities=menu.ambiguities,
            )
        elif isinstance(raw_data, dict) and "page_number" in raw_data and "categories" in raw_data:
            page = PageExtractionResult.model_validate(raw_data)
            page = page.model_copy(update={"page_number": start_page, "image_filename": safe_name})
        else:
            raise FileSecurityError(
                f"JSON file '{safe_name}' does not match RestaurantMenu or PageExtractionResult schema."
            )

        item_count = sum(
            len(c.items) + sum(len(s.items) for s in c.subcategories)
            for c in page.categories
        )
        return AdapterResult(
            pages=[page],
            page_summaries=[
                PageExtractionSummary(
                    page_number=start_page,
                    image_filename=safe_name,
                    status="success",
                    cache_hit=False,
                    attempts=1,
                    categories_extracted=len(page.categories),
                    subcategories_extracted=sum(len(c.subcategories) for c in page.categories),
                    items_extracted=item_count,
                    ambiguities_flagged=len(page.ambiguities),
                )
            ],
        )
