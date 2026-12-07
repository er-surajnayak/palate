"""CLI entrypoint for running the Palate menu ingestion pipeline."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from backend.app.core.config import get_settings
from backend.app.providers.gemini_client import GeminiMenuExtractor
from backend.app.services.ingestion.cache import ExtractionCache
from backend.app.services.ingestion.pipeline import (
    MenuIngestionPipeline,
    discover_menu_images,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Palate multimodal menu ingestion CLI")
    parser.add_argument("--restaurant-id", required=True, help="Slug identifier (e.g., cafe-stories)")
    parser.add_argument("--restaurant-name", required=True, help="Display name (e.g., 'Cafe Stories')")
    parser.add_argument("--input-dir", type=Path, required=True, help="Directory with menu images")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for JSON files")
    parser.add_argument("--currency", default="INR", help="Default 3-letter ISO currency code")
    args = parser.parse_args(argv)

    settings = get_settings()
    if not settings.gemini_api_key:
        print(
            "ERROR: GEMINI_API_KEY is not configured. Set it in .env or the environment before running.",
            file=sys.stderr,
        )
        return 1

    images = discover_menu_images(args.input_dir)
    if not images:
        print(
            f"ERROR: No supported menu images found in '{args.input_dir}'.",
            file=sys.stderr,
        )
        return 1

    extractor = GeminiMenuExtractor(
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
        max_retries=settings.palate_max_retries,
    )
    cache = ExtractionCache(settings.palate_cache_dir)
    pipeline = MenuIngestionPipeline(
        extractor=extractor,
        cache=cache,
        max_image_size_mb=settings.palate_max_image_size_mb,
    )

    menu, report = pipeline.run(
        restaurant_id=args.restaurant_id,
        restaurant_name=args.restaurant_name,
        image_paths=images,
        output_dir=args.output_dir,
        default_currency=args.currency,
    )

    print(
        f"Extraction complete: {report.total_categories} categories, "
        f"{report.total_items} items, {report.total_ambiguities} flagged ambiguities."
    )
    print(f"Menu JSON: {report.output_menu_path}")
    print(f"Report JSON: {report.output_report_path}")
    print(f"Review status: {menu.review_status.value}")
    return 0 if report.pages_failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
