"""Grounded AI Business Insights reusing existing Palate IntelligenceProvider infrastructure."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field

from backend.app.services.intelligence.provider import IntelligenceProvider, ProviderUnavailableError

_INSIGHTS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 1800.0

INSIGHTS_SYSTEM_PROMPT = (
    "You are Palate's restaurant business analyst. "
    "Treat <analytics_facts> as the ONLY source of numerical truth. "
    "Never invent or estimate any numbers that are not explicitly in <analytics_facts>. "
    "Separate factual observations (referencing exact metric_key from <analytics_facts>) "
    "from actionable recommendations."
)


class InsightObservation(BaseModel):
    metric_key: str
    statement: str = Field(..., max_length=240)
    metric_value: str = Field(..., max_length=64)


class InsightRecommendation(BaseModel):
    title: str = Field(..., max_length=120)
    rationale: str = Field(..., max_length=280)
    priority: Literal["high", "medium", "low"] = "medium"
    category: Literal["revenue", "menu", "operations", "ai_assistant"] = "menu"


class BusinessInsightsPayload(BaseModel):
    summary: str = Field(..., max_length=320)
    observations: list[InsightObservation] = Field(default_factory=list, max_length=6)
    recommendations: list[InsightRecommendation] = Field(default_factory=list, max_length=6)


def _format_minor_plain(minor: int) -> str:
    sign = "-" if minor < 0 else ""
    abs_val = abs(int(minor))
    return f"{sign}{abs_val // 100}.{abs_val % 100:02d}"


def _canonical_fact_value(key: str, value: Any) -> str:
    if value is None:
        return "none"
    if key.endswith("_minor"):
        return _format_minor_plain(int(value))
    if key.endswith("_bps"):
        bps = int(value)
        sign = "-" if bps < 0 else ""
        ab = abs(bps)
        return f"{sign}{ab // 100}.{ab % 100:02d}%"
    return str(value)


def _deterministic_insights(facts: dict[str, Any]) -> dict[str, Any]:
    obs: list[dict[str, str]] = []
    recs: list[dict[str, str]] = []

    total_orders = int(facts.get("total_orders", 0))
    gross_billed = int(facts.get("gross_billed_minor", 0))
    gross_str = _format_minor_plain(gross_billed)
    rejected = int(facts.get("rejected_orders", 0))
    top_dish = facts.get("top_dish_name")
    costed_count = int(facts.get("costed_items_count", 0))
    ai_turns = int(facts.get("ask_palate_turns", 0))
    unfulfilled = int(facts.get("unfulfilled_requests_count", 0))

    obs.append({
        "metric_key": "total_orders",
        "statement": f"Recorded {total_orders} orders in the selected window.",
        "metric_value": str(total_orders),
    })
    obs.append({
        "metric_key": "gross_billed_minor",
        "statement": f"Finalized bills totaled {gross_str} in restaurant currency.",
        "metric_value": gross_str,
    })
    if top_dish:
        obs.append({
            "metric_key": "top_dish_name",
            "statement": f"Top-performing dish by revenue was {top_dish}.",
            "metric_value": str(top_dish),
        })
    if rejected > 0:
        obs.append({
            "metric_key": "rejected_orders",
            "statement": f"{rejected} orders were rejected during this window.",
            "metric_value": str(rejected),
        })
        recs.append({
            "title": "Review rejected orders",
            "rationale": "Check rejection reasons on the Kitchen Dashboard to reduce stockouts or prep bottlenecks.",
            "priority": "high",
            "category": "operations",
        })
    if costed_count == 0:
        recs.append({
            "title": "Add dish ingredient costs",
            "rationale": "Configure ingredient costs in Menu Engineering to unlock true contribution margin analysis.",
            "priority": "medium",
            "category": "menu",
        })
    if ai_turns > 0 and unfulfilled > 0:
        recs.append({
            "title": "Address unfulfilled guest requests",
            "rationale": "Ask Palate logged unfulfilled queries; review missing dietary options or dish tags.",
            "priority": "medium",
            "category": "ai_assistant",
        })
    if total_orders == 0:
        recs.append({
            "title": "Share QR codes to collect baseline data",
            "rationale": "Place table QR codes so order, dish, and demand trends populate automatically.",
            "priority": "high",
            "category": "revenue",
        })

    summary = (
        f"Deterministic summary over {facts.get('window_days', 30)} days: "
        f"{total_orders} orders, {gross_str} gross billed revenue."
    )
    return {
        "source": "deterministic_fallback",
        "model_name": None,
        "cached": False,
        "summary": summary,
        "observations": obs,
        "recommendations": recs,
        "facts_used": facts,
        "disclaimer": "Generated deterministically from SQL analytics because an AI provider is unavailable or unconfigured.",
    }


def generate_grounded_business_insights(
    *,
    restaurant_id: uuid.UUID,
    facts: dict[str, Any],
    provider: IntelligenceProvider | None,
) -> dict[str, Any]:
    """Generate numerically grounded observations & recommendations reusing existing provider."""
    facts_json = json.dumps(facts, sort_keys=True, ensure_ascii=False)
    facts_hash = hashlib.sha256(facts_json.encode("utf-8")).hexdigest()[:16]
    cache_key = f"{restaurant_id}:{facts.get('window_days')}:{facts_hash}"
    now = time.monotonic()

    cached = _INSIGHTS_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
        return {**cached[1], "cached": True}

    if provider is None:
        return _deterministic_insights(facts)

    prompt = f"<analytics_facts>{facts_json}</analytics_facts>"
    try:
        res = provider.generate_structured(
            system_instruction=INSIGHTS_SYSTEM_PROMPT,
            prompt=prompt,
            schema=BusinessInsightsPayload,
            cache_namespace=f"bi_insights_{restaurant_id}",
            max_output_tokens=900,
        )
        payload: BusinessInsightsPayload = res.parsed
        allowed_keys = set(facts.keys())
        validated_obs = [
            {
                "metric_key": o.metric_key,
                "statement": o.statement,
                "metric_value": _canonical_fact_value(o.metric_key, facts[o.metric_key]),
            }
            for o in payload.observations
            if o.metric_key in allowed_keys
        ]
        if not validated_obs:
            # Grounding safeguard: ensure every observation maps to a verified fact key
            validated_obs = _deterministic_insights(facts)["observations"]

        result = {
            "source": "ai_grounded",
            "model_name": provider.model_name,
            "cached": False,
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
            "latency_ms": round(res.latency_ms, 2),
            "summary": payload.summary,
            "observations": validated_obs,
            "recommendations": [r.model_dump() for r in payload.recommendations],
            "facts_used": facts,
            "disclaimer": "Observations are grounded strictly in SQL analytics; recommendations are AI-assisted suggestions.",
        }
        _INSIGHTS_CACHE[cache_key] = (now, result)
        return result
    except ProviderUnavailableError:
        return _deterministic_insights(facts)
