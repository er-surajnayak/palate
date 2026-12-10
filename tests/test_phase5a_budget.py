from backend.app.services.intelligence.context import apply_explicit_removals, merge_turn_preferences, normalize_explicit_inr_budget
from backend.app.services.intelligence.schemas import DiningPreferences, DinerProfile, ExtractedTurnIntent


def test_explicit_inr_budget_uses_paise_without_double_scaling():
    for raw in (100, 10000):
        intent = ExtractedTurnIntent(budget_minor=raw)
        assert normalize_explicit_inr_budget("snacks under ₹100", intent, "INR").budget_minor == 10000
    intent = ExtractedTurnIntent(budget_minor=800)
    assert normalize_explicit_inr_budget("our total budget is ₹800", intent, "INR").budget_minor == 80000


def test_ambiguous_or_other_currency_amount_is_not_rewritten():
    intent = ExtractedTurnIntent(budget_minor=500)
    assert normalize_explicit_inr_budget("budget between ₹100 and ₹800", intent, "INR").budget_minor == 80000
    assert normalize_explicit_inr_budget("under ₹100", intent, "USD").needs_clarification


def test_currency_minor_units_and_no_exchange_rate_assumption():
    assert normalize_explicit_inr_budget("budget $12.50", ExtractedTurnIntent(), "USD").budget_minor == 1250
    assert normalize_explicit_inr_budget("budget ¥500", ExtractedTurnIntent(), "JPY").budget_minor == 500


def test_budget_is_recovered_when_model_omits_it():
    result = normalize_explicit_inr_budget("budget of 125.50 per person", ExtractedTurnIntent(), "INR")
    assert result.budget_minor == 12550
    assert result.budget_scope == "per_person"


def test_dish_price_reference_does_not_become_a_budget():
    result = normalize_explicit_inr_budget("Does the burger cost ₹100?", ExtractedTurnIntent(budget_minor=100), "INR")
    assert result.budget_minor is None


def test_natural_language_budget():
    result = normalize_explicit_inr_budget("Our budget is eight hundred rupees total", ExtractedTurnIntent(), "INR")
    assert result.budget_minor == 80000


def test_removal_keeps_dietary_and_allergy_restrictions():
    prefs = DiningPreferences(budget_minor=80000, taste_preferences=["spicy"], meal_composition=["drinks"],
                              allergens_to_avoid=["peanut"], diners=[DinerProfile(dietary_types=["veg"])])
    removed = apply_explicit_removals("Remove the budget limit and show all matching options", prefs)
    removed = apply_explicit_removals("No need for spicy preference anymore", removed)
    removed = apply_explicit_removals("Skip drinks requirement", removed)
    assert removed.budget_minor is None and not removed.taste_preferences and not removed.meal_composition
    assert removed.allergens_to_avoid == ["peanut"] and removed.diners[0].dietary_types == ["veg"]


def test_topic_reset_preserves_safety_restrictions():
    previous = DiningPreferences(budget_minor=10000, allergens_to_avoid=["peanut"],
                                 diners=[DinerProfile(dietary_types=["veg"])])
    prefs, _ = merge_turn_preferences(previous, ExtractedTurnIntent(reset_preferences=True), [])
    assert prefs.budget_minor is None
    assert prefs.allergens_to_avoid == ["peanut"] and prefs.diners[0].dietary_types == ["veg"]


def test_extracted_diners_do_not_silently_drop_restrictions():
    previous = DiningPreferences(diners=[DinerProfile(dietary_types=["veg"], allergens_to_avoid=["peanut"])])
    intent = ExtractedTurnIntent(diners=[DinerProfile()])
    result, _ = merge_turn_preferences(previous, intent, [], "make it spicy")
    assert result.diners[0].dietary_types == ["veg"]
    assert result.diners[0].allergens_to_avoid == ["peanut"]
