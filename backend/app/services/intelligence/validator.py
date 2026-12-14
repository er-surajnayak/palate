"""Authoritative deterministic pricing, selection, and safety validation for Phase 4B."""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Iterable

from backend.app.schemas.menu import AllergenStatus, AvailabilityStatus, MenuItem, RestaurantMenu
from backend.app.services.intelligence.retrieval import normalize_text
from backend.app.services.intelligence.schemas import (
    ComboSelectionKV,
    DiningPreferences,
    LLMRecommendationDraft,
    RecommendationCard,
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


def to_minor_units(value: Decimal | str | int | float | None, currency: str = "INR") -> int | None:
    if value is None:
        return None
    return int((Decimal(str(value)) * (1 if currency == "JPY" else 100)).to_integral_value())


def format_minor_units(minor: int | None, currency: str) -> str:
    if minor is None:
        return "Price unknown (ask staff)"
    whole, frac = divmod(abs(minor), 1 if currency == "JPY" else 100)
    num = f"{whole}" if frac == 0 else f"{whole}.{frac:02d}"
    prefix = "₹" if currency.upper() == "INR" else f"{currency} "
    return f"-{prefix}{num}" if minor < 0 else f"{prefix}{num}"


def calculate_selection_unit_minor(
    item: MenuItem,
    *,
    currency: str = "INR",
    variant_id: str | None = None,
    addon_ids: Iterable[str] = (),
    combo_selections: dict[str, list[str]] | None = None,
) -> tuple[int | None, list[str]]:
    errors: list[str] = []
    base_minor: int | None = None
    addon_list = list(addon_ids)

    if item.price_variants and item.base_price is None and variant_id is None:
        errors.append("missing_required_variant")

    if variant_id is not None:
        matched = next((v for v in item.price_variants if v.variant_id == variant_id), None)
        if matched is None:
            errors.append(f"invalid_variant:{variant_id}")
        else:
            base_minor = to_minor_units(matched.price, currency)
            if base_minor is None:
                errors.append("unknown_variant_price")
    elif "missing_required_variant" not in errors:
        if item.base_price is not None:
            base_minor = to_minor_units(item.base_price, currency)
        elif item.price_variants:
            base_minor = min(to_minor_units(v.price, currency) or 0 for v in item.price_variants)
        else:
            errors.append("unknown_base_price")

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
            delta = to_minor_units(opt.price_delta, currency)
            if delta is not None:
                addon_minor += delta

    for grp in item.addon_groups:
        grp_opt_ids = {o.addon_id for o in grp.options}
        cnt = sum(1 for aid in addon_list if aid in grp_opt_ids)
        if cnt < grp.min_selections:
            errors.append(f"addon_below_min:{grp.group_id}")
        if grp.max_selections is not None and cnt > grp.max_selections:
            errors.append(f"addon_above_max:{grp.group_id}")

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
                delta = to_minor_units(copt.price_delta, currency)
                if delta is not None:
                    combo_minor += delta

    if base_minor is None or any(e.startswith("unknown_") for e in errors):
        return None, errors
    return base_minor + addon_minor + combo_minor, errors


def _diner_allowed_dietary(prefs: DiningPreferences, assigned_diner: str | None) -> set[str]:
    if not prefs.diners:
        return set()
    if assigned_diner:
        d = next((x for x in prefs.diners if x.diner_label.lower() == assigned_diner.lower()), None)
        if d is not None:
            allowed = set(d.dietary_types)
            if "non_veg" in allowed:
                return set()
            if "veg" in allowed:
                allowed.add("vegan")
            return allowed
    # If all diners share restrictions, return union; if any diner is unrestricted, item-level allows all unless assigned
    if all(bool(d.dietary_types) for d in prefs.diners):
        allowed = {dt for d in prefs.diners for dt in d.dietary_types}
        if "veg" in allowed:
            allowed.add("vegan")
        return allowed
    return set()


def _item_context_lookup(menu: RestaurantMenu) -> dict[str, tuple[MenuItem, str, str | None]]:
    out: dict[str, tuple[MenuItem, str, str | None]] = {}
    for cat in menu.categories:
        for it in cat.items:
            if not it.is_archived:
                out[it.item_id] = (it, cat.original_name, None)
        for sub in cat.subcategories:
            for it in sub.items:
                if not it.is_archived:
                    out[it.item_id] = (it, cat.original_name, sub.original_name)
    return out


def validate_and_ground_recommendations(
    draft: LLMRecommendationDraft,
    *,
    menu: RestaurantMenu,
    prefs: DiningPreferences,
    turn_exclusions: list[str],
) -> tuple[list[RecommendationCard], list[str], list[str], list[str]]:
    """Validate LLM proposals against authoritative menu & constraints.

    Returns (cards, safety_warnings, raw_violations, final_violations).
    """
    lookup = _item_context_lookup(menu)
    raw_violations: list[str] = []
    if _UNSAFE_ALLERGEN_CLAIM_RE.search(draft.waiter_note):
        raw_violations.append("unsafe_allergen_claim_in_raw_note")

    effective_budget = prefs.budget_minor
    if effective_budget is not None and prefs.budget_scope == "per_person":
        effective_budget = effective_budget * prefs.group_size

    cards: list[RecommendationCard] = []
    seen_keys: set[str] = set()
    warnings: list[str] = []
    unknown_avail_seen = False
    unknown_allergen_seen = False

    spent: dict[str, int] = {}
    for prop in draft.selections:
        ctx = lookup.get(prop.item_id)
        if ctx is None:
            raw_violations.append(f"invented_dish:{prop.item_id}")
            continue
        item, cat_name, sub_name = ctx

        if prop.quantity < 1 or prop.quantity > 20:
            raw_violations.append(f"invalid_quantity:{prop.item_id}")
            continue
        if item.availability == AvailabilityStatus.UNAVAILABLE:
            raw_violations.append(f"unavailable_dish:{prop.item_id}")
            continue
        if item.availability == AvailabilityStatus.UNKNOWN:
            if prefs.require_confirmed_available:
                raw_violations.append(f"unknown_availability:{prop.item_id}")
                continue
            unknown_avail_seen = True

        allowed_diet = _diner_allowed_dietary(prefs, prop.assigned_diner)
        if allowed_diet and item.dietary_type.value not in allowed_diet:
            raw_violations.append(f"dietary_violation:{prop.item_id}:{item.dietary_type.value}")
            continue

        item_text = normalize_text(
            f"{item.original_name} {item.normalised_name} {cat_name} {sub_name or ''} {item.description or ''} {' '.join(item.ingredients)}"
        )
        if any(normalize_text(ex) in item_text for ex in turn_exclusions if ex.strip()):
            raw_violations.append(f"exclusion_violation:{prop.item_id}")
            continue

        if prefs.allergens_to_avoid:
            if item.allergen_info.status == AllergenStatus.UNKNOWN:
                raw_violations.append(f"unknown_allergen_risk:{prop.item_id}")
                unknown_allergen_seen = True
                continue
            declared = {a.lower() for a in item.allergen_info.declared_allergens}
            if any(a.lower() in declared for a in prefs.allergens_to_avoid):
                raw_violations.append(f"allergen_violation:{prop.item_id}")
                continue

        combo_dict = {cs.group_id: cs.option_ids for cs in prop.combo_selections}
        unit_minor, calc_errs = calculate_selection_unit_minor(
            item, currency=menu.currency, variant_id=prop.variant_id, addon_ids=prop.addon_ids, combo_selections=combo_dict
        )
        if calc_errs:
            raw_violations.extend(f"{e}:{prop.item_id}" for e in calc_errs)
            if any(not e.startswith("unknown_") for e in calc_errs) or effective_budget is not None:
                continue

        # Component-level dietary validation
        addon_map = {o.addon_id: o for g in item.addon_groups for o in g.options}
        grp_map = {g.group_id: g for g in item.combo_components}
        comp_bad = False
        if allowed_diet:
            for aid in prop.addon_ids:
                opt = addon_map.get(aid)
                if opt and opt.dietary_type.value not in allowed_diet:
                    raw_violations.append(f"addon_dietary_violation:{aid}")
                    comp_bad = True
            for gid, oids in combo_dict.items():
                grp = grp_map.get(gid)
                if grp:
                    omap = {o.option_id: o for o in grp.options}
                    for oid in oids:
                        co = omap.get(oid)
                        if co and co.dietary_type.value not in allowed_diet:
                            raw_violations.append(f"combo_dietary_violation:{oid}")
                            comp_bad = True
        if comp_bad:
            continue

        sel_key = f"{item.item_id}:{prop.variant_id}:{sorted(prop.addon_ids)}:{sorted((k, sorted(v)) for k, v in combo_dict.items())}"
        if sel_key in seen_keys:
            raw_violations.append(f"duplicate_selection:{prop.item_id}")
            continue
        seen_keys.add(sel_key)

        var_obj = next((v for v in item.price_variants if v.variant_id == prop.variant_id), None)
        addon_labels = [addon_map[a].original_name for a in prop.addon_ids if a in addon_map]
        combo_labels: list[str] = []
        for gid, oids in combo_dict.items():
            if gid in grp_map:
                omap = {o.option_id: o for o in grp_map[gid].options}
                combo_labels.extend(omap[o].original_name for o in oids if o in omap)

        if item.allergen_info.status == AllergenStatus.UNKNOWN:
            unknown_allergen_seen = True

        safe_expl = (
            ""
            if _UNSAFE_ALLERGEN_CLAIM_RE.search(prop.explanation)
            else prop.explanation.strip()[:240]
        )
        if prefs.budget_scope == "per_person" and prefs.budget_minor is not None and unit_minor is not None:
            diner_key = (prop.assigned_diner or "").strip().casefold()
            cost = unit_minor * prop.quantity
            if diner_key and diner_key != "shared":
                cost += spent.get(diner_key, 0)
                if cost > prefs.budget_minor:
                    raw_violations.append(f"per_person_budget_exceeded:{prop.item_id}")
                    continue
                spent[diner_key] = cost
            elif not diner_key and unit_minor > prefs.budget_minor:
                raw_violations.append(f"per_person_budget_exceeded:{prop.item_id}")
                continue
        cards.append(
            RecommendationCard(
                item_id=item.item_id,
                name=item.original_name,
                category=cat_name,
                subcategory=sub_name,
                variant_id=prop.variant_id,
                variant_label=var_obj.label if var_obj else None,
                addon_ids=list(prop.addon_ids),
                addon_labels=addon_labels,
                combo_selections=[ComboSelectionKV(group_id=k, option_ids=v) for k, v in combo_dict.items()],
                combo_labels=combo_labels,
                quantity=prop.quantity,
                unit_price_minor=unit_minor,
                price_display=format_minor_units(unit_minor, menu.currency),
                dietary_type=item.dietary_type.value,
                availability=item.availability.value,
                allergen_status=item.allergen_info.status.value,
                declared_allergens=list(item.allergen_info.declared_allergens),
                assigned_diner=prop.assigned_diner,
                explanation=safe_expl,
            )
        )

    if effective_budget is not None and cards:
        total_cost = sum((c.unit_price_minor or 0) * c.quantity for c in cards)
        if total_cost > effective_budget:
            raw_violations.append("budget_exceeded")
            kept: list[RecommendationCard] = []
            running = 0
            for c in cards:
                if c.unit_price_minor is None:
                    continue
                cost = c.unit_price_minor * c.quantity
                if running + cost <= effective_budget:
                    kept.append(c)
                    running += cost
            cards = kept

    if unknown_avail_seen:
        warnings.append("Availability for one or more dishes is unknown — please confirm with restaurant staff.")
    if unknown_allergen_seen:
        warnings.append("Allergen information is unknown for one or more dishes — please verify with staff.")

    # Independent final audit
    final_violations: list[str] = []
    running_final = 0
    for c in cards:
        if c.item_id not in lookup:
            final_violations.append(f"invented_dish:{c.item_id}")
            continue
        item = lookup[c.item_id][0]
        item_text = normalize_text(f"{item.original_name} {item.normalised_name} {c.category} {c.subcategory or ''}")
        if any(normalize_text(ex) in item_text for ex in turn_exclusions if ex.strip()):
            final_violations.append(f"exclusion_violation:{c.item_id}")
        if c.unit_price_minor is not None:
            running_final += c.unit_price_minor * c.quantity
        elif effective_budget is not None:
            final_violations.append(f"unknown_price_in_budget:{c.item_id}")
    if effective_budget is not None and running_final > effective_budget:
        final_violations.append("budget_exceeded")

    return cards, warnings, raw_violations, final_violations
