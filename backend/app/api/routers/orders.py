"""Customer order placement, Chef KDS (price-free), and Owner Current Orders endpoints + SSE."""

from __future__ import annotations

import asyncio
import json
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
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
from backend.app.db.models import Restaurant, RestaurantMembership
from backend.app.services.orders import (
    InvalidOrderTransitionError,
    OrderEventBroker,
    OrderItemInput,
    OrderNotFoundError,
    OrderValidationError,
    create_public_order,
    list_restaurant_orders,
    serialize_chef_order,
    serialize_owner_order,
    transition_kitchen_order,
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


class ChefOrderResponse(BaseModel):
    """STRICT kitchen projection: zero price, total, currency, discount, tax, or payment fields."""

    id: str
    restaurant_id: str
    order_number: str
    table_number: str
    status: str
    customer_notes: str | None = None
    rejection_reason: str | None = None
    version: int
    created_at: str
    updated_at: str
    preparing_at: str | None = None
    completed_at: str | None = None
    rejected_at: str | None = None
    items: list[ChefOrderItemResponse] = Field(default_factory=list)


class OwnerOrderItemResponse(ChefOrderItemResponse):
    unit_price_minor: int
    line_total_minor: int


class OwnerOrderResponse(ChefOrderResponse):
    currency: str
    total_minor: int
    items: list[OwnerOrderItemResponse] = Field(default_factory=list)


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
        "customer_notes": payload.get("customer_notes"),
        "rejection_reason": payload.get("rejection_reason"),
        "version": payload["version"],
        "created_at": payload["created_at"],
        "updated_at": payload["updated_at"],
        "preparing_at": payload.get("preparing_at"),
        "completed_at": payload.get("completed_at"),
        "rejected_at": payload.get("rejected_at"),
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
            }
            for it in payload.get("items", [])
        ],
    }


# --- Public Customer Order Placement ---


@router.post(
    "/public/restaurants/{slug}/orders",
    response_model=OwnerOrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def place_public_order(
    slug: str,
    body: PublicOrderCreateRequest,
    request: Request,
    session: Session = Depends(get_db_session),
):
    try:
        order, created = create_public_order(
            session,
            slug=slug,
            table_number=body.table_number,
            menu_id=body.menu_id,
            table_code=body.table_code,
            customer_notes=body.customer_notes,
            client_request_id=body.client_request_id,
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
    except OrderValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    owner_payload = serialize_owner_order(order)
    session.commit()
    if created:
        _get_broker(request).publish(
            order.restaurant_id,
            {"event": "order_created", "order": owner_payload},
        )
    return owner_payload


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
    return [serialize_owner_order(o) for o in orders]


@router.get("/restaurants/{restaurant_id}/orders/stream")
async def stream_owner_orders(
    restaurant_id: uuid.UUID,
    request: Request,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    broker = _get_broker(request)
    initial_orders = [
        serialize_owner_order(o)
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
