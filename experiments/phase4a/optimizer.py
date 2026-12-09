"""Bounded deterministic meal-combination optimizer (replaces highest-price-first greedy)."""

from __future__ import annotations

from dataclasses import dataclass

from backend.app.schemas.menu import MenuItem
from experiments.phase4a.retrieval import expand_query_tokens, lexical_score_item
from experiments.phase4a.schemas import QueryIntent, ScenarioConstraints


@dataclass
class OptimizedMealPick:
    item: MenuItem
    category_name: str
    subcategory_name: str | None
    unit_price_minor: int
    quantity: int
    relevance_score: float


def optimize_meal_combination(
    eligible: list[tuple[MenuItem, str, str | None, int | None]],
    *,
    query: str,
    intent: QueryIntent,
    constraints: ScenarioConstraints,
    max_items: int = 8,
) -> list[OptimizedMealPick]:
    """Select a diverse, budget-compliant combination covering individual dietary needs & preferences."""
    effective_budget = constraints.max_budget_minor
    if effective_budget is not None and constraints.budget_scope == "per_person":
        effective_budget = effective_budget * constraints.group_size

    # Strict budget requests exclude unknown-price items
    priced = [(it, c, s, p) for it, c, s, p in eligible if p is not None and p > 0]
    if not priced:
        return []

    tokens = expand_query_tokens(query, intent)
    scored_pool = [
        (lexical_score_item(it, c, s, tokens), it, c, s, p)
        for it, c, s, p in priced
    ]

    remaining = effective_budget if effective_budget is not None else 10_000_000
    picks: list[OptimizedMealPick] = []
    used_ids: set[str] = set()
    used_categories: set[str] = set()

    # Step 1: Ensure each requested individual dietary preference in mixed groups is covered first
    needed_diets = list(dict.fromkeys(constraints.individual_dietary_preferences or constraints.dietary_types))
    for diet in needed_diets:
        allowed_for_diet = {diet, "vegan"} if diet == "veg" else {diet}
        cands = [
            row for row in scored_pool
            if row[1].item_id not in used_ids
            and row[1].dietary_type.value in allowed_for_diet
            and row[4] <= remaining
        ]
        # Prefer relevant items, moderate price (avoid burning entire budget on 1 item), and category diversity
        cands.sort(key=lambda r: (-r[0], 0 if r[2] not in used_categories else 1, r[4]))
        if cands:
            rel, it, c, s, p = cands[0]
            picks.append(OptimizedMealPick(it, c, s, p, 1, rel))
            used_ids.add(it.item_id)
            used_categories.add(c)
            remaining -= p

    # Step 2: Fill remaining group capacity with diverse categories & relevant dishes within budget
    target_total_units = min(max_items, max(1, constraints.group_size * 2))
    current_units = sum(pk.quantity for pk in picks)

    while current_units < target_total_units:
        cands = [
            row for row in scored_pool
            if row[1].item_id not in used_ids and row[4] <= remaining
        ]
        if not cands:
            break
        # Balance relevance, category diversity, and combo/main value without blowing budget
        cands.sort(
            key=lambda r: (
                -r[0],
                0 if r[2] not in used_categories else 1,
                0 if r[1].is_combo else 1,
                -r[4],
            )
        )
        rel, it, c, s, p = cands[0]
        picks.append(OptimizedMealPick(it, c, s, p, 1, rel))
        used_ids.add(it.item_id)
        used_categories.add(c)
        remaining -= p
        current_units += 1

    return picks
