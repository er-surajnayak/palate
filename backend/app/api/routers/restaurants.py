"""Restaurant onboarding and membership routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.schemas import (
    MembershipResponse,
    RestaurantCreateRequest,
    RestaurantResponse,
    RestaurantUpdateRequest,
)
from backend.app.auth.dependencies import (
    AuthenticatedUser,
    RestaurantAccessContext,
    RestaurantRole,
    get_current_user,
    get_db_session,
    require_restaurant_role,
)
from backend.app.db.models import Restaurant, RestaurantMembership, UserProfile
from backend.app.services.persistence import MenuLifecycleService

router = APIRouter(prefix="/restaurants", tags=["restaurants"])


@router.post("", response_model=RestaurantResponse, status_code=status.HTTP_201_CREATED)
def create_restaurant(
    body: RestaurantCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    if svc.restaurants.get_by_slug(body.slug) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Restaurant slug '{body.slug}' is already taken.",
        )

    restaurant = svc.create_restaurant(
        name=body.name,
        slug=body.slug,
        currency=body.currency,
        timezone_name=body.timezone,
        actor=user.email,
    )
    restaurant.branding_metadata = body.branding_metadata

    membership = RestaurantMembership(
        restaurant_id=restaurant.id,
        user_id=user.user_id,
        role=RestaurantRole.OWNER.value,
    )
    session.add(membership)
    session.flush()

    return RestaurantResponse(
        id=restaurant.id,
        name=restaurant.name,
        slug=restaurant.slug,
        currency=restaurant.currency,
        timezone=restaurant.timezone,
        status=restaurant.status,
        branding_metadata=restaurant.branding_metadata,
        role=RestaurantRole.OWNER.value,
    )


@router.get("", response_model=list[RestaurantResponse])
def list_my_restaurants(
    user: AuthenticatedUser = Depends(get_current_user),
    session: Session = Depends(get_db_session),
):
    stmt = (
        select(Restaurant, RestaurantMembership.role)
        .join(RestaurantMembership, RestaurantMembership.restaurant_id == Restaurant.id)
        .where(RestaurantMembership.user_id == user.user_id)
        .order_by(Restaurant.created_at.asc())
    )
    rows = session.execute(stmt).all()
    return [
        RestaurantResponse(
            id=r.id,
            name=r.name,
            slug=r.slug,
            currency=r.currency,
            timezone=r.timezone,
            status=r.status,
            branding_metadata=r.branding_metadata,
            role=role,
        )
        for r, role in rows
    ]


@router.get("/{restaurant_id}", response_model=RestaurantResponse)
def get_restaurant(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    r = session.get(Restaurant, restaurant_id)
    if r is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    return RestaurantResponse(
        id=r.id,
        name=r.name,
        slug=r.slug,
        currency=r.currency,
        timezone=r.timezone,
        status=r.status,
        branding_metadata=r.branding_metadata,
        role=access.role.value,
    )


@router.patch("/{restaurant_id}", response_model=RestaurantResponse)
def update_restaurant(
    restaurant_id: uuid.UUID,
    body: RestaurantUpdateRequest,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.OWNER)),
    session: Session = Depends(get_db_session),
):
    r = session.get(Restaurant, restaurant_id)
    if r is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    if body.name is not None:
        r.name = body.name
    if body.currency is not None:
        r.currency = body.currency
    if body.timezone is not None:
        r.timezone = body.timezone
    if body.branding_metadata is not None:
        r.branding_metadata = body.branding_metadata
    session.flush()
    return RestaurantResponse(
        id=r.id,
        name=r.name,
        slug=r.slug,
        currency=r.currency,
        timezone=r.timezone,
        status=r.status,
        branding_metadata=r.branding_metadata,
        role=access.role.value,
    )


@router.get("/{restaurant_id}/memberships", response_model=list[MembershipResponse])
def list_memberships(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    stmt = (
        select(RestaurantMembership, UserProfile.email)
        .join(UserProfile, UserProfile.id == RestaurantMembership.user_id)
        .where(RestaurantMembership.restaurant_id == restaurant_id)
    )
    rows = session.execute(stmt).all()
    return [
        MembershipResponse(
            id=m.id,
            restaurant_id=m.restaurant_id,
            user_id=m.user_id,
            email=email,
            role=m.role,
        )
        for m, email in rows
    ]
