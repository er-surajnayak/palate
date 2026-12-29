"""Dish ingredient costing CRUD and deterministic Menu Engineering matrix (Stars, Plowhorses, Puzzles, Dogs)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import DishCostProfile
from backend.app.services.analytics.dishes_service import get_dish_analytics
from backend.app.services.analytics.timezone_utils import DateWindow


def list_dish_costs(session: Session, *, restaurant_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = list(
        session.scalars(
            select(DishCostProfile)
            .where(DishCostProfile.restaurant_id == restaurant_id)
            .order_by(DishCostProfile.item_name.asc())
        ).all()
    )
    return [
        {
            "id": str(r.id),
            "restaurant_id": str(r.restaurant_id),
            "item_id": r.item_id,
            "item_name": r.item_name,
            "ingredient_cost_minor": int(r.ingredient_cost_minor),
            "currency": r.currency,
            "notes": r.notes,
            "updated_by": r.updated_by,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]


def upsert_dish_cost(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    item_id: str,
    item_name: str,
    ingredient_cost_minor: int,
    currency: str = "INR",
    notes: str | None = None,
    actor_email: str,
) -> dict[str, Any]:
    if ingredient_cost_minor < 0:
        raise ValueError("Ingredient cost cannot be negative.")
    clean_id = item_id.strip()
    if not clean_id:
        raise ValueError("item_id is required.")
    if len(clean_id) > 128:
        raise ValueError("item_id must be at most 128 characters.")
    clean_name = item_name.strip() or clean_id
    existing = session.scalar(
        select(DishCostProfile).where(
            DishCostProfile.restaurant_id == restaurant_id,
            DishCostProfile.item_id == clean_id,
        )
    )
    now = datetime.now(timezone.utc)
    if existing is None:
        existing = DishCostProfile(
            restaurant_id=restaurant_id,
            item_id=clean_id,
            item_name=clean_name[:255],
            ingredient_cost_minor=int(ingredient_cost_minor),
            currency=currency[:8],
            notes=notes.strip() if notes and notes.strip() else None,
            updated_by=actor_email,
            created_at=now,
            updated_at=now,
        )
        session.add(existing)
    else:
        existing.item_name = clean_name[:255]
        existing.ingredient_cost_minor = int(ingredient_cost_minor)
        existing.currency = currency[:8]
        existing.notes = notes.strip() if notes and notes.strip() else None
        existing.updated_by = actor_email
        existing.updated_at = now
    session.flush()
    return {
        "id": str(existing.id),
        "restaurant_id": str(existing.restaurant_id),
        "item_id": existing.item_id,
        "item_name": existing.item_name,
        "ingredient_cost_minor": int(existing.ingredient_cost_minor),
        "currency": existing.currency,
        "notes": existing.notes,
        "updated_by": existing.updated_by,
        "updated_at": existing.updated_at.isoformat(),
    }


def delete_dish_cost(session: Session, *, restaurant_id: uuid.UUID, item_id: str) -> bool:
    existing = session.scalar(
        select(DishCostProfile).where(
            DishCostProfile.restaurant_id == restaurant_id,
            DishCostProfile.item_id == item_id.strip(),
        )
    )
    if existing is None:
        return False
    session.delete(existing)
    session.flush()
    return True


def get_menu_engineering(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    currency: str,
    window: DateWindow,
) -> dict[str, Any]:
    """Classify costed dishes into Stars, Plowhorses, Puzzles, and Dogs without fabricating margins."""
    dish_data = get_dish_analytics(
        session,
        restaurant_id=restaurant_id,
        currency=currency,
        window=window,
        limit=200,
        offset=0,
    )
    sold_items = [it for it in dish_data["items"] if it["quantity_sold"] > 0]
    costs = {
        r.item_id: int(r.ingredient_cost_minor)
        for r in session.scalars(
            select(DishCostProfile).where(DishCostProfile.restaurant_id == restaurant_id)
        ).all()
    }

    costed_rows: list[dict[str, Any]] = []
    uncosted_rows: list[dict[str, Any]] = []
    total_qty = sum(it["quantity_sold"] for it in sold_items)

    for it in sold_items:
        qty = int(it["quantity_sold"])
        rev = int(it["revenue_minor"])
        avg_price = (rev + qty // 2) // qty if qty else 0
        mix_bps = (qty * 10_000 + total_qty // 2) // total_qty if total_qty > 0 else 0
        cost_minor = costs.get(it["item_id"])
        if cost_minor is None:
            uncosted_rows.append(
                {
                    "item_id": it["item_id"],
                    "item_name": it["item_name"],
                    "category": it["category"],
                    "quantity_sold": qty,
                    "revenue_minor": rev,
                    "avg_unit_price_minor": avg_price,
                    "ingredient_cost_minor": None,
                    "unit_margin_minor": None,
                    "total_profit_minor": None,
                    "margin_bps": None,
                    "menu_mix_bps": mix_bps,
                    "quadrant": "unclassified",
                }
            )
            continue

        unit_margin = avg_price - cost_minor
        total_profit = rev - (cost_minor * qty)
        margin_bps = (
            (unit_margin * 10_000) // avg_price if avg_price > 0 else 0
        )
        costed_rows.append(
            {
                "item_id": it["item_id"],
                "item_name": it["item_name"],
                "category": it["category"],
                "quantity_sold": qty,
                "revenue_minor": rev,
                "avg_unit_price_minor": avg_price,
                "ingredient_cost_minor": cost_minor,
                "unit_margin_minor": unit_margin,
                "total_profit_minor": total_profit,
                "margin_bps": margin_bps,
                "menu_mix_bps": mix_bps,
                "quadrant": "unclassified",
            }
        )

    avg_margin_minor = 0
    popularity_threshold_qty = 0
    counts = {"star": 0, "plowhorse": 0, "puzzle": 0, "dog": 0, "unclassified": len(uncosted_rows)}
    total_profit_minor = 0

    if costed_rows:
        costed_qty_sum = sum(r["quantity_sold"] for r in costed_rows)
        total_profit_minor = sum(int(r["total_profit_minor"]) for r in costed_rows)
        avg_margin_minor = (
            total_profit_minor // costed_qty_sum if costed_qty_sum > 0 else 0
        )
        avg_pop = costed_qty_sum / len(costed_rows)
        # Standard Kasavana & Smith 70% popularity rule computed with integer floor
        popularity_threshold_qty = max(1, (int(avg_pop * 100) * 70) // 10_000)
        for r in costed_rows:
            high_margin = int(r["unit_margin_minor"]) >= avg_margin_minor
            high_pop = int(r["quantity_sold"]) >= popularity_threshold_qty
            if high_margin and high_pop:
                q = "star"
            elif not high_margin and high_pop:
                q = "plowhorse"
            elif high_margin and not high_pop:
                q = "puzzle"
            else:
                q = "dog"
            r["quadrant"] = q
            counts[q] += 1

    return {
        "restaurant_id": str(restaurant_id),
        "currency": currency,
        "date_from": window.start_date.isoformat(),
        "date_to": window.end_date.isoformat(),
        "total_sold_items": len(sold_items),
        "costed_items_count": len(costed_rows),
        "uncosted_items_count": len(uncosted_rows),
        "avg_unit_margin_minor": avg_margin_minor if costed_rows else None,
        "popularity_threshold_qty": popularity_threshold_qty if costed_rows else None,
        "total_profit_minor": total_profit_minor if costed_rows else None,
        "quadrant_counts": counts,
        "empty_cost_notice": (
            "Add dish costs to unlock margin analysis." if len(costed_rows) == 0 else None
        ),
        "items": costed_rows + uncosted_rows,
    }
