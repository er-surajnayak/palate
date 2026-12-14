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


def test_negative_zero_and_excessive_budgets_require_clarification():
    for msg in ("under -₹200", "budget -500", "budget ₹0", "budget ₹99999999999"):
        res = normalize_explicit_inr_budget(msg, ExtractedTurnIntent(budget_minor=50000), "INR")
        assert res.budget_minor is None
        assert res.needs_clarification is True


def test_spending_limit_removal_works():
    prefs = DiningPreferences(budget_minor=50000, budget_scope="per_person")
    removed = apply_explicit_removals("Forget the spending limit", prefs)
    assert removed.budget_minor is None
    assert removed.budget_scope == "total"


def test_minor_units_group_size_and_new_topic():
    for text, expected in [("budget 800 paise", 800), ("₹200 per person", 20000),
                           ("budget ₹150.50 for 3 people", 15050)]:
        assert normalize_explicit_inr_budget(text, ExtractedTurnIntent(), "INR").budget_minor == expected
    previous = DiningPreferences(budget_minor=10000, allergens_to_avoid=["peanut"])
    result, _ = merge_turn_preferences(previous, ExtractedTurnIntent(group_size=3), [])
    assert result.budget_minor is None and result.allergens_to_avoid == ["peanut"]


def test_partial_diner_edit_retains_other_diners_and_additive_taste():
    previous = DiningPreferences(group_size=2, taste_preferences=["light"], diners=[
        DinerProfile(), DinerProfile(diner_label="Diner 2", allergens_to_avoid=["milk"])])
    result, _ = merge_turn_preferences(previous, ExtractedTurnIntent(
        diners=[DinerProfile()], taste_preferences=["spicy"]), [], "also spicy")
    assert result.diners[1].allergens_to_avoid == ["milk"]
    assert result.taste_preferences == ["light", "spicy"]
    assert not apply_explicit_removals("Clear all taste preferences", result).taste_preferences


def test_punctuated_comparison_requires_both_published_names():
    from backend.app.services.intelligence.service import exact_comparison
    from tests.test_phase4b_conversations import _build_test_menu
    from backend.app.services.intelligence.retrieval import filter_eligible_items
    rows = filter_eligible_items(_build_test_menu(), DiningPreferences(), [])
    rows[0][0].original_name = "Black Tea/Coffee"
    rows[1][0].original_name = "Masala Tea"
    assert exact_comparison("Compare Black Tea/Coffee and Masala Tea", rows) == rows[:2]
    assert not exact_comparison("Compare Black Tea/Coffee and missing dish", rows)


def test_per_diner_cap_and_yen_precision():
    from tests.test_phase4b_conversations import _build_test_menu
    from backend.app.services.intelligence.schemas import LLMRecommendationDraft, LLMSelectionProposal
    from backend.app.services.intelligence.validator import validate_and_ground_recommendations
    menu = _build_test_menu()
    menu.currency = "JPY"
    draft = LLMRecommendationDraft(selections=[
        LLMSelectionProposal(item_id="item_paneer", assigned_diner="Diner 1"),
        LLMSelectionProposal(item_id="item_mojito", assigned_diner="Diner 1")])
    cards, _, raw, final = validate_and_ground_recommendations(
        draft, menu=menu, turn_exclusions=[],
        prefs=DiningPreferences(group_size=3, budget_minor=250, budget_scope="per_person"))
    assert [c.price_display for c in cards] == ["JPY 220"]
    assert "per_person_budget_exceeded:item_mojito" in raw and not final
