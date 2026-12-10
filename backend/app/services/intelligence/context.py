"""Multi-turn conversation context retention and individual-diner constraint merging."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re

from backend.app.services.intelligence.schemas import (
    DinerProfile,
    DiningPreferences,
    ExtractedTurnIntent,
)


def normalize_explicit_inr_budget(message: str, intent: ExtractedTurnIntent, currency: str) -> ExtractedTurnIntent:
    """Resolve unambiguous INR spending limits from the customer's words."""
    if currency.upper() != "INR":
        return intent
    text = message.lower()
    if not re.search(r"\b(?:budget|spend|spending|under|below|within|maximum|at most|up to|no more than)\b", text):
        return intent
    number = r"(?:\d[\d,]*(?:\.\d{1,2})?)"
    pattern = rf"(?:₹\s*|\b(?:inr|rs\.?|rupees?)\s*)?({number})(?:\s*(?:rupees?|rs\.?))?"
    amounts = list(re.finditer(pattern, text, re.IGNORECASE))
    # Do not mistake group size for an amount; require a currency marker or
    # adjacency to a spending cue. Ranges intentionally use their upper bound.
    candidates = []
    for match in amounts:
        before, after = text[max(0, match.start() - 24):match.start()], text[match.end():match.end() + 12]
        marked = bool(re.search(r"₹|\b(?:inr|rs|rupees?)\b", match.group(), re.I))
        near_cue = bool(re.search(r"(?:budget(?:\s+is|\s+of)?|under|below|within|at most|up to|spend|to|and)\s*$", before))
        if marked or near_cue or re.match(r"\s*rupees?\b", after):
            candidates.append(match.group(1))
    if not candidates:
        return intent
    if len(candidates) > 1 and not re.search(r"\b(?:between|from)\b.*\b(?:and|to)\b|\d\s*[-–]\s*(?:₹\s*)?\d", text):
        return intent.model_copy(update={"budget_minor": None, "needs_clarification": True, "clarification_reason": "What is your spending limit?"})
    try:
        minor = Decimal(candidates[-1].replace(",", "")) * 100
    except InvalidOperation:
        return intent
    if minor != minor.to_integral_value():
        return intent
    scope = "per_person" if re.search(r"\b(?:per person|each|per head)\b", text) else "total"
    return intent.model_copy(update={"budget_minor": int(minor), "budget_scope": scope})


def apply_explicit_removals(message: str, prefs: DiningPreferences) -> DiningPreferences:
    """Apply narrowly scoped UI removal prompts without relaxing safety restrictions."""
    result = prefs.model_copy(deep=True)
    text = message.strip().casefold()
    if re.search(r"\b(?:remove|clear|no|without)\b.{0,24}\bbudget\b", text):
        result.budget_minor = None
    for field in ("taste_preferences", "meal_composition", "preferred_categories"):
        values = getattr(result, field)
        if re.search(r"\b(?:remove|skip|no need for|without)\b", text):
            setattr(result, field, [value for value in values if not re.search(r"(?<!\w)" + re.escape(value.casefold()) + r"(?!\w)", text)])
    return result


def merge_turn_preferences(
    previous: DiningPreferences,
    intent: ExtractedTurnIntent,
    last_recommendations: list[dict],
) -> tuple[DiningPreferences, list[str]]:
    """Retain applicable constraints across turns while updating changed preferences.

    Returns (updated_preferences, turn_specific_exclusions).
    """
    prefs = previous.model_copy(deep=True)
    if intent.reset_preferences:
        # A topic change must not silently remove dietary or allergy safeguards.
        prefs.budget_minor = None
        prefs.budget_scope = "total"
        prefs.taste_preferences = []
        prefs.preferred_categories = []
        prefs.meal_composition = []

    if intent.group_size is not None:
        prefs.group_size = intent.group_size

    if intent.budget_minor is not None:
        prefs.budget_minor = intent.budget_minor
    if intent.budget_scope is not None:
        prefs.budget_scope = intent.budget_scope

    if intent.exclusions:
        prefs.exclusions = list(dict.fromkeys(prefs.exclusions + intent.exclusions))
    if intent.allergens_to_avoid:
        prefs.allergens_to_avoid = list(dict.fromkeys(prefs.allergens_to_avoid + intent.allergens_to_avoid))

    if intent.taste_preferences:
        prefs.taste_preferences = list(dict.fromkeys(intent.taste_preferences))
    if intent.preferred_categories:
        prefs.preferred_categories = list(dict.fromkeys(intent.preferred_categories))
    if intent.meal_composition:
        prefs.meal_composition = list(dict.fromkeys(intent.meal_composition))

    # Individual diner dietary assignment
    if intent.diners:
        prefs.diners = intent.diners
        if len(prefs.diners) > prefs.group_size:
            prefs.group_size = len(prefs.diners)
    elif intent.dietary_types:
        if prefs.group_size == 1:
            prefs.diners = [DinerProfile(diner_label="Diner 1", dietary_types=list(dict.fromkeys(intent.dietary_types)))]
        elif not prefs.diners:
            # Apply requested dietary types to Diner 1 if unspecified for others, or all if single dietary intent
            prefs.diners = [
                DinerProfile(
                    diner_label=f"Diner {i + 1}",
                    dietary_types=list(dict.fromkeys(intent.dietary_types)) if i == 0 or len(intent.dietary_types) == 1 else [],
                )
                for i in range(prefs.group_size)
            ]
        else:
            # Update Diner 1 if user changed dietary preference in a 1-person or follow-up turn
            prefs.diners[0].dietary_types = list(dict.fromkeys(intent.dietary_types))

    # Ensure diner list matches group_size when group_size > 1 and diners exist
    if prefs.group_size > 1 and prefs.diners and len(prefs.diners) < prefs.group_size:
        for idx in range(len(prefs.diners), prefs.group_size):
            prefs.diners.append(DinerProfile(diner_label=f"Diner {idx + 1}"))

    turn_exclusions = list(prefs.exclusions)
    if intent.action == "replace_item" and intent.replace_target_name:
        target_low = intent.replace_target_name.strip().lower()
        turn_exclusions.append(target_low)
        for prev_rec in last_recommendations:
            name = str(prev_rec.get("name", "")).lower()
            if target_low in name or name in target_low:
                turn_exclusions.append(name)

    return prefs, list(dict.fromkeys(turn_exclusions))
