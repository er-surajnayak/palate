"""Customer running orders, Chef KDS (price-free), and Owner Current Orders endpoints + SSE.

Slice A2.1 expiry gating: every order *write* (guest placement/close, chef
KDS transitions, owner close) requires the ``live_guest_ordering_kds``
entitlement on a write-entitled subscription (trialing/active/past-due, or
canceled inside its access period). Expired/suspended subscriptions get the
standard A2 ``403`` entitlement payload (``TRIAL_EXPIRED`` /
``SUBSCRIPTION_SUSPENDED`` / ``SUBSCRIPTION_CANCELED`` /
``FEATURE_NOT_ENTITLED``). All order *reads* (active order, owner/chef
lists, SSE streams, KOT PDF export) and the public guest menu stay available
in read-only mode.
"""

from __future__ import annotations

import asyncio
import json
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import (
    AuthenticatedUser,
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_chef_restaurant_access,
    require_chef_user,
    require_restaurant_role,
)
from backend.app.db.models import Bill, ConversationSession, Order, Restaurant, RestaurantBillingConfig, RestaurantMembership, RestaurantTable
from backend.app.services.billing import ensure_finalized_bill_for_order
from backend.app.services.receipts import build_kot_document, render_kot_pdf
from backend.app.services.orders import (
    InvalidOrderTransitionError,
    OrderAuthError,
    OrderEventBroker,
    OrderForbiddenError,
    OrderItemInput,
    OrderNotFoundError,
    OrderValidationError,
    close_order,
    create_public_order,
    get_active_table_order,
    list_restaurant_orders,
    normalize_table_key,
    serialize_chef_order,
    serialize_owner_order,
    transition_kitchen_order,
    transition_kitchen_order_item,
)
from backend.app.services.orders.service import _validate_order_session
from backend.app.services.subscriptions import (
    EntitlementContext,
    enforce_public_restaurant_entitlement,
    enforce_restaurant_entitlement,
    require_entitlement,
)

router = APIRouter(tags=["orders"])


# --- Request / Response Schemas ---


class PublicOrderItemRequest(BaseModel):
    item_id: str = Field(..., min_length=1, max_length=128)
    quantity: int = Field(..., ge=1, le=50)
    variant_id: str | None = Field(default=None, max_length=128)
    addon_ids: list[str] = Field(default_factory=list)
    combo_selections: dict[str, list[str]] = Field(default_factory=dict)
    specifications: str | None = Field(default=None, max_length=1000)


class PublicOrderCreateRequest(BaseModel):
    table_number: str = Field(..., min_length=1, max_length=64)
    menu_id: uuid.UUID | None = None
    table_code: str | None = Field(default=None, max_length=64)
    customer_notes: str | None = Field(default=None, max_length=1000)
    client_request_id: str | None = Field(default=None, max_length=128)
    items: list[PublicOrderItemRequest] = Field(..., min_length=1, max_length=50)


class PublicOrderCloseRequest(BaseModel):
    table_number: str | None = Field(default=None, max_length=64)
    table_code: str | None = Field(default=None, max_length=64)


class ChefOrderItemResponse(BaseModel):
    """STRICT kitchen projection: zero price, total, discount, tax, or payment fields."""

    id: str
    item_id: str
    item_name: str
    quantity: int
    variant_label: str | None = None
    addon_labels: list[str] = Field(default_factory=list)
    combo_labels: list[str] = Field(default_factory=list)
    specifications: str | None = None
    status: str
    created_at: str
    updated_at: str
    preparing_at: str | None = None
    completed_at: str | None = None
    rejected_at: str | None = None
    rejection_reason: str | None = None


class ChefOrderResponse(BaseModel):
    """STRICT kitchen projection: zero price, total, currency, discount, tax, or payment fields."""

    id: str
    restaurant_id: str
    order_number: str
    table_number: str
    status: str
    is_active: bool
    customer_notes: str | None = None
    rejection_reason: str | None = None
    version: int
    created_at: str
    updated_at: str
    preparing_at: str | None = None
    completed_at: str | None = None
    rejected_at: str | None = None
    closed_at: str | None = None
    closed_by: str | None = None
    items: list[ChefOrderItemResponse] = Field(default_factory=list)


class OwnerOrderItemResponse(ChefOrderItemResponse):
    unit_price_minor: int
    line_total_minor: int


class OwnerOrderResponse(ChefOrderResponse):
    currency: str
    total_minor: int
    items: list[OwnerOrderItemResponse] = Field(default_factory=list)
    bill_id: str | None = None
    bill_number: str | None = None
    bill_status: str | None = None
    bill_grand_total_minor: int | None = None
    bill_paid_minor: int = 0


class ChefStatusActionRequest(BaseModel):
    action: Literal["preparing", "complete", "reject"]
    rejection_reason: str | None = Field(default=None, max_length=500)


class ChefRestaurantSummary(BaseModel):
    id: str
    name: str
    slug: str


def _get_broker(request: Request) -> OrderEventBroker:
    broker = getattr(request.app.state, "order_broker", None)
    if broker is None:
        broker = OrderEventBroker()
        request.app.state.order_broker = broker
    return broker


def _format_sse(event_name: str, data: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data)}\n\n"


def _strip_owner_fields(payload: dict) -> dict:
    """Guarantee financial fields never leak into Chef SSE events."""
    return {
        "id": payload["id"],
        "restaurant_id": payload["restaurant_id"],
        "order_number": payload["order_number"],
        "table_number": payload["table_number"],
        "status": payload["status"],
        "is_active": payload.get("is_active", False),
        "customer_notes": payload.get("customer_notes"),
        "rejection_reason": payload.get("rejection_reason"),
        "version": payload["version"],
        "created_at": payload["created_at"],
        "updated_at": payload["updated_at"],
        "preparing_at": payload.get("preparing_at"),
        "completed_at": payload.get("completed_at"),
        "rejected_at": payload.get("rejected_at"),
        "closed_at": payload.get("closed_at"),
        "closed_by": payload.get("closed_by"),
        "items": [
            {
                "id": it["id"],
                "item_id": it["item_id"],
                "item_name": it["item_name"],
                "quantity": it["quantity"],
                "variant_label": it.get("variant_label"),
                "addon_labels": list(it.get("addon_labels") or []),
                "combo_labels": list(it.get("combo_labels") or []),
                "specifications": it.get("specifications"),
                "status": it.get("status", "pending"),
                "created_at": it.get("created_at", payload["created_at"]),
                "updated_at": it.get("updated_at", payload["updated_at"]),
                "preparing_at": it.get("preparing_at"),
                "completed_at": it.get("completed_at"),
                "rejected_at": it.get("rejected_at"),
                "rejection_reason": it.get("rejection_reason"),
            }
            for it in payload.get("items", [])
        ],
    }


def _filter_guest_order_payload(payload: dict) -> dict:
    """Ensure draft or void bill details never leak or auto-trigger a guest receipt."""
    filtered = dict(payload)
    if filtered.get("bill_status") in {"draft", "void"}:
        filtered["bill_id"] = None
        filtered["bill_number"] = None
        filtered["bill_status"] = None
        filtered["bill_grand_total_minor"] = None
        filtered["bill_paid_minor"] = 0
    return filtered


ORDER_SESSION_HEADER = "X-Palate-Order-Session"

_NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate",
    "Pragma": "no-cache",
    "Referrer-Policy": "no-referrer",
}


def _apply_no_store(response: Response) -> None:
    for key, value in _NO_STORE_HEADERS.items():
        response.headers[key] = value


def _enforce_guest_ordering_entitlement(session: Session, request: Request, slug: str) -> None:
    """Gate a public guest ordering write on the restaurant subscription (A2.1).

    Unknown/inactive slug: return silently so the order service raises its
    existing 404 (same pattern as Ask Palate conversations). A known
    restaurant with no linked subscription fails closed with
    ``403 SUBSCRIPTION_REQUIRED`` via the A2 resolver.
    """
    restaurant = session.scalar(
        select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active")
    )
    if restaurant is None:
        return
    enforce_public_restaurant_entitlement(
        session, request, restaurant, "live_guest_ordering_kds"
    )


def _enforce_chef_ordering_entitlement(
    session: Session, request: Request, restaurant_id: uuid.UUID
) -> None:
    """Gate a chef/KDS order write on the restaurant subscription (A2.1).

    Chef auth is separate from ``require_restaurant_role``, so entitlement is
    enforced explicitly after chef access has been verified.
    """
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    enforce_restaurant_entitlement(session, request, restaurant, "live_guest_ordering_kds")


def _resolve_public_expected_table_key(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    table_number: str | None,
    table_code: str | None,
) -> str:
    clean_table = table_number.strip() if table_number and table_number.strip() else ""
    if table_code is not None and table_code.strip():
        resolved_table = session.scalar(
            select(RestaurantTable).where(
                RestaurantTable.restaurant_id == restaurant_id,
                RestaurantTable.public_code == table_code.strip(),
                RestaurantTable.is_archived.is_(False),
                RestaurantTable.status == "active",
            )
        )
        if resolved_table is None:
            raise OrderValidationError("Invalid or inactive table code.")
        clean_table = resolved_table.name
    if not clean_table:
        raise OrderValidationError("Table number or table code is required to close an order.")
    return normalize_table_key(clean_table)


# --- Public Customer Order Placement, Active Lookup & Closure ---


@router.post(
    "/public/restaurants/{slug}/orders",
    response_model=OwnerOrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def place_public_order(
    slug: str,
    body: PublicOrderCreateRequest,
    request: Request,
    response: Response,
    x_palate_order_session: str | None = Header(default=None, alias=ORDER_SESSION_HEADER),
    x_palate_session_token: str | None = Header(default=None, alias="X-Palate-Session-Token"),
    session: Session = Depends(get_db_session),
):
    _apply_no_store(response)
    _enforce_guest_ordering_entitlement(session, request, slug)
    try:
        order, event_type, issued_token = create_public_order(
            session,
            slug=slug,
            table_number=body.table_number,
            menu_id=body.menu_id,
            table_code=body.table_code,
            customer_notes=body.customer_notes,
            client_request_id=body.client_request_id,
            session_token=x_palate_order_session,
            items=[
                OrderItemInput(
                    item_id=it.item_id,
                    quantity=it.quantity,
                    variant_id=it.variant_id,
                    addon_ids=it.addon_ids,
                    combo_selections=it.combo_selections,
                    specifications=it.specifications,
                )
                for it in body.items
            ],
        )
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OrderAuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except OrderForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except OrderValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    owner_payload = serialize_owner_order(order)
    # Track legitimate Ask Palate order conversion if guest shares an active conversation token
    if event_type is not None and x_palate_session_token and x_palate_session_token.strip():
        try:
            with session.begin_nested():
                conv = session.scalar(
                    select(ConversationSession).where(
                        ConversationSession.session_token == x_palate_session_token.strip(),
                        ConversationSession.restaurant_id == order.restaurant_id,
                    )
                )
                if conv is not None:
                    rec_ids = {
                        str(r.get("item_id"))
                        for r in (conv.last_recommendations or [])
                        if isinstance(r, dict) and r.get("item_id")
                    }
                    matched = [it.item_id for it in body.items if it.item_id in rec_ids]
                    if matched:
                        from backend.app.services.analytics.ai_telemetry import record_ai_event

                        record_ai_event(
                            session,
                            restaurant_id=order.restaurant_id,
                            menu_id=conv.menu_id,
                            session_id=conv.id,
                            order_id=order.id,
                            event_type="order_conversion",
                            accepted_item_id=matched[0],
                            recommended_item_ids=matched,
                        )
        except Exception:
            pass
    session.commit()
    if issued_token is not None:
        response.headers[ORDER_SESSION_HEADER] = issued_token
    if event_type is not None:
        _get_broker(request).publish(
            order.restaurant_id,
            {"event": event_type, "order": owner_payload},
        )
    return owner_payload


@router.get(
    "/public/restaurants/{slug}/orders/active",
    response_model=OwnerOrderResponse | None,
)
def read_public_active_order(
    slug: str,
    response: Response,
    table_number: str | None = Query(default=None, max_length=64),
    table_code: str | None = Query(default=None, max_length=64),
    x_palate_order_session: str | None = Header(default=None, alias=ORDER_SESSION_HEADER),
    session: Session = Depends(get_db_session),
):
    _apply_no_store(response)
    try:
        order = get_active_table_order(
            session,
            slug=slug,
            session_token=x_palate_order_session,
            table_number=table_number,
            table_code=table_code,
        )
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OrderAuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except OrderForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except OrderValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if order is None:
        return None
    payload = serialize_owner_order(order)
    bill = session.scalar(
        select(Bill).where(
            Bill.restaurant_id == order.restaurant_id,
            Bill.order_id == order.id,
            Bill.status.notin_(["void", "draft"]),
        )
    )
    if bill is not None:
        payload["bill_id"] = str(bill.id)
        payload["bill_number"] = bill.bill_number
        payload["bill_status"] = bill.status
        payload["bill_grand_total_minor"] = bill.grand_total_minor
        payload["bill_paid_minor"] = bill.paid_minor
    return payload


@router.post(
    "/public/restaurants/{slug}/orders/{order_id}/close",
    response_model=OwnerOrderResponse,
)
def close_public_order(
    slug: str,
    order_id: uuid.UUID,
    body: PublicOrderCloseRequest,
    request: Request,
    response: Response,
    x_palate_order_session: str | None = Header(default=None, alias=ORDER_SESSION_HEADER),
    session: Session = Depends(get_db_session),
):
    _apply_no_store(response)
    restaurant = session.scalar(
        select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active")
    )
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    enforce_public_restaurant_entitlement(
        session, request, restaurant, "live_guest_ordering_kds"
    )

    try:
        expected_table_key: str | None = None
        if (body.table_code is not None and body.table_code.strip()) or (
            body.table_number is not None and body.table_number.strip()
        ):
            expected_table_key = _resolve_public_expected_table_key(
                session,
                restaurant_id=restaurant.id,
                table_number=body.table_number,
                table_code=body.table_code,
            )
        order, did_close = close_order(
            session,
            restaurant_id=restaurant.id,
            order_id=order_id,
            actor="customer",
            expected_table_key=expected_table_key,
            session_token=x_palate_order_session,
            require_session_token=True,
        )
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OrderAuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except OrderForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except OrderValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if did_close and order.status == "closed":
        ensure_finalized_bill_for_order(
            session,
            restaurant_id=restaurant.id,
            order_id=order.id,
            actor_email="customer",
        )
    owner_payload = _attach_bill_summaries(
        session, restaurant.id, [serialize_owner_order(order)]
    )[0]
    session.commit()
    if did_close:
        _get_broker(request).publish(
            restaurant.id,
            {"event": "order_updated", "order": owner_payload},
        )
    return _filter_guest_order_payload(owner_payload)


@router.get("/public/restaurants/{slug}/orders/{order_id}/stream")
async def stream_public_order(
    slug: str,
    order_id: uuid.UUID,
    request: Request,
    x_palate_order_session: str | None = Header(default=None, alias=ORDER_SESSION_HEADER),
    session: Session = Depends(get_db_session),
):
    restaurant = session.scalar(
        select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active")
    )
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    try:
        order = _validate_order_session(
            session,
            restaurant_id=restaurant.id,
            session_token=x_palate_order_session,
            expected_order_id=order_id,
            allow_closed=True,
        )
    except OrderAuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except OrderForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    broker = _get_broker(request)
    initial_payload = _filter_guest_order_payload(
        _attach_bill_summaries(session, restaurant.id, [serialize_owner_order(order)])[0]
    )
    target_order_id = str(order_id)
    queue = broker.subscribe(restaurant.id)

    async def event_gen():
        try:
            yield _format_sse("snapshot", {"order": initial_payload})
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    ord_payload = msg.get("order")
                    if isinstance(ord_payload, dict) and ord_payload.get("id") == target_order_id:
                        yield _format_sse(
                            "order_updated",
                            {"order": _filter_guest_order_payload(ord_payload)},
                        )
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            broker.unsubscribe(restaurant.id, queue)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no",
            "Referrer-Policy": "no-referrer",
        },
    )


# --- Chef-Only Kitchen Endpoints (STRICTLY price-free) ---


@router.get("/chef/restaurants", response_model=list[ChefRestaurantSummary])
def list_chef_restaurants(
    user: AuthenticatedUser = Depends(require_chef_user),
    session: Session = Depends(get_db_session),
):
    rows = session.execute(
        select(Restaurant)
        .join(RestaurantMembership, RestaurantMembership.restaurant_id == Restaurant.id)
        .where(
            RestaurantMembership.user_id == user.user_id,
            RestaurantMembership.role == RestaurantRole.CHEF.value,
            Restaurant.status == "active",
        )
        .order_by(Restaurant.created_at.asc())
    ).scalars().all()
    return [ChefRestaurantSummary(id=str(r.id), name=r.name, slug=r.slug) for r in rows]


@router.get("/chef/restaurants/{restaurant_id}/orders", response_model=list[ChefOrderResponse])
def get_chef_orders(
    restaurant_id: uuid.UUID,
    status_filter: str | None = Query(default=None, alias="status"),
    access: RestaurantAccessContext = Depends(require_chef_restaurant_access),
    session: Session = Depends(get_db_session),
):
    orders = list_restaurant_orders(
        session, restaurant_id=access.restaurant_id, status_filter=status_filter
    )
    return [serialize_chef_order(o) for o in orders]


@router.post(
    "/chef/restaurants/{restaurant_id}/orders/{order_id}/status",
    response_model=ChefOrderResponse,
)
def update_chef_order_status(
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    body: ChefStatusActionRequest,
    request: Request,
    access: RestaurantAccessContext = Depends(require_chef_restaurant_access),
    session: Session = Depends(get_db_session),
):
    _enforce_chef_ordering_entitlement(session, request, access.restaurant_id)
    try:
        order = transition_kitchen_order(
            session,
            restaurant_id=access.restaurant_id,
            order_id=order_id,
            action=body.action,
            actor_email=access.user.email,
            rejection_reason=body.rejection_reason,
        )
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OrderValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InvalidOrderTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    owner_payload = serialize_owner_order(order)
    chef_payload = serialize_chef_order(order)
    session.commit()
    _get_broker(request).publish(
        access.restaurant_id,
        {"event": "order_updated", "order": owner_payload},
    )
    return chef_payload


@router.post(
    "/chef/restaurants/{restaurant_id}/orders/{order_id}/items/{item_id}/status",
    response_model=ChefOrderResponse,
)
def update_chef_order_item_status(
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    item_id: uuid.UUID,
    body: ChefStatusActionRequest,
    request: Request,
    access: RestaurantAccessContext = Depends(require_chef_restaurant_access),
    session: Session = Depends(get_db_session),
):
    _enforce_chef_ordering_entitlement(session, request, access.restaurant_id)
    try:
        order = transition_kitchen_order_item(
            session,
            restaurant_id=access.restaurant_id,
            order_id=order_id,
            order_item_id=item_id,
            action=body.action,
            actor_email=access.user.email,
            rejection_reason=body.rejection_reason,
        )
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OrderValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InvalidOrderTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    owner_payload = serialize_owner_order(order)
    chef_payload = serialize_chef_order(order)
    session.commit()
    _get_broker(request).publish(
        access.restaurant_id,
        {"event": "order_updated", "order": owner_payload},
    )
    return chef_payload


@router.get("/chef/restaurants/{restaurant_id}/orders/stream")
async def stream_chef_orders(
    restaurant_id: uuid.UUID,
    request: Request,
    access: RestaurantAccessContext = Depends(require_chef_restaurant_access),
    session: Session = Depends(get_db_session),
):
    broker = _get_broker(request)
    initial_orders = [
        serialize_chef_order(o)
        for o in list_restaurant_orders(session, restaurant_id=access.restaurant_id)
    ]
    queue = broker.subscribe(access.restaurant_id)

    async def event_gen():
        try:
            yield _format_sse("snapshot", {"orders": initial_orders})
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield _format_sse(
                        msg["event"],
                        {"order": _strip_owner_fields(msg["order"])},
                    )
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            broker.unsubscribe(access.restaurant_id, queue)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- Owner / Staff Current Orders Endpoints (Chef blocked with 403 via require_restaurant_role) ---


def _attach_bill_summaries(
    session: Session,
    restaurant_id: uuid.UUID,
    payloads: list[dict],
) -> list[dict]:
    """Attach active non-void Bill summary fields to OwnerOrderResponse dicts only (never KDS)."""
    if not payloads:
        return payloads
    order_ids = [uuid.UUID(p["id"]) for p in payloads]
    bills = session.scalars(
        select(Bill).where(
            Bill.restaurant_id == restaurant_id,
            Bill.order_id.in_(order_ids),
            Bill.status != "void",
        )
    ).all()
    by_order = {str(b.order_id): b for b in bills}
    for payload in payloads:
        bill = by_order.get(payload["id"])
        if bill is not None:
            payload["bill_id"] = str(bill.id)
            payload["bill_number"] = bill.bill_number
            payload["bill_status"] = bill.status
            payload["bill_grand_total_minor"] = bill.grand_total_minor
            payload["bill_paid_minor"] = bill.paid_minor
    return payloads


@router.get("/restaurants/{restaurant_id}/orders", response_model=list[OwnerOrderResponse])
def get_owner_orders(
    restaurant_id: uuid.UUID,
    status_filter: str | None = Query(default=None, alias="status"),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    orders = list_restaurant_orders(
        session, restaurant_id=access.restaurant_id, status_filter=status_filter
    )
    payloads = [serialize_owner_order(o) for o in orders]
    return _attach_bill_summaries(session, access.restaurant_id, payloads)


@router.post(
    "/restaurants/{restaurant_id}/orders/{order_id}/close",
    response_model=OwnerOrderResponse,
)
def close_owner_order(
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    request: Request,
    ent: EntitlementContext = Depends(
        require_entitlement(
            "live_guest_ordering_kds",
            minimum_role=RestaurantRole.STAFF,
            allow_read_only_on_expired=False,
        )
    ),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    try:
        order, did_close = close_order(
            session,
            restaurant_id=access.restaurant_id,
            order_id=order_id,
            actor=access.user.email,
        )
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OrderValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if did_close and order.status == "closed":
        ensure_finalized_bill_for_order(
            session,
            restaurant_id=access.restaurant_id,
            order_id=order.id,
            actor_email=access.user.email,
        )
    owner_payload = _attach_bill_summaries(
        session, access.restaurant_id, [serialize_owner_order(order)]
    )[0]
    session.commit()
    if did_close:
        _get_broker(request).publish(
            access.restaurant_id,
            {"event": "order_updated", "order": owner_payload},
        )
    return owner_payload


@router.get("/restaurants/{restaurant_id}/orders/stream")
async def stream_owner_orders(
    restaurant_id: uuid.UUID,
    request: Request,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    broker = _get_broker(request)
    initial_orders = _attach_bill_summaries(
        session,
        access.restaurant_id,
        [
            serialize_owner_order(o)
            for o in list_restaurant_orders(session, restaurant_id=access.restaurant_id)
        ],
    )
    queue = broker.subscribe(access.restaurant_id)

    async def event_gen():
        try:
            yield _format_sse("snapshot", {"orders": initial_orders})
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield _format_sse(msg["event"], {"order": msg["order"]})
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            broker.unsubscribe(access.restaurant_id, queue)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _render_kot_response(session: Session, restaurant_id: uuid.UUID, order_id: uuid.UUID, paper: Literal["80mm", "58mm"]) -> Response:
    from sqlalchemy.orm import selectinload

    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order_id, Order.restaurant_id == restaurant_id)
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    rest = session.get(Restaurant, restaurant_id)
    cfg = session.scalar(
        select(RestaurantBillingConfig).where(RestaurantBillingConfig.restaurant_id == restaurant_id)
    )
    kot = build_kot_document(
        order,
        restaurant_name=rest.name if rest else "Restaurant",
        kot_header=cfg.kot_header if cfg else None,
        timezone_name=rest.timezone if rest else "Asia/Kolkata",
    )
    pdf_bytes = render_kot_pdf(kot, paper=paper)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="kot-{order.order_number}-{paper}.pdf"',
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )


@router.get("/chef/restaurants/{restaurant_id}/orders/{order_id}/kot.pdf")
def download_chef_kot_pdf(
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    paper: Literal["80mm", "58mm"] = Query(default="80mm"),
    access: RestaurantAccessContext = Depends(require_chef_restaurant_access),
    session: Session = Depends(get_db_session),
):
    return _render_kot_response(session, access.restaurant_id, order_id, paper)


@router.get("/restaurants/{restaurant_id}/orders/{order_id}/kot.pdf")
def download_manager_kot_pdf(
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    paper: Literal["80mm", "58mm"] = Query(default="80mm"),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    return _render_kot_response(session, access.restaurant_id, order_id, paper)
