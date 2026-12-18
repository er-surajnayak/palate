"""Conservative routing for requests answerable from published facts."""

import re

from rapidfuzz import fuzz

from .retrieval import iter_active_items, normalize_text
from .schemas import ExtractedTurnIntent


def key(text: str) -> str:
    words = normalize_text(text).split()
    return " ".join(w[:-2] if w.endswith("ches") else w[:-1]
                    if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words)


def route(message, menu, prefs):
    text = message.strip().casefold().rstrip("?.!")
    if text in {"remove the budget limit", "remove the budget limit and show all matching options",
                "clear the budget", "forget the spending limit"} or re.fullmatch(
        r"no need for .+ preference anymore|skip .+ requirement", text
    ):
        return "remove", ExtractedTurnIntent(), []
    if text.startswith("compare ") and " and " in text:
        return "compare", ExtractedTurnIntent(action="compare"), []
    if prefs.group_size > 1:
        return None
    cap = re.fullmatch(r"(?:show |suggest )?(?:me )?(?:dishes|options|items|food) (?:under|below|within) (?:₹|rs\.? *)?\d+(?:\.\d{1,2})?", text)
    if cap:
        return "budget", ExtractedTurnIntent(), []
    lookup = re.fullmatch(r"(?:price of |how much is |is (.+) available$|show me |show )(.+)?", text)
    subject = (lookup[1] or lookup[2]) if lookup else text
    if not subject:
        return None
    target = key(subject)
    if not target:
        return None
    rows = list(iter_active_items(menu))
    names = [(key(item.original_name), item.item_id) for item, _, _ in rows]
    ids = [item_id for name, item_id in names if name == target]
    category = [item.item_id for item, cat, sub in rows if target in (key(cat), key(sub or ""))]
    if category and (not ids or text.startswith("show ")):
        return "category", ExtractedTurnIntent(), category
    if len(ids) == 1:
        return "lookup", ExtractedTurnIntent(), ids
    if lookup:
        if any(tok in f" {text.lower()} " for tok in (" all ", " items ", " dishes ", " options ")):
            return None
        possible = [item_id for name, item_id in names if target in name or fuzz.ratio(target, name) >= 86]
        if not ids and len(possible) == 1 and len(target) >= 5:
            return "possible_match", ExtractedTurnIntent(), possible
        return "ambiguous", ExtractedTurnIntent(), []
    return None
