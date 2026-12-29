"""Slice D subscription lifecycle API.

RBAC: OWNER only for restaurant subscription reads/actions. Manager, staff,
and Kitchen Manager (chef) accounts are blocked by require_restaurant_role.
Add-on activation/rejection additionally requires a platform-admin account
role, so owners can request but cannot self-activate paid add-ons.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import (
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_restaurant_role,
)
from backend.app.services.subscriptions.lifecycle import (
    SubscriptionConflictError,
    SubscriptionNotFoundError,
    SubscriptionValidationError,
    apply_plan_change,
    cancel_plan_change,
    create_invoice,
    create_plan_change,
    get_add_ons,
    get_invoice,
    get_overview,
    list_invoices,
    preview_change,
    record_invoice_payment,
    request_add_on,
    serialize_add_on,
    serialize_invoice,
    serialize_plan_change,
    start_trial,
    transition_add_on,
    void_invoice,
)

router = APIRouter(tags=["subscriptions"])
OwnerAccess = Depends(require_restaurant_role(RestaurantRole.OWNER))
PlanLiteral = Literal["starter", "professional", "enterprise"]
PaymentMethodLiteral = Literal["cash", "upi_offline", "card_pos", "other"]


class PlanPreviewRequest(BaseModel):
    target_plan: PlanLiteral


class ExcessResolution(BaseModel):
    keep_table_ids: list[str] = Field(default_factory=list)
    plan_hold_table_ids: list[str] = Field(default_factory=list)


class PlanChangeCreateRequest(BaseModel):
    target_plan: PlanLiteral
    effective_at: datetime | None = None
    excess_resolution: ExcessResolution | None = None
    client_request_id: str | None = Field(default=None, max_length=128)


class PlanChangeApplyRequest(BaseModel):
    excess_resolution: ExcessResolution | None = None


class AddOnRequestCreate(BaseModel):
    catalog_code: str = Field(..., min_length=1, max_length=80)
    quantity: int = Field(default=1, gt=0, le=1000)
    note: str | None = Field(default=None, max_length=1000)
    client_request_id: str | None = Field(default=None, max_length=128)


class AddOnTransitionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)
    ends_at: datetime | None = None


class InvoiceLineItemCreate(BaseModel):
    description: str = Field(..., min_length=1, max_length=255)
    quantity: int = Field(default=1, gt=0)
    unit_amount_minor: int = Field(..., ge=0)
    tax_bps: int = Field(default=0, ge=0, le=10000)


class InvoiceCreateRequest(BaseModel):
    period_started_at: datetime | None = None
    period_ends_at: datetime | None = None
    due_at: datetime | None = None
    currency: str = Field(default="INR", min_length=3, max_length=8)
    line_items: list[InvoiceLineItemCreate] = Field(..., min_length=1)
    notes: str | None = Field(default=None, max_length=1000)
    issue: bool = False
    client_request_id: str | None = Field(default=None, max_length=128)


class InvoicePaymentCreateRequest(BaseModel):
    method: PaymentMethodLiteral
    amount_minor: int = Field(..., gt=0)
    reference_code: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=1000)
    client_request_id: str | None = Field(default=None, max_length=128)


class InvoiceVoidRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


# Response models are intentionally explicit enough for OpenAPI/client types
# while allowing config snapshots whose feature matrix is Suraj-owned.
class SubscriptionOverviewResponse(BaseModel):
    restaurant_id: str
    subscription: dict | None
    plans: list[dict]
    trial_duration_days: int
    usage: dict
    add_ons: dict
    pending_plan_change: dict | None
    invoices_summary: dict


class PlanPreviewResponse(BaseModel):
    current_plan: str
    target_plan: str
    state: str
    is_downgrade: bool
    requires_excess_resolution: bool
    tables: dict
    outlets: dict
    gained_features: list[str]
    lost_features: list[str]
    pricing_status: str
    target_price_minor: int | None
    currency: str | None


class PlanChangeResponse(BaseModel):
    id: str
    from_plan: str
    to_plan: str
    status: str
    effective_at: str | None
    excess_snapshot: dict
    resolution: dict
    applied_at: str | None
    cancelled_at: str | None
    created_at: str | None


class AddOnsResponse(BaseModel):
    catalog: list[dict]
    activations: list[dict]


class AddOnActivationResponse(BaseModel):
    id: str
    catalog_code: str | None
    quantity: int
    status: str
    requested_at: str | None
    activated_at: str | None
    ends_at: str | None
    note: str | None


class InvoiceResponse(BaseModel):
    id: str
    invoice_number: str
    status: str
    currency: str
    subtotal_minor: int
    tax_total_minor: int
    total_minor: int
    paid_minor: int
    outstanding_minor: int
    period_started_at: str | None
    period_ends_at: str | None
    issued_at: str | None
    due_at: str | None
    paid_at: str | None
    voided_at: str | None
    notes: str | None
    created_at: str | None
    line_items: list[dict] = Field(default_factory=list)
    payments: list[dict] = Field(default_factory=list)


class InvoiceListResponse(BaseModel):
    invoices: list[InvoiceResponse]


def _handle(exc: Exception) -> HTTPException:
    if isinstance(exc, SubscriptionNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, SubscriptionConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _require_platform_admin(access: RestaurantAccessContext) -> None:
    if access.user.account_role not in {"platform_admin", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manual add-on activation requires Palate platform-admin access.",
        )


@router.get(
    "/restaurants/{restaurant_id}/subscription",
    response_model=SubscriptionOverviewResponse,
)
def read_subscription(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    return get_overview(
        session, restaurant_id=access.restaurant_id, actor_user_id=access.user.user_id
    )


@router.post(
    "/restaurants/{restaurant_id}/subscription/trial",
    response_model=SubscriptionOverviewResponse,
)
def start_subscription_trial(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        return start_trial(
            session,
            restaurant_id=access.restaurant_id,
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc


@router.post(
    "/restaurants/{restaurant_id}/subscription/plan-preview",
    response_model=PlanPreviewResponse,
)
def preview_subscription_plan_change(
    restaurant_id: uuid.UUID,
    body: PlanPreviewRequest,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        return preview_change(
            session,
            restaurant_id=access.restaurant_id,
            actor_user_id=access.user.user_id,
            target_plan=body.target_plan,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc


@router.post(
    "/restaurants/{restaurant_id}/subscription/plan-changes",
    response_model=PlanChangeResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_subscription_plan_change(
    restaurant_id: uuid.UUID,
    body: PlanChangeCreateRequest,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        row = create_plan_change(
            session,
            restaurant_id=access.restaurant_id,
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
            target_plan=body.target_plan,
            effective_at=body.effective_at,
            excess_resolution=body.excess_resolution.model_dump() if body.excess_resolution else None,
            client_request_id=body.client_request_id,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc
    return serialize_plan_change(row)


@router.post(
    "/restaurants/{restaurant_id}/subscription/plan-changes/{change_id}/apply",
    response_model=PlanChangeResponse,
)
def apply_subscription_plan_change(
    restaurant_id: uuid.UUID,
    change_id: uuid.UUID,
    body: PlanChangeApplyRequest | None = None,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        row = apply_plan_change(
            session,
            restaurant_id=access.restaurant_id,
            change_id=change_id,
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
            excess_resolution=(
                body.excess_resolution.model_dump()
                if body and body.excess_resolution
                else None
            ),
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc
    return serialize_plan_change(row)


@router.post(
    "/restaurants/{restaurant_id}/subscription/plan-changes/{change_id}/cancel",
    response_model=PlanChangeResponse,
)
def cancel_subscription_plan_change(
    restaurant_id: uuid.UUID,
    change_id: uuid.UUID,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        row = cancel_plan_change(
            session,
            restaurant_id=access.restaurant_id,
            change_id=change_id,
            actor_email=access.user.email,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc
    return serialize_plan_change(row)


@router.get(
    "/restaurants/{restaurant_id}/subscription/add-ons",
    response_model=AddOnsResponse,
)
def read_subscription_add_ons(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    return get_add_ons(session, restaurant_id=access.restaurant_id)


@router.post(
    "/restaurants/{restaurant_id}/subscription/add-ons/requests",
    response_model=AddOnActivationResponse,
    status_code=status.HTTP_201_CREATED,
)
def request_subscription_add_on(
    restaurant_id: uuid.UUID,
    body: AddOnRequestCreate,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        row = request_add_on(
            session,
            restaurant_id=access.restaurant_id,
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
            catalog_code=body.catalog_code,
            quantity=body.quantity,
            note=body.note,
            client_request_id=body.client_request_id,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc
    return serialize_add_on(row)


@router.post(
    "/restaurants/{restaurant_id}/subscription/add-ons/{add_on_id}/activate",
    response_model=AddOnActivationResponse,
)
def activate_subscription_add_on(
    restaurant_id: uuid.UUID,
    add_on_id: uuid.UUID,
    body: AddOnTransitionRequest | None = None,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    _require_platform_admin(access)
    try:
        row = transition_add_on(
            session,
            restaurant_id=access.restaurant_id,
            add_on_id=add_on_id,
            action="activate",
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
            reason=body.reason if body else None,
            ends_at=body.ends_at if body else None,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc
    return serialize_add_on(row)


@router.post(
    "/restaurants/{restaurant_id}/subscription/add-ons/{add_on_id}/reject",
    response_model=AddOnActivationResponse,
)
def reject_subscription_add_on(
    restaurant_id: uuid.UUID,
    add_on_id: uuid.UUID,
    body: AddOnTransitionRequest | None = None,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    _require_platform_admin(access)
    try:
        row = transition_add_on(
            session,
            restaurant_id=access.restaurant_id,
            add_on_id=add_on_id,
            action="reject",
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
            reason=body.reason if body else None,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc
    return serialize_add_on(row)


@router.post(
    "/restaurants/{restaurant_id}/subscription/add-ons/{add_on_id}/cancel",
    response_model=AddOnActivationResponse,
)
def cancel_subscription_add_on(
    restaurant_id: uuid.UUID,
    add_on_id: uuid.UUID,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        row = transition_add_on(
            session,
            restaurant_id=access.restaurant_id,
            add_on_id=add_on_id,
            action="cancel",
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc
    return serialize_add_on(row)


@router.get(
    "/restaurants/{restaurant_id}/subscription/invoices",
    response_model=InvoiceListResponse,
)
def read_subscription_invoices(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    return {
        "invoices": [
            serialize_invoice(row)
            for row in list_invoices(session, restaurant_id=access.restaurant_id)
        ]
    }


@router.post(
    "/restaurants/{restaurant_id}/subscription/invoices",
    response_model=InvoiceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_subscription_invoice(
    restaurant_id: uuid.UUID,
    body: InvoiceCreateRequest,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        row = create_invoice(
            session,
            restaurant_id=access.restaurant_id,
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
            line_items=[item.model_dump() for item in body.line_items],
            currency=body.currency,
            period_started_at=body.period_started_at,
            period_ends_at=body.period_ends_at,
            due_at=body.due_at,
            notes=body.notes,
            issue=body.issue,
            client_request_id=body.client_request_id,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc
    return serialize_invoice(row, detail=True)


@router.get(
    "/restaurants/{restaurant_id}/subscription/invoices/{invoice_id}",
    response_model=InvoiceResponse,
)
def read_subscription_invoice(
    restaurant_id: uuid.UUID,
    invoice_id: uuid.UUID,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        row = get_invoice(session, restaurant_id=access.restaurant_id, invoice_id=invoice_id)
    except SubscriptionNotFoundError as exc:
        raise _handle(exc) from exc
    return serialize_invoice(row, detail=True)


@router.post(
    "/restaurants/{restaurant_id}/subscription/invoices/{invoice_id}/payments",
    response_model=InvoiceResponse,
)
def record_subscription_invoice_payment(
    restaurant_id: uuid.UUID,
    invoice_id: uuid.UUID,
    body: InvoicePaymentCreateRequest,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        row = record_invoice_payment(
            session,
            restaurant_id=access.restaurant_id,
            invoice_id=invoice_id,
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
            method=body.method,
            amount_minor=body.amount_minor,
            reference_code=body.reference_code,
            notes=body.notes,
            client_request_id=body.client_request_id,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc
    return serialize_invoice(row, detail=True)


@router.post(
    "/restaurants/{restaurant_id}/subscription/invoices/{invoice_id}/void",
    response_model=InvoiceResponse,
)
def void_subscription_invoice(
    restaurant_id: uuid.UUID,
    invoice_id: uuid.UUID,
    body: InvoiceVoidRequest | None = None,
    access: RestaurantAccessContext = OwnerAccess,
    session: Session = Depends(get_db_session),
):
    try:
        row = void_invoice(
            session,
            restaurant_id=access.restaurant_id,
            invoice_id=invoice_id,
            actor_email=access.user.email,
            reason=body.reason if body else None,
        )
    except (SubscriptionValidationError, SubscriptionConflictError, SubscriptionNotFoundError) as exc:
        raise _handle(exc) from exc
    return serialize_invoice(row, detail=True)
