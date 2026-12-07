"""Local review and manual correction utility for extracted RestaurantMenu JSON."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from backend.app.schemas.menu import (
    AddOnOption,
    AllergenStatus,
    AvailabilityStatus,
    ComboOption,
    DietaryType,
    FieldProvenance,
    MenuItem,
    MenuReviewStatus,
    PriceVariant,
    RestaurantMenu,
    VerificationStatus,
)


def validate_menu(menu: RestaurantMenu) -> RestaurantMenu:
    """Re-run full Pydantic schema validation on a mutated RestaurantMenu."""
    return RestaurantMenu.model_validate(menu.model_dump())


def load_menu(menu_path: Path) -> RestaurantMenu:
    """Load and validate a RestaurantMenu from JSON."""
    return RestaurantMenu.model_validate_json(menu_path.read_text(encoding="utf-8"))


def save_menu(menu: RestaurantMenu, menu_path: Path) -> None:
    """Validate and persist a RestaurantMenu to JSON."""
    validated = validate_menu(menu)
    menu_path.parent.mkdir(parents=True, exist_ok=True)
    menu_path.write_text(validated.model_dump_json(indent=2), encoding="utf-8")


def find_item(menu: RestaurantMenu, item_id: str) -> MenuItem | None:
    """Find a MenuItem by its unique item_id."""
    for item in menu.all_items():
        if item.item_id == item_id:
            return item
    return None


def _record_correction(item: MenuItem, field_path: str, note: str | None) -> None:
    item.field_provenance[field_path] = FieldProvenance(
        source=item.source,
        verification_status=VerificationStatus.CORRECTED,
        inferred_by_ai=False,
        notes=note,
    )


def apply_item_correction(
    menu: RestaurantMenu,
    item_id: str,
    *,
    original_name: str | None = None,
    normalised_name: str | None = None,
    base_price: Decimal | None = None,
    availability: AvailabilityStatus | None = None,
    dietary_type: DietaryType | None = None,
    note: str | None = None,
) -> MenuItem:
    """Apply a manual correction to an item, validate schema, and record provenance."""
    item = find_item(menu, item_id)
    if item is None:
        raise KeyError(f"Item '{item_id}' not found in menu.")

    old_state = item.model_copy(deep=True)
    old_status = menu.review_status
    try:
        if original_name is not None:
            item.original_name = original_name
            _record_correction(item, "original_name", note)
        if normalised_name is not None:
            item.normalised_name = normalised_name
            _record_correction(item, "normalised_name", note)
        if base_price is not None:
            item.base_price = base_price
            _record_correction(item, "base_price", note)
        if availability is not None:
            item.availability = availability
            _record_correction(item, "availability", note)
        if dietary_type is not None:
            item.dietary_type = dietary_type
            _record_correction(item, "dietary_type", note)

        if menu.review_status == MenuReviewStatus.DRAFT:
            menu.review_status = MenuReviewStatus.IN_REVIEW

        validate_menu(menu)
    except Exception:
        item.__dict__.update(old_state.__dict__)
        menu.review_status = old_status
        raise
    return item


def apply_variant_correction(
    menu: RestaurantMenu,
    item_id: str,
    variant_id: str,
    *,
    label: str | None = None,
    price: Decimal | None = None,
    portion_size: str | None = None,
    preparation: str | None = None,
    dietary_type: DietaryType | None = None,
    note: str | None = None,
) -> PriceVariant:
    """Apply a manual correction to a PriceVariant and validate schema."""
    item = find_item(menu, item_id)
    if item is None:
        raise KeyError(f"Item '{item_id}' not found in menu.")

    target: PriceVariant | None = next(
        (v for v in item.price_variants if v.variant_id == variant_id), None
    )
    if target is None:
        raise KeyError(f"Variant '{variant_id}' not found on item '{item_id}'.")

    old_state = item.model_copy(deep=True)
    old_status = menu.review_status
    try:
        if label is not None:
            target.label = label
        if price is not None:
            target.price = price
        if portion_size is not None:
            target.portion_size = portion_size
        if preparation is not None:
            target.preparation = preparation
        if dietary_type is not None:
            target.dietary_type = dietary_type

        _record_correction(item, f"price_variants.{variant_id}", note)
        if menu.review_status == MenuReviewStatus.DRAFT:
            menu.review_status = MenuReviewStatus.IN_REVIEW

        validate_menu(menu)
    except Exception:
        item.__dict__.update(old_state.__dict__)
        menu.review_status = old_status
        raise
    return target


def apply_addon_correction(
    menu: RestaurantMenu,
    item_id: str,
    addon_id: str,
    *,
    original_name: str | None = None,
    normalised_name: str | None = None,
    price_delta: Decimal | None = None,
    mark_free: bool = False,
    note: str | None = None,
) -> AddOnOption:
    """Apply a manual correction to an AddOnOption and validate schema."""
    item = find_item(menu, item_id)
    if item is None:
        raise KeyError(f"Item '{item_id}' not found in menu.")

    target: AddOnOption | None = None
    for grp in item.addon_groups:
        for opt in grp.options:
            if opt.addon_id == addon_id:
                target = opt
                break
        if target is not None:
            break

    if target is None:
        raise KeyError(f"Add-on '{addon_id}' not found on item '{item_id}'.")

    old_state = item.model_copy(deep=True)
    old_status = menu.review_status
    try:
        if original_name is not None:
            target.original_name = original_name
        if normalised_name is not None:
            target.normalised_name = normalised_name
        if mark_free:
            target.price_delta = Decimal("0")
        elif price_delta is not None:
            target.price_delta = price_delta

        _record_correction(item, f"addon_groups.{addon_id}", note)
        if menu.review_status == MenuReviewStatus.DRAFT:
            menu.review_status = MenuReviewStatus.IN_REVIEW

        validate_menu(menu)
    except Exception:
        item.__dict__.update(old_state.__dict__)
        menu.review_status = old_status
        raise
    return target


def apply_combo_option_correction(
    menu: RestaurantMenu,
    item_id: str,
    option_id: str,
    *,
    original_name: str | None = None,
    normalised_name: str | None = None,
    price_delta: Decimal | None = None,
    note: str | None = None,
) -> ComboOption:
    """Apply a manual correction to a ComboOption and validate schema."""
    item = find_item(menu, item_id)
    if item is None:
        raise KeyError(f"Item '{item_id}' not found in menu.")

    target: ComboOption | None = None
    for grp in item.combo_components:
        for opt in grp.options:
            if opt.option_id == option_id:
                target = opt
                break
        if target is not None:
            break

    if target is None:
        raise KeyError(f"Combo option '{option_id}' not found on item '{item_id}'.")

    old_state = item.model_copy(deep=True)
    old_status = menu.review_status
    try:
        if original_name is not None:
            target.original_name = original_name
        if normalised_name is not None:
            target.normalised_name = normalised_name
        if price_delta is not None:
            target.price_delta = price_delta

        _record_correction(item, f"combo_components.{option_id}", note)
        if menu.review_status == MenuReviewStatus.DRAFT:
            menu.review_status = MenuReviewStatus.IN_REVIEW

        validate_menu(menu)
    except Exception:
        item.__dict__.update(old_state.__dict__)
        menu.review_status = old_status
        raise
    return target


def resolve_ambiguity(
    menu: RestaurantMenu,
    flag_id: str,
    resolution_note: str,
) -> None:
    """Mark an ambiguity flag as resolved with a human note."""
    for flag in menu.ambiguities:
        if flag.flag_id == flag_id:
            flag.resolved = True
            flag.resolution_note = resolution_note
            if menu.review_status == MenuReviewStatus.DRAFT:
                menu.review_status = MenuReviewStatus.IN_REVIEW
            validate_menu(menu)
            return
    raise KeyError(f"Ambiguity flag '{flag_id}' not found.")


def mark_menu_reviewed(
    menu: RestaurantMenu,
    reviewer: str,
    allow_unresolved_ambiguities: bool = False,
) -> RestaurantMenu:
    """Transition menu to REVIEWED status after manual verification.

    Incomplete or failed page extractions are never eligible for publication/reviewed status.
    """
    if not menu.extraction_complete or menu.failed_pages:
        raise ValueError(
            f"Cannot mark menu as reviewed: extraction is incomplete (failed pages: {menu.failed_pages})."
        )

    unresolved = [flag for flag in menu.ambiguities if not flag.resolved]
    if unresolved and not allow_unresolved_ambiguities:
        raise ValueError(
            f"Cannot mark menu as reviewed: {len(unresolved)} unresolved ambiguity flag(s) remain."
        )
    menu.review_status = MenuReviewStatus.REVIEWED
    menu.reviewed_by = reviewer
    menu.reviewed_at = datetime.now(timezone.utc)
    return validate_menu(menu)


def format_review_summary(menu: RestaurantMenu) -> str:
    """Render a human-readable review summary of extracted menu data and open issues."""
    items = menu.all_items()
    lines: list[str] = [
        f"=== Palate Menu Review: {menu.restaurant_name} ({menu.restaurant_id}) ===",
        f"Review Status       : {menu.review_status.value}",
        f"Extraction Complete : {menu.extraction_complete} (failed pages: {menu.failed_pages})",
        f"Publish Eligible    : {menu.is_eligible_for_publication}",
        f"Currency            : {menu.currency} | Tax Status: {menu.tax_status.value}",
        f"Categories          : {len(menu.categories)} | Total Items: {len(items)}",
        "",
        "--- Categories & Items ---",
    ]

    for cat in menu.categories:
        lines.append(f"\n[{cat.category_id}] {cat.original_name} ({cat.normalised_name})")
        for item in cat.items:
            lines.extend(_format_item_lines(item, menu.currency))
        for sub in cat.subcategories:
            lines.append(f"  Subcategory [{sub.subcategory_id}]: {sub.original_name} ({sub.normalised_name})")
            for item in sub.items:
                lines.extend(_format_item_lines(item, menu.currency, indent="    "))

    unresolved = [flag for flag in menu.ambiguities if not flag.resolved]
    lines.append("")
    lines.append(f"--- Unresolved Ambiguities ({len(unresolved)}) ---")
    if not unresolved:
        lines.append("  None")
    else:
        for flag in unresolved:
            src = (
                f" [page {flag.source.page_number}: {flag.source.image_filename}]"
                if flag.source
                else ""
            )
            lines.append(
                f"  - ({flag.flag_id}) [{flag.issue_type.value}] {flag.description}{src}"
            )

    missing_price = [i for i in items if i.base_price is None and not i.price_variants]
    missing_allergens = [i for i in items if i.allergen_info.status == AllergenStatus.UNKNOWN]
    lines.append("")
    lines.append("--- Missing Information Summary ---")
    lines.append(f"  Items missing price     : {len(missing_price)}")
    lines.append(f"  Items unknown allergens : {len(missing_allergens)}")
    lines.append(f"  Potential duplicates    : {len(menu.potential_duplicates)}")
    return "\n".join(lines)


def _format_addon_charge(price_delta: Decimal | None, currency: str) -> str:
    if price_delta is None:
        return "charge unknown"
    if price_delta == Decimal("0"):
        return "free"
    return f"+{currency} {price_delta}"


def _format_item_lines(item: MenuItem, currency: str, indent: str = "  ") -> list[str]:
    price_str = f"{currency} {item.base_price}" if item.base_price is not None else "Price via variants / missing"
    out = [
        f"{indent}- [{item.item_id}] {item.original_name} ({item.normalised_name}) | "
        f"{price_str} | {item.dietary_type.value} | "
        f"src: p{item.source.page_number} ({item.source.image_filename})"
    ]
    for variant in item.price_variants:
        out.append(f"{indent}    * Variant [{variant.variant_id}]: {variant.label} -> {currency} {variant.price}")
    for group in item.addon_groups:
        opts = ", ".join(
            f"{o.original_name} [{o.addon_id}] ({_format_addon_charge(o.price_delta, currency)})"
            for o in group.options
        )
        out.append(f"{indent}    * Add-ons ({group.name}): {opts}")
    for comp in item.combo_components:
        opts = ", ".join(
            f"{o.original_name} [{o.option_id}]"
            + (f" (+{currency} {o.price_delta})" if o.price_delta else "")
            for o in comp.options
        )
        out.append(
            f"{indent}    * Combo [{comp.name} ({comp.min_selections}-{comp.max_selections})]: {opts}"
        )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Palate local menu review utility")
    parser.add_argument("menu_json", type=Path, help="Path to extracted menu.json")
    parser.add_argument("--fix-item", help="Item ID to correct")
    parser.add_argument("--fix-variant", help="Variant ID (requires --fix-item)")
    parser.add_argument("--fix-addon", help="Add-on ID (requires --fix-item)")
    parser.add_argument("--fix-combo-option", help="Combo option ID (requires --fix-item)")
    parser.add_argument("--set-price", type=Decimal, help="Corrected price or price_delta")
    parser.add_argument("--set-name", help="Corrected original_name or variant label")
    parser.add_argument("--mark-free", action="store_true", help="Mark add-on as explicitly free (0)")
    parser.add_argument("--resolve-flag", help="Ambiguity flag_id to mark resolved")
    parser.add_argument("--resolution-note", default="Verified manually", help="Note for --resolve-flag")
    parser.add_argument("--mark-reviewed-by", help="Reviewer name to mark menu as reviewed")
    parser.add_argument(
        "--allow-unresolved",
        action="store_true",
        help="Allow marking reviewed even if non-critical ambiguities remain",
    )
    args = parser.parse_args(argv)

    menu = load_menu(args.menu_json)
    modified = False

    if args.fix_item:
        if args.fix_variant:
            apply_variant_correction(
                menu,
                args.fix_item,
                args.fix_variant,
                label=args.set_name,
                price=args.set_price,
                note="Manual CLI variant correction",
            )
        elif args.fix_addon:
            apply_addon_correction(
                menu,
                args.fix_item,
                args.fix_addon,
                original_name=args.set_name,
                price_delta=args.set_price,
                mark_free=args.mark_free,
                note="Manual CLI add-on correction",
            )
        elif args.fix_combo_option:
            apply_combo_option_correction(
                menu,
                args.fix_item,
                args.fix_combo_option,
                original_name=args.set_name,
                price_delta=args.set_price,
                note="Manual CLI combo option correction",
            )
        else:
            apply_item_correction(
                menu,
                args.fix_item,
                original_name=args.set_name,
                base_price=args.set_price,
                note="Manual CLI review correction",
            )
        modified = True

    if args.resolve_flag:
        resolve_ambiguity(menu, args.resolve_flag, args.resolution_note)
        modified = True

    if args.mark_reviewed_by:
        mark_menu_reviewed(
            menu,
            reviewer=args.mark_reviewed_by,
            allow_unresolved_ambiguities=args.allow_unresolved,
        )
        modified = True

    if modified:
        save_menu(menu, args.menu_json)
        print(f"Saved updates to {args.menu_json}\n")

    print(format_review_summary(menu))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
