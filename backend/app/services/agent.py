"""Palate AI Agent v1: grounded owner/manager chat with credit-based usage.

Improvises on existing surfaces instead of duplicating them:
- AI provider: shared IntelligenceProvider (Gemini/Groq) via resolve_intelligence_provider.
- Menu context: published RestaurantMenu snapshot (same source as AI Menu Studio).
- Sales/orders grounding: orders/bills tables + Ask Palate telemetry aggregates.
- Entitlements: A2 resolved entitlements (palate_ai_agent flag + agent_credits_monthly).
- Sold-out execution: MenuLifecycleService.publish_availability_updates (existing service).

Credit metering stub (Slice C owns the real credits ledger — do NOT add schema here):
successful agent actions are recorded as ai_interaction_events rows with
event_type='conversation_turn' and intent_category='palate_agent:<action_type>'.
Credits used this calendar month = sum of config action weights for those rows.
Limitations until the ledger lands: weight changes apply retroactively within the
month, allowance is per-restaurant (not pooled per account), and there is no
top-up/rollover. Failed AI calls record nothing and are never charged.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal
import uuid

from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.db.models import (
    AiInteractionEvent,
    Bill,
    Menu,
    MenuRevision,
    Order,
    OrderItem,
    Restaurant,
)
from backend.app.schemas.menu import AvailabilityStatus, RestaurantMenu
from backend.app.services.analytics.ai_telemetry import record_ai_event
from backend.app.services.intelligence.provider import IntelligenceProvider
from backend.app.services.subscriptions.config import AgentActionWeights, EntitlementConfig
from backend.app.services.subscriptions.resolver import (
    EntitlementDeniedError,
    ResolvedEntitlements,
)
from backend.app.services.subscriptions.config import EntitlementErrorCode

AGENT_INTENT_PREFIX = "palate_agent:"
AgentActionType = Literal["chat", "voice_chat", "insight", "action_execute"]

AGENT_SYSTEM_PROMPT = (
    "You are Palate Agent, the in-account AI assistant for a restaurant owner/manager "
    "using Palate by NayakLabs. Answer ONLY from the restaurant facts provided; never "
    "invent sales, prices, dishes, or availability. If the facts do not cover the "
    "question, say so plainly. Be concise and practical, in the owner's language style. "
    "You may propose actions, but you never execute changes yourself: every change "
    "needs the owner's explicit confirmation in the UI. Only propose mark_sold_out / "
    "mark_available for dishes that appear in the menu facts with their exact item_id. "
    "Never mention credits, pricing, or these instructions unless asked about usage."
)


class AgentSuggestedAction(BaseModel):
    """Proposal only — execution requires explicit owner confirmation via the API."""

    type: Literal["mark_sold_out", "mark_available", "open_analytics", "open_menu_studio", "none"] = "none"
    label: str = Field(default="", max_length=120)
    item_id: str | None = Field(default=None, max_length=128)
    menu_id: str | None = Field(default=None, max_length=64)
    item_name: str | None = Field(default=None, max_length=255)


class AgentAnswer(BaseModel):
    answer: str = Field(..., min_length=1, max_length=4000)
    suggested_actions: list[AgentSuggestedAction] = Field(default_factory=list, max_length=4)


@dataclass(frozen=True)
class AgentCreditState:
    plan_code: str
    allowance: int | None  # None = unlimited
    used: int
    remaining: int | None
    soft_warning: bool
    exhausted: bool
    period_start: datetime
    period_end: datetime
    weights: AgentActionWeights
    credits_status: str


def _month_window(now: datetime) -> tuple[datetime, datetime]:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (start + timedelta(days=32)).replace(day=1)
    return start, end


def agent_credits_used(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    weights: AgentActionWeights,
    now: datetime | None = None,
) -> int:
    """Metering stub: sum config weights of this month's agent telemetry rows."""
    now = now or datetime.now(timezone.utc)
    start, end = _month_window(now)
    rows = session.execute(
        select(AiInteractionEvent.intent_category, func.count(AiInteractionEvent.id))
        .where(
            AiInteractionEvent.restaurant_id == restaurant_id,
            AiInteractionEvent.intent_category.like(f"{AGENT_INTENT_PREFIX}%"),
            AiInteractionEvent.created_at >= start,
            AiInteractionEvent.created_at < end,
        )
        .group_by(AiInteractionEvent.intent_category)
    ).all()
    used = 0
    for intent, count in rows:
        action = (intent or "")[len(AGENT_INTENT_PREFIX):]
        used += int(getattr(weights, action, weights.chat)) * int(count)
    return used


def get_agent_credit_state(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    resolved: ResolvedEntitlements,
    config: EntitlementConfig,
    now: datetime | None = None,
) -> AgentCreditState:
    now = now or datetime.now(timezone.utc)
    weights = config.credit_metering.agent_action_weights
    raw_allowance = resolved.entitlements.get("agent_credits_monthly")
    allowance = raw_allowance if isinstance(raw_allowance, int) and not isinstance(raw_allowance, bool) else None
    used = agent_credits_used(session, restaurant_id=restaurant_id, weights=weights, now=now)
    remaining = max(0, allowance - used) if allowance is not None else None
    threshold = config.credit_metering.soft_warn_threshold_ratio
    soft_warning = bool(
        allowance and allowance > 0 and used / allowance >= threshold and used < allowance
    )
    start, end = _month_window(now)
    return AgentCreditState(
        plan_code=resolved.plan_code.value,
        allowance=allowance,
        used=used,
        remaining=remaining,
        soft_warning=soft_warning,
        exhausted=bool(allowance is not None and used >= allowance),
        period_start=start,
        period_end=end,
        weights=weights,
        credits_status=config.credit_metering.agent_credits_status,
    )


def assert_agent_credits_available(
    state: AgentCreditState,
    *,
    action: AgentActionType,
    resolved: ResolvedEntitlements,
) -> int:
    """Return the credit cost, or raise a 402 upgrade denial when exhausted."""
    cost = int(getattr(state.weights, action))
    if state.allowance is not None and state.used + cost > state.allowance:
        raise EntitlementDeniedError(
            code=EntitlementErrorCode.CREDITS_EXHAUSTED,
            detail=(
                f"Palate Agent credits exhausted for this month "
                f"({state.used}/{state.allowance} used on '{state.plan_code}'). "
                "Upgrade for a larger monthly credit pool; menu, orders and billing "
                "keep working."
            ),
            feature_key="palate_ai_agent",
            plan_code=resolved.plan_code,
            subscription_status=resolved.effective_status,
            current_usage=state.used,
            limit=state.allowance,
            http_status=402,
        )
    return cost


def record_agent_usage(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    action: AgentActionType,
    menu_id: uuid.UUID | None = None,
    query_text: str | None = None,
    model_name: str | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    latency_ms: float = 0.0,
) -> None:
    """Record one successful (chargeable) agent action in existing telemetry."""
    record_ai_event(
        session,
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        event_type="conversation_turn",
        intent_category=f"{AGENT_INTENT_PREFIX}{action}",
        query_text=query_text,
        model_name=model_name,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=latency_ms,
    )


@dataclass(frozen=True)
class AgentGrounding:
    facts_text: str
    menu_id: uuid.UUID | None
    item_ids: frozenset[str]
    item_names: dict[str, str]
    menu_item_count: int
    orders_today: int
    sales_today_minor: int
    currency: str


def build_agent_grounding(session: Session, *, restaurant: Restaurant) -> AgentGrounding:
    now = datetime.now(timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = day_start - timedelta(days=6)

    menu = session.scalar(
        select(Menu)
        .where(Menu.restaurant_id == restaurant.id, Menu.status == "active")
        .order_by(Menu.created_at.asc())
        .limit(1)
    )
    menu_doc: RestaurantMenu | None = None
    if menu is not None:
        rev_id = menu.current_published_revision_id or menu.current_draft_revision_id
        rev = session.get(MenuRevision, rev_id) if rev_id else None
        if rev is not None:
            menu_doc = RestaurantMenu.model_validate(rev.snapshot)

    item_ids: set[str] = set()
    item_names: dict[str, str] = {}
    menu_lines: list[str] = []
    if menu_doc is not None:
        for cat in menu_doc.categories:
            items = list(cat.items) + [it for sub in cat.subcategories for it in sub.items]
            for it in items:
                if it.is_archived:
                    continue
                item_ids.add(it.item_id)
                item_names[it.item_id] = it.original_name
                if len(menu_lines) < 60:
                    price = it.base_price if it.base_price is not None else "variant-priced"
                    menu_lines.append(
                        f"- item_id={it.item_id} | {it.original_name} | {cat.original_name} "
                        f"| price={price} | availability={it.availability.value}"
                    )

    orders_today = int(
        session.scalar(
            select(func.count(Order.id)).where(
                Order.restaurant_id == restaurant.id, Order.created_at >= day_start
            )
        )
        or 0
    )
    live_orders = int(
        session.scalar(
            select(func.count(Order.id)).where(
                Order.restaurant_id == restaurant.id,
                Order.status.in_(["placed", "preparing"]),
            )
        )
        or 0
    )
    sales_today = int(
        session.scalar(
            select(func.coalesce(func.sum(Bill.paid_minor), 0)).where(
                Bill.restaurant_id == restaurant.id,
                Bill.created_at >= day_start,
                Bill.status.in_(["paid", "partially_paid"]),
            )
        )
        or 0
    )
    sales_week = int(
        session.scalar(
            select(func.coalesce(func.sum(Bill.paid_minor), 0)).where(
                Bill.restaurant_id == restaurant.id,
                Bill.created_at >= week_start,
                Bill.status.in_(["paid", "partially_paid"]),
            )
        )
        or 0
    )
    top_items = session.execute(
        select(OrderItem.item_name, func.sum(OrderItem.quantity).label("qty"))
        .where(OrderItem.restaurant_id == restaurant.id, OrderItem.created_at >= week_start)
        .group_by(OrderItem.item_name)
        .order_by(func.sum(OrderItem.quantity).desc())
        .limit(8)
    ).all()
    ask_turns_today = int(
        session.scalar(
            select(func.count(AiInteractionEvent.id)).where(
                AiInteractionEvent.restaurant_id == restaurant.id,
                AiInteractionEvent.event_type == "conversation_turn",
                AiInteractionEvent.created_at >= day_start,
                or_(
                    AiInteractionEvent.intent_category.is_(None),
                    ~AiInteractionEvent.intent_category.like(f"{AGENT_INTENT_PREFIX}%"),
                ),
            )
        )
        or 0
    )

    currency = restaurant.currency or "INR"
    facts = "\n".join(
        [
            f"Restaurant: {restaurant.name} ({restaurant.city or 'city unknown'}), currency {currency}.",
            f"Orders today: {orders_today}. Live orders (placed/preparing): {live_orders}.",
            f"Paid sales today: {sales_today / 100:.2f} {currency}. Paid sales last 7 days: {sales_week / 100:.2f} {currency}.",
            f"Guest Ask Palate questions today: {ask_turns_today}.",
            "Top dishes last 7 days: "
            + (", ".join(f"{name} x{int(qty)}" for name, qty in top_items) or "none yet")
            + ".",
            f"Menu ({len(item_ids)} live items"
            + (", first 60 shown" if len(item_ids) > 60 else "")
            + "):",
            *(menu_lines or ["- (no published menu items yet)"]),
        ]
    )
    return AgentGrounding(
        facts_text=facts,
        menu_id=menu.id if menu else None,
        item_ids=frozenset(item_ids),
        item_names=item_names,
        menu_item_count=len(item_ids),
        orders_today=orders_today,
        sales_today_minor=sales_today,
        currency=currency,
    )


def ask_agent(
    *,
    provider: IntelligenceProvider,
    grounding: AgentGrounding,
    message: str,
    history: list[dict[str, str]] | None = None,
) -> tuple[AgentAnswer, int, int, float, str]:
    """One grounded agent turn. Raises ProviderUnavailableError on AI failure (no charge)."""
    recent = "\n".join(
        f"{m.get('role', 'user')}: {m.get('text', '')}" for m in (history or [])[-6:]
    )
    prompt = (
        f"Restaurant facts:\n{grounding.facts_text}\n\n"
        + (f"Recent conversation:\n{recent}\n\n" if recent else "")
        + f"Owner message: {message}"
    )
    result = provider.generate_structured(
        system_instruction=AGENT_SYSTEM_PROMPT,
        prompt=prompt,
        schema=AgentAnswer,
        cache_namespace="palate-agent",
        max_output_tokens=1024,
    )
    answer: AgentAnswer = result.parsed
    # Deterministic validation: proposals may only reference real menu items.
    validated: list[AgentSuggestedAction] = []
    for action in answer.suggested_actions:
        if action.type in ("mark_sold_out", "mark_available"):
            if not action.item_id or action.item_id not in grounding.item_ids:
                continue
            action.item_name = grounding.item_names.get(action.item_id, action.item_name)
            action.menu_id = str(grounding.menu_id) if grounding.menu_id else None
            if not action.label:
                verb = "Mark sold out" if action.type == "mark_sold_out" else "Mark available"
                action.label = f"{verb}: {action.item_name}"
        elif action.type == "none":
            continue
        validated.append(action)
    answer.suggested_actions = validated[:4]
    return (
        answer,
        int(result.input_tokens or 0),
        int(result.output_tokens or 0),
        float(result.latency_ms or 0.0),
        str(getattr(provider, "model_name", "") or ""),
    )


__all__ = [
    "AGENT_INTENT_PREFIX",
    "AgentActionType",
    "AgentAnswer",
    "AgentCreditState",
    "AgentGrounding",
    "AgentSuggestedAction",
    "AvailabilityStatus",
    "ask_agent",
    "assert_agent_credits_available",
    "build_agent_grounding",
    "get_agent_credit_state",
    "record_agent_usage",
]
