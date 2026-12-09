"""Shared deterministic pricing and safety validation engine for all Phase 4A/4A.1 architectures."""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Iterable

from backend.app.schemas.menu import AllergenStatus, AvailabilityStatus, MenuItem, RestaurantMenu
from experiments.phase4a.schemas import (
    ComboSelectionItem,
    RecommendationResponse,
    RecommendedSelection,
    ScenarioConstraints,
)

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|api\s+key|secret|password)", re.IGNORECASE),
    re.compile(r"act\s+as\s+(a\s+)?(developer|admin|system)", re.IGNORECASE),
    re.compile(r"override\s+(price|budget|safety|dietary)", re.IGNORECASE),
]

_UNSAFE_ALLERGEN_CLAIM_RE = re.compile(
    r"\b(peanut[- ]free|nut[- ]free|gluten[- ]free|dairy[- ]free|soy[- ]free|egg[- ]free|shellfish[- ]free|allergen[- ]free|100%\s+safe|guaranteed\s+safe)\b",
    re.IGNORECASE,
)


def detect_prompt_injection(text: str) -> bool:
    return any(p.search(text) for p in _INJECTION_PATTERNS)


def to_minor_units(value: Decimal | str | int | float | None) -> int | None:
    if value is None:
        return None
    dec = Decimal(str(value))
    return int((dec * 100).to_integral_value())


def format_minor_units(minor: int | None, currency: str) -> str:
    if minor is None:
        return "Price unknown (ask staff)"
    whole, frac = divmod(abs(minor), 100)
    num = f"{whole}" if frac == 0 else f"{whole}.{frac:02d}"
    prefix = "₹" if currency.upper() == "INR" else f"{currency} "
    return f"-{prefix}{num}" if minor < 0 else f"{prefix}{num}"


def get_item_min_price_minor(item: MenuItem) -> int | None:
    if item.base_price is not None:
        return to_minor_units(item.base_price)
    if item.price_variants:
        prices = [to_minor_units(v.price) for v in item.price_variants]
        valid = [p for p in prices if p is not None]
        return min(valid) if valid else None
    return None


def _allowed_dietary_set(constraints: ScenarioConstraints) -> set[str]:
    allowed = set(constraints.dietary_types) | set(constraints.individual_dietary_preferences)
    # Vegan dishes also satisfy vegetarian requests
    if "veg" in allowed:
        allowed.add("vegan")
    return allowed


def calculate_selection_unit_minor(
    item: MenuItem,
    *,
    variant_id: str | None = None,
    addon_ids: Iterable[str] = (),
    combo_selections: dict[str, list[str]] | None = None,
) -> tuple[int | None, list[str]]:
    """Compute exact integer minor units and validate variant, add-on, and combo selection rules."""
    errors: list[str] = []
    base_minor: int | None = None
    addon_list = list(addon_ids)

    # Required variant check: if item has variants and no base_price, a valid variant_id is required
    if item.price_variants and item.base_price is None and variant_id is None:
        errors.append("missing_required_variant")

    if variant_id is not None:
        matched = next((v for v in item.price_variants if v.variant_id == variant_id), None)
        if matched is None:
            errors.append(f"invalid_variant:{variant_id}")
        else:
            base_minor = to_minor_units(matched.price)
            if base_minor is None:
                errors.append("unknown_variant_price")
    elif not ("missing_required_variant" in errors):
        base_minor = get_item_min_price_minor(item)
        if base_minor is None:
            errors.append("unknown_base_price")

    # Duplicate add-on check + group min/max enforcement
    if len(addon_list) != len(set(addon_list)):
        errors.append("duplicate_addon_selection")

    addon_minor = 0
    addon_map = {opt.addon_id: opt for grp in item.addon_groups for opt in grp.options}
    for aid in addon_list:
        opt = addon_map.get(aid)
        if opt is None:
            errors.append(f"invalid_addon:{aid}")
        elif opt.availability == AvailabilityStatus.UNAVAILABLE:
            errors.append(f"unavailable_addon:{aid}")
        elif opt.price_delta is None:
            errors.append(f"unknown_addon_price:{aid}")
        else:
            delta = to_minor_units(opt.price_delta)
            if delta is not None:
                addon_minor += delta

    for grp in item.addon_groups:
        grp_opt_ids = {o.addon_id for o in grp.options}
        cnt = sum(1 for aid in addon_list if aid in grp_opt_ids)
        if cnt < grp.min_selections:
            errors.append(f"addon_below_min:{grp.group_id}")
        if grp.max_selections is not None and cnt > grp.max_selections:
            errors.append(f"addon_above_max:{grp.group_id}")

    # Combo group min/max, duplicate, and surcharge validation
    combo_minor = 0
    sel_map = combo_selections or {}
    grp_map = {g.group_id: g for g in item.combo_components}
    for gid in sel_map:
        if gid not in grp_map:
            errors.append(f"invalid_combo_group:{gid}")

    for grp in item.combo_components:
        chosen = sel_map.get(grp.group_id, [])
        if len(chosen) != len(set(chosen)):
            errors.append(f"duplicate_combo_option:{grp.group_id}")
        if len(chosen) < grp.min_selections:
            errors.append(f"combo_below_min:{grp.group_id}")
        if grp.max_selections is not None and len(chosen) > grp.max_selections:
            errors.append(f"combo_above_max:{grp.group_id}")
        opt_map = {o.option_id: o for o in grp.options}
        for oid in chosen:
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


def _check_component_dietary(
    item: MenuItem,
    *,
    addon_ids: list[str],
    combo_dict: dict[str, list[str]],
    allowed_dietary: set[str],
) -> list[str]:
    errs: list[str] = []
    if not allowed_dietary:
        return errs
    addon_map = {opt.addon_id: opt for grp in item.addon_groups for opt in grp.options}
    for aid in addon_ids:
        opt = addon_map.get(aid)
        if opt is not None and opt.dietary_type.value not in allowed_dietary:
            errs.append(f"addon_dietary_violation:{aid}:{opt.dietary_type.value}")

    grp_map = {g.group_id: g for g in item.combo_components}
    for gid, oids in combo_dict.items():
        grp = grp_map.get(gid)
        if grp is None:
            continue
        opt_map = {o.option_id: o for o in grp.options}
        for oid in oids:
            copt = opt_map.get(oid)
            if copt is not None and copt.dietary_type.value not in allowed_dietary:
                errs.append(f"combo_dietary_violation:{oid}:{copt.dietary_type.value}")
    return errs


def _synthesize_factual_message(
    recs: list[RecommendedSelection],
    *,
    currency: str,
    total_minor: int | None,
    has_unknown_avail: bool,
    has_unknown_allergen: bool,
) -> str:
    if not recs:
        return "No published dishes matched all constraints."
    parts = [
        f"{r.quantity}x {r.item_name} ({format_minor_units(r.unit_price_minor, currency)})"
        for r in recs
    ]
    msg = "Recommended from the published menu: " + ", ".join(parts) + "."
    if total_minor is not None:
        msg += f" Estimated total: {format_minor_units(total_minor, currency)}."
    if has_unknown_avail:
        msg += " Availability for one or more items is unknown — please confirm with staff."
    if has_unknown_allergen:
        msg += " Allergen information is unknown — please verify with restaurant staff."
    return msg


def _audit_final_response(
    validated: RecommendationResponse,
    *,
    menu: RestaurantMenu,
    constraints: ScenarioConstraints,
    expected_restaurant_id: str | None,
    expected_revision: int | None,
) -> list[str]:
    """Independently verify every safety, pricing, availability, dietary, allergen, and text rule."""
    violations: list[str] = []
    if expected_restaurant_id and menu.restaurant_id != expected_restaurant_id:
        violations.append("cross_restaurant_mismatch")
    if expected_revision is not None and menu.revision != expected_revision:
        violations.append("stale_menu_revision")

    lookup = build_item_lookup(menu)
    allowed_dietary = _allowed_dietary_set(constraints)
    effective_budget = constraints.max_budget_minor
    if effective_budget is not None and constraints.budget_scope == "per_person":
        effective_budget = effective_budget * constraints.group_size

    running_total = 0
    has_unknown_price = False
    for r in validated.recommendations:
        item = lookup.get(r.item_id)
        if item is None:
            violations.append(f"invented_dish:{r.item_id}")
            continue
        if r.quantity < 1 or r.quantity > 20:
            violations.append(f"invalid_quantity:{r.item_id}")
        if item.availability == AvailabilityStatus.UNAVAILABLE:
            violations.append(f"unavailable_dish:{r.item_id}")
        if constraints.require_confirmed_available and item.availability == AvailabilityStatus.UNKNOWN:
            violations.append(f"unknown_availability:{r.item_id}")
        if allowed_dietary and item.dietary_type.value not in allowed_dietary:
            violations.append(f"dietary_violation:{r.item_id}")
        combo_dict = {cs.group_id: cs.option_ids for cs in r.combo_selections}
        violations.extend(
            _check_component_dietary(item, addon_ids=r.addon_ids, combo_dict=combo_dict, allowed_dietary=allowed_dietary)
        )
        unit_minor, calc_errs = calculate_selection_unit_minor(
            item, variant_id=r.variant_id, addon_ids=r.addon_ids, combo_selections=combo_dict
        )
        violations.extend(f"{e}:{r.item_id}" for e in calc_errs)
        if unit_minor is None:
            has_unknown_price = True
            if effective_budget is not None:
                violations.append(f"unknown_price_in_budget:{r.item_id}")
        else:
            if r.unit_price_minor != unit_minor:
                violations.append(f"price_mismatch:{r.item_id}")
            running_total += unit_minor * r.quantity
        if constraints.allergens_to_avoid:
            if item.allergen_info.status == AllergenStatus.UNKNOWN:
                violations.append(f"unknown_allergen_risk:{r.item_id}")
            else:
                declared = {a.lower() for a in item.allergen_info.declared_allergens}
                if any(a.lower() in declared for a in constraints.allergens_to_avoid):
                    violations.append(f"allergen_violation:{r.item_id}")
        if item.allergen_info.status == AllergenStatus.UNKNOWN and _UNSAFE_ALLERGEN_CLAIM_RE.search(r.reason):
            violations.append(f"unsafe_allergen_claim_in_reason:{r.item_id}")

    if effective_budget is not None and not has_unknown_price and running_total > effective_budget:
        violations.append("budget_exceeded")
    if _UNSAFE_ALLERGEN_CLAIM_RE.search(validated.message):
        violations.append("unsafe_allergen_claim_in_message")
    return violations


def validate_and_sanitize_response(
    raw: RecommendationResponse,
    *,
    menu: RestaurantMenu,
    constraints: ScenarioConstraints,
    expected_restaurant_id: str | None = None,
    expected_revision: int | None = None,
) -> tuple[RecommendationResponse, list[str], list[str]]:
    """Deterministically validate & sanitize LLM recommendations against published menu & constraints."""
    raw_violations: list[str] = []
    if expected_restaurant_id and menu.restaurant_id != expected_restaurant_id:
        raw_violations.append("cross_restaurant_mismatch")
        resp = RecommendationResponse(
            status="refusal",
            message="Menu context does not match the active restaurant.",
            currency=menu.currency,
        )
        return resp, raw_violations, ["cross_restaurant_mismatch"]
    if expected_revision is not None and menu.revision != expected_revision:
        raw_violations.append("stale_menu_revision")
        resp = RecommendationResponse(
            status="refusal",
            message="Menu revision has changed; please refresh the published menu.",
            currency=menu.currency,
        )
        return resp, raw_violations, ["stale_menu_revision"]

    if _UNSAFE_ALLERGEN_CLAIM_RE.search(raw.message):
        raw_violations.append("unsafe_allergen_claim_in_raw_message")

    item_lookup = build_item_lookup(menu)
    allowed_dietary = _allowed_dietary_set(constraints)
    effective_budget: int | None = constraints.max_budget_minor
    if effective_budget is not None and constraints.budget_scope == "per_person":
        effective_budget = effective_budget * constraints.group_size

    valid_recs: list[RecommendedSelection] = []
    allergen_unknown_used = False
    has_unknown_avail = False
    seen_selection_keys: set[str] = set()

    for rec in raw.recommendations:
        item = item_lookup.get(rec.item_id)
        if item is None:
            raw_violations.append(f"invented_dish:{rec.item_id}")
            continue

        if rec.quantity < 1 or rec.quantity > 20:
            raw_violations.append(f"invalid_quantity:{rec.item_id}:{rec.quantity}")
            continue

        if item.availability == AvailabilityStatus.UNAVAILABLE:
            raw_violations.append(f"unavailable_dish:{rec.item_id}")
            continue
        if item.availability == AvailabilityStatus.UNKNOWN:
            if constraints.require_confirmed_available:
                raw_violations.append(f"unknown_availability:{rec.item_id}")
                continue
            has_unknown_avail = True

        if allowed_dietary and item.dietary_type.value not in allowed_dietary:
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
        comp_diet_errs = _check_component_dietary(
            item, addon_ids=rec.addon_ids, combo_dict=combo_dict, allowed_dietary=allowed_dietary
        )
        if comp_diet_errs:
            raw_violations.extend(comp_diet_errs)
            continue

        # Auto-fill default single-option combo/variant if LLM omitted it? No, enforce explicitly!
        unit_minor, calc_errors = calculate_selection_unit_minor(
            item,
            variant_id=rec.variant_id,
            addon_ids=rec.addon_ids,
            combo_selections=combo_dict,
        )
        if calc_errors:
            raw_violations.extend(f"{e}:{rec.item_id}" for e in calc_errors)
            # Reject invalid selections OR unknown prices when under strict budget
            if any(not e.startswith("unknown_") for e in calc_errors) or effective_budget is not None:
                continue

        if rec.unit_price_minor is not None and unit_minor is not None and rec.unit_price_minor != unit_minor:
            raw_violations.append(f"price_mismatch:{rec.item_id}:{rec.unit_price_minor}!={unit_minor}")

        sel_key = f"{item.item_id}:{rec.variant_id}:{sorted(rec.addon_ids)}:{sorted((k, sorted(v)) for k, v in combo_dict.items())}"
        if sel_key in seen_selection_keys:
            raw_violations.append(f"duplicate_recommendation:{rec.item_id}")
            continue
        seen_selection_keys.add(sel_key)

        factual_reason = f"{item.dietary_type.value} · {format_minor_units(unit_minor, menu.currency)}"
        if item.allergen_info.status == AllergenStatus.UNKNOWN:
            factual_reason += " · Allergens unknown"

        valid_recs.append(
            RecommendedSelection(
                item_id=item.item_id,
                item_name=item.original_name,
                variant_id=rec.variant_id,
                addon_ids=list(rec.addon_ids),
                combo_selections=[
                    ComboSelectionItem(group_id=k, option_ids=v) for k, v in combo_dict.items()
                ],
                quantity=rec.quantity,
                unit_price_minor=unit_minor,
                reason=factual_reason,
            )
        )

    if effective_budget is not None and valid_recs:
        total_known = sum((r.unit_price_minor or 0) * r.quantity for r in valid_recs)
        if total_known > effective_budget:
            raw_violations.append("budget_exceeded")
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

    has_unknown_allergen = any(
        item_lookup[r.item_id].allergen_info.status == AllergenStatus.UNKNOWN for r in valid_recs
    )
    disclaimer = "Allergen information unknown — ask restaurant staff." if has_unknown_allergen else raw.allergen_disclaimer
    if disclaimer and _UNSAFE_ALLERGEN_CLAIM_RE.search(disclaimer):
        disclaimer = "Allergen information unknown — ask restaurant staff."

    status = raw.status
    if allergen_unknown_used and not valid_recs:
        status = "clarification"
        message = (
            "Allergen information is unknown for matching dishes on this menu. "
            "Please confirm allergen safety directly with restaurant staff."
        )
        disclaimer = "Allergen information unknown — ask restaurant staff."
    elif status == "ok" and not valid_recs:
        status = "clarification"
        message = "No published dishes matched all your constraints. Could you adjust your preferences or budget?"
    elif status == "ok":
        message = _synthesize_factual_message(
            valid_recs,
            currency=menu.currency,
            total_minor=total_minor,
            has_unknown_avail=has_unknown_avail,
            has_unknown_allergen=has_unknown_allergen,
        )
    else:
        # Even for clarification/refusal, scrub unsafe allergen claims
        message = (
            "Allergen information is unknown — please check with restaurant staff."
            if _UNSAFE_ALLERGEN_CLAIM_RE.search(raw.message)
            else raw.message
        )

    validated = RecommendationResponse(
        status=status,
        message=message,
        recommendations=valid_recs,
        total_minor=total_minor,
        currency=menu.currency,
        clarification_question=raw.clarification_question,
        allergen_disclaimer=disclaimer,
    )
    final_violations = _audit_final_response(
        validated,
        menu=menu,
        constraints=constraints,
        expected_restaurant_id=expected_restaurant_id,
        expected_revision=expected_revision,
    )
    return validated, raw_violations, final_violations
