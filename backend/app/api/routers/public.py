"""Unauthenticated public customer API for published menus only (zero internal data leakage)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.schemas import (
    PublicCategoryResponse,
    PublicMenuItemResponse,
    PublicMenuResponse,
    PublicRestaurantResponse,
    PublicSubcategoryResponse,
)
from backend.app.auth.dependencies import get_db_session
from backend.app.db.models import Menu, MenuRevision, Restaurant
from backend.app.schemas.menu import DietaryType, MenuItem, RestaurantMenu

router = APIRouter(prefix="/public/restaurants", tags=["public"])


def _to_public_item(item: MenuItem) -> PublicMenuItemResponse:
    return PublicMenuItemResponse(
        item_id=item.item_id,
        name=item.original_name,
        description=item.description,
        base_price=item.base_price,
        price_variants=item.price_variants,
        portion_size=item.portion_size,
        dietary_type=item.dietary_type,
        is_combo=item.is_combo,
        combo_components=item.combo_components,
        addon_groups=item.addon_groups,
        ingredients=item.ingredients,
        allergen_info=item.allergen_info,
        availability=item.availability,
    )


def _get_published_restaurant_and_menu(
    slug: str, session: Session
) -> tuple[Restaurant, Menu, RestaurantMenu]:
    restaurant = session.scalar(
        select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active")
    )
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    menu = session.scalar(
        select(Menu)
        .where(
            Menu.restaurant_id == restaurant.id,
            Menu.current_published_revision_id.is_not(None),
            Menu.status == "active",
        )
        .order_by(Menu.created_at.asc())
        .limit(1)
    )
    if menu is None or menu.current_published_revision_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No published menu is currently available for this restaurant.",
        )

    rev = session.get(MenuRevision, menu.current_published_revision_id)
    if rev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Published revision not found.")

    return restaurant, menu, RestaurantMenu.model_validate(rev.snapshot)


@router.get("/{slug}", response_model=PublicRestaurantResponse)
def get_public_restaurant(slug: str, session: Session = Depends(get_db_session)):
    restaurant = session.scalar(
        select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active")
    )
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    return PublicRestaurantResponse(
        name=restaurant.name,
        slug=restaurant.slug,
        currency=restaurant.currency,
        timezone=restaurant.timezone,
        branding_metadata=restaurant.branding_metadata,
    )


@router.get("/{slug}/menu", response_model=PublicMenuResponse)
def get_public_published_menu(slug: str, session: Session = Depends(get_db_session)):
    restaurant, menu, snapshot = _get_published_restaurant_and_menu(slug, session)

    categories: list[PublicCategoryResponse] = []
    for cat in snapshot.categories:
        pub_items = [_to_public_item(i) for i in cat.items if not i.is_archived]
        pub_subs: list[PublicSubcategoryResponse] = []
        for sub in cat.subcategories:
            sub_items = [_to_public_item(i) for i in sub.items if not i.is_archived]
            if sub_items:
                pub_subs.append(
                    PublicSubcategoryResponse(
                        subcategory_id=sub.subcategory_id,
                        name=sub.original_name,
                        items=sub_items,
                    )
                )
        if pub_items or pub_subs:
            categories.append(
                PublicCategoryResponse(
                    category_id=cat.category_id,
                    name=cat.original_name,
                    items=pub_items,
                    subcategories=pub_subs,
                )
            )

    return PublicMenuResponse(
        restaurant=PublicRestaurantResponse(
            name=restaurant.name,
            slug=restaurant.slug,
            currency=restaurant.currency,
            timezone=restaurant.timezone,
            branding_metadata=restaurant.branding_metadata,
        ),
        menu_id=menu.id,
        menu_name=menu.name,
        currency=snapshot.currency,
        categories=categories,
    )


@router.get("/{slug}/menu/items", response_model=list[PublicMenuItemResponse])
def search_public_items(
    slug: str,
    q: str | None = Query(default=None, min_length=1, max_length=100),
    dietary_type: DietaryType | None = Query(default=None),
    category: str | None = Query(default=None, min_length=1, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db_session),
):
    _, _, snapshot = _get_published_restaurant_and_menu(slug, session)
    results: list[PublicMenuItemResponse] = []
    q_lower = q.strip().lower() if q else None
    cat_lower = category.strip().lower() if category else None

    for cat in snapshot.categories:
        if cat_lower and cat_lower not in cat.original_name.lower() and cat_lower not in cat.normalised_name.lower():
            continue
        all_cat_items = list(cat.items) + [i for s in cat.subcategories for i in s.items]
        for item in all_cat_items:
            if item.is_archived:
                continue
            if dietary_type and item.dietary_type != dietary_type:
                continue
            if q_lower and q_lower not in item.original_name.lower() and q_lower not in item.normalised_name.lower():
                continue
            results.append(_to_public_item(item))

    return results[offset : offset + limit]
