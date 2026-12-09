"""Bounded deterministic meal-combination optimizer with individual diner assignments."""

from __future__ import annotations

from dataclasses import dataclass

from backend.app.schemas.menu import MenuItem
from backend.app.services.intelligence.retrieval import expand_query_tokens, lexical_score, normalize_text
from backend.app.services.intelligence.schemas import DinerProfile, DiningPreferences, ExtractedTurnIntent


@dataclass
class MealPlanPick:
    item: MenuItem
    category_name: str
    subcategory_name: str | None
    unit_price_minor: int
    quantity: int
    assigned_diner: str
    relevance_score: float


@dataclass
class MealOptimizationResult:
    picks: list[MealPlanPick]
    total_minor: int
    is_partial_match: bool
    partial_match_note: str | None


def _diner_allows(item: MenuItem, diner: DinerProfile) -> bool:
    if not diner.dietary_types:
        return True
    allowed = set(diner.dietary_types)
    if "veg" in allowed:
        allowed.add("vegan")
    return item.dietary_type.value in allowed


def optimize_group_meal(
    eligible: list[tuple[MenuItem, str, str | None, int | None]],
    *,
    query: str,
    prefs: DiningPreferences,
    intent: ExtractedTurnIntent,
    max_items: int = 8,
) -> MealOptimizationResult:
    """Select a diverse, budget-compliant meal plan assigning dishes to individual diners."""
    effective_budget = prefs.budget_minor
    if effective_budget is not None and prefs.budget_scope == "per_person":
        effective_budget = effective_budget * prefs.group_size

    priced = [(it, c, s, p) for it, c, s, p in eligible if p is not None and p > 0]
    if not priced:
        return MealOptimizationResult([], 0, True, "No priced dishes matched all constraints.")

    tokens = expand_query_tokens(query, prefs, intent)
    pool = [(lexical_score(it, c, s, tokens), it, c, s, p) for it, c, s, p in priced]

    diners = list(prefs.diners)
    if len(diners) < prefs.group_size:
        for i in range(len(diners), prefs.group_size):
            diners.append(DinerProfile(diner_label=f"Diner {i + 1}"))

    remaining = effective_budget if effective_budget is not None else 10_000_000
    picks: list[MealPlanPick] = []
    used_ids: set[str] = set()
    used_cats: set[str] = set()
    uncovered_diners: list[str] = []

    # Reserve minimum headroom per remaining diner when budget is tight
    for idx, diner in enumerate(diners):
        diners_left = len(diners) - idx - 1
        min_reserve = diners_left * min((p for _, _, _, _, p in pool), default=0)
        max_spend = max(0, remaining - min_reserve) if diners_left > 0 else remaining

        cands = [
            r for r in pool
            if r[1].item_id not in used_ids and r[4] <= max_spend and _diner_allows(r[1], diner)
        ]
        if not cands:
            cands = [
                r for r in pool
                if r[1].item_id not in used_ids and r[4] <= remaining and _diner_allows(r[1], diner)
            ]
        if not cands:
            uncovered_diners.append(diner.diner_label)
            continue

        cands.sort(
            key=lambda r: (
                -r[0],
                0 if r[2] not in used_cats else 1,
                0 if not r[1].is_combo else 1,
                r[4],
            )
        )
        rel, it, c, s, p = cands[0]
        picks.append(MealPlanPick(it, c, s, p, 1, diner.diner_label, rel))
        used_ids.add(it.item_id)
        used_cats.add(c)
        remaining -= p

    # Cover requested meal composition (e.g. drinks) if budget remains
    missing_comp: list[str] = []
    for comp in prefs.meal_composition:
        if len(picks) >= max_items:
            break
        comp_tokens = expand_query_tokens(comp, prefs, intent)
        comp_cands = [
            r for r in pool
            if r[1].item_id not in used_ids
            and r[4] <= remaining
            and any(t in normalize_text(f"{r[1].original_name} {r[2]}") for t in comp_tokens)
        ]
        if not comp_cands:
            missing_comp.append(comp)
            continue
        comp_cands.sort(key=lambda r: (-r[0], r[4]))
        rel, it, c, s, p = comp_cands[0]
        picks.append(MealPlanPick(it, c, s, p, 1, "Shared", rel))
        used_ids.add(it.item_id)
        used_cats.add(c)
        remaining -= p

    total_minor = sum(pk.unit_price_minor * pk.quantity for pk in picks)
    notes: list[str] = []
    if uncovered_diners:
        notes.append(f"Could not fit dishes within budget for: {', '.join(uncovered_diners)}.")
    if missing_comp:
        notes.append(f"Could not fit {', '.join(missing_comp)} within remaining budget.")
    return MealOptimizationResult(
        picks=picks,
        total_minor=total_minor,
        is_partial_match=bool(notes),
        partial_match_note=" ".join(notes) if notes else None,
    )
