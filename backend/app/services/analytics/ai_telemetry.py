"""Privacy-conscious Ask Palate AI interaction telemetry and analytics aggregation."""

from __future__ import annotations

from collections import Counter
import re
from typing import Any
import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.app.db.models import AiInteractionEvent, Menu, MenuItemIndex
from backend.app.services.analytics.timezone_utils import DateWindow

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_FORMATTED_NUM_RE = re.compile(r"(?:\+?\d[\d\s\-().]{6,}\d)")
_LONG_DIGITS_RE = re.compile(r"\b\d{6,}\b")
_WS_RE = re.compile(r"\s+")

# Conservative integer USD micro-dollars per 1M tokens (1 USD = 1_000_000 micros).
# Only applied to actual provider token counts for known models. Never fabricated.
_MODEL_RATES_MICROS_PER_M: dict[str, tuple[int, int]] = {
    "gemini-2.5-flash": (300_000, 2_500_000),
    "gemini-2.0-flash": (100_000, 400_000),
    "gemini-2.5-flash-lite": (100_000, 400_000),
    "openai/gpt-oss-20b": (100_000, 500_000),
    "llama-3.3-70b-versatile": (590_000, 790_000),
}
_EMBEDDING_CALL_MICROS = 20  # conservative per-call estimate when embedding API invoked


def scrub_query_for_telemetry(query: str | None) -> str | None:
    if not query or not query.strip():
        return None
    s = query.strip().lower()
    s = _EMAIL_RE.sub("[email]", s)
    s = _FORMATTED_NUM_RE.sub("[redacted]", s)
    s = _LONG_DIGITS_RE.sub("[redacted]", s)
    s = _WS_RE.sub(" ", s)
    return s[:240]


def estimate_ai_cost_micros(
    model_name: str | None,
    prompt_tokens: int,
    completion_tokens: int,
    embedding_calls: int = 0,
) -> tuple[int, bool]:
    """Return (estimated_cost_micros_usd, is_known_rate) using exact integer arithmetic."""
    pt = max(0, int(prompt_tokens or 0))
    ct = max(0, int(completion_tokens or 0))
    ec = max(0, int(embedding_calls or 0))
    if pt == 0 and ct == 0 and ec == 0:
        return 0, True
    rate = _MODEL_RATES_MICROS_PER_M.get((model_name or "").strip().lower())
    if rate is None:
        return ec * _EMBEDDING_CALL_MICROS, False
    in_rate, out_rate = rate
    cost = (pt * in_rate + ct * out_rate + 500_000) // 1_000_000
    cost += ec * _EMBEDDING_CALL_MICROS
    return cost, True


def record_ai_event(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    event_type: str,
    menu_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    intent_category: str | None = None,
    query_text: str | None = None,
    recommended_item_ids: list[str] | None = None,
    accepted_item_id: str | None = None,
    dietary_preferences: list[str] | None = None,
    taste_preferences: list[str] | None = None,
    unfulfilled_reason: str | None = None,
    model_name: str | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    embedding_calls: int = 0,
    latency_ms: float = 0.0,
) -> AiInteractionEvent:
    cost_micros, _ = estimate_ai_cost_micros(
        model_name, prompt_tokens, completion_tokens, embedding_calls
    )
    ev = AiInteractionEvent(
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        session_id=session_id,
        order_id=order_id,
        event_type=event_type,
        intent_category=(intent_category or None)[:64] if intent_category else None,
        scrubbed_query=scrub_query_for_telemetry(query_text),
        recommended_item_ids=list(recommended_item_ids or [])[:20],
        accepted_item_id=accepted_item_id[:128] if accepted_item_id else None,
        dietary_preferences=[str(d)[:64] for d in (dietary_preferences or [])][:12],
        taste_preferences=[str(t)[:64] for t in (taste_preferences or [])][:12],
        unfulfilled_reason=unfulfilled_reason[:128] if unfulfilled_reason else None,
        model_name=model_name[:128] if model_name else None,
        prompt_tokens=max(0, int(prompt_tokens or 0)),
        completion_tokens=max(0, int(completion_tokens or 0)),
        embedding_calls=max(0, int(embedding_calls or 0)),
        estimated_cost_micros=cost_micros,
        latency_ms=max(0, int(round(latency_ms or 0))),
    )
    session.add(ev)
    session.flush()
    return ev


def _load_item_names(session: Session, restaurant_id: uuid.UUID) -> dict[str, str]:
    menu = session.scalar(
        select(Menu)
        .where(Menu.restaurant_id == restaurant_id, Menu.status == "active")
        .order_by(Menu.created_at.asc())
        .limit(1)
    )
    if menu is None:
        return {}
    rev_id = menu.current_published_revision_id or menu.current_draft_revision_id
    if rev_id is None:
        return {}
    return dict(
        session.execute(
            select(MenuItemIndex.persistent_item_id, MenuItemIndex.item_name).where(
                MenuItemIndex.restaurant_id == restaurant_id,
                MenuItemIndex.revision_id == rev_id,
            )
        ).all()
    )


def get_ask_palate_analytics(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    window: DateWindow,
) -> dict[str, Any]:
    """Aggregate Ask Palate usage, conversion funnel, preferences, FAQs, and real AI cost telemetry."""
    events = list(
        session.scalars(
            select(AiInteractionEvent).where(
                AiInteractionEvent.restaurant_id == restaurant_id,
                AiInteractionEvent.created_at >= window.start_utc,
                AiInteractionEvent.created_at <= window.end_utc,
                # Palate Agent (owner) usage shares this telemetry table for credit
                # metering; it is not guest Ask Palate activity.
                or_(
                    AiInteractionEvent.intent_category.is_(None),
                    ~AiInteractionEvent.intent_category.like("palate_agent:%"),
                ),
            )
        ).all()
    )
    name_map = _load_item_names(session, restaurant_id)

    unique_sessions: set[uuid.UUID] = set()
    turns = 0
    recs_served_events = 0
    total_recs_shown = 0
    clicks = 0
    shortlist_adds = 0
    conversions = 0
    unfulfilled_count = 0
    prompt_tokens = 0
    completion_tokens = 0
    embedding_calls = 0
    estimated_cost_micros = 0
    latency_sum = 0
    latency_count = 0

    rec_counter: Counter[str] = Counter()
    dietary_counter: Counter[str] = Counter()
    taste_counter: Counter[str] = Counter()
    faq_counter: Counter[str] = Counter()
    unfulfilled_counter: Counter[str] = Counter()
    models: dict[str, dict[str, int]] = {}

    for ev in events:
        if ev.session_id is not None:
            unique_sessions.add(ev.session_id)
        if ev.event_type == "conversation_turn":
            turns += 1
            if ev.scrubbed_query:
                faq_counter[ev.scrubbed_query] += 1
            for d in ev.dietary_preferences or []:
                dietary_counter[str(d)] += 1
            for t in ev.taste_preferences or []:
                taste_counter[str(t)] += 1
            if ev.recommended_item_ids:
                recs_served_events += 1
                for item_id in ev.recommended_item_ids:
                    rec_counter[str(item_id)] += 1
                    total_recs_shown += 1
            if ev.latency_ms > 0:
                latency_sum += ev.latency_ms
                latency_count += 1
            prompt_tokens += ev.prompt_tokens
            completion_tokens += ev.completion_tokens
            embedding_calls += ev.embedding_calls
            estimated_cost_micros += ev.estimated_cost_micros
            if ev.model_name:
                mb = models.setdefault(
                    ev.model_name,
                    {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "estimated_cost_micros": 0},
                )
                mb["calls"] += 1
                mb["prompt_tokens"] += ev.prompt_tokens
                mb["completion_tokens"] += ev.completion_tokens
                mb["estimated_cost_micros"] += ev.estimated_cost_micros
        elif ev.event_type == "recommendation_served":
            recs_served_events += 1
            for item_id in ev.recommended_item_ids or []:
                rec_counter[str(item_id)] += 1
                total_recs_shown += 1
        elif ev.event_type == "recommendation_click":
            clicks += 1
        elif ev.event_type == "shortlist_add":
            shortlist_adds += 1
        elif ev.event_type == "order_conversion":
            conversions += 1
        elif ev.event_type == "unfulfilled_request":
            unfulfilled_count += 1
            label = ev.unfulfilled_reason or ev.scrubbed_query or "unspecified"
            unfulfilled_counter[label] += 1

    accepted_actions = clicks + shortlist_adds
    acceptance_rate_bps = (
        min(10_000, (accepted_actions * 10_000 + total_recs_shown // 2) // total_recs_shown)
        if total_recs_shown > 0
        else None
    )
    conversion_rate_bps = (
        min(10_000, (conversions * 10_000 + len(unique_sessions) // 2) // len(unique_sessions))
        if unique_sessions
        else None
    )
    avg_latency_ms = (latency_sum + latency_count // 2) // latency_count if latency_count else 0

    return {
        "restaurant_id": str(restaurant_id),
        "timezone": window.tz_name,
        "date_from": window.start_date.isoformat(),
        "date_to": window.end_date.isoformat(),
        "conversation_turns": turns,
        "unique_sessions": len(unique_sessions),
        "recommendations_served_turns": recs_served_events,
        "total_recommendations_shown": total_recs_shown,
        "recommendation_clicks": clicks,
        "shortlist_adds": shortlist_adds,
        "order_conversions": conversions,
        "unfulfilled_requests_count": unfulfilled_count,
        "acceptance_rate_bps": acceptance_rate_bps,
        "conversion_rate_bps": conversion_rate_bps,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "embedding_calls": embedding_calls,
        "estimated_cost_micros": estimated_cost_micros,
        "avg_latency_ms": avg_latency_ms,
        "top_recommended_dishes": [
            {"item_id": iid, "item_name": name_map.get(iid, iid), "count": cnt}
            for iid, cnt in rec_counter.most_common(10)
        ],
        "dietary_trends": [{"label": k, "count": v} for k, v in dietary_counter.most_common(10)],
        "taste_trends": [{"label": k, "count": v} for k, v in taste_counter.most_common(10)],
        "faq_clusters": [{"query": k, "count": v} for k, v in faq_counter.most_common(10)],
        "unfulfilled_requests": [{"reason": k, "count": v} for k, v in unfulfilled_counter.most_common(10)],
        "model_usage": [{"model_name": m, **stats} for m, stats in sorted(models.items())],
    }
