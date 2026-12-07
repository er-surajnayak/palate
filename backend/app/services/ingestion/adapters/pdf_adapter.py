"""Format-specific adapter for text-based, scanned, and mixed PDFs using PyMuPDF."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import tempfile

import pymupdf as fitz

from backend.app.providers.gemini_client import MenuExtractorProvider
from backend.app.schemas.extraction import PageExtractionResult, PageExtractionSummary
from backend.app.schemas.menu import (
    MenuCategory,
    MenuItem,
    PriceVariant,
    SourceReference,
)
from backend.app.services.ingestion.adapters.base import (
    AdapterResult,
    FileSecurityError,
    sanitize_filename,
    validate_file_basics,
)
from backend.app.services.ingestion.adapters.image_adapter import ImageMenuAdapter
from backend.app.services.ingestion.cache import ExtractionCache

_ITEM_PRICE_LINE_RE = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9 &/,()'+\-]{1,80}?)\s*(?:[-–—.]{2,}|\s{2,}|\s+(?:Rs\.?|INR|₹)\s*|\s+)\s*(?:Rs\.?|INR|₹)?\s*(?P<price>\d+(?:\.\d{1,2})?)\s*$",
    re.IGNORECASE,
)
_ITEM_TWO_PRICES_RE = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9 &/,()'+\-]{1,80}?)\s+(?P<p1>\d+(?:\.\d{1,2})?)\s*/\s*(?P<p2>\d+(?:\.\d{1,2})?)\s*$"
)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_") or "item"


def _parse_text_menu_page(text: str, page_number: int, filename: str) -> PageExtractionResult:
    """Deterministically parse structured text lines from a text-based PDF page."""
    current_category = "General"
    categories: dict[str, MenuCategory] = {}
    src_page = SourceReference(image_filename=filename, page_number=page_number)

    for line_idx, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue

        two_match = _ITEM_TWO_PRICES_RE.match(line)
        one_match = _ITEM_PRICE_LINE_RE.match(line) if not two_match else None

        if two_match:
            name = two_match.group("name").strip(" .-:")
            p1 = Decimal(two_match.group("p1"))
            p2 = Decimal(two_match.group("p2"))
            cat_key = _slug(current_category)
            if cat_key not in categories:
                categories[cat_key] = MenuCategory(
                    category_id=f"cat_{cat_key}",
                    original_name=current_category,
                    normalised_name=current_category,
                    display_order=len(categories),
                    source=src_page,
                )
            item_id = f"p{page_number}_{cat_key}_{_slug(name)}_{line_idx}"
            categories[cat_key].items.append(
                MenuItem(
                    item_id=item_id,
                    original_name=name,
                    normalised_name=name,
                    price_variants=[
                        PriceVariant(variant_id=f"{item_id}_v1", label="Option 1", price=p1),
                        PriceVariant(variant_id=f"{item_id}_v2", label="Option 2", price=p2),
                    ],
                    source=SourceReference(image_filename=filename, page_number=page_number, raw_text_snippet=line),
                )
            )
        elif one_match:
            name = one_match.group("name").strip(" .-:")
            try:
                price = Decimal(one_match.group("price"))
            except InvalidOperation:
                continue
            cat_key = _slug(current_category)
            if cat_key not in categories:
                categories[cat_key] = MenuCategory(
                    category_id=f"cat_{cat_key}",
                    original_name=current_category,
                    normalised_name=current_category,
                    display_order=len(categories),
                    source=src_page,
                )
            item_id = f"p{page_number}_{cat_key}_{_slug(name)}_{line_idx}"
            categories[cat_key].items.append(
                MenuItem(
                    item_id=item_id,
                    original_name=name,
                    normalised_name=name,
                    base_price=price,
                    source=SourceReference(image_filename=filename, page_number=page_number, raw_text_snippet=line),
                )
            )
        elif len(line) <= 45 and not any(ch.isdigit() for ch in line):
            # Likely a section/category heading
            current_category = line.strip(":- ")

    return PageExtractionResult(
        page_number=page_number,
        image_filename=filename,
        categories=list(categories.values()),
    )


class PdfMenuAdapter:
    """Per-page adaptive PDF adapter (text extraction for text pages, multimodal for scanned pages)."""

    def __init__(
        self,
        extractor: MenuExtractorProvider | None = None,
        cache: ExtractionCache | None = None,
        max_file_size_mb: int = 20,
        max_pages: int = 50,
        min_text_chars: int = 40,
    ) -> None:
        self.extractor = extractor
        self.cache = cache
        self.max_file_size_mb = max_file_size_mb
        self.max_pages = max_pages
        self.min_text_chars = min_text_chars
        self._image_adapter = ImageMenuAdapter(
            extractor=extractor,
            cache=cache,
            max_image_size_mb=max_file_size_mb,
        )

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() == ".pdf"

    def ingest(
        self,
        path: Path,
        start_page: int = 1,
        column_mapping: dict[str, str] | None = None,
    ) -> AdapterResult:
        validate_file_basics(path, max_size_mb=self.max_file_size_mb)
        safe_name = sanitize_filename(path.name)

        try:
            doc = fitz.open(path)
        except Exception as exc:
            raise FileSecurityError(f"Corrupt or unreadable PDF '{safe_name}': {exc}") from exc

        try:
            if doc.page_count == 0:
                raise FileSecurityError(f"PDF '{safe_name}' contains zero pages.")
            if doc.page_count > self.max_pages:
                raise FileSecurityError(
                    f"PDF '{safe_name}' ({doc.page_count} pages) exceeds maximum page limit of {self.max_pages}."
                )

            out = AdapterResult()
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_root = Path(tmp_dir)
                for idx in range(doc.page_count):
                    logical_page = start_page + idx
                    pdf_page = doc.load_page(idx)
                    text = pdf_page.get_text("text") or ""

                    if len(text.strip()) >= self.min_text_chars:
                        parsed = _parse_text_menu_page(text, logical_page, safe_name)
                        if any(c.items for c in parsed.categories):
                            item_count = sum(len(c.items) for c in parsed.categories)
                            out.pages.append(parsed)
                            out.page_summaries.append(
                                PageExtractionSummary(
                                    page_number=logical_page,
                                    image_filename=safe_name,
                                    status="success",
                                    cache_hit=False,
                                    attempts=1,
                                    categories_extracted=len(parsed.categories),
                                    items_extracted=item_count,
                                )
                            )
                            continue

                    # Scanned page or non-tabular text layout -> render PNG and reuse multimodal pipeline
                    pix = pdf_page.get_pixmap(dpi=150)
                    img_path = tmp_root / f"{Path(safe_name).stem}_p{logical_page}.png"
                    pix.save(str(img_path))
                    img_res = self._image_adapter.ingest(img_path, start_page=logical_page)
                    out.pages.extend(
                        p.model_copy(update={"image_filename": safe_name}) for p in img_res.pages
                    )
                    out.api_calls += img_res.api_calls
                    out.cache_hits += img_res.cache_hits
                    out.input_tokens += img_res.input_tokens
                    out.output_tokens += img_res.output_tokens
                    out.total_tokens += img_res.total_tokens
                    out.failed_pages.extend(img_res.failed_pages)
                    out.page_summaries.extend(
                        s.model_copy(update={"image_filename": safe_name})
                        for s in img_res.page_summaries
                    )
            return out
        finally:
            doc.close()
