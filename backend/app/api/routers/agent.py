"""Palate AI Agent routes: credit state, grounded chat, confirm-before-execute actions.

Owner/manager only (Kitchen Manager/chef accounts get 403 via the MANAGER role
gate). Usage is credit-based per action weight, never per question. Suggested
actions are proposals; execution needs an explicit confirmed call.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import (
    RestaurantRole,
    get_db_session,
)
from backend.app.db.models import Restaurant
from backend.app.schemas.menu import AvailabilityStatus
from backend.app.services.agent import (
    AgentActionType,
    AgentCreditState,
    AgentSuggestedAction,
    ask_agent,
    assert_agent_credits_available,
    build_agent_grounding,
    get_agent_credit_state,
    record_agent_usage,
)
from backend.app.services.intelligence.provider import (
    ProviderUnavailableError,
    resolve_intelligence_provider,
)
from backend.app.services.persistence.lifecycle_service import MenuLifecycleService
from backend.app.services.subscriptions import EntitlementContext, require_entitlement
from backend.app.services.subscriptions.dependencies import get_entitlement_config

router = APIRouter(prefix="/restaurants/{restaurant_id}/agent", tags=["palate-agent"])


class AgentCreditWeightsResponse(BaseModel):
    chat: int
    voice_chat: int
    insight: int
    action_execute: int


class AgentCreditsResponse(BaseModel):
    plan_code: str
    allowance: int | None
    used: int
    remaining: int | None
    soft_warning: bool
    exhausted: bool
    period_start: datetime
    period_end: datetime
    weights: AgentCreditWeightsResponse
    # Allowances/weights are config defaults until final numbers are decided.
    credits_status: str
    metering: str = "telemetry_stub_until_credits_ledger"


class AgentHistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(..., min_length=1, max_length=2000)


class AgentChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    input_mode: Literal["chat", "voice_chat", "insight"] = "chat"
    history: list[AgentHistoryTurn] = Field(default_factory=list, max_length=12)


class AgentChatResponse(BaseModel):
    answer: str
    suggested_actions: list[AgentSuggestedAction]
    credits_used: int
    credits_remaining: int | None
    credits_allowance: int | None
    soft_warning: bool
    plan_code: str
    model_name: str | None = None


class AgentActionExecuteRequest(BaseModel):
    action_type: Literal["mark_sold_out", "mark_available"]
    menu_id: uuid.UUID
    item_id: str = Field(..., min_length=1, max_length=128)
    item_name: str | None = Field(default=None, max_length=255)
    # Confirm-before-execute: the UI must send an explicit confirmation.
    confirmed: bool = False


class AgentActionExecuteResponse(BaseModel):
    executed: bool
    action_type: str
    item_id: str
    item_name: str | None
    availability: str
    credits_used: int
    credits_remaining: int | None
    credits_allowance: int | None
    soft_warning: bool


def _credits_response(state: AgentCreditState) -> AgentCreditsResponse:
    return AgentCreditsResponse(
        plan_code=state.plan_code,
        allowance=state.allowance,
        used=state.used,
        remaining=state.remaining,
        soft_warning=state.soft_warning,
        exhausted=state.exhausted,
        period_start=state.period_start,
        period_end=state.period_end,
        weights=AgentCreditWeightsResponse(**state.weights.model_dump()),
        credits_status=state.credits_status,
    )


def _state(request: Request, ent: EntitlementContext, session: Session) -> AgentCreditState:
    return get_agent_credit_state(
        session,
        restaurant_id=ent.access.restaurant_id,
        resolved=ent.resolved,
        config=get_entitlement_config(request),
    )


@router.get("/credits", response_model=AgentCreditsResponse)
def get_agent_credits(
    restaurant_id: uuid.UUID,
    request: Request,
    ent: EntitlementContext = Depends(
        require_entitlement(
            "palate_ai_agent",
            minimum_role=RestaurantRole.MANAGER,
            allow_read_only_on_expired=True,
            require_writes=False,
        )
    ),
    session: Session = Depends(get_db_session),
) -> AgentCreditsResponse:
    """Current monthly agent credit state for the FAB/panel meter."""
    return _credits_response(_state(request, ent, session))


@router.post("/chat", response_model=AgentChatResponse)
def agent_chat(
    restaurant_id: uuid.UUID,
    body: AgentChatRequest,
    request: Request,
    ent: EntitlementContext = Depends(
        require_entitlement(
            "palate_ai_agent",
            minimum_role=RestaurantRole.MANAGER,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
) -> AgentChatResponse:
    """One grounded agent turn; credits charged only on a successful AI answer."""
    state = _state(request, ent, session)
    action: AgentActionType = body.input_mode
    cost = assert_agent_credits_available(state, action=action, resolved=ent.resolved)

    restaurant = session.get(Restaurant, ent.access.restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    provider = resolve_intelligence_provider(request)
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Palate Agent AI provider is unavailable. No credits were charged.",
        )
    grounding = build_agent_grounding(session, restaurant=restaurant)
    try:
        answer, in_tokens, out_tokens, latency_ms, model_name = ask_agent(
            provider=provider,
            grounding=grounding,
            message=body.message,
            history=[t.model_dump() for t in body.history],
        )
    except ProviderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Palate Agent could not answer right now. No credits were charged.",
        ) from exc

    record_agent_usage(
        session,
        restaurant_id=restaurant.id,
        action=action,
        menu_id=grounding.menu_id,
        query_text=body.message,
        model_name=model_name or None,
        prompt_tokens=in_tokens,
        completion_tokens=out_tokens,
        latency_ms=latency_ms,
    )
    session.flush()
    after = _state(request, ent, session)
    return AgentChatResponse(
        answer=answer.answer,
        suggested_actions=answer.suggested_actions,
        credits_used=cost,
        credits_remaining=after.remaining,
        credits_allowance=after.allowance,
        soft_warning=after.soft_warning,
        plan_code=after.plan_code,
        model_name=model_name or None,
    )


@router.post("/actions/execute", response_model=AgentActionExecuteResponse)
def agent_execute_action(
    restaurant_id: uuid.UUID,
    body: AgentActionExecuteRequest,
    request: Request,
    ent: EntitlementContext = Depends(
        require_entitlement(
            "palate_ai_agent",
            minimum_role=RestaurantRole.MANAGER,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
) -> AgentActionExecuteResponse:
    """Execute one owner-confirmed safe action via the existing availability service."""
    if not body.confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Agent actions require explicit owner confirmation before execution.",
        )
    state = _state(request, ent, session)
    cost = assert_agent_credits_available(state, action="action_execute", resolved=ent.resolved)
    availability = (
        AvailabilityStatus.UNAVAILABLE
        if body.action_type == "mark_sold_out"
        else AvailabilityStatus.AVAILABLE
    )
    try:
        MenuLifecycleService(session).publish_availability_updates(
            restaurant_id=ent.access.restaurant_id,
            menu_id=body.menu_id,
            updates=[(body.item_id, availability)],
            actor=f"palate-agent:{ent.access.user.email}",
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Published menu not found for this restaurant. No credits were charged.",
        ) from exc
    record_agent_usage(
        session,
        restaurant_id=ent.access.restaurant_id,
        action="action_execute",
        menu_id=body.menu_id,
        query_text=f"{body.action_type}:{body.item_id}",
    )
    session.flush()
    after = _state(request, ent, session)
    return AgentActionExecuteResponse(
        executed=True,
        action_type=body.action_type,
        item_id=body.item_id,
        item_name=body.item_name,
        availability=availability.value,
        credits_used=cost,
        credits_remaining=after.remaining,
        credits_allowance=after.allowance,
        soft_warning=after.soft_warning,
    )
