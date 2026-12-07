"""Merges per-page extractions into a unified RestaurantMenu and detects duplicates."""

from __future__ import annotations

from difflib import SequenceMatcher
import re
import unicodedata

from backend.app.schemas.extraction import PageExtractionResult
from backend.app.schemas.menu import (
    AllergenStatus,
    AmbiguityFlag,
    AmbiguityType,
    DuplicateCandidate,
    MenuCategory,
    MenuItem,
    MenuReviewStatus,
    MenuSubcategory,
    RestaurantMenu,
    TaxStatus,
)


def _normalise_key(text: str) -> str:
    """Unicode-aware name normalization supporting multilingual menus (Latin, Indic, CJK, etc.)."""
    decomposed = unicodedata.normalize("NFKD", text)
    # Strip Latin combining diacritics while preserving non-Latin combining marks (e.g., Indic matras)
    stripped_latin = "".join(
        ch for ch in decomposed if not ("\u0300" <= ch <= "\u036f")
    )
    folded = unicodedata.normalize("NFKC", stripped_latin).casefold()
    cleaned_chars: list[str] = []
    for ch in folded:
        cat = unicodedata.category(ch)
        if cat[0] in {"L", "M", "N"}:
            cleaned_chars.append(ch)
        else:
            cleaned_chars.append(" ")
    return re.sub(r"\s+", " ", "".join(cleaned_chars)).strip()


def _ensure_unique_item_id(
    item: MenuItem,
    page_number: int,
    seen_ids: set[str],
    id_remap: dict[str, str],
) -> MenuItem:
    if item.item_id not in seen_ids:
        seen_ids.add(item.item_id)
        return item

    candidate = f"{item.item_id}_p{page_number}"
    counter = 2
    while candidate in seen_ids:
        candidate = f"{item.item_id}_p{page_number}_{counter}"
        counter += 1
    seen_ids.add(candidate)
    id_remap[item.item_id] = candidate
    return item.model_copy(update={"item_id": candidate})


def _ensure_unique_subcategory_id(
    sub: MenuSubcategory,
    page_number: int,
    seen_sub_ids: set[str],
) -> str:
    if sub.subcategory_id not in seen_sub_ids:
        seen_sub_ids.add(sub.subcategory_id)
        return sub.subcategory_id

    candidate = f"{sub.subcategory_id}_p{page_number}"
    counter = 2
    while candidate in seen_sub_ids:
        candidate = f"{sub.subcategory_id}_p{page_number}_{counter}"
        counter += 1
    seen_sub_ids.add(candidate)
    return candidate


_DISTINCT_QUALIFIER_TOKENS: frozenset[str] = frozenset(
    {
        "veg",
        "nonveg",
        "non",
        "egg",
        "chicken",
        "paneer",
        "gobi",
        "mushroom",
        "babycorn",
        "fish",
        "prawns",
        "prawn",
        "shrimp",
        "walnut",
        "hazelnut",
        "chilli",
        "chilly",
        "crispy",
        "schezwan",
        "regular",
        "small",
        "large",
        "bone",
        "boneless",
        "chocolate",
        "strawberry",
        "vanilla",
        "pista",
        "badam",
        "rose",
        "boost",
        "horlicks",
        "mango",
        "butterscotch",
        "oreo",
        "kitkat",
        "lemon",
        "lime",
        "peach",
        "pineapple",
        "blueberry",
        "watermelon",
        "kiwi",
        "litchi",
        "blackcurrant",
        "bournvita",
    }
)


def _differ_only_by_distinct_qualifiers(norm_a: str, norm_b: str) -> bool:
    tokens_a = set(norm_a.split())
    tokens_b = set(norm_b.split())
    diff = tokens_a.symmetric_difference(tokens_b)
    return bool(diff) and diff.issubset(_DISTINCT_QUALIFIER_TOKENS)


def detect_potential_duplicates(
    items: list[MenuItem],
    similarity_threshold: float = 0.88,
    category_keys: dict[str, str] | None = None,
) -> list[DuplicateCandidate]:
    """Detect potential duplicate dishes without automatically merging them.

    Uses category-aware and qualifier-aware matching so distinct dishes, flavours,
    preparations, and dietary variants are not falsely flagged.
    """
    candidates: list[DuplicateCandidate] = []
    for idx, item_a in enumerate(items):
        norm_a = _normalise_key(item_a.normalised_name)
        if not norm_a:
            continue
        cat_a = category_keys.get(item_a.item_id) if category_keys else None

        for item_b in items[idx + 1 :]:
            norm_b = _normalise_key(item_b.normalised_name)
            if not norm_b:
                continue
            cat_b = category_keys.get(item_b.item_id) if category_keys else None
            same_category = (cat_a is None and cat_b is None) or (cat_a == cat_b)

            if norm_a == norm_b:
                if same_category or (
                    item_a.base_price is not None
                    and item_a.base_price == item_b.base_price
                ):
                    candidates.append(
                        DuplicateCandidate(
                            item_id_a=item_a.item_id,
                            item_id_b=item_b.item_id,
                            reason="Exact normalised dish name match",
                            similarity_score=1.0,
                        )
                    )
            elif same_category:
                if _differ_only_by_distinct_qualifiers(norm_a, norm_b):
                    continue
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
    failed_pages: list[int] | None = None,
) -> RestaurantMenu:
    """Combine extracted pages into a unified draft RestaurantMenu."""
    categories_by_key: dict[str, MenuCategory] = {}
    seen_category_ids: set[str] = set()
    seen_subcategory_ids: set[str] = set()
    seen_item_ids: set[str] = set()
    all_ambiguities: list[AmbiguityFlag] = []

    detected_currencies: set[str] = set()
    detected_tax_statuses: set[TaxStatus] = set()

    for page in sorted(page_results, key=lambda p: p.page_number):
        if page.detected_currency:
            detected_currencies.add(page.detected_currency)
        if page.detected_tax_status != TaxStatus.UNKNOWN:
            detected_tax_statuses.add(page.detected_tax_status)

        page_item_id_remap: dict[str, str] = {}

        for cat in page.categories:
            cat_key = _normalise_key(cat.normalised_name) or cat.category_id
            unique_items = [
                _ensure_unique_item_id(item, page.page_number, seen_item_ids, page_item_id_remap)
                for item in cat.items
            ]

            updated_subs: list[MenuSubcategory] = []
            for sub in cat.subcategories:
                sub_id = _ensure_unique_subcategory_id(sub, page.page_number, seen_subcategory_ids)
                sub_items = [
                    _ensure_unique_item_id(item, page.page_number, seen_item_ids, page_item_id_remap)
                    for item in sub.items
                ]
                updated_subs.append(
                    sub.model_copy(update={"subcategory_id": sub_id, "items": sub_items})
                )

            if cat_key in categories_by_key:
                existing = categories_by_key[cat_key]
                existing.items.extend(unique_items)
                existing_subs_by_key = {
                    _normalise_key(s.normalised_name) or s.subcategory_id: s
                    for s in existing.subcategories
                }
                for sub in updated_subs:
                    sub_key = _normalise_key(sub.normalised_name) or sub.subcategory_id
                    if sub_key in existing_subs_by_key:
                        existing_subs_by_key[sub_key].items.extend(sub.items)
                    else:
                        existing.subcategories.append(sub)
                        existing_subs_by_key[sub_key] = sub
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

        # Preserve ambiguity references when item IDs are remapped on this page
        for flag in page.ambiguities:
            if flag.item_id and flag.item_id in page_item_id_remap:
                flag = flag.model_copy(update={"item_id": page_item_id_remap[flag.item_id]})
            all_ambiguities.append(flag)

    currency = next(iter(detected_currencies)) if len(detected_currencies) == 1 else default_currency
    tax_status = next(iter(detected_tax_statuses)) if len(detected_tax_statuses) == 1 else TaxStatus.UNKNOWN

    failed_list = sorted(failed_pages or [])
    menu = RestaurantMenu(
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
        currency=currency,
        tax_status=tax_status,
        review_status=MenuReviewStatus.DRAFT,
        extraction_complete=len(failed_list) == 0,
        failed_pages=failed_list,
        categories=list(categories_by_key.values()),
        ambiguities=all_ambiguities,
    )

    existing_flag_ids = {flag.flag_id for flag in menu.ambiguities}
    for page_num in failed_list:
        flag_id = f"failed_page_{page_num}"
        if flag_id not in existing_flag_ids:
            existing_flag_ids.add(flag_id)
            menu.ambiguities.append(
                AmbiguityFlag(
                    flag_id=flag_id,
                    item_id=None,
                    field_path=f"pages[{page_num}]",
                    issue_type=AmbiguityType.FAILED_EXTRACTION,
                    description=f"Extraction failed for menu page {page_num}; menu is incomplete.",
                )
            )

    all_items = menu.all_items()
    item_category_keys: dict[str, str] = {}
    for cat in menu.categories:
        cat_key = _normalise_key(cat.normalised_name) or cat.category_id
        for item in cat.items:
            item_category_keys[item.item_id] = cat_key
        for sub in cat.subcategories:
            for item in sub.items:
                item_category_keys[item.item_id] = cat_key

    duplicates = detect_potential_duplicates(all_items, category_keys=item_category_keys)
    menu.potential_duplicates = duplicates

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
        for grp in item.addon_groups:
            for opt in grp.options:
                if opt.price_delta is None:
                    flag_id = f"unknown_addon_price_{item.item_id}_{opt.addon_id}"
                    if flag_id not in existing_flag_ids:
                        existing_flag_ids.add(flag_id)
                        menu.ambiguities.append(
                            AmbiguityFlag(
                                flag_id=flag_id,
                                item_id=item.item_id,
                                field_path=f"addon_groups.{grp.group_id}.{opt.addon_id}.price_delta",
                                issue_type=AmbiguityType.AMBIGUOUS_PRICE,
                                description=f"Add-on '{opt.original_name}' on '{item.original_name}' has unknown charge.",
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
