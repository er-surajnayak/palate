"""Offline billing, Cash/UPI/Card payment recording, refund, and receipt API endpoints.

Strict RBAC:
- OWNER & MANAGER: view bills/payments, generate bills, record payments, void unpaid bills, issue refunds.
- OWNER: modify restaurant billing/tax/receipt configuration.
- STAFF & CHEF (Kitchen Manager): blocked with HTTP 403.

Slice A2.1 expiry gating: every billing *write* (billing-config update, bill
create/refresh/finalize/split/void, payment and refund recording) requires
the ``offline_billing_receipts_kot`` entitlement on a write-entitled
subscription. Expired/suspended subscriptions get the standard A2 ``403``
entitlement payload (``TRIAL_EXPIRED`` / ``SUBSCRIPTION_SUSPENDED`` /
``SUBSCRIPTION_CANCELED`` / ``FEATURE_NOT_ENTITLED``). All billing *reads*
(config, bill list/detail, receipt JSON/PDF) and the guest receipt routes
stay available in read-only/export mode.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.auth.dependencies import (
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_restaurant_role,
)
from backend.app.db.models import Bill, Order, Restaurant
from backend.app.services.billing import (
    BillingConflictError,
    BillingNotFoundError,
    BillingValidationError,
    apply_bill_split,
    finalize_draft_bill,
    generate_bill_for_order,
    get_bill_detail,
    get_billing_config,
    list_bills_and_summary,
    record_bill_payment,
    refresh_draft_bill,
    refund_bill_payment,
    serialize_bill_detail,
    serialize_billing_config,
    update_billing_config,
    void_bill,
)
from backend.app.services.orders import serialize_owner_order
from backend.app.services.orders.service import (
    OrderAuthError,
    OrderForbiddenError,
    _validate_order_session,
)
from backend.app.services.subscriptions import EntitlementContext, require_entitlement
from backend.app.services.receipts import (
    ReceiptDocument,
    build_receipt_document,
    render_receipt_pdf,
)

router = APIRouter(tags=["billing"])

PaymentMethodLiteral = Literal["cash", "upi_offline", "card_pos", "other"]


# --- Schemas ---


class TaxComponentInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    bps: int = Field(..., ge=0, le=5000, description="Basis points (e.g. 250 = 2.5%)")


class BillingConfigResponse(BaseModel):
    restaurant_id: str
    legal_name: str | None = None
    gstin: str | None = None
    state: str | None = None
    pin_code: str | None = None
    tagline: str | None = None
    show_gstin: bool = True
    tax_inclusive: bool = False
    tax_components: list[TaxComponentInput] = Field(default_factory=list)
    service_charge_bps: int = 0
    rounding_mode: str = "none"
    invoice_prefix: str = "INV"
    receipt_header: str | None = None
    receipt_footer: str | None = None
    receipt_terms: str | None = None
    receipt_return_message: str | None = None
    kot_header: str | None = None
    show_receipt_qr: bool = False
    paper_width_mm: int = 80
    upi_id: str | None = None
    upi_payee_name: str | None = None
    accept_upi_payments: bool = False
    updated_at: str | None = None


class BillingConfigUpdateRequest(BaseModel):
    legal_name: str | None = Field(default=None, max_length=255)
    gstin: str | None = Field(default=None, max_length=32)
    state: str | None = Field(default=None, max_length=120)
    pin_code: str | None = Field(default=None, max_length=32)
    tagline: str | None = Field(default=None, max_length=255)
    show_gstin: bool | None = None
    tax_inclusive: bool | None = None
    tax_components: list[TaxComponentInput] | None = None
    service_charge_bps: int | None = Field(default=None, ge=0, le=5000)
    rounding_mode: Literal["none", "nearest_rupee", "floor_rupee", "ceil_rupee"] | None = None
    invoice_prefix: str | None = Field(default=None, min_length=1, max_length=16)
    receipt_header: str | None = Field(default=None, max_length=500)
    receipt_footer: str | None = Field(default=None, max_length=500)
    receipt_terms: str | None = Field(default=None, max_length=1000)
    receipt_return_message: str | None = Field(default=None, max_length=500)
    kot_header: str | None = Field(default=None, max_length=500)
    show_receipt_qr: bool | None = None
    paper_width_mm: Literal[58, 80, 210] | None = None
    upi_id: str | None = Field(default=None, max_length=255)
    upi_payee_name: str | None = Field(default=None, max_length=255)
    accept_upi_payments: bool | None = None


class BillCreateRequest(BaseModel):
    discount_minor: int = Field(default=0, ge=0)
    discount_type: Literal["flat", "percent"] = "flat"
    discount_bps: int = Field(default=0, ge=0, le=10000)
    discount_reason: str | None = Field(default=None, max_length=500)
    customer_name: str | None = Field(default=None, max_length=120)
    as_draft: bool = False


class BillRefreshRequest(BaseModel):
    discount_minor: int | None = Field(default=None, ge=0)
    discount_type: Literal["flat", "percent"] | None = None
    discount_bps: int | None = Field(default=None, ge=0, le=10000)
    discount_reason: str | None = Field(default=None, max_length=500)
    customer_name: str | None = Field(default=None, max_length=120)


class BillSplitGroupInput(BaseModel):
    label: str = Field(..., min_length=1, max_length=64)
    item_indices: list[int] = Field(..., min_length=1)


class BillSplitRequest(BaseModel):
    mode: Literal["equal", "by_item"]
    num_ways: int | None = Field(default=None, ge=2, le=20)
    groups: list[BillSplitGroupInput] | None = None


class PaymentRecordCreateRequest(BaseModel):
    method: PaymentMethodLiteral
    amount_minor: int = Field(..., gt=0)
    reference_code: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=500)
    client_request_id: str | None = Field(default=None, max_length=128)


class RefundCreateRequest(BaseModel):
    payment_record_id: uuid.UUID
    amount_minor: int = Field(..., gt=0)
    reason: str = Field(..., min_length=2, max_length=500)
    method: PaymentMethodLiteral | None = None
    client_request_id: str | None = Field(default=None, max_length=128)


class BillVoidRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class TaxBreakdownItem(BaseModel):
    name: str
    bps: int
    amount_minor: int


class PaymentRecordResponse(BaseModel):
    id: str
    restaurant_id: str
    bill_id: str
    method: str
    status: str
    amount_minor: int
    refunded_amount_minor: int = 0
    refundable_minor: int = 0
    reference_code: str | None = None
    notes: str | None = None
    recorded_by: str | None = None
    recorded_by_email: str | None = None
    recorded_at: str
    updated_at: str


class RefundRecordResponse(BaseModel):
    id: str
    restaurant_id: str
    bill_id: str
    payment_record_id: str
    method: str
    amount_minor: int
    reason: str
    actor_email: str
    created_at: str


class BillDetailResponse(BaseModel):
    id: str
    restaurant_id: str
    order_id: str
    order_number: str
    table_number: str
    bill_number: str
    status: str
    currency: str
    subtotal_minor: int
    discount_type: str = "flat"
    discount_bps: int = 0
    discount_minor: int
    discount_reason: str | None = None
    service_charge_minor: int
    round_off_minor: int = 0
    tax_breakdown: list[TaxBreakdownItem] = Field(default_factory=list)
    tax_total_minor: int
    grand_total_minor: int
    paid_minor: int
    refunded_minor: int
    outstanding_minor: int
    customer_name: str | None = None
    split_config: dict | None = None
    receipt_snapshot: dict
    version: int
    created_by: str | None = None
    finalized_at: str | None = None
    finalized_by: str | None = None
    voided_at: str | None = None
    voided_by: str | None = None
    void_reason: str | None = None
    created_at: str
    updated_at: str
    payments: list[PaymentRecordResponse] = Field(default_factory=list)
    refunds: list[RefundRecordResponse] = Field(default_factory=list)


class BillingSummaryResponse(BaseModel):
    total_bills: int
    paid_bills: int
    partially_paid_bills: int
    unpaid_bills: int
    refunded_bills: int
    total_collections_minor: int
    collections_by_method: dict[str, int]


class BillingDashboardResponse(BaseModel):
    summary: BillingSummaryResponse
    bills: list[BillDetailResponse]


def _commit_and_publish_bill_order_event(
    request: Request,
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    bill: Bill,
) -> None:
    """Commit bill mutation and publish order_updated so dashboards & guests sync immediately."""
    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order_id, Order.restaurant_id == restaurant_id)
    )
    payload: dict | None = None
    if order is not None:
        payload = serialize_owner_order(order)
        if bill.status != "void":
            payload["bill_id"] = str(bill.id)
            payload["bill_number"] = bill.bill_number
            payload["bill_status"] = bill.status
            payload["bill_grand_total_minor"] = bill.grand_total_minor
            payload["bill_paid_minor"] = bill.paid_minor
        else:
            payload["bill_id"] = None
            payload["bill_number"] = None
            payload["bill_status"] = None
            payload["bill_grand_total_minor"] = None
            payload["bill_paid_minor"] = 0
    session.commit()
    broker = getattr(request.app.state, "order_broker", None)
    if broker is not None and payload is not None:
        broker.publish(restaurant_id, {"event": "order_updated", "order": payload})


def _parse_iso_datetime(raw: str | None, *, end_of_day: bool = False) -> datetime | None:
    if not raw or not raw.strip():
        return None
    val = raw.strip()
    try:
        if len(val) == 10 and val[4] == "-" and val[7] == "-":
            parsed = datetime.strptime(val, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            if end_of_day:
                parsed = parsed.replace(hour=23, minute=59, second=59, microsecond=999999)
            return parsed
        if val.endswith("Z"):
            val = val[:-1] + "+00:00"
        dt = datetime.fromisoformat(val)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid date parameter '{raw}'. Use ISO-8601 format.",
        ) from exc


# --- Routes ---


@router.get(
    "/restaurants/{restaurant_id}/billing-config",
    response_model=BillingConfigResponse,
)
def read_billing_config(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    cfg = get_billing_config(session, restaurant_id=access.restaurant_id)
    return serialize_billing_config(access.restaurant_id, cfg)


@router.patch(
    "/restaurants/{restaurant_id}/billing-config",
    response_model=BillingConfigResponse,
)
def save_billing_config(
    restaurant_id: uuid.UUID,
    body: BillingConfigUpdateRequest,
    ent: EntitlementContext = Depends(
        require_entitlement(
            "offline_billing_receipts_kot",
            minimum_role=RestaurantRole.OWNER,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    try:
        cfg = update_billing_config(
            session,
            restaurant_id=access.restaurant_id,
            actor_email=access.user.email,
            legal_name=body.legal_name,
            gstin=body.gstin,
            state=body.state,
            pin_code=body.pin_code,
            tagline=body.tagline,
            show_gstin=body.show_gstin,
            tax_inclusive=body.tax_inclusive,
            tax_components=(
                [c.model_dump() for c in body.tax_components]
                if body.tax_components is not None
                else None
            ),
            service_charge_bps=body.service_charge_bps,
            rounding_mode=body.rounding_mode,
            invoice_prefix=body.invoice_prefix,
            receipt_header=body.receipt_header,
            receipt_footer=body.receipt_footer,
            receipt_terms=body.receipt_terms,
            receipt_return_message=body.receipt_return_message,
            kot_header=body.kot_header,
            show_receipt_qr=body.show_receipt_qr,
            paper_width_mm=body.paper_width_mm,
            upi_id=body.upi_id,
            upi_payee_name=body.upi_payee_name,
            accept_upi_payments=body.accept_upi_payments,
            fields_set=set(body.model_fields_set),
        )
    except BillingValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return serialize_billing_config(access.restaurant_id, cfg)


@router.post(
    "/restaurants/{restaurant_id}/orders/{order_id}/bill",
    response_model=BillDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_order_bill(
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    body: BillCreateRequest,
    request: Request,
    response: Response,
    ent: EntitlementContext = Depends(
        require_entitlement(
            "offline_billing_receipts_kot",
            minimum_role=RestaurantRole.MANAGER,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    try:
        bill, created = generate_bill_for_order(
            session,
            restaurant_id=access.restaurant_id,
            order_id=order_id,
            actor_email=access.user.email,
            discount_minor=body.discount_minor,
            discount_type=body.discount_type,
            discount_bps=body.discount_bps,
            discount_reason=body.discount_reason,
            customer_name=body.customer_name,
            as_draft=body.as_draft,
        )
    except BillingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BillingValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not created:
        response.status_code = status.HTTP_200_OK
    serialized = serialize_bill_detail(bill)
    if bill.status != "draft":
        _commit_and_publish_bill_order_event(
            request,
            session,
            restaurant_id=access.restaurant_id,
            order_id=bill.order_id,
            bill=bill,
        )
    return serialized


@router.get(
    "/restaurants/{restaurant_id}/bills",
    response_model=BillingDashboardResponse,
)
def list_restaurant_bills(
    restaurant_id: uuid.UUID,
    status_filter: str | None = Query(default=None, alias="status"),
    method_filter: PaymentMethodLiteral | None = Query(default=None, alias="method"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    return list_bills_and_summary(
        session,
        restaurant_id=access.restaurant_id,
        status_filter=status_filter,
        method_filter=method_filter,
        date_from=_parse_iso_datetime(date_from, end_of_day=False),
        date_to=_parse_iso_datetime(date_to, end_of_day=True),
        limit=limit,
    )


@router.get(
    "/restaurants/{restaurant_id}/bills/{bill_id}",
    response_model=BillDetailResponse,
)
def read_bill_detail(
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    try:
        bill = get_bill_detail(session, restaurant_id=access.restaurant_id, bill_id=bill_id)
    except BillingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return serialize_bill_detail(bill)


@router.post(
    "/restaurants/{restaurant_id}/bills/{bill_id}/payments",
    response_model=BillDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_bill_payment(
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    body: PaymentRecordCreateRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ent: EntitlementContext = Depends(
        require_entitlement(
            "offline_billing_receipts_kot",
            minimum_role=RestaurantRole.MANAGER,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    req_id = body.client_request_id or idempotency_key
    try:
        bill, _payment, created = record_bill_payment(
            session,
            restaurant_id=access.restaurant_id,
            bill_id=bill_id,
            method=body.method,
            amount_minor=body.amount_minor,
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
            reference_code=body.reference_code,
            notes=body.notes,
            client_request_id=req_id,
        )
    except BillingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BillingValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if not created:
        response.status_code = status.HTTP_200_OK
    serialized = serialize_bill_detail(bill)
    _commit_and_publish_bill_order_event(
        request,
        session,
        restaurant_id=access.restaurant_id,
        order_id=bill.order_id,
        bill=bill,
    )
    return serialized


@router.post(
    "/restaurants/{restaurant_id}/bills/{bill_id}/refunds",
    response_model=BillDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_bill_refund(
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    body: RefundCreateRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ent: EntitlementContext = Depends(
        require_entitlement(
            "offline_billing_receipts_kot",
            minimum_role=RestaurantRole.MANAGER,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    req_id = body.client_request_id or idempotency_key
    try:
        bill, _refund, created = refund_bill_payment(
            session,
            restaurant_id=access.restaurant_id,
            bill_id=bill_id,
            payment_record_id=body.payment_record_id,
            amount_minor=body.amount_minor,
            reason=body.reason,
            actor_user_id=access.user.user_id,
            actor_email=access.user.email,
            method=body.method,
            client_request_id=req_id,
        )
    except BillingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BillingValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if not created:
        response.status_code = status.HTTP_200_OK
    serialized = serialize_bill_detail(bill)
    _commit_and_publish_bill_order_event(
        request,
        session,
        restaurant_id=access.restaurant_id,
        order_id=bill.order_id,
        bill=bill,
    )
    return serialized


@router.post(
    "/restaurants/{restaurant_id}/bills/{bill_id}/void",
    response_model=BillDetailResponse,
)
def void_restaurant_bill(
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    body: BillVoidRequest,
    request: Request,
    ent: EntitlementContext = Depends(
        require_entitlement(
            "offline_billing_receipts_kot",
            minimum_role=RestaurantRole.MANAGER,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    try:
        bill = void_bill(
            session,
            restaurant_id=access.restaurant_id,
            bill_id=bill_id,
            actor_email=access.user.email,
            reason=body.reason,
        )
    except BillingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    serialized = serialize_bill_detail(bill)
    _commit_and_publish_bill_order_event(
        request,
        session,
        restaurant_id=access.restaurant_id,
        order_id=bill.order_id,
        bill=bill,
    )
    return serialized


def _load_logo_bytes_safe(request: Request, session: Session, restaurant_id: uuid.UUID) -> bytes | None:
    storage = getattr(request.app.state, "object_storage", None)
    if storage is None:
        return None
    rest = session.get(Restaurant, restaurant_id)
    if rest is None or not rest.logo_storage_key:
        return None
    try:
        data, _ = storage.download_bytes(restaurant_id, rest.logo_storage_key)
        return data
    except Exception:
        return None


def _menu_base_url(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin and origin.startswith(("http://", "https://")):
        return origin.rstrip("/")
    cfg = getattr(request.app.state, "settings", None)
    if cfg and cfg.palate_cors_origins:
        first = cfg.palate_cors_origins.split(",")[0].strip()
        if first.startswith(("http://", "https://")):
            return first.rstrip("/")
    return None


@router.post(
    "/restaurants/{restaurant_id}/bills/{bill_id}/refresh",
    response_model=BillDetailResponse,
)
def refresh_restaurant_draft_bill(
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    body: BillRefreshRequest,
    ent: EntitlementContext = Depends(
        require_entitlement(
            "offline_billing_receipts_kot",
            minimum_role=RestaurantRole.MANAGER,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    try:
        bill = refresh_draft_bill(
            session,
            restaurant_id=access.restaurant_id,
            bill_id=bill_id,
            actor_email=access.user.email,
            discount_minor=body.discount_minor,
            discount_type=body.discount_type,
            discount_bps=body.discount_bps,
            discount_reason=body.discount_reason,
            customer_name=body.customer_name,
        )
    except BillingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BillingValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return serialize_bill_detail(bill)


@router.post(
    "/restaurants/{restaurant_id}/bills/{bill_id}/finalize",
    response_model=BillDetailResponse,
)
def finalize_restaurant_bill(
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    request: Request,
    ent: EntitlementContext = Depends(
        require_entitlement(
            "offline_billing_receipts_kot",
            minimum_role=RestaurantRole.MANAGER,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    try:
        bill = finalize_draft_bill(
            session,
            restaurant_id=access.restaurant_id,
            bill_id=bill_id,
            actor_email=access.user.email,
        )
    except BillingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BillingValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    serialized = serialize_bill_detail(bill)
    _commit_and_publish_bill_order_event(
        request,
        session,
        restaurant_id=access.restaurant_id,
        order_id=bill.order_id,
        bill=bill,
    )
    return serialized


@router.post(
    "/restaurants/{restaurant_id}/bills/{bill_id}/split",
    response_model=BillDetailResponse,
)
def configure_bill_split(
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    body: BillSplitRequest,
    request: Request,
    ent: EntitlementContext = Depends(
        require_entitlement(
            "offline_billing_receipts_kot",
            minimum_role=RestaurantRole.MANAGER,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    try:
        bill = apply_bill_split(
            session,
            restaurant_id=access.restaurant_id,
            bill_id=bill_id,
            actor_email=access.user.email,
            mode=body.mode,
            num_ways=body.num_ways,
            groups=[g.model_dump() for g in body.groups] if body.groups else None,
        )
    except BillingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BillingValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    serialized = serialize_bill_detail(bill)
    if bill.status != "draft":
        _commit_and_publish_bill_order_event(
            request,
            session,
            restaurant_id=access.restaurant_id,
            order_id=bill.order_id,
            bill=bill,
        )
    return serialized


@router.get(
    "/restaurants/{restaurant_id}/bills/{bill_id}/receipt",
    response_model=ReceiptDocument,
)
def read_bill_receipt_json(
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    request: Request,
    response: Response,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    try:
        bill = get_bill_detail(session, restaurant_id=access.restaurant_id, bill_id=bill_id)
    except BillingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return build_receipt_document(
        bill,
        menu_base_url=_menu_base_url(request),
        billing_config=get_billing_config(session, restaurant_id=access.restaurant_id),
    )


@router.get("/restaurants/{restaurant_id}/bills/{bill_id}/receipt.pdf")
def download_bill_receipt_pdf(
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    request: Request,
    paper: Literal["a4", "80mm", "58mm"] = Query(default="80mm"),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    try:
        bill = get_bill_detail(session, restaurant_id=access.restaurant_id, bill_id=bill_id)
    except BillingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    doc = build_receipt_document(
        bill,
        menu_base_url=_menu_base_url(request),
        billing_config=get_billing_config(session, restaurant_id=bill.restaurant_id),
    )
    logo_bytes = _load_logo_bytes_safe(request, session, access.restaurant_id) if doc.restaurant.has_logo else None
    pdf_bytes = render_receipt_pdf(doc, paper=paper, logo_bytes=logo_bytes)
    filename = f"receipt-{bill.bill_number}-{paper}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )


def _resolve_guest_bill_for_order(
    session: Session,
    *,
    slug: str,
    order_id: uuid.UUID,
    order_session_token: str | None,
) -> Bill:
    restaurant = session.scalar(
        select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active")
    )
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    try:
        _validate_order_session(
            session,
            restaurant_id=restaurant.id,
            session_token=order_session_token,
            expected_order_id=order_id,
            allow_closed=True,
        )
    except OrderAuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except OrderForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    bill = session.scalar(
        select(Bill)
        .options(selectinload(Bill.payments), selectinload(Bill.refunds))
        .where(
            Bill.restaurant_id == restaurant.id,
            Bill.order_id == order_id,
            Bill.status.notin_(["void", "draft"]),
        )
    )
    if bill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No finalized receipt is available for this order yet.")
    return bill


@router.get(
    "/public/restaurants/{slug}/orders/{order_id}/receipt",
    response_model=ReceiptDocument,
)
def read_public_order_receipt(
    slug: str,
    order_id: uuid.UUID,
    request: Request,
    response: Response,
    x_palate_order_session: str | None = Header(default=None, alias="X-Palate-Order-Session"),
    session: Session = Depends(get_db_session),
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    bill = _resolve_guest_bill_for_order(
        session, slug=slug, order_id=order_id, order_session_token=x_palate_order_session
    )
    return build_receipt_document(
        bill,
        menu_base_url=_menu_base_url(request),
        billing_config=get_billing_config(session, restaurant_id=bill.restaurant_id),
    )


@router.get("/public/restaurants/{slug}/orders/{order_id}/receipt.pdf")
def download_public_order_receipt_pdf(
    slug: str,
    order_id: uuid.UUID,
    request: Request,
    paper: Literal["a4", "80mm", "58mm"] = Query(default="80mm"),
    x_palate_order_session: str | None = Header(default=None, alias="X-Palate-Order-Session"),
    session: Session = Depends(get_db_session),
):
    bill = _resolve_guest_bill_for_order(
        session, slug=slug, order_id=order_id, order_session_token=x_palate_order_session
    )
    doc = build_receipt_document(
        bill,
        menu_base_url=_menu_base_url(request),
        billing_config=get_billing_config(session, restaurant_id=bill.restaurant_id),
    )
    logo_bytes = _load_logo_bytes_safe(request, session, bill.restaurant_id) if doc.restaurant.has_logo else None
    pdf_bytes = render_receipt_pdf(doc, paper=paper, logo_bytes=logo_bytes)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="receipt-{bill.bill_number}-{paper}.pdf"',
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )
