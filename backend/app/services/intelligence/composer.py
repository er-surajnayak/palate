"""Grounded waiter-style natural-language response composition."""

from __future__ import annotations

from backend.app.services.intelligence.schemas import (
    BudgetSummaryCard,
    DishComparisonCard,
    DiningPreferences,
    MealCombinationCard,
    RecommendationCard,
)
from backend.app.services.intelligence.validator import _UNSAFE_ALLERGEN_CLAIM_RE, format_minor_units


def compose_grounded_reply(
    *,
    restaurant_name: str,
    currency: str,
    action: str,
    cards: list[RecommendationCard],
    waiter_note: str,
    prefs: DiningPreferences,
    warnings: list[str],
    clarification_question: str | None = None,
    is_partial_match: bool = False,
    partial_match_note: str | None = None,
) -> tuple[
    str,
    DishComparisonCard | None,
    MealCombinationCard | None,
    BudgetSummaryCard | None,
]:
    """Compose factual cards, totals, and a warm, grounded natural-language reply."""
    if not cards:
        msg = (
            clarification_question
            or f"I couldn't find published dishes at {restaurant_name} matching all of those preferences. Would you like to adjust your budget or dietary filters?"
        )
        return msg, None, None, None

    all_priced = all(c.unit_price_minor is not None for c in cards)
    total_minor = sum((c.unit_price_minor or 0) * c.quantity for c in cards) if all_priced and action != "compare" else None
    total_display = format_minor_units(total_minor, currency) if total_minor is not None else "Varies (ask staff)"

    effective_budget = prefs.budget_minor
    if effective_budget is not None and prefs.budget_scope == "per_person":
        effective_budget = effective_budget * prefs.group_size

    budget_card = None
    if effective_budget is not None or total_minor is not None:
        budget_card = BudgetSummaryCard(
            budget_minor=effective_budget,
            budget_display=format_minor_units(effective_budget, currency) if effective_budget is not None else None,
            estimated_total_minor=total_minor,
            estimated_total_display=total_display,
            within_budget=(total_minor <= effective_budget) if (effective_budget is not None and total_minor is not None) else None,
        )

    comparison = (
        DishComparisonCard(title="Dish Comparison", items=cards[:4])
        if action == "compare" and len(cards) >= 2
        else None
    )
    meal_combo = (
        MealCombinationCard(
            title=f"Suggested Meal for {prefs.group_size}" if prefs.group_size > 1 else "Suggested Meal Combination",
            items=cards,
            total_minor=total_minor,
            total_display=total_display,
            is_partial_match=is_partial_match,
            partial_match_note=partial_match_note,
        )
        if action == "meal_plan" or (action != "compare" and prefs.group_size > 1)
        else None
    )

    factual_lines = []
    for c in cards:
        diner_tag = f" for {c.assigned_diner}" if c.assigned_diner else ""
        opts = ", ".join(x for x in [c.variant_label, *c.addon_labels, *c.combo_labels] if x)
        opt_str = f" [{opts}]" if opts else ""
        factual_lines.append(f"{c.quantity}x {c.name}{opt_str}{diner_tag} ({c.price_display})")

    raw_lead = waiter_note.strip()
    if not raw_lead or _UNSAFE_ALLERGEN_CLAIM_RE.search(raw_lead):
        lead = f"Here are matching options from {restaurant_name}'s menu:"
    else:
        lead = raw_lead
    msg = f"{lead} " + "; ".join(factual_lines) + "."
    if total_minor is not None and len(cards) > 1:
        msg += f" Estimated total: {total_display}."
    if partial_match_note:
        msg += f" Note: {partial_match_note}"
    if warnings:
        msg += " " + " ".join(warnings)
    return msg, comparison, meal_combo, budget_card
