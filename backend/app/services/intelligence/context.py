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
    """Use an unambiguous explicit rupee amount, independent of model unit conversion."""
    if currency.upper() != "INR" or intent.budget_minor is None:
        return intent
    amounts = re.findall(r"(?:₹|\b(?:inr|rs\.?)\s*)(\d[\d,]*(?:\.\d{1,2})?)", message, re.IGNORECASE)
    if len(amounts) != 1:
        return intent
    try:
        minor = Decimal(amounts[0].replace(",", "")) * 100
    except InvalidOperation:
        return intent
    if minor != minor.to_integral_value():
        return intent
    return intent.model_copy(update={"budget_minor": int(minor)})


def merge_turn_preferences(
    previous: DiningPreferences,
    intent: ExtractedTurnIntent,
    last_recommendations: list[dict],
) -> tuple[DiningPreferences, list[str]]:
    """Retain applicable constraints across turns while updating changed preferences.

    Returns (updated_preferences, turn_specific_exclusions).
    """
    prefs = DiningPreferences() if intent.reset_preferences else previous.model_copy(deep=True)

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
