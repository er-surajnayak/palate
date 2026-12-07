"""Unit tests for Phase 1.3 format-specific adapters (CSV, XLSX, PDF, JSON) and UniversalMenuIngestor."""

from decimal import Decimal
import json
from pathlib import Path
import pymupdf as fitz
import openpyxl
from PIL import Image
import pytest

from backend.app.providers.gemini_client import PageExtractionOutput
from backend.app.schemas.extraction import PageExtractionResult
from backend.app.schemas.menu import (
    DietaryType,
    MenuCategory,
    MenuItem,
    SourceReference,
)
from backend.app.schemas.updates import IngestionMode
from backend.app.services.ingestion.adapters import (
    FileSecurityError,
    JsonMenuAdapter,
    PdfMenuAdapter,
    TabularMenuAdapter,
    sanitize_filename,
)
from backend.app.services.ingestion.universal_ingestor import UniversalMenuIngestor


def test_sanitize_filename_strips_traversal() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("cafe menu (final).xlsx") == "cafe_menu_final_.xlsx"


def test_csv_adapter_delimiter_and_ambiguous_mapping_preview(tmp_path: Path) -> None:
    """Semicolon-delimited CSV parses deterministically; ambiguous headers return ColumnMappingPreview."""
    csv_path = tmp_path / "menu.csv"
    csv_path.write_text(
        "Category;Dish Name;Price;Dietary;Variants;Addons\n"
        "Burgers;Chicken Burger;120;non_veg;;Extra Cheese:20\n"
        "Noodles;Veg Noodles;;veg;Regular:110 | Schezwan:130;\n",
        encoding="utf-8",
    )
    adapter = TabularMenuAdapter()
    res = adapter.ingest(csv_path)
    assert len(res.pages) == 1
    assert res.api_calls == 0
    assert not res.mapping_previews

    items = [i for c in res.pages[0].categories for i in c.items]
    assert len(items) == 2
    assert items[0].base_price == Decimal("120")
    assert items[0].addon_groups[0].options[0].price_delta == Decimal("20")
    assert len(items[1].price_variants) == 2

    # Ambiguous columns (two price candidates: Price and Rate)
    amb_csv = tmp_path / "ambiguous.csv"
    amb_csv.write_text("Dish Name,Price,Rate\nTea,20,25\n", encoding="utf-8")
    amb_res = adapter.ingest(amb_csv)
    assert len(amb_res.mapping_previews) == 1
    assert amb_res.mapping_previews[0].requires_confirmation is True
    assert "price" in amb_res.mapping_previews[0].ambiguous_fields


def test_xlsx_adapter_and_security_limits(tmp_path: Path) -> None:
    """XLSX adapter reads workbooks safely; oversized/corrupt/macro files are rejected."""
    xlsx_path = tmp_path / "menu.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Category", "Item Name", "Rate", "Diet"])
    ws.append(["Milk Shakes", "Vanilla", 100, "Veg"])
    wb.save(xlsx_path)
    wb.close()

    adapter = TabularMenuAdapter(max_rows=5000)
    res = adapter.ingest(xlsx_path)
    assert res.pages[0].categories[0].items[0].base_price == Decimal("100")

    # Enforce row limit
    limited_adapter = TabularMenuAdapter(max_rows=0)
    with pytest.raises(FileSecurityError, match="maximum row limit"):
        limited_adapter.ingest(xlsx_path)

    # Reject corrupt xlsx
    bad_xlsx = tmp_path / "bad.xlsx"
    bad_xlsx.write_bytes(b"not-a-zip")
    with pytest.raises(FileSecurityError, match="Corrupt or unreadable"):
        adapter.ingest(bad_xlsx)


def test_pdf_adapter_mixed_text_and_scanned_pages(tmp_path: Path) -> None:
    """Mixed PDF uses deterministic text parsing on page 1 and mocked Gemini on scanned page 2."""
    pdf_path = tmp_path / "mixed.pdf"
    doc = fitz.open()

    # Page 1: text-based menu
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "BURGERS\nChicken Burger .... 120\nVeg Burger ........ 80\n",
        fontsize=12,
    )

    # Page 2: scanned image-only page (no extractable text)
    p2 = doc.new_page()
    img_tmp = tmp_path / "scan.png"
    Image.new("RGB", (200, 200), color="white").save(img_tmp, format="PNG")
    p2.insert_image(fitz.Rect(10, 10, 190, 190), filename=str(img_tmp))
    doc.save(pdf_path)
    doc.close()

    class MockExtractor:
        model_name = "mock-gemini"
        prompt_version = "v3"

        def __init__(self) -> None:
            self.called_pages: list[int] = []

        def extract_page(self, image_path: Path, page_number: int, mime_type: str) -> PageExtractionOutput:
            self.called_pages.append(page_number)
            return PageExtractionOutput(
                result=PageExtractionResult(
                    page_number=page_number,
                    image_filename=image_path.name,
                    categories=[
                        MenuCategory(
                            category_id="cat_scanned",
                            original_name="MOCKTAILS",
                            normalised_name="MOCKTAILS",
                            items=[
                                MenuItem(
                                    item_id="blue_lagoon",
                                    original_name="Blue Lagoon",
                                    normalised_name="Blue Lagoon",
                                    base_price=Decimal("110"),
                                    source=SourceReference(image_filename=image_path.name, page_number=page_number),
                                )
                            ],
                        )
                    ],
                ),
                attempts=1,
            )

    extractor = MockExtractor()
    adapter = PdfMenuAdapter(extractor=extractor, min_text_chars=20)
    res = adapter.ingest(pdf_path)

    # Page 1 used deterministic text extraction; only Page 2 called extractor
    assert extractor.called_pages == [2]
    assert len(res.pages) == 2
    assert res.api_calls == 1
    assert res.pages[0].categories[0].items[0].base_price == Decimal("120")
    assert res.pages[1].categories[0].items[0].original_name == "Blue Lagoon"


def test_universal_ingestor_mixed_formats_and_full_replacement_guard(tmp_path: Path) -> None:
    """UniversalMenuIngestor combines CSV + JSON + manual items and blocks incomplete FULL_REPLACEMENT."""
    csv_path = tmp_path / "a.csv"
    csv_path.write_text("Category,Item Name,Price\nBurgers,Chicken Burger,120\n", encoding="utf-8")

    json_path = tmp_path / "b.json"
    json_path.write_text(
        json.dumps(
            PageExtractionResult(
                page_number=1,
                image_filename="b.json",
                categories=[
                    MenuCategory(
                        category_id="cat_tea",
                        original_name="Tea",
                        normalised_name="Tea",
                        items=[
                            MenuItem(
                                item_id="iced_tea",
                                original_name="Iced Tea",
                                normalised_name="Iced Tea",
                                base_price=Decimal("80"),
                                source=SourceReference(image_filename="b.json", page_number=1),
                            )
                        ],
                    )
                ],
            ).model_dump(mode="json")
        ),
        encoding="utf-8",
    )

    manual_item = MenuItem(
        item_id="manual_mojito",
        original_name="Mint Mojito",
        normalised_name="Mint Mojito",
        base_price=Decimal("110"),
        dietary_type=DietaryType.VEG,
        source=SourceReference(image_filename="manual_input", page_number=1),
    )

    ingestor = UniversalMenuIngestor()
    result = ingestor.ingest(
        restaurant_id="r1",
        restaurant_name="Test",
        file_paths=[csv_path, json_path],
        manual_items=[("Mojito", manual_item)],
        mode=IngestionMode.CREATE_NEW,
    )
    assert result.report.total_items == 3
    assert result.report.api_calls == 0

    # Unsupported file causes incomplete extraction -> FULL_REPLACEMENT must reject
    bad_file = tmp_path / "macro.xlsm"
    bad_file.write_bytes(b"fake")
    with pytest.raises(ValueError, match="incomplete extraction"):
        ingestor.ingest(
            restaurant_id="r1",
            restaurant_name="Test",
            file_paths=[csv_path, bad_file],
            mode=IngestionMode.FULL_REPLACEMENT,
        )
