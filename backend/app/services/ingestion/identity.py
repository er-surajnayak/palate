"""Stable identity matching across menu revisions for items, variants, add-ons, and combo options."""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re

from backend.app.schemas.menu import (
    AddOnOption,
    ComboOption,
    DietaryType,
    MenuItem,
    PriceVariant,
    RestaurantMenu,
)
from backend.app.services.ingestion.merger import _differ_only_by_distinct_qualifiers


def normalise_name(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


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


class MenuIdentityMatcher:
    """Deterministic identity matcher preserving stable IDs across price/category/name changes."""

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
    ) -> MatchDecision:
        """Match an incoming item against the existing menu without relying on price or Gemini IDs alone."""
        # 1. Exact internal item_id match
        if incoming.item_id in self.by_id:
            return MatchDecision(
                status="matched",
                matched=self.by_id[incoming.item_id],
                reason="Exact internal item_id match",
            )

        in_norm = normalise_name(incoming.normalised_name)
        in_cat_norm = normalise_name(incoming_category_name)

        # 2. Exact normalised name + category context
        exact_name_matches = [
            e for e in self.indexed if normalise_name(e.item.normalised_name) == in_norm
        ]
        if exact_name_matches:
            same_cat = [
                e for e in exact_name_matches if normalise_name(e.category_name) == in_cat_norm
            ]
            if len(same_cat) == 1:
                return MatchDecision(
                    status="matched",
                    matched=same_cat[0],
                    reason="Exact normalised name + category match",
                )
            if len(same_cat) > 1:
                return MatchDecision(
                    status="ambiguous",
                    candidates=same_cat,
                    reason="Multiple existing items match exact name in the same category",
                )

            # Cross-category exact match (handles category movements when unambiguous)
            if len(exact_name_matches) == 1:
                e = exact_name_matches[0]
                if (
                    incoming.dietary_type != DietaryType.UNKNOWN
                    and e.item.dietary_type != DietaryType.UNKNOWN
                    and incoming.dietary_type != e.item.dietary_type
                ):
                    return MatchDecision(
                        status="ambiguous",
                        candidates=exact_name_matches,
                        reason="Exact name match across categories has conflicting dietary classification",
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


def preserve_variant_identities(
    existing_variants: list[PriceVariant],
    incoming_variants: list[PriceVariant],
) -> list[PriceVariant]:
    """Preserve existing variant_ids when matching by ID or normalised label/portion/preparation."""
    by_id = {v.variant_id: v for v in existing_variants}
    by_key = {
        (
            normalise_name(v.label),
            normalise_name(v.portion_size or ""),
            normalise_name(v.preparation or ""),
            v.dietary_type,
        ): v
        for v in existing_variants
    }
    out: list[PriceVariant] = []
    for v in incoming_variants:
        if v.variant_id in by_id:
            out.append(v)
            continue
        key = (
            normalise_name(v.label),
            normalise_name(v.portion_size or ""),
            normalise_name(v.preparation or ""),
            v.dietary_type,
        )
        matched = by_key.get(key)
        if matched is None:
            # Fallback to label-only match
            matched = next(
                (ev for ev in existing_variants if normalise_name(ev.label) == normalise_name(v.label)),
                None,
            )
        out.append(v.model_copy(update={"variant_id": matched.variant_id}) if matched else v)
    return out


def preserve_addon_identities(
    existing_addons: list[AddOnOption],
    incoming_addons: list[AddOnOption],
) -> list[AddOnOption]:
    by_id = {a.addon_id: a for a in existing_addons}
    by_name = {normalise_name(a.normalised_name): a for a in existing_addons}
    out: list[AddOnOption] = []
    for a in incoming_addons:
        if a.addon_id in by_id:
            out.append(a)
        elif (matched := by_name.get(normalise_name(a.normalised_name))) is not None:
            out.append(a.model_copy(update={"addon_id": matched.addon_id}))
        else:
            out.append(a)
    return out


def preserve_combo_option_identities(
    existing_options: list[ComboOption],
    incoming_options: list[ComboOption],
) -> list[ComboOption]:
    by_id = {o.option_id: o for o in existing_options}
    by_name = {normalise_name(o.normalised_name): o for o in existing_options}
    out: list[ComboOption] = []
    for o in incoming_options:
        if o.option_id in by_id:
            out.append(o)
        elif (matched := by_name.get(normalise_name(o.normalised_name))) is not None:
            out.append(o.model_copy(update={"option_id": matched.option_id}))
        else:
            out.append(o)
    return out
