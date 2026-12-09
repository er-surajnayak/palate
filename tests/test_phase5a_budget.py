from backend.app.services.intelligence.context import normalize_explicit_inr_budget
from backend.app.services.intelligence.schemas import ExtractedTurnIntent


def test_explicit_inr_budget_uses_paise_without_double_scaling():
    for raw in (100, 10000):
        intent = ExtractedTurnIntent(budget_minor=raw)
        assert normalize_explicit_inr_budget("snacks under ₹100", intent, "INR").budget_minor == 10000
    intent = ExtractedTurnIntent(budget_minor=800)
    assert normalize_explicit_inr_budget("our total budget is ₹800", intent, "INR").budget_minor == 80000


def test_ambiguous_or_other_currency_amount_is_not_rewritten():
    intent = ExtractedTurnIntent(budget_minor=500)
    assert normalize_explicit_inr_budget("between ₹100 and ₹800", intent, "INR").budget_minor == 500
    assert normalize_explicit_inr_budget("under ₹100", intent, "USD").budget_minor == 500
