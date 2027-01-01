"""Guest service requests + manager queue (R52 + U74-U77)."""
from __future__ import annotations
import uuid
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.app.auth.dependencies import RestaurantAccessContext, RestaurantRole, get_db_session, require_restaurant_role
from backend.app.db.models import Restaurant, RestaurantTable, ServiceRequest

router = APIRouter(tags=["service-requests"])
RequestType = Literal["call_waiter", "water", "bill", "clean_table", "custom"]
RequestStatus = Literal["new", "acknowledged", "done"]

class ServiceRequestCreate(BaseModel):
    table_id: uuid.UUID | None = None
    session_id: str = Field(..., min_length=1, max_length=128)
    type: RequestType
    note: str | None = Field(default=None, max_length=500)

class ServiceRequestPatch(BaseModel):
    status: Literal["acknowledged", "done"]

class ServiceRequestResponse(BaseModel):
    id: str
    restaurant_id: str
    table_id: str | None = None
    table_name: str | None = None
    session_id: str
    type: str
    note: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime

def _restaurant(session: Session, restaurant_id: str) -> Restaurant:
    restaurant = None
    try:
        restaurant = session.get(Restaurant, uuid.UUID(restaurant_id))
    except ValueError:
        restaurant = session.scalar(select(Restaurant).where(Restaurant.slug == restaurant_id))
    if restaurant is None or restaurant.status != "active":
        raise HTTPException(status_code=404, detail="Restaurant not found")
    return restaurant

def _serialize(session: Session, item: ServiceRequest) -> ServiceRequestResponse:
    table = session.get(RestaurantTable, item.table_id) if item.table_id else None
    return ServiceRequestResponse(id=str(item.id), restaurant_id=str(item.restaurant_id), table_id=str(item.table_id) if item.table_id else None, table_name=table.name if table else None, session_id=item.session_id, type=item.type, note=item.note, status=item.status, created_at=item.created_at, updated_at=item.updated_at)

@router.post("/restaurants/{restaurant_id}/service-requests", response_model=ServiceRequestResponse, status_code=status.HTTP_201_CREATED)
def create_service_request(restaurant_id: str, payload: ServiceRequestCreate, session: Session = Depends(get_db_session)):
    restaurant = _restaurant(session, restaurant_id)
    if payload.table_id:
        table = session.get(RestaurantTable, payload.table_id)
        if table is None or table.restaurant_id != restaurant.id or table.is_archived or table.status != "active":
            raise HTTPException(status_code=422, detail="Invalid table")
    if payload.type == "custom" and not (payload.note or "").strip():
        raise HTTPException(status_code=422, detail="Custom request needs a note")
    item = ServiceRequest(restaurant_id=restaurant.id, table_id=payload.table_id, session_id=payload.session_id, type=payload.type, note=(payload.note or "").strip() or None, status="new")
    session.add(item); session.commit(); session.refresh(item)
    return _serialize(session, item)

@router.get("/restaurants/{restaurant_id}/service-requests/{request_id}", response_model=ServiceRequestResponse)
def get_service_request(restaurant_id: str, request_id: uuid.UUID, session_id: str = Query(..., min_length=1, max_length=128), session: Session = Depends(get_db_session)):
    restaurant = _restaurant(session, restaurant_id)
    item = session.get(ServiceRequest, request_id)
    if item is None or item.restaurant_id != restaurant.id or item.session_id != session_id:
        raise HTTPException(status_code=404, detail="Service request not found")
    return _serialize(session, item)

@router.get("/restaurants/{restaurant_id}/service-requests", response_model=list[ServiceRequestResponse])
def list_service_requests(restaurant_id: uuid.UUID, status_filter: RequestStatus | None = Query(default=None, alias="status"), access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)), session: Session = Depends(get_db_session)):
    stmt = select(ServiceRequest).where(ServiceRequest.restaurant_id == restaurant_id)
    if status_filter:
        stmt = stmt.where(ServiceRequest.status == status_filter)
    items = session.scalars(stmt.order_by(ServiceRequest.created_at.desc()).limit(200)).all()
    return [_serialize(session, item) for item in items]

@router.patch("/restaurants/{restaurant_id}/service-requests/{request_id}", response_model=ServiceRequestResponse)
def update_service_request(restaurant_id: uuid.UUID, request_id: uuid.UUID, payload: ServiceRequestPatch, access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)), session: Session = Depends(get_db_session)):
    item = session.get(ServiceRequest, request_id)
    if item is None or item.restaurant_id != restaurant_id:
        raise HTTPException(status_code=404, detail="Service request not found")
    if item.status == "done" and payload.status != "done":
        raise HTTPException(status_code=409, detail="Completed request cannot be reopened")
    item.status = payload.status
    session.commit(); session.refresh(item)
    return _serialize(session, item)
