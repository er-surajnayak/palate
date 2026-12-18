"""Structured AI Menu Studio operation planner, deterministic compiler, and diff engine."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import re
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field, TypeAdapter, field_validator
from sqlalchemy.orm import Session

from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    AllergenInfo,
    AllergenStatus,
    AvailabilityStatus,
    ComboComponentGroup,
    ComboOption,
    DietaryType,
    IdOrigin,
    MenuCategory,
    MenuItem,
    PriceVariant,
    RestaurantMenu,
    SourceReference,
)
from backend.app.schemas.updates import (
    ArchiveItemOp,
    ChangeAvailabilityOp,
    CreateItemOp,
    EditVariantsOp,
    ManualUpdateOp,
    MoveCategoryOp,
    RenameItemOp,
    RestoreItemOp,
    UpdateItemDetailsOp,
    UpdatePriceOp,
)
from backend.app.services.ingestion.manual_updates import apply_manual_operations
from backend.app.services.intelligence.provider import IntelligenceProvider
from backend.app.services.persistence import ConcurrencyConflictError, MenuLifecycleService

_OPS_ADAPTER = TypeAdapter(list[ManualUpdateOp])


class StudioVariantSpec(BaseModel):
    label: str = Field(..., min_length=1, max_length=60)
    price: Decimal = Field(..., ge=Decimal("0"))


class StudioIntentOp(BaseModel):
    action: Literal[
        "create_item",
        "update_price",
        "bulk_price_adjust",
        "change_availability",
        "rename_item",
        "move_category",
        "edit_variants",
        "update_details",
        "archive_item",
        "restore_item",
    ]
    target_item_id: str | None = None
    target_item_name: str | None = None
    target_category: str | None = None
    name_filter: str | None = None
    category_name: str | None = None
    subcategory_name: str | None = None
    item_name: str | None = None
    description: str | None = None
    price: Decimal | None = Field(default=None, ge=Decimal("0"))
    dietary_type: DietaryType | None = None
    availability: AvailabilityStatus | None = None
    new_name: str | None = None
    variants: list[StudioVariantSpec] = Field(default_factory=list)
    combo_items: list[str] = Field(default_factory=list)
    ingredients: list[str] | None = None
    allergens: list[str] | None = None
    percent_delta: Decimal | None = None
    amount_delta: Decimal | None = None

    @field_validator("variants", "combo_items", mode="before")
    @classmethod
    def _none_to_empty_list(cls, v: Any) -> Any:
        return [] if v is None else v

    @field_validator("price", "percent_delta", "amount_delta", mode="before")
    @classmethod
    def _clean_numeric_str(cls, v: Any) -> Any:
        if isinstance(v, str):
            cleaned = re.sub(r"[^\d.\-]", "", v)
            return cleaned or None
        return v


class StudioOperationPlan(BaseModel):
    assistant_message: str = "Here is the proposed menu update."
    clarification_needed: bool = False
    clarification_question: str | None = None
    operations: list[StudioIntentOp] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @field_validator("operations", "warnings", mode="before")
    @classmethod
    def _none_to_empty_list(cls, v: Any) -> Any:
        return [] if v is None else v


class StudioDiffItem(BaseModel):
    item_id: str
    item_name: str
    action: str
    category: str | None = None
    before: dict[str, Any] = Field(default_factory=dict)
    after: dict[str, Any] = Field(default_factory=dict)


class StudioProposal(BaseModel):
    proposal_id: str = Field(default_factory=lambda: f"prop_{uuid.uuid4().hex[:12]}")
    summary: str
    base_revision_number: int
    base_content_hash: str
    status: Literal["pending", "applied", "rejected"] = "pending"
    warnings: list[str] = Field(default_factory=list)
    diffs: list[StudioDiffItem] = Field(default_factory=list)
    compiled_ops: list[dict[str, Any]] = Field(default_factory=list)


STUDIO_SYSTEM_PROMPT = """You are Palate AI Menu Studio, an expert restaurant menu operations planner.
Convert the restaurant owner's instruction into structured menu operations against the provided menu snapshot.

CRITICAL SAFETY RULES:
1. Never invent verified allergens, ingredients, or prices that were not stated by the owner.
   If the owner doesn't specify allergens, omit `allergens`.
2. For edits/renames/moves/price updates on existing dishes, match items from the provided menu context.
3. For bulk rules (e.g. "Increase all pizza prices by 10%", "Reduce beverage prices by ₹20", "Mark all chicken dishes unavailable today"), use `bulk_price_adjust` or `change_availability` with `target_category` and/or `name_filter`.
4. For creating a combo (e.g. "Create a breakfast combo with Idli, Vada and Coffee"), use `create_item` with `combo_items`.
5. If the instruction is too ambiguous to act safely (e.g. "change the price" without saying which dish or amount), set `clarification_needed=true` and ask a concise `clarification_question`.
6. Never emit raw SQL or claim an action is already saved—proposals are always previewed for owner approval first."""


def _slug_id(prefix: str, text: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_") or "item"
    return f"{prefix}_{clean[:40]}_{uuid.uuid4().hex[:6]}"


def _quantize_price(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _format_menu_context(menu: RestaurantMenu | None) -> str:
    if menu is None:
        return "Current menu: EMPTY (no menu or categories created yet)."
    lines = [f"Menu: {menu.restaurant_name} | Currency: {menu.currency} | Revision: {menu.revision}"]
    for cat in menu.categories:
        items = list(cat.items) + [it for sub in cat.subcategories for it in sub.items]
        lines.append(f"Category: {cat.original_name} ({len(items)} items)")
        for it in items[:40]:
            price_str = (
                f"{it.base_price}"
                if it.base_price is not None
                else ", ".join(f"{v.label}:{v.price}" for v in it.price_variants) or "unknown"
            )
            lines.append(
                f"  - id={it.item_id} | name={it.original_name} | price={price_str} | "
                f"diet={it.dietary_type.value} | avail={it.availability.value} | archived={it.is_archived}"
            )
    return "\n".join(lines[:180])


def plan_studio_instruction(
    *,
    instruction: str,
    menu: RestaurantMenu | None,
    provider: IntelligenceProvider,
    history: list[dict[str, Any]] | None = None,
) -> StudioOperationPlan:
    context_text = _format_menu_context(menu)
    recent = "\n".join(
        f"{m.get('role', 'user')}: {m.get('text', '')}"
        for m in (history or [])[-6:]
    )
    prompt = (
        f"{context_text}\n\n"
        + (f"Recent studio turns:\n{recent}\n\n" if recent else "")
        + f"Owner instruction: {instruction}"
    )
    res = provider.generate_structured(
        system_instruction=STUDIO_SYSTEM_PROMPT,
        prompt=prompt,
        schema=StudioOperationPlan,
        cache_namespace="studio",
        max_output_tokens=2048,
    )
    return res.parsed


def _find_matching_items(
    menu: RestaurantMenu,
    *,
    target_item_id: str | None = None,
    target_item_name: str | None = None,
    target_category: str | None = None,
    name_filter: str | None = None,
    include_archived: bool = False,
) -> list[tuple[MenuItem, str]]:
    matches: list[tuple[MenuItem, str]] = []
    for cat in menu.categories:
        cat_match = True
        if target_category:
            tc = target_category.strip().lower()
            cat_match = tc in cat.original_name.lower() or tc in cat.normalised_name.lower()
        cat_items = list(cat.items) + [it for sub in cat.subcategories for it in sub.items]
        for it in cat_items:
            if not include_archived and it.is_archived:
                continue
            if target_item_id and it.item_id == target_item_id:
                return [(it, cat.original_name)]
            if target_item_name:
                tn = target_item_name.strip().lower()
                if it.original_name.strip().lower() == tn or tn in it.original_name.lower():
                    matches.append((it, cat.original_name))
                continue
            if cat_match:
                if name_filter:
                    nf = name_filter.strip().lower()
                    hay = f"{it.original_name} {it.description or ''} {' '.join(it.ingredients)}".lower()
                    if nf in hay:
                        matches.append((it, cat.original_name))
                elif target_category:
                    matches.append((it, cat.original_name))
    return matches


def compile_and_preview_studio_plan(
    *,
    plan: StudioOperationPlan,
    current_menu: RestaurantMenu | None,
    restaurant_id: str,
    restaurant_name: str,
    currency: str = "INR",
) -> tuple[StudioProposal | None, str | None]:
    """Deterministically compile LLM intents into typed ManualUpdateOps & before/after diffs.

    Returns (proposal, clarification_or_error_message).
    """
    if plan.clarification_needed:
        return None, plan.clarification_question or plan.assistant_message

    working_menu = current_menu or RestaurantMenu(
        restaurant_id=restaurant_id,
        restaurant_name=restaurant_name,
        currency=currency,
        revision=1,
        categories=[],
    )
    base_rev = working_menu.revision
    base_hash = working_menu.compute_content_hash()
    compiled_ops: list[ManualUpdateOp] = []
    diffs: list[StudioDiffItem] = []
    warnings = list(plan.warnings)
    src = SourceReference(image_filename="ai_menu_studio", page_number=1)

    for intent in plan.operations:
        if intent.action == "create_item":
            item_name = (intent.item_name or intent.target_item_name or "").strip()
            cat_name = (intent.category_name or intent.target_category or "Specials").strip()
            if not item_name:
                continue
            item_id = _slug_id("item", item_name)
            variants = [
                PriceVariant(
                    variant_id=_slug_id("var", v.label),
                    label=v.label,
                    price=_quantize_price(v.price),
                )
                for v in intent.variants
            ]
            base_price = _quantize_price(intent.price) if intent.price is not None else None
            if base_price is None and not variants:
                warnings.append(f"Price for '{item_name}' was not specified and left unknown.")

            combo_groups: list[ComboComponentGroup] = []
            if intent.combo_items:
                combo_groups.append(
                    ComboComponentGroup(
                        group_id=_slug_id("cgrp", "included"),
                        name="Included Items",
                        min_selections=len(intent.combo_items),
                        max_selections=len(intent.combo_items),
                        options=[
                            ComboOption(
                                option_id=_slug_id("copt", cname),
                                original_name=cname.strip(),
                                normalised_name=cname.strip().lower(),
                            )
                            for cname in intent.combo_items
                            if cname.strip()
                        ],
                    )
                )

            allergen_info = (
                AllergenInfo(status=AllergenStatus.STATED, declared_allergens=intent.allergens)
                if intent.allergens
                else AllergenInfo(status=AllergenStatus.UNKNOWN)
            )
            new_item = MenuItem(
                item_id=item_id,
                id_origin=IdOrigin.PERSISTENT,
                original_name=item_name,
                normalised_name=item_name.lower(),
                description=intent.description,
                base_price=base_price,
                price_variants=variants,
                dietary_type=intent.dietary_type or DietaryType.UNKNOWN,
                is_combo=bool(combo_groups),
                combo_components=combo_groups,
                ingredients=list(intent.ingredients or []),
                allergen_info=allergen_info,
                availability=intent.availability or AvailabilityStatus.AVAILABLE,
                source=src,
            )
            compiled_ops.append(
                CreateItemOp(
                    category_name=cat_name,
                    subcategory_name=intent.subcategory_name,
                    item=new_item,
                )
            )
            diffs.append(
                StudioDiffItem(
                    item_id=item_id,
                    item_name=item_name,
                    action="create",
                    category=cat_name,
                    before={},
                    after={
                        "price": str(base_price) if base_price is not None else [f"{v.label}: {v.price}" for v in variants],
                        "dietary_type": new_item.dietary_type.value,
                        "availability": new_item.availability.value,
                    },
                )
            )
            continue

        if intent.action == "bulk_price_adjust":
            targets = _find_matching_items(
                working_menu,
                target_category=intent.target_category or intent.category_name,
                name_filter=intent.name_filter or intent.target_item_name,
            )
            if not targets:
                return None, "No active menu items matched that bulk price adjustment filter."
            for it, cat_name in targets:
                if it.base_price is not None:
                    new_p = (
                        it.base_price * (Decimal("1") + intent.percent_delta / Decimal("100"))
                        if intent.percent_delta is not None
                        else it.base_price + (intent.amount_delta or Decimal("0"))
                    )
                    new_p = max(Decimal("0.00"), _quantize_price(new_p))
                    compiled_ops.append(
                        UpdatePriceOp(item_id=it.item_id, new_price=new_p, note="AI Studio bulk price adjust")
                    )
                    diffs.append(
                        StudioDiffItem(
                            item_id=it.item_id,
                            item_name=it.original_name,
                            action="update_price",
                            category=cat_name,
                            before={"base_price": str(it.base_price)},
                            after={"base_price": str(new_p)},
                        )
                    )
                for v in it.price_variants:
                    new_vp = (
                        v.price * (Decimal("1") + intent.percent_delta / Decimal("100"))
                        if intent.percent_delta is not None
                        else v.price + (intent.amount_delta or Decimal("0"))
                    )
                    new_vp = max(Decimal("0.00"), _quantize_price(new_vp))
                    compiled_ops.append(
                        UpdatePriceOp(
                            item_id=it.item_id,
                            variant_id=v.variant_id,
                            new_price=new_vp,
                            note="AI Studio bulk variant price adjust",
                        )
                    )
                    diffs.append(
                        StudioDiffItem(
                            item_id=it.item_id,
                            item_name=f"{it.original_name} ({v.label})",
                            action="update_price",
                            category=cat_name,
                            before={"price": str(v.price)},
                            after={"price": str(new_vp)},
                        )
                    )
            continue

        # Single or filtered item actions
        targets = _find_matching_items(
            working_menu,
            target_item_id=intent.target_item_id,
            target_item_name=intent.target_item_name,
            target_category=intent.target_category,
            name_filter=intent.name_filter,
            include_archived=(intent.action == "restore_item"),
        )
        if not targets:
            label = intent.target_item_name or intent.name_filter or intent.target_category or "the target dish"
            return None, f"I couldn't find '{label}' in the current menu. Please specify the exact dish name."

        # Single-item operations require unambiguous match
        if intent.action in {"update_price", "rename_item", "move_category", "edit_variants", "update_details"} and len(targets) > 1:
            exact = [t for t in targets if intent.target_item_name and t[0].original_name.lower() == intent.target_item_name.strip().lower()]
            if len(exact) == 1:
                targets = exact
            else:
                names = ", ".join(t[0].original_name for t in targets[:5])
                return None, f"Multiple dishes matched ({names}). Which specific dish should I update?"

        for it, cat_name in targets:
            if intent.action == "update_price" and intent.price is not None:
                new_p = _quantize_price(intent.price)
                compiled_ops.append(UpdatePriceOp(item_id=it.item_id, new_price=new_p))
                diffs.append(
                    StudioDiffItem(
                        item_id=it.item_id,
                        item_name=it.original_name,
                        action="update_price",
                        category=cat_name,
                        before={"base_price": str(it.base_price) if it.base_price is not None else "unset"},
                        after={"base_price": str(new_p)},
                    )
                )
            elif intent.action == "change_availability":
                avail = intent.availability or AvailabilityStatus.UNAVAILABLE
                compiled_ops.append(ChangeAvailabilityOp(item_id=it.item_id, availability=avail))
                diffs.append(
                    StudioDiffItem(
                        item_id=it.item_id,
                        item_name=it.original_name,
                        action="availability",
                        category=cat_name,
                        before={"availability": it.availability.value},
                        after={"availability": avail.value},
                    )
                )
            elif intent.action == "rename_item" and intent.new_name:
                compiled_ops.append(
                    RenameItemOp(
                        item_id=it.item_id,
                        new_original_name=intent.new_name.strip(),
                        new_normalised_name=intent.new_name.strip().lower(),
                    )
                )
                diffs.append(
                    StudioDiffItem(
                        item_id=it.item_id,
                        item_name=it.original_name,
                        action="rename",
                        category=cat_name,
                        before={"name": it.original_name},
                        after={"name": intent.new_name.strip()},
                    )
                )
            elif intent.action == "move_category" and (intent.category_name or intent.target_category):
                dest = (intent.category_name or intent.target_category or "").strip()
                compiled_ops.append(
                    MoveCategoryOp(
                        item_id=it.item_id,
                        target_category_name=dest,
                        target_subcategory_name=intent.subcategory_name,
                    )
                )
                diffs.append(
                    StudioDiffItem(
                        item_id=it.item_id,
                        item_name=it.original_name,
                        action="move_category",
                        category=dest,
                        before={"category": cat_name},
                        after={"category": dest},
                    )
                )
            elif intent.action == "edit_variants" and intent.variants:
                new_vars = [
                    PriceVariant(
                        variant_id=_slug_id("var", v.label),
                        label=v.label,
                        price=_quantize_price(v.price),
                    )
                    for v in intent.variants
                ]
                compiled_ops.append(EditVariantsOp(item_id=it.item_id, price_variants=new_vars))
                diffs.append(
                    StudioDiffItem(
                        item_id=it.item_id,
                        item_name=it.original_name,
                        action="edit_variants",
                        category=cat_name,
                        before={"variants": [f"{v.label}: {v.price}" for v in it.price_variants]},
                        after={"variants": [f"{v.label}: {v.price}" for v in new_vars]},
                    )
                )
            elif intent.action == "update_details":
                allergen_obj = (
                    AllergenInfo(status=AllergenStatus.STATED, declared_allergens=intent.allergens)
                    if intent.allergens is not None
                    else None
                )
                compiled_ops.append(
                    UpdateItemDetailsOp(
                        item_id=it.item_id,
                        description=intent.description,
                        dietary_type=intent.dietary_type,
                        ingredients=intent.ingredients,
                        allergen_info=allergen_obj,
                    )
                )
                diffs.append(
                    StudioDiffItem(
                        item_id=it.item_id,
                        item_name=it.original_name,
                        action="update_details",
                        category=cat_name,
                        before={"description": it.description, "dietary_type": it.dietary_type.value},
                        after={
                            "description": intent.description or it.description,
                            "dietary_type": (intent.dietary_type or it.dietary_type).value,
                        },
                    )
                )
            elif intent.action in {"archive_item", "restore_item"}:
                arch = intent.action == "archive_item"
                compiled_ops.append(
                    ArchiveItemOp(item_id=it.item_id) if arch else RestoreItemOp(item_id=it.item_id)
                )
                diffs.append(
                    StudioDiffItem(
                        item_id=it.item_id,
                        item_name=it.original_name,
                        action="archive" if arch else "restore",
                        category=cat_name,
                        before={"archived": it.is_archived},
                        after={"archived": arch},
                    )
                )

    if not compiled_ops:
        return None, plan.clarification_question or plan.assistant_message

    # Dry-run simulation to guarantee deterministic validity before showing preview
    apply_manual_operations(working_menu, compiled_ops)

    proposal = StudioProposal(
        summary=plan.assistant_message,
        base_revision_number=base_rev,
        base_content_hash=base_hash,
        warnings=warnings,
        diffs=diffs,
        compiled_ops=json.loads(_OPS_ADAPTER.dump_json(compiled_ops)),
    )
    return proposal, None


def apply_studio_proposal(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    restaurant_name: str,
    currency: str,
    menu_id: uuid.UUID | None,
    proposal: StudioProposal,
    actor: str,
) -> tuple[uuid.UUID, int]:
    """Atomically apply an approved StudioProposal to the draft menu revision."""
    if proposal.status != "pending":
        raise ValueError(f"Proposal is already '{proposal.status}'.")

    ops = _OPS_ADAPTER.validate_python(proposal.compiled_ops)
    svc = MenuLifecycleService(session)

    if menu_id is None:
        menu = svc.create_menu(restaurant_id=restaurant_id, name="Main Menu", actor=actor)
        base_snap = RestaurantMenu(
            restaurant_id=str(restaurant_id),
            restaurant_name=restaurant_name,
            currency=currency,
            revision=1,
            categories=[],
        )
        updated = apply_manual_operations(base_snap, ops)
        rev = svc.persist_draft_revision(
            restaurant_id=restaurant_id,
            menu_id=menu.id,
            menu_snapshot=updated,
            change_reason=f"AI Menu Studio: {proposal.summary[:120]}",
            actor=actor,
        )
        return menu.id, rev.revision_number

    menu = svc.menus.get(restaurant_id=restaurant_id, menu_id=menu_id)
    if menu is None:
        raise LookupError("Target menu not found.")

    if menu.current_draft_revision_id is None:
        base_snap = RestaurantMenu(
            restaurant_id=str(restaurant_id),
            restaurant_name=restaurant_name,
            currency=currency,
            revision=1,
            categories=[],
        )
        updated = apply_manual_operations(base_snap, ops)
        rev = svc.persist_draft_revision(
            restaurant_id=restaurant_id,
            menu_id=menu.id,
            menu_snapshot=updated,
            change_reason=f"AI Menu Studio: {proposal.summary[:120]}",
            actor=actor,
        )
        return menu.id, rev.revision_number

    draft_rev = svc.revisions.get_by_id(
        restaurant_id=restaurant_id,
        menu_id=menu.id,
        revision_id=menu.current_draft_revision_id,
    )
    if draft_rev is None:
        raise LookupError("Draft revision not found.")
    if draft_rev.revision_number != proposal.base_revision_number:
        raise ConcurrencyConflictError(
            f"Menu changed since preview (expected rev {proposal.base_revision_number}, found {draft_rev.revision_number}). Re-run your instruction."
        )

    new_rev = svc.apply_manual_updates(
        restaurant_id=restaurant_id,
        menu_id=menu.id,
        operations=ops,
        expected_revision_number=draft_rev.revision_number,
        actor=actor,
        change_reason=f"AI Menu Studio: {proposal.summary[:120]}",
    )
    return menu.id, new_rev.revision_number
