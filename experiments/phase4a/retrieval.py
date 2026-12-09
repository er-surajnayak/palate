"""Improved deterministic lexical retrieval with Unicode, plural, spacing, synonym, and RapidFuzz matching."""

from __future__ import annotations

import re
import unicodedata

from rapidfuzz import fuzz

from backend.app.schemas.menu import AvailabilityStatus, MenuItem, RestaurantMenu
from experiments.phase4a.enrichment import iter_menu_items_with_context
from experiments.phase4a.schemas import QueryIntent, ScenarioConstraints
from experiments.phase4a.validator import get_item_min_price_minor

_STOPWORDS = {
    "the", "and", "for", "with", "you", "have", "show", "give", "want", "please",
    "any", "some", "dish", "dishes", "menu", "under", "below", "max", "recommend",
    "suggest", "what", "which", "are", "there", "can", "get", "serve", "meal", "options",
}

_FOOD_SYNONYMS: dict[str, set[str]] = {
    "tea": {"chai", "tea"},
    "chai": {"tea", "chai"},
    "beverage": {"drink", "tea", "coffee", "shake", "milkshake", "mojito", "juice"},
    "drink": {"beverage", "tea", "coffee", "shake", "milkshake", "mojito", "juice"},
    "mocktail": {"mojito", "mocktail", "cooler"},
    "mojito": {"mojito", "mocktail"},
    "milkshake": {"milkshake", "milk shake", "shake"},
    "shake": {"shake", "milkshake", "milk shake"},
    "dessert": {"chocolate", "brownie", "ice cream", "cake", "dessert"},
    "snack": {"fries", "wings", "nuggets", "sandwich", "burger", "starter"},
    "spicy": {"chilli", "schezwan", "pepper", "peri-peri", "masala", "spicy"},
}


def normalize_text(text: str) -> str:
    nfkc = unicodedata.normalize("NFKC", text).casefold()
    cleaned = re.sub(r"[^\w\s]", " ", nfkc)
    return re.sub(r"\s+", " ", cleaned).strip()


def _stem_token(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("es") and not tok.endswith(("ches", "shes")):
        return tok[:-1]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def expand_query_tokens(query: str, intent: QueryIntent) -> list[str]:
    norm = normalize_text(query)
    raw_tokens = [t for t in norm.split() if len(t) > 2 and t not in _STOPWORDS]
    for t in intent.taste_preferences + intent.preferred_categories + intent.meal_composition:
        raw_tokens.extend(normalize_text(t).split())

    expanded: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        for cand in (tok, _stem_token(tok)):
            if cand not in seen:
                seen.add(cand)
                expanded.append(cand)
            for syn in _FOOD_SYNONYMS.get(cand, ()):
                if syn not in seen:
                    seen.add(syn)
                    expanded.append(syn)
    return expanded


def filter_eligible_items(
    menu: RestaurantMenu,
    constraints: ScenarioConstraints,
) -> list[tuple[MenuItem, str, str | None, int | None]]:
    """Deterministic hard-constraint filtering over published menu items."""
    effective_budget = constraints.max_budget_minor
    if effective_budget is not None and constraints.budget_scope == "per_person":
        effective_budget = effective_budget * constraints.group_size

    allowed_dietary = set(constraints.dietary_types) | set(constraints.individual_dietary_preferences)
    if "veg" in allowed_dietary:
        allowed_dietary.add("vegan")

    eligible: list[tuple[MenuItem, str, str | None, int | None]] = []
    for item, cat_name, sub_name in iter_menu_items_with_context(menu):
        if item.availability == AvailabilityStatus.UNAVAILABLE:
            continue
        if constraints.require_confirmed_available and item.availability == AvailabilityStatus.UNKNOWN:
            continue
        if allowed_dietary and item.dietary_type.value not in allowed_dietary:
            continue
        text = normalize_text(f"{item.original_name} {item.normalised_name} {cat_name} {sub_name or ''} {item.description or ''}")
        if any(normalize_text(ex) in text for ex in constraints.exclusions):
            continue
        if constraints.allergens_to_avoid:
            if item.allergen_info.status.value == "unknown":
                continue
            declared = {a.lower() for a in item.allergen_info.declared_allergens}
            if any(a.lower() in declared for a in constraints.allergens_to_avoid):
                continue

        min_minor = get_item_min_price_minor(item)
        if effective_budget is not None and (min_minor is None or min_minor > effective_budget):
            continue
        eligible.append((item, cat_name, sub_name, min_minor))
    return eligible


def lexical_score_item(
    item: MenuItem,
    cat_name: str,
    sub_name: str | None,
    tokens: list[str],
) -> float:
    """Compute normalized lexical + RapidFuzz score across name, category, subcategory, and description."""
    if not tokens:
        return 0.0
    name_norm = normalize_text(f"{item.original_name} {item.normalised_name}")
    name_compact = name_norm.replace(" ", "")
    cat_norm = normalize_text(f"{cat_name} {sub_name or ''}")
    cat_compact = cat_norm.replace(" ", "")
    desc_norm = normalize_text(item.description or "")

    score = 0.0
    for tok in tokens:
        tok_compact = tok.replace(" ", "")
        if tok in name_norm or tok_compact in name_compact:
            score += 3.0
        elif tok in cat_norm or tok_compact in cat_compact:
            score += 2.5
        elif tok in desc_norm:
            score += 1.5
        else:
            # RapidFuzz typo tolerance
            best_fuzz = max(
                fuzz.partial_ratio(tok, name_norm),
                fuzz.partial_ratio(tok, cat_norm),
            )
            if best_fuzz >= 78 and len(tok) >= 4:
                score += 1.8 * (best_fuzz / 100.0)
    return score


def rank_lexical_candidates(
    eligible: list[tuple[MenuItem, str, str | None, int | None]],
    query: str,
    intent: QueryIntent,
    *,
    top_k: int = 15,
) -> tuple[list[tuple[MenuItem, str, str | None, int | None]], float]:
    """Return (top_k_candidates, max_lexical_score) so callers know lexical confidence."""
    tokens = expand_query_tokens(query, intent)
    scored = [
        (lexical_score_item(it, c, s, tokens), it, c, s, p)
        for it, c, s, p in eligible
    ]
    scored.sort(key=lambda row: (-row[0], row[4] if row[4] is not None else 999999))
    max_score = scored[0][0] if scored else 0.0
    return [(it, c, s, p) for _, it, c, s, p in scored[:top_k]], max_score
