"""Local review and manual correction utility for extracted RestaurantMenu JSON."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from backend.app.schemas.menu import (
    AllergenStatus,
    AvailabilityStatus,
    FieldProvenance,
    MenuItem,
    MenuReviewStatus,
    RestaurantMenu,
    VerificationStatus,
)


def load_menu(menu_path: Path) -> RestaurantMenu:
    """Load and validate a RestaurantMenu from JSON."""
    return RestaurantMenu.model_validate_json(menu_path.read_text(encoding="utf-8"))


def save_menu(menu: RestaurantMenu, menu_path: Path) -> None:
    """Persist a RestaurantMenu to JSON."""
    menu_path.parent.mkdir(parents=True, exist_ok=True)
    menu_path.write_text(menu.model_dump_json(indent=2), encoding="utf-8")


def find_item(menu: RestaurantMenu, item_id: str) -> MenuItem | None:
    """Find a MenuItem by its unique item_id."""
    for item in menu.all_items():
        if item.item_id == item_id:
            return item
    return None


def apply_item_correction(
    menu: RestaurantMenu,
    item_id: str,
    *,
    original_name: str | None = None,
    normalised_name: str | None = None,
    base_price: Decimal | None = None,
    availability: AvailabilityStatus | None = None,
    note: str | None = None,
) -> MenuItem:
    """Apply a manual correction to an item and record field-level provenance."""
    item = find_item(menu, item_id)
    if item is None:
        raise KeyError(f"Item '{item_id}' not found in menu.")

    if original_name is not None:
        item.original_name = original_name
        item.field_provenance["original_name"] = FieldProvenance(
            source=item.source,
            verification_status=VerificationStatus.CORRECTED,
            inferred_by_ai=False,
            notes=note,
        )
    if normalised_name is not None:
        item.normalised_name = normalised_name
        item.field_provenance["normalised_name"] = FieldProvenance(
            source=item.source,
            verification_status=VerificationStatus.CORRECTED,
            inferred_by_ai=False,
            notes=note,
        )
    if base_price is not None:
        if base_price < Decimal("0"):
            raise ValueError("Price cannot be negative.")
        item.base_price = base_price
        item.field_provenance["base_price"] = FieldProvenance(
            source=item.source,
            verification_status=VerificationStatus.CORRECTED,
            inferred_by_ai=False,
            notes=note,
        )
    if availability is not None:
        item.availability = availability
        item.field_provenance["availability"] = FieldProvenance(
            source=item.source,
            verification_status=VerificationStatus.CORRECTED,
            inferred_by_ai=False,
            notes=note,
        )

    if menu.review_status == MenuReviewStatus.DRAFT:
        menu.review_status = MenuReviewStatus.IN_REVIEW
    return item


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
            return
    raise KeyError(f"Ambiguity flag '{flag_id}' not found.")


def mark_menu_reviewed(
    menu: RestaurantMenu,
    reviewer: str,
    allow_unresolved_ambiguities: bool = False,
) -> RestaurantMenu:
    """Transition menu to REVIEWED status after manual verification."""
    unresolved = [flag for flag in menu.ambiguities if not flag.resolved]
    if unresolved and not allow_unresolved_ambiguities:
        raise ValueError(
            f"Cannot mark menu as reviewed: {len(unresolved)} unresolved ambiguity flag(s) remain."
        )
    menu.review_status = MenuReviewStatus.REVIEWED
    menu.reviewed_by = reviewer
    menu.reviewed_at = datetime.now(timezone.utc)
    return menu


def format_review_summary(menu: RestaurantMenu) -> str:
    """Render a human-readable review summary of extracted menu data and open issues."""
    items = menu.all_items()
    lines: list[str] = [
        f"=== Palate Menu Review: {menu.restaurant_name} ({menu.restaurant_id}) ===",
        f"Review Status : {menu.review_status.value}",
        f"Currency      : {menu.currency} | Tax Status: {menu.tax_status.value}",
        f"Categories    : {len(menu.categories)} | Total Items: {len(items)}",
        "",
        "--- Categories & Items ---",
    ]

    for cat in menu.categories:
        lines.append(f"\n[{cat.category_id}] {cat.original_name} ({cat.normalised_name})")
        for item in cat.items:
            lines.extend(_format_item_lines(item, menu.currency))
        for sub in cat.subcategories:
            lines.append(f"  Subcategory: {sub.original_name} ({sub.normalised_name})")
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
        opts = ", ".join(f"{o.original_name} (+{currency} {o.price_delta})" for o in group.options)
        out.append(f"{indent}    * Add-ons ({group.name}): {opts}")
    for comp in item.combo_components:
        opts = ", ".join(
            f"{o.original_name}" + (f" (+{currency} {o.price_delta})" if o.price_delta else "")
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
    parser.add_argument("--set-price", type=Decimal, help="Corrected base price for --fix-item")
    parser.add_argument("--set-name", help="Corrected original_name for --fix-item")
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
