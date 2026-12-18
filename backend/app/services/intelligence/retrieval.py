"""Adaptive retrieval, semantic fingerprinting, and DB-backed dish embeddings."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
import uuid

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import MenuItemEmbedding
from backend.app.schemas.menu import AvailabilityStatus, MenuItem, RestaurantMenu
from backend.app.services.intelligence.provider import IntelligenceProvider, ProviderUnavailableError
from backend.app.services.intelligence.schemas import DiningPreferences, ExtractedTurnIntent

_STOPWORDS = {
    "the", "and", "for", "with", "you", "have", "show", "give", "want", "please",
    "any", "some", "dish", "dishes", "menu", "under", "below", "max", "recommend",
    "suggest", "what", "which", "are", "there", "can", "get", "serve", "meal", "options",
    "replace", "instead", "something", "our", "total", "budget", "people",
}

_FOOD_SYNONYMS: dict[str, set[str]] = {
    "tea": {"chai", "tea"},
    "chai": {"tea", "chai"},
    "beverage": {"drink", "tea", "coffee", "shake", "milkshake", "mojito", "juice", "lassi", "cooler"},
    "drink": {"beverage", "tea", "coffee", "shake", "milkshake", "mojito", "juice", "lassi", "cooler"},
    "drinks": {"beverage", "tea", "coffee", "shake", "milkshake", "mojito", "juice", "lassi", "cooler"},
    "refreshing": {"iced", "mojito", "lemonade", "cooler", "juice", "mint", "soda", "lassi", "cold"},
    "mocktail": {"mojito", "mocktail", "cooler", "lemonade"},
    "mojito": {"mojito", "mocktail", "mint"},
    "milkshake": {"milkshake", "milk shake", "shake"},
    "shake": {"shake", "milkshake", "milk shake"},
    "dessert": {"chocolate", "brownie", "ice cream", "cake", "dessert", "sweet", "gulab", "halwa", "kheer"},
    "snack": {"fries", "wings", "nuggets", "sandwich", "burger", "starter", "vada", "samosa", "pakora"},
    "starter": {"fries", "wings", "nuggets", "tikka", "kebab", "pakora", "samosa", "chilli", "manchurian"},
    "spicy": {"chilli", "schezwan", "pepper", "peri-peri", "masala", "spicy", "tandoori", "madras", "chettinad"},
    "lighter": {"tea", "salad", "soup", "mojito", "lemon", "sandwich", "iced", "idli", "poha", "upma"},
    "light": {"salad", "soup", "idli", "upma", "poha", "sandwich", "tea", "steamed", "grilled"},
    "breakfast": {"idli", "dosa", "vada", "uttapam", "upma", "poha", "pongal", "paratha", "omelette", "toast", "pancake", "coffee", "tea", "chai"},
    "south indian": {"idli", "dosa", "vada", "uttapam", "upma", "pongal", "sambar", "rasam", "appam", "medu", "rava", "filter coffee", "south indian"},
    "north indian": {"paneer", "naan", "roti", "kulcha", "dal", "biryani", "tikka", "butter", "masala", "paratha", "tandoori", "north indian"},
    "fried": {"fried", "crispy", "fries", "pakora", "bhajji", "samosa", "vada", "nuggets", "tempura", "manchurian"},
    "milk": {"milk", "paneer", "cheese", "butter", "cream", "curd", "yogurt", "lassi", "milkshake", "kheer", "malai"},
    "dairy": {"milk", "paneer", "cheese", "butter", "cream", "curd", "yogurt", "lassi", "milkshake", "kheer", "malai"},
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


def iter_active_items(menu: RestaurantMenu):
    for cat in menu.categories:
        for item in cat.items:
            if not item.is_archived:
                yield item, cat.original_name, None
        for sub in cat.subcategories:
            for item in sub.items:
                if not item.is_archived:
                    yield item, cat.original_name, sub.original_name


def get_item_min_price_minor(item: MenuItem, currency: str = "INR") -> int | None:
    multiplier = 1 if currency == "JPY" else 100
    if item.base_price is not None:
        return int((item.base_price * multiplier).to_integral_value())
    if item.price_variants:
        return min(int((v.price * multiplier).to_integral_value()) for v in item.price_variants)
    return None


def compute_semantic_fingerprint(item: MenuItem, cat_name: str, sub_name: str | None) -> tuple[str, str]:
    """Build semantic text & SHA-256 fingerprint excluding price and availability."""
    semantic_text = " | ".join(
        p
        for p in [
            item.normalised_name or item.original_name,
            cat_name,
            sub_name or "",
            item.dietary_type.value,
            item.description or "",
            ", ".join(item.ingredients),
        ]
        if p
    )
    fp = hashlib.sha256(semantic_text.encode("utf-8")).hexdigest()
    return semantic_text, fp


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return 0.0 if (na == 0.0 or nb == 0.0) else dot / (na * nb)


def sync_menu_embeddings(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    menu: RestaurantMenu,
    provider: IntelligenceProvider,
    batch_limit: int | None = None,
) -> tuple[dict[str, list[float]], int]:
    """Incrementally sync dish embeddings; price-only & availability-only edits reuse cached vectors."""
    existing_rows = {
        row.item_id: row
        for row in session.scalars(
            select(MenuItemEmbedding).where(
                MenuItemEmbedding.restaurant_id == restaurant_id,
                MenuItemEmbedding.menu_id == menu_id,
                MenuItemEmbedding.embedding_model == provider.embedding_model,
            )
        ).all()
    }

    vectors: dict[str, list[float]] = {}
    to_embed: list[tuple[MenuItem, str, str]] = []

    for item, cat_name, sub_name in iter_active_items(menu):
        text, fp = compute_semantic_fingerprint(item, cat_name, sub_name)
        row = existing_rows.get(item.item_id)
        if row is not None and row.content_fingerprint == fp and row.vector:
            vectors[item.item_id] = list(row.vector)
        else:
            to_embed.append((item, text, fp))

    if batch_limit is not None:
        to_embed = to_embed[:batch_limit]
    if not to_embed:
        return vectors, 0

    emb_vecs, _ = provider.embed_texts([t for _, t, _ in to_embed])
    if len(emb_vecs) != len(to_embed) or not all(emb_vecs):
        raise ProviderUnavailableError("Incomplete embedding batch")
    for (item, _, fp), vec in zip(to_embed, emb_vecs):
        vectors[item.item_id] = vec
        row = existing_rows.get(item.item_id)
        if row is None:
            session.add(
                MenuItemEmbedding(
                    restaurant_id=restaurant_id,
                    menu_id=menu_id,
                    item_id=item.item_id,
                    content_fingerprint=fp,
                    embedding_model=provider.embedding_model,
                    vector=vec,
                )
            )
        else:
            row.content_fingerprint = fp
            row.vector = vec
    session.flush()
    return vectors, len(to_embed)


def expand_query_tokens(query: str, prefs: DiningPreferences, intent: ExtractedTurnIntent) -> list[str]:
    norm = normalize_text(query)
    raw = [t for t in norm.split() if len(t) > 2 and t not in _STOPWORDS]
    for t in prefs.taste_preferences + prefs.preferred_categories + intent.meal_composition:
        raw.extend(normalize_text(t).split())
    expanded: list[str] = []
    seen: set[str] = set()
    # Expand multi-word food/cuisine phrases first (e.g. "south indian", "north indian")
    for phrase, syns in _FOOD_SYNONYMS.items():
        if " " in phrase and phrase in norm:
            for syn in syns:
                if syn not in seen:
                    seen.add(syn)
                    expanded.append(syn)
    for tok in raw:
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
    prefs: DiningPreferences,
    turn_exclusions: list[str],
) -> list[tuple[MenuItem, str, str | None, int | None]]:
    """Hard-constraint filtering supporting mixed individual diner dietary preferences."""
    effective_budget = prefs.budget_minor
    if effective_budget is not None and prefs.budget_scope == "per_person":
        effective_budget = effective_budget * prefs.group_size

    # Union of all diner dietary types if all diners have explicit restrictions;
    # if any diner is flexible (empty dietary_types), all dietary types remain eligible for that diner.
    all_diners_restricted = bool(prefs.diners) and all(bool(d.dietary_types) for d in prefs.diners)
    allowed_union: set[str] = set()
    if all_diners_restricted:
        for d in prefs.diners:
            for dt in d.dietary_types:
                allowed_union.add(dt)
                if dt == "veg":
                    allowed_union.add("vegan")

    eligible: list[tuple[MenuItem, str, str | None, int | None]] = []
    for item, cat_name, sub_name in iter_active_items(menu):
        if item.availability == AvailabilityStatus.UNAVAILABLE:
            continue
        if prefs.require_confirmed_available and item.availability == AvailabilityStatus.UNKNOWN:
            continue
        if allowed_union and item.dietary_type.value not in allowed_union:
            continue
        text = normalize_text(
            f"{item.original_name} {item.normalised_name} {cat_name} {sub_name or ''} {item.description or ''} {' '.join(item.ingredients)}"
        )
        if any(normalize_text(ex) in text for ex in turn_exclusions if ex.strip()):
            continue
        if prefs.allergens_to_avoid:
            if item.allergen_info.status.value == "unknown":
                continue
            declared = {a.lower() for a in item.allergen_info.declared_allergens}
            if any(a.lower() in declared for a in prefs.allergens_to_avoid):
                continue

        min_minor = get_item_min_price_minor(item, menu.currency)
        if effective_budget is not None and (min_minor is None or min_minor > effective_budget):
            continue
        eligible.append((item, cat_name, sub_name, min_minor))
    return eligible


def lexical_score(item: MenuItem, cat_name: str, sub_name: str | None, tokens: list[str]) -> float:
    if not tokens:
        return 0.0
    name_norm = normalize_text(f"{item.original_name} {item.normalised_name}")
    name_compact = name_norm.replace(" ", "")
    cat_norm = normalize_text(f"{cat_name} {sub_name or ''}")
    cat_compact = cat_norm.replace(" ", "")
    desc_norm = normalize_text(f"{item.description or ''} {' '.join(item.ingredients)}")

    score = 0.0
    for tok in tokens:
        tc = tok.replace(" ", "")
        if tok in name_norm or tc in name_compact:
            score += 3.0
        elif tok in cat_norm or tc in cat_compact:
            score += 2.5
        elif tok in desc_norm:
            score += 1.5
        elif len(tok) >= 4:
            best = max(fuzz.partial_ratio(tok, name_norm), fuzz.partial_ratio(tok, cat_norm))
            if best >= 78:
                score += 1.8 * (best / 100.0)
    return score


def retrieve_candidates(
    *,
    session: Session,
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    menu: RestaurantMenu,
    query: str,
    prefs: DiningPreferences,
    intent: ExtractedTurnIntent,
    eligible: list[tuple[MenuItem, str, str | None, int | None]],
    provider: IntelligenceProvider,
    architecture: str = "adaptive_hybrid",
    top_k: int = 15,
) -> tuple[list[tuple[MenuItem, str, str | None, int | None]], str, int]:
    """Route deterministically between lexical, semantic, and combined retrieval with graceful fallback."""
    tokens = expand_query_tokens(query, prefs, intent)
    scored_lex = [(lexical_score(it, c, s, tokens), it, c, s, p) for it, c, s, p in eligible]
    scored_lex.sort(key=lambda r: (-r[0], r[4] if r[4] is not None else 999999))
    max_lex = scored_lex[0][0] if scored_lex else 0.0
    lex_top = [(it, c, s, p) for _, it, c, s, p in scored_lex[:top_k]]

    use_semantic = architecture == "hybrid" or (
        architecture == "adaptive_hybrid"
        and (
            bool(prefs.taste_preferences)
            or max_lex < 2.5
            or (len(eligible) > 0 and len(lex_top) < min(3, len(eligible)))
        )
    )
    if not use_semantic or not eligible:
        return lex_top, "lexical_fastpath", 0

    try:
        item_vecs, _ = sync_menu_embeddings(
            session, restaurant_id=restaurant_id, menu_id=menu_id, menu=menu, provider=provider, batch_limit=0
        )
        eligible_with_vecs = sum(1 for row in eligible if row[0].item_id in item_vecs)
        if eligible_with_vecs == 0:
            return lex_top, "lexical_index_pending", 0
        q_vecs, _ = provider.embed_texts([query])
        q_vec = q_vecs[0] if q_vecs else []
        lex_rank = {it.item_id: max(0.0, 1.0 - i * 0.05) for i, (it, _, _, _) in enumerate(lex_top)}
        combined = sorted(
            eligible,
            key=lambda row: -(
                0.65 * cosine_similarity(q_vec, item_vecs.get(row[0].item_id, []))
                + (0.35 * lex_rank.get(row[0].item_id, 0.0) if architecture == "adaptive_hybrid" else 0.0)
            ),
        )
        if eligible_with_vecs < len(eligible):
            strategy = "partial_semantic_fallback"
        else:
            strategy = "semantic" if architecture == "hybrid" else ("combined" if max_lex > 0 else "semantic_fallback")
        return combined[:top_k], strategy, 1
    except ProviderUnavailableError:
        return lex_top, "lexical_fallback_on_emb_error", 0
