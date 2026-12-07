"""Format-specific adapter for menu images (JPG, JPEG, PNG, WEBP)."""

from __future__ import annotations

from pathlib import Path

from backend.app.providers.gemini_client import MenuExtractorProvider
from backend.app.schemas.extraction import PageExtractionSummary
from backend.app.services.ingestion.adapters.base import AdapterResult
from backend.app.services.ingestion.cache import ExtractionCache
from backend.app.services.ingestion.image_validator import (
    SUPPORTED_IMAGE_EXTENSIONS,
    validate_menu_image,
)
from backend.app.services.ingestion.pipeline import rebind_page_sources


class ImageMenuAdapter:
    """Reuses the Phase 1 multimodal Gemini pipeline + local cache for images."""

    def __init__(
        self,
        extractor: MenuExtractorProvider | None = None,
        cache: ExtractionCache | None = None,
        max_image_size_mb: int = 20,
    ) -> None:
        self.extractor = extractor
        self.cache = cache
        self.max_image_size_mb = max_image_size_mb

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS

    def ingest(
        self,
        path: Path,
        start_page: int = 1,
        column_mapping: dict[str, str] | None = None,
    ) -> AdapterResult:
        img = validate_menu_image(path, max_size_mb=self.max_image_size_mb)
        out = AdapterResult()

        if self.extractor is None:
            out.failed_pages.append(start_page)
            out.page_summaries.append(
                PageExtractionSummary(
                    page_number=start_page,
                    image_filename=img.path.name,
                    status="failed",
                    error_message="No multimodal extractor configured for image ingestion.",
                )
            )
            return out

        prompt_version = getattr(self.extractor, "prompt_version", "v3")
        cached = (
            self.cache.get(img.sha256, self.extractor.model_name, prompt_version=prompt_version)
            if self.cache is not None
            else None
        )
        if cached is not None:
            rebound = rebind_page_sources(cached, start_page, img.path.name)
            out.pages.append(rebound)
            out.cache_hits += 1
            item_count = sum(
                len(c.items) + sum(len(s.items) for s in c.subcategories)
                for c in rebound.categories
            )
            out.page_summaries.append(
                PageExtractionSummary(
                    page_number=start_page,
                    image_filename=img.path.name,
                    status="success",
                    cache_hit=True,
                    attempts=1,
                    categories_extracted=len(rebound.categories),
                    subcategories_extracted=sum(len(c.subcategories) for c in rebound.categories),
                    items_extracted=item_count,
                    ambiguities_flagged=len(rebound.ambiguities),
                )
            )
            return out

        try:
            call_out = self.extractor.extract_page(img.path, start_page, img.mime_type)
            rebound = rebind_page_sources(call_out.result, start_page, img.path.name)
            if self.cache is not None:
                self.cache.set(img.sha256, self.extractor.model_name, rebound, prompt_version=prompt_version)
            out.pages.append(rebound)
            out.api_calls += call_out.attempts
            out.input_tokens += call_out.input_tokens or 0
            out.output_tokens += call_out.output_tokens or 0
            out.total_tokens += call_out.total_tokens or 0
            item_count = sum(
                len(c.items) + sum(len(s.items) for s in c.subcategories)
                for c in rebound.categories
            )
            out.page_summaries.append(
                PageExtractionSummary(
                    page_number=start_page,
                    image_filename=img.path.name,
                    status="success",
                    cache_hit=False,
                    attempts=call_out.attempts,
                    categories_extracted=len(rebound.categories),
                    subcategories_extracted=sum(len(c.subcategories) for c in rebound.categories),
                    items_extracted=item_count,
                    ambiguities_flagged=len(rebound.ambiguities),
                    input_tokens=call_out.input_tokens,
                    output_tokens=call_out.output_tokens,
                    total_tokens=call_out.total_tokens,
                )
            )
        except Exception as exc:
            attempts_used = getattr(exc, "attempts", 1)
            out.api_calls += attempts_used
            out.failed_pages.append(start_page)
            out.page_summaries.append(
                PageExtractionSummary(
                    page_number=start_page,
                    image_filename=img.path.name,
                    status="failed",
                    attempts=attempts_used,
                    error_message=str(exc),
                )
            )
        return out
