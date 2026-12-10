"""Multi-turn conversation context retention and individual-diner constraint merging."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re

from backend.app.services.intelligence.schemas import (
    DinerProfile,
    DiningPreferences,
    ExtractedTurnIntent,
)


_SMALL_NUMBERS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
                  "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                  "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
                  "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
                  "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
                  "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
                  "eighty": 80, "ninety": 90}


def _word_amount(words: str) -> int | None:
    total = current = 0
    found = False
    for word in words.replace("-", " ").split():
        if word in _SMALL_NUMBERS:
            current += _SMALL_NUMBERS[word]
            found = True
        elif word == "hundred" and current:
            current *= 100
        elif word == "thousand" and current:
            total += current * 1000
            current = 0
        elif word != "and":
            return None
    return total + current if found else None


def normalize_explicit_inr_budget(message: str, intent: ExtractedTurnIntent, currency: str) -> ExtractedTurnIntent:
    """Resolve supported currency spending limits without estimating exchange rates."""
    units = {"INR": (100, r"₹|\binr\b|\brs\.?\b|\brupees?\b"),
             "USD": (100, r"\$|\busd\b|\bdollars?\b"),
             "EUR": (100, r"€|\beur\b|\beuros?\b"),
             "GBP": (100, r"£|\bgbp\b|\bpounds?\b"),
             "JPY": (1, r"¥|\bjpy\b|\byen\b")}
    currency = currency.upper()
    text = message.lower()
    if not re.search(r"\b(?:budget|spend|spending|under|below|within|maximum|at most|up to|no more than)\b", text):
        # Do not let a model-inferred amount from history silently become a new
        # constraint, or confuse a quoted dish price with a spending limit.
        return intent.model_copy(update={"budget_minor": None, "budget_scope": None})
    if currency not in units or any(re.search(pattern, text, re.I) for code, (_, pattern) in units.items() if code != currency):
        return intent.model_copy(update={"budget_minor": None, "needs_clarification": True,
                                         "clarification_reason": f"What is your budget in {currency}?"})
    multiplier, marker = units[currency]
    if re.search(r"\b(?:remove|clear|no|without)\b.{0,24}\bbudget\b", text):
        return intent.model_copy(update={"budget_minor": None, "budget_scope": None})
    if re.search(r"\d+\.\d{3,}", text):
        return intent.model_copy(update={"budget_minor": None, "needs_clarification": True,
                                         "clarification_reason": "What is your spending limit?"})
    word_pattern = "|".join(sorted(_SMALL_NUMBERS, key=len, reverse=True))
    phrase = re.search(rf"\b(?:budget(?:\s+is|\s+of)?|under|below|within|at most|up to|spend)\s+((?:(?:{word_pattern}|hundred|thousand|and)[ -]*)+)", text)
    if phrase:
        amount = _word_amount(phrase.group(1))
        if amount is not None:
            scope = "per_person" if re.search(r"\b(?:per person|each|per head)\b", text) else "total"
            return intent.model_copy(update={"budget_minor": amount * multiplier, "budget_scope": scope})
    number = r"(?:\d[\d,]*(?:\.\d{1,2})?)"
    pattern = rf"(?:(?:{marker})\s*)?({number})(?:\s*(?:{marker}))?"
    amounts = list(re.finditer(pattern, text, re.IGNORECASE))
    # Do not mistake group size for an amount; require a currency marker or
    # adjacency to a spending cue. Ranges intentionally use their upper bound.
    candidates = []
    for match in amounts:
        before, after = text[max(0, match.start() - 24):match.start()], text[match.end():match.end() + 12]
        marked = bool(re.search(marker, match.group(), re.I))
        near_cue = bool(re.search(r"(?:budget(?:\s+is|\s+of)?|under|below|within|at most|up to|spend|to|and)\s*$", before))
        if marked or near_cue or re.match(r"\s*rupees?\b", after):
            candidates.append(match.group(1))
    if not candidates:
        if intent.budget_minor is not None:
            return intent.model_copy(update={"budget_minor": None, "needs_clarification": True,
                                             "clarification_reason": "What is your spending limit?"})
        return intent
    if len(candidates) > 1 and not re.search(r"\b(?:between|from)\b.*\b(?:and|to)\b|\d\s*[-–]\s*(?:₹\s*)?\d", text):
        return intent.model_copy(update={"budget_minor": None, "needs_clarification": True, "clarification_reason": "What is your spending limit?"})
    try:
        minor = Decimal(candidates[-1].replace(",", "")) * multiplier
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
    message: str = "",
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
        incoming = [d.model_copy(deep=True) for d in intent.diners]
        explicit_diet_change = bool(re.search(r"\b(?:no longer|not|remove|change|instead)\b.{0,32}\b(?:vegetarian|vegan|dietary|diet)\b", message, re.I))
        explicit_allergy_change = bool(re.search(r"\b(?:no longer|not|remove|change)\b.{0,32}\b(?:allerg(?:y|ies|ic)|allergen)\b", message, re.I))
        for index, diner in enumerate(incoming):
            if index >= len(prefs.diners):
                continue
            prior = prefs.diners[index]
            if not explicit_diet_change:
                diner.dietary_types = list(dict.fromkeys(prior.dietary_types + diner.dietary_types))
            if not explicit_allergy_change:
                diner.allergens_to_avoid = list(dict.fromkeys(prior.allergens_to_avoid + diner.allergens_to_avoid))
            diner.exclusions = list(dict.fromkeys(prior.exclusions + diner.exclusions))
        prefs.diners = incoming
        if len(prefs.diners) > prefs.group_size:
            prefs.group_size = len(prefs.diners)
    elif intent.dietary_types:
        if prefs.group_size == 1:
            diner = prefs.diners[0].model_copy(deep=True) if prefs.diners else DinerProfile(diner_label="Diner 1")
            diner.dietary_types = list(dict.fromkeys(intent.dietary_types))
            prefs.diners = [diner]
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
