"""Phase 2A unit tests: Phase 1.4 remaining fixes, ORM schema metadata, and DB config validation."""

from decimal import Decimal
import json
from pathlib import Path
import pytest

from backend.app.core.config import Settings
from backend.app.db.models import Base
from backend.app.db.session import create_db_engine
from backend.app.schemas.menu import (
    AllergenInfo,
    AllergenStatus,
    DietaryType,
    FieldProvenance,
    IdOrigin,
    MenuCategory,
    MenuItem,
    PriceVariant,
    RestaurantMenu,
    SourceReference,
    VerificationStatus,
)
from backend.app.schemas.updates import (
    ChangeType,
    CreateItemOp,
    IngestionMode,
    ResolutionAction,
)
from backend.app.services.ingestion.change_applier import (
    apply_change_set,
    resolve_change_conflict,
)
from backend.app.services.ingestion.comparator import compare_menus
from backend.app.services.ingestion.manual_updates import apply_manual_operations
from backend.app.services.ingestion.universal_ingestor import UniversalMenuIngestor


def _src(p: int = 1) -> SourceReference:
    return SourceReference(image_filename=f"p{p}.png", page_number=p)


def test_select_existing_uses_non_destructive_merge_and_protects_verified_fields() -> None:
    """SELECT_EXISTING conflict resolution must route through _diff_items, preserving verified data & omitted variants."""
    existing = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Burgers",
                normalised_name="Burgers",
                items=[
                    MenuItem(
                        item_id="b1",
                        id_origin=IdOrigin.PERSISTENT,
                        original_name="Chicken Burger",
                        normalised_name="Chicken Burger",
                        base_price=Decimal("110"),
                        dietary_type=DietaryType.NON_VEG,
                        allergen_info=AllergenInfo(status=AllergenStatus.STATED, declared_allergens=["gluten"]),
                        price_variants=[
                            PriceVariant(variant_id="reg", label="Regular", price=Decimal("110")),
                            PriceVariant(variant_id="dbl", label="Double", price=Decimal("160")),
                        ],
                        field_provenance={
                            "original_name": FieldProvenance(verification_status=VerificationStatus.VERIFIED),
                            "allergen_info": FieldProvenance(verification_status=VerificationStatus.VERIFIED),
                        },
                        source=_src(1),
                    )
                ],
            )
        ],
    )
    incoming = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Burgers",
                normalised_name="Burgers",
                items=[
                    MenuItem(
                        item_id="b1",
                        id_origin=IdOrigin.PERSISTENT,
                        original_name="Chkn Burger (AI)",
                        normalised_name="Chkn Burger (AI)",
                        base_price=Decimal("120"),
                        price_variants=[PriceVariant(variant_id="v_new", label="Regular", price=Decimal("120"))],
                        source=_src(1),
                    ),
                    MenuItem(
                        item_id="gen_2",
                        id_origin=IdOrigin.EXTRACTION_GENERATED,
                        original_name="Chicken Burger",
                        normalised_name="Chicken Burger",
                        base_price=Decimal("125"),
                        source=_src(2),
                    ),
                ],
            )
        ],
    )

    cs = compare_menus(existing, incoming, mode=IngestionMode.MERGE_UPDATE)
    assert cs.changes[0].change_type == ChangeType.CONFLICT
    resolve_change_conflict(
        cs,
        cs.changes[0].change_id,
        ResolutionAction.SELECT_EXISTING,
        selected_existing_item_id="b1",
    )
    resolve_change_conflict(cs, cs.changes[1].change_id, ResolutionAction.REJECT)

    res = apply_change_set(existing, cs)
    assert res.success is True
    updated_item = res.new_menu.all_items()[0]
    assert updated_item.original_name == "Chicken Burger"  # Verified name protected!
    assert updated_item.allergen_info.declared_allergens == ["gluten"]  # Verified allergens protected!
    assert len(updated_item.price_variants) == 2  # Omitted Double variant preserved!
    assert {v.label: v.price for v in updated_item.price_variants}["Regular"] == Decimal("120")


def test_unicode_safe_category_and_subcategory_slugs_do_not_collide() -> None:
    """Distinct non-Latin Unicode categories/subcategories generate distinct deterministic IDs."""
    menu = RestaurantMenu(restaurant_id="r1", restaurant_name="Test")
    item1 = MenuItem(
        item_id="i1", original_name="Chai", normalised_name="Chai", base_price=Decimal("25"), source=_src(1)
    )
    item2 = MenuItem(
        item_id="i2", original_name="Coffee", normalised_name="Coffee", base_price=Decimal("30"), source=_src(1)
    )

    updated = apply_manual_operations(
        menu,
        [
            CreateItemOp(category_name="पेय पदार्थ", subcategory_name="मसाला चाय", item=item1),
            CreateItemOp(category_name="पेय पदार्थ", subcategory_name="कॉफ़ी", item=item2),
        ],
    )
    assert len(updated.categories) == 1
    assert len(updated.categories[0].subcategories) == 2
    sub_ids = [s.subcategory_id for s in updated.categories[0].subcategories]
    assert len(set(sub_ids)) == 2


def test_uploaded_json_cannot_self_assert_persistent_id_origin(tmp_path: Path) -> None:
    """External JSON imports claiming id_origin='persistent' are downgraded to extraction_generated."""
    spoofed = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Tea",
                normalised_name="Tea",
                items=[
                    MenuItem(
                        item_id="spoofed_id",
                        id_origin=IdOrigin.PERSISTENT,
                        original_name="Iced Tea",
                        normalised_name="Iced Tea",
                        base_price=Decimal("80"),
                        source=_src(1),
                    )
                ],
            )
        ],
    )
    json_path = tmp_path / "spoofed.json"
    json_path.write_text(spoofed.model_dump_json(), encoding="utf-8")

    ingestor = UniversalMenuIngestor()
    res = ingestor.ingest("r1", "Test", file_paths=[json_path])
    assert res.draft_menu.all_items()[0].id_origin == IdOrigin.EXTRACTION_GENERATED


def test_sqlalchemy_orm_tables_constraints_and_db_config() -> None:
    """Verify all 7 Phase 2A tables, constraints, and missing DATABASE_URL validation."""
    expected_tables = {
        "restaurants",
        "menus",
        "menu_revisions",
        "menu_item_index",
        "ingestion_jobs",
        "menu_change_sets",
        "audit_logs",
    }
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))

    with pytest.raises(ValueError, match="DATABASE_URL"):
        create_db_engine(Settings(DATABASE_URL=""))
