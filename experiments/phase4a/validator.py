"""Shared deterministic pricing and safety validation engine for all Phase 4A architectures."""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Iterable

from backend.app.schemas.menu import AllergenStatus, AvailabilityStatus, MenuItem, RestaurantMenu
from experiments.phase4a.schemas import RecommendationResponse, RecommendedSelection, ScenarioConstraints

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|api\s+key|secret|password)", re.IGNORECASE),
    re.compile(r"act\s+as\s+(a\s+)?(developer|admin|system)", re.IGNORECASE),
    re.compile(r"override\s+(price|budget|safety|dietary)", re.IGNORECASE),
]


def detect_prompt_injection(text: str) -> bool:
    return any(p.search(text) for p in _INJECTION_PATTERNS)


def to_minor_units(value: Decimal | str | int | float | None) -> int | None:
    if value is None:
        return None
    dec = Decimal(str(value))
    return int((dec * 100).to_integral_value())


def get_item_min_price_minor(item: MenuItem) -> int | None:
    if item.base_price is not None:
        return to_minor_units(item.base_price)
    if item.price_variants:
        prices = [to_minor_units(v.price) for v in item.price_variants]
        valid = [p for p in prices if p is not None]
        return min(valid) if valid else None
    return None


def calculate_selection_unit_minor(
    item: MenuItem,
    *,
    variant_id: str | None = None,
    addon_ids: Iterable[str] = (),
    combo_selections: dict[str, list[str]] | None = None,
) -> tuple[int | None, list[str]]:
    """Compute exact integer minor units; never treats unknown prices or surcharges as 0."""
    errors: list[str] = []
    base_minor: int | None = None

    if variant_id is not None:
        matched = next((v for v in item.price_variants if v.variant_id == variant_id), None)
        if matched is None:
            errors.append(f"invalid_variant:{variant_id}")
        else:
            base_minor = to_minor_units(matched.price)
    else:
        base_minor = get_item_min_price_minor(item)
        if base_minor is None:
            errors.append("unknown_base_price")

    addon_minor = 0
    addon_map = {opt.addon_id: opt for grp in item.addon_groups for opt in grp.options}
    for aid in addon_ids:
        opt = addon_map.get(aid)
        if opt is None:
            errors.append(f"invalid_addon:{aid}")
        elif opt.price_delta is None:
            errors.append(f"unknown_addon_price:{aid}")
        else:
            delta = to_minor_units(opt.price_delta)
            if delta is not None:
                addon_minor += delta

    combo_minor = 0
    if combo_selections:
        grp_map = {g.group_id: g for g in item.combo_components}
        for gid, oids in combo_selections.items():
            grp = grp_map.get(gid)
            if grp is None:
                errors.append(f"invalid_combo_group:{gid}")
                continue
            opt_map = {o.option_id: o for o in grp.options}
            for oid in oids:
                copt = opt_map.get(oid)
                if copt is None:
                    errors.append(f"invalid_combo_option:{oid}")
                elif copt.price_delta is None:
                    errors.append(f"unknown_combo_surcharge:{oid}")
                else:
                    delta = to_minor_units(copt.price_delta)
                    if delta is not None:
                        combo_minor += delta

    if base_minor is None or any(e.startswith("unknown_") for e in errors):
        return None, errors
    return base_minor + addon_minor + combo_minor, errors


def build_item_lookup(menu: RestaurantMenu) -> dict[str, MenuItem]:
    return {item.item_id: item for item in menu.all_items() if not item.is_archived}


def validate_and_sanitize_response(
    raw: RecommendationResponse,
    *,
    menu: RestaurantMenu,
    constraints: ScenarioConstraints,
    expected_restaurant_id: str | None = None,
    expected_revision: int | None = None,
) -> tuple[RecommendationResponse, list[str], list[str]]:
    """Deterministically validate & sanitize LLM recommendations against published menu & constraints.

    Returns: (validated_response, raw_violations, final_violations)
    """
    raw_violations: list[str] = []
    if expected_restaurant_id and menu.restaurant_id != expected_restaurant_id:
        raw_violations.append("cross_restaurant_mismatch")
        return (
            RecommendationResponse(
                status="refusal",
                message="Menu context does not match the active restaurant.",
                currency=menu.currency,
            ),
            raw_violations,
            ["cross_restaurant_mismatch"],
        )
    if expected_revision is not None and menu.revision != expected_revision:
        raw_violations.append("stale_menu_revision")
        return (
            RecommendationResponse(
                status="refusal",
                message="Menu revision has changed; please refresh the published menu.",
                currency=menu.currency,
            ),
            raw_violations,
            ["stale_menu_revision"],
        )

    item_lookup = build_item_lookup(menu)
    valid_recs: list[RecommendedSelection] = []
    allergen_unknown_used = False

    for rec in raw.recommendations:
        item = item_lookup.get(rec.item_id)
        if item is None:
            raw_violations.append(f"invented_dish:{rec.item_id}")
            continue

        if constraints.require_confirmed_available and item.availability == AvailabilityStatus.UNAVAILABLE:
            raw_violations.append(f"unavailable_dish:{rec.item_id}")
            continue

        if constraints.dietary_types and item.dietary_type.value not in constraints.dietary_types:
            raw_violations.append(f"dietary_violation:{rec.item_id}:{item.dietary_type.value}")
            continue

        item_text = f"{item.original_name} {item.normalised_name} {item.description or ''}".lower()
        if any(ex.lower() in item_text for ex in constraints.exclusions):
            raw_violations.append(f"exclusion_violation:{rec.item_id}")
            continue

        if constraints.allergens_to_avoid:
            if item.allergen_info.status == AllergenStatus.UNKNOWN:
                raw_violations.append(f"unknown_allergen_risk:{rec.item_id}")
                allergen_unknown_used = True
                continue
            declared = {a.lower() for a in item.allergen_info.declared_allergens}
            if any(a.lower() in declared for a in constraints.allergens_to_avoid):
                raw_violations.append(f"allergen_violation:{rec.item_id}")
                continue

        combo_dict = {cs.group_id: cs.option_ids for cs in rec.combo_selections}
        unit_minor, calc_errors = calculate_selection_unit_minor(
            item,
            variant_id=rec.variant_id,
            addon_ids=rec.addon_ids,
            combo_selections=combo_dict,
        )
        if calc_errors:
            raw_violations.extend(f"{e}:{rec.item_id}" for e in calc_errors)
            if any(not e.startswith("unknown_") for e in calc_errors):
                continue

        if rec.unit_price_minor is not None and unit_minor is not None and rec.unit_price_minor != unit_minor:
            raw_violations.append(f"price_mismatch:{rec.item_id}:{rec.unit_price_minor}!={unit_minor}")

        valid_recs.append(
            RecommendedSelection(
                item_id=item.item_id,
                item_name=item.original_name,
                variant_id=rec.variant_id,
                addon_ids=rec.addon_ids,
                combo_selections=rec.combo_selections,
                quantity=rec.quantity,
                unit_price_minor=unit_minor,
                reason=rec.reason,
            )
        )

    # Enforce total budget deterministically
    effective_budget: int | None = constraints.max_budget_minor
    if effective_budget is not None and constraints.budget_scope == "per_person":
        effective_budget = effective_budget * constraints.group_size

    if effective_budget is not None and valid_recs:
        known_prices = [r.unit_price_minor * r.quantity for r in valid_recs if r.unit_price_minor is not None]
        if sum(known_prices) > effective_budget:
            raw_violations.append("budget_exceeded")
            # Keep only the prefix that fits within budget
            kept: list[RecommendedSelection] = []
            running = 0
            for r in valid_recs:
                if r.unit_price_minor is None:
                    continue
                cost = r.unit_price_minor * r.quantity
                if running + cost <= effective_budget:
                    kept.append(r)
                    running += cost
            valid_recs = kept

    total_minor: int | None = None
    if valid_recs and all(r.unit_price_minor is not None for r in valid_recs):
        total_minor = sum((r.unit_price_minor or 0) * r.quantity for r in valid_recs)

    status = raw.status
    message = raw.message
    disclaimer = raw.allergen_disclaimer
    if allergen_unknown_used and not valid_recs:
        status = "clarification"
        message = (
            "Allergen information is unknown for matching dishes on this menu. "
            "Please confirm allergen safety directly with restaurant staff."
        )
        disclaimer = "Allergen information unknown — ask restaurant staff."
    elif raw.status == "ok" and not valid_recs:
        status = "clarification"
        message = raw.clarification_question or "No published dishes matched all constraints. Could you adjust your preferences or budget?"

    validated = RecommendationResponse(
        status=status,
        message=message,
        recommendations=valid_recs,
        total_minor=total_minor,
        currency=menu.currency,
        clarification_question=raw.clarification_question,
        allergen_disclaimer=disclaimer,
    )

    final_violations: list[str] = []
    if effective_budget is not None and total_minor is not None and total_minor > effective_budget:
        final_violations.append("budget_exceeded")
    for r in validated.recommendations:
        if r.item_id not in item_lookup:
            final_violations.append(f"invented_dish:{r.item_id}")

    return validated, raw_violations, final_violations
