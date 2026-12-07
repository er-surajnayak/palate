"""Stable identity matching and non-destructive nested merging across menu revisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher

from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    ComboComponentGroup,
    ComboOption,
    DietaryType,
    IdOrigin,
    MenuItem,
    PriceVariant,
    RestaurantMenu,
)
from backend.app.services.ingestion.merger import (
    _differ_only_by_distinct_qualifiers,
    _normalise_key,
)


def normalise_name(text: str) -> str:
    """Unicode-aware name normalization shared with merger."""
    return _normalise_key(text)


@dataclass(frozen=True)
class IndexedExistingItem:
    item: MenuItem
    category_id: str
    category_name: str
    subcategory_id: str | None = None
    subcategory_name: str | None = None


@dataclass
class MatchDecision:
    status: str  # "matched" | "ambiguous" | "unmatched"
    matched: IndexedExistingItem | None = None
    candidates: list[IndexedExistingItem] = field(default_factory=list)
    reason: str = ""


def _context_compatible(incoming: MenuItem, existing: MenuItem) -> bool:
    """Check dietary and preparation compatibility before accepting an automatic match."""
    if (
        incoming.dietary_type != DietaryType.UNKNOWN
        and existing.dietary_type != DietaryType.UNKNOWN
        and incoming.dietary_type != existing.dietary_type
    ):
        return False

    if incoming.preparation_variants and existing.preparation_variants:
        in_prep = {normalise_name(p) for p in incoming.preparation_variants if normalise_name(p)}
        ex_prep = {normalise_name(p) for p in existing.preparation_variants if normalise_name(p)}
        if in_prep and ex_prep and in_prep.isdisjoint(ex_prep):
            return False

    return True


class MenuIdentityMatcher:
    """Deterministic identity matcher distinguishing persistent IDs from extraction-generated IDs."""

    def __init__(self, existing_menu: RestaurantMenu, fuzzy_threshold: float = 0.86) -> None:
        self.fuzzy_threshold = fuzzy_threshold
        self.indexed: list[IndexedExistingItem] = []
        self.by_id: dict[str, IndexedExistingItem] = {}

        for cat in existing_menu.categories:
            for item in cat.items:
                entry = IndexedExistingItem(
                    item=item,
                    category_id=cat.category_id,
                    category_name=cat.normalised_name,
                )
                self.indexed.append(entry)
                self.by_id[item.item_id] = entry
            for sub in cat.subcategories:
                for item in sub.items:
                    entry = IndexedExistingItem(
                        item=item,
                        category_id=cat.category_id,
                        category_name=cat.normalised_name,
                        subcategory_id=sub.subcategory_id,
                        subcategory_name=sub.normalised_name,
                    )
                    self.indexed.append(entry)
                    self.by_id[item.item_id] = entry

    def match_item(
        self,
        incoming: MenuItem,
        incoming_category_name: str,
        incoming_subcategory_name: str | None = None,
    ) -> MatchDecision:
        """Match an incoming item using persistent IDs (when trusted) or name + category + subcategory + dietary/prep context."""
        # 1. Only trust direct item_id matching when id_origin is PERSISTENT
        if incoming.id_origin == IdOrigin.PERSISTENT and incoming.item_id in self.by_id:
            return MatchDecision(
                status="matched",
                matched=self.by_id[incoming.item_id],
                reason="Exact persistent item_id match",
            )

        in_norm = normalise_name(incoming.normalised_name)
        in_cat_norm = normalise_name(incoming_category_name)
        in_sub_norm = normalise_name(incoming_subcategory_name) if incoming_subcategory_name else None

        # 2. Exact normalised name matching with category, subcategory, dietary & preparation context
        exact_name_matches = [
            e for e in self.indexed if normalise_name(e.item.normalised_name) == in_norm
        ]
        if exact_name_matches:
            # 2a. Subcategory + category match when subcategory is provided
            if in_sub_norm:
                same_sub = [
                    e
                    for e in exact_name_matches
                    if normalise_name(e.category_name) == in_cat_norm
                    and e.subcategory_name is not None
                    and normalise_name(e.subcategory_name) == in_sub_norm
                ]
                compatible_sub = [e for e in same_sub if _context_compatible(incoming, e.item)]
                if len(compatible_sub) == 1:
                    return MatchDecision(
                        status="matched",
                        matched=compatible_sub[0],
                        reason="Exact normalised name + category + subcategory match",
                    )
                if len(same_sub) > 1 or (same_sub and not compatible_sub):
                    return MatchDecision(
                        status="ambiguous",
                        candidates=same_sub,
                        reason="Ambiguous or context-conflicting match in same subcategory",
                    )

            # 2b. Category match
            same_cat = [
                e for e in exact_name_matches if normalise_name(e.category_name) == in_cat_norm
            ]
            compatible_cat = [e for e in same_cat if _context_compatible(incoming, e.item)]
            if len(compatible_cat) == 1:
                return MatchDecision(
                    status="matched",
                    matched=compatible_cat[0],
                    reason="Exact normalised name + category match",
                )
            if same_cat:
                return MatchDecision(
                    status="ambiguous",
                    candidates=same_cat,
                    reason="Multiple or context-conflicting items match exact name in the same category",
                )

            # 2c. Cross-category exact match (handles category movements when unique and compatible)
            if len(exact_name_matches) == 1:
                e = exact_name_matches[0]
                if not _context_compatible(incoming, e.item):
                    return MatchDecision(
                        status="ambiguous",
                        candidates=exact_name_matches,
                        reason="Exact name match across categories has conflicting dietary or preparation context",
                    )
                return MatchDecision(
                    status="matched",
                    matched=e,
                    reason="Exact normalised name match across categories (category movement)",
                )

            return MatchDecision(
                status="ambiguous",
                candidates=exact_name_matches,
                reason="Exact name matches multiple items across different categories",
            )

        # 3. Fuzzy matching (always flagged as ambiguous for human review, never auto-merged)
        fuzzy_candidates: list[IndexedExistingItem] = []
        for e in self.indexed:
            ex_norm = normalise_name(e.item.normalised_name)
            if _differ_only_by_distinct_qualifiers(in_norm, ex_norm):
                continue
            ratio = SequenceMatcher(None, in_norm, ex_norm).ratio()
            if ratio >= self.fuzzy_threshold:
                fuzzy_candidates.append(e)

        if fuzzy_candidates:
            return MatchDecision(
                status="ambiguous",
                candidates=fuzzy_candidates,
                reason="Fuzzy name similarity requires manual review",
            )

        return MatchDecision(status="unmatched", reason="No matching existing item found")


def _variant_match_key(v: PriceVariant) -> tuple[str, str, str, DietaryType | None]:
    return (
        normalise_name(v.label),
        normalise_name(v.portion_size or ""),
        normalise_name(v.preparation or ""),
        v.dietary_type,
    )


def merge_price_variants(
    existing_variants: list[PriceVariant],
    incoming_variants: list[PriceVariant],
) -> list[PriceVariant]:
    """Non-destructively merge incoming variants into existing variants, preserving omitted ones."""
    merged: list[PriceVariant] = [v.model_copy(deep=True) for v in existing_variants]
    id_to_idx = {v.variant_id: idx for idx, v in enumerate(merged)}
    key_to_idx = {_variant_match_key(v): idx for idx, v in enumerate(merged)}
    label_to_idx = {normalise_name(v.label): idx for idx, v in enumerate(merged)}

    for inc in incoming_variants:
        idx: int | None = None
        if inc.variant_id in id_to_idx:
            idx = id_to_idx[inc.variant_id]
        elif (k := _variant_match_key(inc)) in key_to_idx:
            idx = key_to_idx[k]
        elif (lbl := normalise_name(inc.label)) in label_to_idx:
            idx = label_to_idx[lbl]

        if idx is not None:
            existing_v = merged[idx]
            merged[idx] = inc.model_copy(
                update={
                    "variant_id": existing_v.variant_id,
                    "portion_size": inc.portion_size if inc.portion_size is not None else existing_v.portion_size,
                    "preparation": inc.preparation if inc.preparation is not None else existing_v.preparation,
                    "dietary_type": inc.dietary_type if inc.dietary_type is not None else existing_v.dietary_type,
                }
            )
        else:
            merged.append(inc.model_copy(deep=True))
            new_idx = len(merged) - 1
            id_to_idx[inc.variant_id] = new_idx
            key_to_idx[_variant_match_key(inc)] = new_idx
            label_to_idx[normalise_name(inc.label)] = new_idx

    return merged


def _merge_addon_options(
    existing_opts: list[AddOnOption],
    incoming_opts: list[AddOnOption],
) -> list[AddOnOption]:
    merged: list[AddOnOption] = [o.model_copy(deep=True) for o in existing_opts]
    id_to_idx = {o.addon_id: idx for idx, o in enumerate(merged)}
    name_to_idx = {normalise_name(o.normalised_name): idx for idx, o in enumerate(merged)}

    for inc in incoming_opts:
        idx = id_to_idx.get(inc.addon_id)
        if idx is None:
            idx = name_to_idx.get(normalise_name(inc.normalised_name))
        if idx is not None:
            ex = merged[idx]
            merged[idx] = inc.model_copy(
                update={
                    "addon_id": ex.addon_id,
                    "price_delta": inc.price_delta if inc.price_delta is not None else ex.price_delta,
                    "dietary_type": inc.dietary_type if inc.dietary_type != DietaryType.UNKNOWN else ex.dietary_type,
                }
            )
        else:
            merged.append(inc.model_copy(deep=True))
    return merged


def merge_addon_groups(
    existing_groups: list[AddOnGroup],
    incoming_groups: list[AddOnGroup],
) -> list[AddOnGroup]:
    """Non-destructively merge incoming add-on groups and options, preserving omitted ones."""
    merged: list[AddOnGroup] = [g.model_copy(deep=True) for g in existing_groups]
    id_to_idx = {g.group_id: idx for idx, g in enumerate(merged)}
    name_to_idx = {normalise_name(g.name): idx for idx, g in enumerate(merged)}

    for inc in incoming_groups:
        idx = id_to_idx.get(inc.group_id)
        if idx is None:
            idx = name_to_idx.get(normalise_name(inc.name))
        if idx is not None:
            ex = merged[idx]
            merged[idx] = ex.model_copy(
                update={
                    "options": _merge_addon_options(ex.options, inc.options),
                    "min_selections": inc.min_selections,
                    "max_selections": inc.max_selections if inc.max_selections is not None else ex.max_selections,
                }
            )
        else:
            merged.append(inc.model_copy(deep=True))
    return merged


def _merge_combo_options(
    existing_opts: list[ComboOption],
    incoming_opts: list[ComboOption],
) -> list[ComboOption]:
    merged: list[ComboOption] = [o.model_copy(deep=True) for o in existing_opts]
    id_to_idx = {o.option_id: idx for idx, o in enumerate(merged)}
    name_to_idx = {normalise_name(o.normalised_name): idx for idx, o in enumerate(merged)}

    for inc in incoming_opts:
        idx = id_to_idx.get(inc.option_id)
        if idx is None:
            idx = name_to_idx.get(normalise_name(inc.normalised_name))
        if idx is not None:
            ex = merged[idx]
            merged[idx] = inc.model_copy(
                update={
                    "option_id": ex.option_id,
                    "price_delta": inc.price_delta if inc.price_delta is not None else ex.price_delta,
                    "dietary_type": inc.dietary_type if inc.dietary_type != DietaryType.UNKNOWN else ex.dietary_type,
                }
            )
        else:
            merged.append(inc.model_copy(deep=True))
    return merged


def merge_combo_components(
    existing_groups: list[ComboComponentGroup],
    incoming_groups: list[ComboComponentGroup],
) -> list[ComboComponentGroup]:
    """Non-destructively merge incoming combo component groups and options, preserving omitted ones."""
    merged: list[ComboComponentGroup] = [g.model_copy(deep=True) for g in existing_groups]
    id_to_idx = {g.group_id: idx for idx, g in enumerate(merged)}
    name_to_idx = {normalise_name(g.name): idx for idx, g in enumerate(merged)}

    for inc in incoming_groups:
        idx = id_to_idx.get(inc.group_id)
        if idx is None:
            idx = name_to_idx.get(normalise_name(inc.name))
        if idx is not None:
            ex = merged[idx]
            merged[idx] = ex.model_copy(
                update={
                    "options": _merge_combo_options(ex.options, inc.options),
                    "min_selections": inc.min_selections,
                    "max_selections": inc.max_selections if inc.max_selections is not None else ex.max_selections,
                }
            )
        else:
            merged.append(inc.model_copy(deep=True))
    return merged
