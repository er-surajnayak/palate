"""Unit tests for the universal Palate menu schema and data integrity constraints."""

from decimal import Decimal
import pytest
from pydantic import ValidationError

from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    AllergenStatus,
    AvailabilityStatus,
    ComboComponentGroup,
    ComboOption,
    DietaryType,
    MenuCategory,
    MenuItem,
    MenuReviewStatus,
    MenuSubcategory,
    PriceVariant,
    RestaurantMenu,
    SourceReference,
    TaxStatus,
)


def _src(page: int = 1) -> SourceReference:
    return SourceReference(image_filename=f"page_{page}.jpg", page_number=page)


def test_cafe_stories_complex_variants_addons_and_combos() -> None:
    """Verify the schema cleanly models all real-world Cafe Stories menu complexities."""
    hot_wings = MenuItem(
        item_id="wings_hot",
        original_name="Hot Wings",
        normalised_name="Hot Wings",
        dietary_type=DietaryType.NON_VEG,
        price_variants=[
            PriceVariant(variant_id="3pc", label="3 Pcs", price=Decimal("149.00"), portion_size="3 pcs"),
            PriceVariant(variant_id="6pc", label="6 Pcs", price=Decimal("269.00"), portion_size="6 pcs"),
        ],
        source=_src(1),
    )

    chicken_dish = MenuItem(
        item_id="chilli_chicken",
        original_name="Chilli Chicken",
        normalised_name="Chilli Chicken",
        dietary_type=DietaryType.NON_VEG,
        price_variants=[
            PriceVariant(variant_id="bone", label="With Bone", price=Decimal("220.00"), preparation="bone"),
            PriceVariant(variant_id="boneless", label="Boneless", price=Decimal("250.00"), preparation="boneless"),
        ],
        source=_src(2),
    )

    fried_rice = MenuItem(
        item_id="fried_rice",
        original_name="Veg Fried Rice",
        normalised_name="Veg Fried Rice",
        dietary_type=DietaryType.VEG,
        price_variants=[
            PriceVariant(variant_id="regular", label="Regular", price=Decimal("160.00"), preparation="regular"),
            PriceVariant(variant_id="schezwan", label="Schezwan", price=Decimal("180.00"), preparation="schezwan"),
        ],
        source=_src(2),
    )

    fries = MenuItem(
        item_id="classic_fries",
        original_name="French Fries",
        normalised_name="French Fries",
        dietary_type=DietaryType.VEG,
        price_variants=[
            PriceVariant(variant_id="reg", label="Regular", price=Decimal("99.00"), portion_size="Regular"),
            PriceVariant(variant_id="lrg", label="Large", price=Decimal("139.00"), portion_size="Large"),
        ],
        addon_groups=[
            AddOnGroup(
                group_id="cheese_addon",
                name="Add-ons",
                min_selections=0,
                max_selections=1,
                options=[
                    AddOnOption(
                        addon_id="extra_cheese",
                        original_name="Extra Cheese",
                        normalised_name="Extra Cheese",
                        price_delta=Decimal("35.00"),
                        dietary_type=DietaryType.VEG,
                    )
                ],
            )
        ],
        source=_src(1),
    )

    pasta = MenuItem(
        item_id="alfredo_pasta",
        original_name="Alfredo Pasta",
        normalised_name="Alfredo Pasta",
        price_variants=[
            PriceVariant(variant_id="veg", label="Veg", price=Decimal("210.00"), dietary_type=DietaryType.VEG),
            PriceVariant(variant_id="non_veg", label="Chicken", price=Decimal("250.00"), dietary_type=DietaryType.NON_VEG),
        ],
        source=_src(3),
    )

    iced_tea = MenuItem(
        item_id="iced_tea",
        original_name="Iced Tea",
        normalised_name="Iced Tea",
        base_price=Decimal("90.00"),
        dietary_type=DietaryType.VEG,
        addon_groups=[
            AddOnGroup(
                group_id="flavours",
                name="Flavour Surcharge",
                min_selections=0,
                max_selections=1,
                options=[
                    AddOnOption(
                        addon_id="peach",
                        original_name="Peach Flavour",
                        normalised_name="Peach Flavour",
                        price_delta=Decimal("20.00"),
                    )
                ],
            )
        ],
        source=_src(4),
    )

    combo = MenuItem(
        item_id="meal_combo_1",
        original_name="Chinese & Shake Combo",
        normalised_name="Chinese and Shake Combo",
        base_price=Decimal("349.00"),
        is_combo=True,
        combo_components=[
            ComboComponentGroup(
                group_id="base_choice",
                name="Choice of Base",
                min_selections=1,
                max_selections=1,
                options=[
                    ComboOption(option_id="rice", original_name="Fried Rice", normalised_name="Fried Rice"),
                    ComboOption(option_id="noodles", original_name="Hakka Noodles", normalised_name="Hakka Noodles"),
                ],
            ),
            ComboComponentGroup(
                group_id="shake_choice",
                name="Choice of Milkshake",
                min_selections=1,
                max_selections=1,
                options=[
                    ComboOption(option_id="choc", original_name="Chocolate", normalised_name="Chocolate"),
                    ComboOption(option_id="straw", original_name="Strawberry", normalised_name="Strawberry"),
                    ComboOption(option_id="oreo", original_name="Oreo", normalised_name="Oreo", price_delta=Decimal("20.00")),
                ],
            ),
        ],
        source=_src(5),
    )

    menu = RestaurantMenu(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        categories=[
            MenuCategory(
                category_id="cat_main",
                original_name="Menu",
                normalised_name="Menu",
                items=[hot_wings, chicken_dish, fried_rice, fries, pasta, iced_tea, combo],
            )
        ],
    )

    assert menu.review_status == MenuReviewStatus.DRAFT
    assert menu.tax_status == TaxStatus.UNKNOWN
    assert len(menu.all_items()) == 7
    assert hot_wings.allergen_info.status == AllergenStatus.UNKNOWN
    assert hot_wings.availability == AvailabilityStatus.UNKNOWN


def test_duplicate_item_ids_rejected() -> None:
    """Duplicate item_ids across categories or subcategories must fail validation."""
    item_a = MenuItem(
        item_id="dup_id",
        original_name="Dish A",
        normalised_name="Dish A",
        base_price=Decimal("100"),
        source=_src(1),
    )
    item_b = MenuItem(
        item_id="dup_id",
        original_name="Dish B",
        normalised_name="Dish B",
        base_price=Decimal("120"),
        source=_src(2),
    )

    with pytest.raises(ValidationError, match="Duplicate item_id"):
        RestaurantMenu(
            restaurant_id="r1",
            restaurant_name="Test",
            categories=[
                MenuCategory(
                    category_id="c1",
                    original_name="Cat 1",
                    normalised_name="Cat 1",
                    items=[item_a],
                    subcategories=[
                        MenuSubcategory(
                            subcategory_id="s1",
                            original_name="Sub 1",
                            normalised_name="Sub 1",
                            items=[item_b],
                        )
                    ],
                )
            ],
        )


def test_invalid_prices_rejected() -> None:
    """Negative or non-finite prices must raise ValidationError."""
    with pytest.raises(ValidationError, match="negative"):
        MenuItem(
            item_id="bad_price",
            original_name="Bad Price",
            normalised_name="Bad Price",
            base_price=Decimal("-10.00"),
            source=_src(1),
        )

    with pytest.raises(ValidationError, match="finite"):
        PriceVariant(
            variant_id="nan_var",
            label="NaN",
            price=Decimal("NaN"),
        )

    with pytest.raises(ValidationError, match="negative"):
        AddOnOption(
            addon_id="neg_addon",
            original_name="Neg",
            normalised_name="Neg",
            price_delta=Decimal("-5"),
        )


def test_invalid_selection_bounds_rejected() -> None:
    """max_selections < min_selections must fail validation."""
    with pytest.raises(ValidationError, match="max_selections"):
        ComboComponentGroup(
            group_id="g1",
            name="Base",
            min_selections=2,
            max_selections=1,
            options=[ComboOption(option_id="o1", original_name="Rice", normalised_name="Rice")],
        )


def test_unknown_vs_free_addon_and_nested_id_uniqueness() -> None:
    """Distinguish unknown add-on price (None) from free (0) and reject duplicate nested IDs."""
    unknown_addon = AddOnOption(
        addon_id="a1",
        original_name="Secret Sauce",
        normalised_name="Secret Sauce",
    )
    free_addon = AddOnOption(
        addon_id="a2",
        original_name="Oregano",
        normalised_name="Oregano",
        price_delta=Decimal("0"),
    )
    assert unknown_addon.price_delta is None
    assert free_addon.price_delta == Decimal("0")

    with pytest.raises(ValidationError, match="Duplicate variant_id"):
        MenuItem(
            item_id="i1",
            original_name="Wings",
            normalised_name="Wings",
            price_variants=[
                PriceVariant(variant_id="v1", label="3 pcs", price=Decimal("149")),
                PriceVariant(variant_id="v1", label="6 pcs", price=Decimal("269")),
            ],
            source=_src(1),
        )

    with pytest.raises(ValidationError, match="Duplicate addon_id"):
        AddOnGroup(
            group_id="g1",
            name="Toppings",
            options=[free_addon, free_addon],
        )

    with pytest.raises(ValidationError, match="Duplicate option_id"):
        ComboComponentGroup(
            group_id="cg1",
            name="Shake",
            options=[
                ComboOption(option_id="o1", original_name="Choc", normalised_name="Choc"),
                ComboOption(option_id="o1", original_name="Vanilla", normalised_name="Vanilla"),
            ],
        )

    with pytest.raises(ValidationError, match="Duplicate subcategory_id"):
        MenuCategory(
            category_id="c1",
            original_name="Main",
            normalised_name="Main",
            subcategories=[
                MenuSubcategory(subcategory_id="s1", original_name="A", normalised_name="A"),
                MenuSubcategory(subcategory_id="s1", original_name="B", normalised_name="B"),
            ],
        )


def test_incomplete_extraction_not_eligible_for_publication() -> None:
    menu = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        review_status=MenuReviewStatus.REVIEWED,
        failed_pages=[2],
    )
    assert menu.extraction_complete is False
    assert menu.is_eligible_for_publication is False
