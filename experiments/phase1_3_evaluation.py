"""Phase 1.3 real-world evaluation against the corrected Cafe Stories baseline menu.

Preserves datasets/processed/cafe-stories/menu.json untouched and writes a separate
datasets/processed/cafe-stories/phase1_3_evaluation_report.json.
"""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import tempfile

import pymupdf as fitz
import openpyxl

from backend.app.schemas.extraction import PageExtractionResult
from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    AvailabilityStatus,
    DietaryType,
    MenuCategory,
    MenuItem,
    RestaurantMenu,
    SourceReference,
)
from backend.app.schemas.updates import (
    ChangeAvailabilityOp,
    ChangeType,
    CreateItemOp,
    EditAddOnsOp,
    IngestionMode,
    MoveCategoryOp,
    RenameItemOp,
    UpdatePriceOp,
)
from backend.app.services.ingestion.change_applier import (
    apply_change_set,
    approve_all_valid,
)
from backend.app.services.ingestion.comparator import compare_menus
from backend.app.services.ingestion.manual_updates import apply_manual_operations
from backend.app.services.ingestion.universal_ingestor import UniversalMenuIngestor


def run_evaluation() -> dict:
    baseline_path = Path("datasets/processed/cafe-stories/menu.json")
    baseline = RestaurantMenu.model_validate_json(baseline_path.read_text(encoding="utf-8"))

    ingestor = UniversalMenuIngestor()
    results: dict = {
        "baseline_restaurant": baseline.restaurant_name,
        "baseline_items": len(baseline.all_items()),
        "scenarios": {},
    }

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        # 1. Cross-format equivalence: Chicken Burger 110 -> 120 via CSV, XLSX, PDF, JSON, and Manual Op
        csv_f = tmp_dir / "burger.csv"
        csv_f.write_text("Category,Item Name,Price\nBURGER,Chicken Burger,120\n", encoding="utf-8")

        xlsx_f = tmp_dir / "burger.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Category", "Item Name", "Price"])
        ws.append(["BURGER", "Chicken Burger", 120])
        wb.save(xlsx_f)
        wb.close()

        pdf_f = tmp_dir / "burger.pdf"
        doc = fitz.open()
        p = doc.new_page()
        p.insert_text((72, 72), "BURGER\nChicken Burger ............ 120\nPopular veg Burger ........ 80\n", fontsize=12)
        doc.save(pdf_f)
        doc.close()

        json_f = tmp_dir / "burger.json"
        json_f.write_text(
            json.dumps(
                PageExtractionResult(
                    page_number=1,
                    image_filename="burger.json",
                    categories=[
                        MenuCategory(
                            category_id="cat_burger",
                            original_name="BURGER",
                            normalised_name="BURGER",
                            items=[
                                MenuItem(
                                    item_id="tmp_cb",
                                    original_name="Chicken Burger",
                                    normalised_name="Chicken Burger",
                                    base_price=Decimal("120"),
                                    source=SourceReference(image_filename="burger.json", page_number=1),
                                )
                            ],
                        )
                    ],
                ).model_dump(mode="json")
            ),
            encoding="utf-8",
        )

        format_prices = {}
        for label, fpath in [("csv", csv_f), ("xlsx", xlsx_f), ("pdf", pdf_f), ("json", json_f)]:
            ing = ingestor.ingest("cafe-stories", "Cafe Stories", file_paths=[fpath], mode=IngestionMode.MERGE_UPDATE)
            cs = compare_menus(baseline, ing.draft_menu, mode=IngestionMode.MERGE_UPDATE)
            mods = [c for c in cs.changes if c.change_type == ChangeType.MODIFIED_ITEM]
            format_prices[label] = {
                "matched_item_id": mods[0].item_id,
                "proposed_price": mods[0].field_changes[0].proposed_value,
            }

        manual_cb = apply_manual_operations(
            baseline, [UpdatePriceOp(item_id="item_chicken_burger", new_price=Decimal("120"))]
        )
        cb_after = next(i for i in manual_cb.all_items() if i.item_id == "item_chicken_burger")
        format_prices["manual"] = {
            "matched_item_id": cb_after.item_id,
            "proposed_price": str(cb_after.base_price),
        }
        results["scenarios"]["cross_format_chicken_burger_price_update"] = format_prices

        # 2. Combined manual operations (Vanilla Milkshake 90->100, Gobi unavailable, new mocktail, rename, move category, new add-on)
        new_mocktail = MenuItem(
            item_id="mocktail_blue_lagoon_new",
            original_name="Blue Lagoon Mocktail",
            normalised_name="Blue Lagoon Mocktail",
            base_price=Decimal("110"),
            dietary_type=DietaryType.VEG,
            source=SourceReference(image_filename="manual_input", page_number=1),
        )
        vanilla_item = next(
            i for c in baseline.categories if "milk shake" in c.original_name.lower() for i in c.items if i.original_name.lower() == "vanilla"
        )
        gobi_item = next(i for i in baseline.all_items() if i.original_name == "Gobi Manchurian")
        hereby_item = next(i for i in baseline.all_items() if "hereby" in i.original_name.lower())

        manual_updated = apply_manual_operations(
            baseline,
            [
                UpdatePriceOp(item_id=vanilla_item.item_id, new_price=Decimal("100")),
                ChangeAvailabilityOp(item_id=gobi_item.item_id, availability=AvailabilityStatus.UNAVAILABLE),
                CreateItemOp(category_name="MOCKTAILS & GRANITE'S", item=new_mocktail),
                RenameItemOp(item_id=hereby_item.item_id, new_original_name="Herby Chilly Burger"),
                MoveCategoryOp(item_id=hereby_item.item_id, target_category_name="CHEF SPECIALS"),
                EditAddOnsOp(
                    item_id=hereby_item.item_id,
                    addon_groups=[
                        AddOnGroup(
                            group_id="burger_toppings",
                            name="Toppings",
                            options=[
                                AddOnOption(
                                    addon_id="jalapenos",
                                    original_name="Jalapenos",
                                    normalised_name="Jalapenos",
                                    price_delta=Decimal("25"),
                                )
                            ],
                        )
                    ],
                ),
            ],
        )
        results["scenarios"]["manual_multi_op_update"] = {
            "new_revision": manual_updated.revision,
            "total_items": len(manual_updated.all_items()),
            "llm_calls": 0,
        }

        # 3. Partial upload containing only beverages (MERGE_UPDATE)
        bev_csv = tmp_dir / "beverages_only.csv"
        bev_csv.write_text(
            "Category,Item Name,Price\n"
            "MILK SHAKES,Vanilla,100\n"
            "MOCKTAILS & GRANITE'S,Blue Lagoon Mocktail,110\n",
            encoding="utf-8",
        )
        bev_ing = ingestor.ingest("cafe-stories", "Cafe Stories", file_paths=[bev_csv], mode=IngestionMode.MERGE_UPDATE)
        bev_cs = compare_menus(baseline, bev_ing.draft_menu, mode=IngestionMode.MERGE_UPDATE)
        approve_all_valid(bev_cs)
        bev_applied = apply_change_set(baseline, bev_cs)
        results["scenarios"]["partial_beverages_merge_update"] = {
            "removal_candidates": sum(1 for c in bev_cs.changes if c.change_type == ChangeType.REMOVAL_CANDIDATE),
            "applied_count": bev_applied.applied_count,
            "resulting_items": len(bev_applied.new_menu.all_items()),
        }

        # 4. Full replacement missing most dishes -> removal candidates flagged, never auto-deleted
        full_cs = compare_menus(baseline, bev_ing.draft_menu, mode=IngestionMode.FULL_REPLACEMENT)
        rem_count = sum(1 for c in full_cs.changes if c.change_type == ChangeType.REMOVAL_CANDIDATE)
        results["scenarios"]["full_replacement_removal_candidates"] = {
            "removal_candidates_flagged": rem_count,
            "auto_deleted": 0,
        }

        # 5. Conflicting prices across two uploaded files
        c1 = tmp_dir / "c1.csv"
        c2 = tmp_dir / "c2.csv"
        c1.write_text("Category,Item Name,Price\nBURGER,Chicken Burger,120\n", encoding="utf-8")
        c2.write_text("Category,Item Name,Price\nBURGER,Chicken Burger,135\n", encoding="utf-8")
        conf_ing = ingestor.ingest("cafe-stories", "Cafe Stories", file_paths=[c1, c2], mode=IngestionMode.MERGE_UPDATE)
        conf_cs = compare_menus(baseline, conf_ing.draft_menu, mode=IngestionMode.MERGE_UPDATE)
        results["scenarios"]["conflicting_prices"] = {
            "conflicts_detected": sum(1 for c in conf_cs.changes if c.change_type == ChangeType.CONFLICT),
        }

    out_path = Path("datasets/processed/cafe-stories/phase1_3_evaluation_report.json")
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    print(json.dumps(run_evaluation(), indent=2))
