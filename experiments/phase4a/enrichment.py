"""Menu Knowledge Enrichment experiment helpers (Levels A, B, and C with strict provenance)."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field

from backend.app.schemas.menu import MenuItem, RestaurantMenu


class TentativeTasteProfile(BaseModel):
    """AI-inferred tentative culinary profile — NEVER used for dietary or allergen compliance."""

    item_id: str
    taste_notes: list[str] = Field(default_factory=list)
    texture_notes: list[str] = Field(default_factory=list)
    meal_role: str = "unknown"
    provenance: Literal["llm_inferred"] = "llm_inferred"
    confidence: str = "tentative"


def build_dish_text(
    item: MenuItem,
    *,
    category_name: str,
    subcategory_name: str | None,
    level: Literal["A", "B", "C"],
    taste_profile: TentativeTasteProfile | None = None,
) -> str:
    """Construct dish text for retrieval/embedding at Enrichment Level A, B, or C."""
    if level == "A":
        return f"{item.original_name} | {category_name}"

    parts = [
        item.normalised_name or item.original_name,
        category_name,
        subcategory_name or "",
        item.dietary_type.value,
        item.description or "",
    ]
    if level == "C" and taste_profile is not None:
        parts.extend(taste_profile.taste_notes)
        parts.extend(taste_profile.texture_notes)
        if taste_profile.meal_role != "unknown":
            parts.append(taste_profile.meal_role)
    return " | ".join(p for p in parts if p)


def infer_deterministic_taste_tags(item: MenuItem, category_name: str) -> TentativeTasteProfile:
    """Heuristic fallback taste/texture tagger (tagged llm_inferred/tentative, never touching dietary/allergens)."""
    text = f"{item.original_name} {item.normalised_name} {category_name} {item.description or ''}".lower()
    taste: list[str] = []
    texture: list[str] = []
    if any(w in text for w in ("chilli", "schezwan", "pepper", "masala", "peri-peri", "spicy")):
        taste.append("spicy")
    if any(w in text for w in ("chocolate", "vanilla", "strawberry", "caramel", "brownie", "shake", "mojito", "sweet")):
        taste.append("sweet")
    if any(w in text for w in ("lemon", "lime", "mint", "mojito", "iced tea", "tangy")):
        taste.append("refreshing tangy")
    if any(w in text for w in ("crispy", "fries", "wings", "manchurian", "nuggets", "crunchy")):
        texture.append("crispy")
    if any(w in text for w in ("soup", "pasta", "cream", "cheese", "butter", "paneer")):
        texture.append("creamy rich")

    role = "beverage" if any(w in category_name.lower() for w in ("tea", "mojito", "shake", "milk", "juice", "drink")) else "dish"
    if item.is_combo:
        role = "combo meal"
    elif "platter" in text:
        role = "sharing platter"

    return TentativeTasteProfile(
        item_id=item.item_id,
        taste_notes=taste,
        texture_notes=texture,
        meal_role=role,
        provenance="llm_inferred",
        confidence="tentative",
    )


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def iter_menu_items_with_context(menu: RestaurantMenu):
    for cat in menu.categories:
        for item in cat.items:
            if not item.is_archived:
                yield item, cat.original_name, None
        for sub in cat.subcategories:
            for item in sub.items:
                if not item.is_archived:
                    yield item, cat.original_name, sub.original_name
