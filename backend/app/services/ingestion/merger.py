"""Merges per-page extractions into a unified RestaurantMenu and detects duplicates."""

from __future__ import annotations

from difflib import SequenceMatcher
import re

from backend.app.schemas.extraction import PageExtractionResult
from backend.app.schemas.menu import (
    AllergenStatus,
    AmbiguityFlag,
    AmbiguityType,
    DuplicateCandidate,
    MenuCategory,
    MenuItem,
    MenuReviewStatus,
    RestaurantMenu,
    TaxStatus,
)


def _normalise_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _ensure_unique_item_id(item: MenuItem, page_number: int, seen_ids: set[str]) -> MenuItem:
    if item.item_id not in seen_ids:
        seen_ids.add(item.item_id)
        return item

    candidate = f"{item.item_id}_p{page_number}"
    counter = 2
    while candidate in seen_ids:
        candidate = f"{item.item_id}_p{page_number}_{counter}"
        counter += 1
    seen_ids.add(candidate)
    return item.model_copy(update={"item_id": candidate})


def detect_potential_duplicates(
    items: list[MenuItem],
    similarity_threshold: float = 0.88,
) -> list[DuplicateCandidate]:
    """Detect potential duplicate dishes without automatically merging them."""
    candidates: list[DuplicateCandidate] = []
    for idx, item_a in enumerate(items):
        norm_a = _normalise_key(item_a.normalised_name)
        if not norm_a:
            continue
        for item_b in items[idx + 1 :]:
            norm_b = _normalise_key(item_b.normalised_name)
            if not norm_b:
                continue

            if norm_a == norm_b:
                candidates.append(
                    DuplicateCandidate(
                        item_id_a=item_a.item_id,
                        item_id_b=item_b.item_id,
                        reason="Exact normalised dish name match",
                        similarity_score=1.0,
                    )
                )
            else:
                ratio = SequenceMatcher(None, norm_a, norm_b).ratio()
                if ratio >= similarity_threshold:
                    candidates.append(
                        DuplicateCandidate(
                            item_id_a=item_a.item_id,
                            item_id_b=item_b.item_id,
                            reason=f"High name similarity ({ratio:.2f})",
                            similarity_score=round(ratio, 3),
                        )
                    )
    return candidates


def merge_page_results(
    restaurant_id: str,
    restaurant_name: str,
    page_results: list[PageExtractionResult],
    default_currency: str = "INR",
) -> RestaurantMenu:
    """Combine extracted pages into a unified draft RestaurantMenu."""
    categories_by_key: dict[str, MenuCategory] = {}
    seen_category_ids: set[str] = set()
    seen_item_ids: set[str] = set()
    all_ambiguities: list[AmbiguityFlag] = []

    detected_currencies: set[str] = set()
    detected_tax_statuses: set[TaxStatus] = set()

    for page in sorted(page_results, key=lambda p: p.page_number):
        if page.detected_currency:
            detected_currencies.add(page.detected_currency)
        if page.detected_tax_status != TaxStatus.UNKNOWN:
            detected_tax_statuses.add(page.detected_tax_status)

        all_ambiguities.extend(page.ambiguities)

        for cat in page.categories:
            cat_key = _normalise_key(cat.normalised_name) or cat.category_id
            unique_items = [
                _ensure_unique_item_id(item, page.page_number, seen_item_ids)
                for item in cat.items
            ]

            updated_subs = []
            for sub in cat.subcategories:
                sub_items = [
                    _ensure_unique_item_id(item, page.page_number, seen_item_ids)
                    for item in sub.items
                ]
                updated_subs.append(sub.model_copy(update={"items": sub_items}))

            if cat_key in categories_by_key:
                existing = categories_by_key[cat_key]
                existing.items.extend(unique_items)
                existing.subcategories.extend(updated_subs)
            else:
                cat_id = cat.category_id
                if cat_id in seen_category_ids:
                    cat_id = f"{cat_id}_p{page.page_number}"
                seen_category_ids.add(cat_id)
                categories_by_key[cat_key] = cat.model_copy(
                    update={
                        "category_id": cat_id,
                        "display_order": len(categories_by_key),
                        "items": unique_items,
                        "subcategories": updated_subs,
                    }
                )

    currency = next(iter(detected_currencies)) if len(detected_currencies) == 1 else default_currency
    tax_status = next(iter(detected_tax_statuses)) if len(detected_tax_statuses) == 1 else TaxStatus.UNKNOWN

    menu = RestaurantMenu(
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
        currency=currency,
        tax_status=tax_status,
        review_status=MenuReviewStatus.DRAFT,
        categories=list(categories_by_key.values()),
        ambiguities=all_ambiguities,
    )

    all_items = menu.all_items()
    duplicates = detect_potential_duplicates(all_items)
    menu.potential_duplicates = duplicates

    existing_flag_ids = {flag.flag_id for flag in menu.ambiguities}
    for dup in duplicates:
        flag_id = f"dup_{dup.item_id_a}_{dup.item_id_b}"
        if flag_id not in existing_flag_ids:
            existing_flag_ids.add(flag_id)
            menu.ambiguities.append(
                AmbiguityFlag(
                    flag_id=flag_id,
                    item_id=dup.item_id_a,
                    field_path="normalised_name",
                    issue_type=AmbiguityType.POTENTIAL_DUPLICATE,
                    description=f"Potential duplicate with '{dup.item_id_b}': {dup.reason}",
                )
            )

    for item in all_items:
        if item.base_price is None and not item.price_variants:
            flag_id = f"missing_price_{item.item_id}"
            if flag_id not in existing_flag_ids:
                existing_flag_ids.add(flag_id)
                menu.ambiguities.append(
                    AmbiguityFlag(
                        flag_id=flag_id,
                        item_id=item.item_id,
                        field_path="base_price",
                        issue_type=AmbiguityType.AMBIGUOUS_PRICE,
                        description=f"Item '{item.original_name}' has no extracted base price or price variants.",
                        source=item.source,
                    )
                )
        if item.allergen_info.status == AllergenStatus.UNKNOWN:
            flag_id = f"missing_allergens_{item.item_id}"
            if flag_id not in existing_flag_ids:
                existing_flag_ids.add(flag_id)
                menu.ambiguities.append(
                    AmbiguityFlag(
                        flag_id=flag_id,
                        item_id=item.item_id,
                        field_path="allergen_info",
                        issue_type=AmbiguityType.MISSING_ALLERGENS,
                        description=f"Allergen information not stated on menu for '{item.original_name}'.",
                        source=item.source,
                    )
                )

    return menu
