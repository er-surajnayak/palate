"""Idempotently seed isolated Cafe Stories development data for local mobile preview."""

from __future__ import annotations

from pathlib import Path
import uuid

from dotenv import load_dotenv
from sqlalchemy import select

from backend.app.core.config import get_settings
from backend.app.db.models import Menu, Restaurant, RestaurantMembership, UserProfile
from backend.app.db.session import create_db_engine, create_session_factory, session_scope
from backend.app.schemas.menu import RestaurantMenu
from backend.app.services.persistence import MenuLifecycleService

DEV_EMAIL = "owner@cafestories.local"
DEV_FULL_NAME = "Cafe Stories Owner"
PREVIEW_SLUG = "cafe-stories-dev"
PREVIEW_NAME = "Cafe Stories (Dev Preview)"


def main() -> None:
    load_dotenv(".env")
    cfg = get_settings()
    if not cfg.database_url:
        raise RuntimeError("DATABASE_URL is not configured.")

    engine = create_db_engine(cfg)
    factory = create_session_factory(engine)
    user_id = uuid.uuid5(uuid.NAMESPACE_DNS, DEV_EMAIL)

    fixture_path = Path("datasets/processed/cafe-stories/menu.json")
    if not fixture_path.exists():
        fixture_path = Path("frontend/tests/fixtures/synthetic_menu.json")
    snapshot = RestaurantMenu.model_validate_json(fixture_path.read_text(encoding="utf-8"))

    with session_scope(factory) as session:
        profile = session.get(UserProfile, user_id)
        if profile is None:
            profile = UserProfile(id=user_id, email=DEV_EMAIL, full_name=DEV_FULL_NAME, is_active=True)
            session.add(profile)
            session.flush()

        restaurant = session.scalar(select(Restaurant).where(Restaurant.slug == PREVIEW_SLUG))
        if restaurant is None:
            restaurant = Restaurant(
                name=PREVIEW_NAME,
                slug=PREVIEW_SLUG,
                currency=snapshot.currency,
                timezone="Asia/Kolkata",
                status="active",
            )
            session.add(restaurant)
            session.flush()

        membership = session.scalar(
            select(RestaurantMembership).where(
                RestaurantMembership.restaurant_id == restaurant.id,
                RestaurantMembership.user_id == user_id,
            )
        )
        if membership is None:
            session.add(
                RestaurantMembership(
                    restaurant_id=restaurant.id,
                    user_id=user_id,
                    role="owner",
                )
            )
            session.flush()

        menu = session.scalar(
            select(Menu).where(Menu.restaurant_id == restaurant.id, Menu.name == "Main Menu")
        )
        svc = MenuLifecycleService(session)
        if menu is None:
            menu = svc.create_menu(
                restaurant_id=restaurant.id,
                name="Main Menu",
                actor=DEV_EMAIL,
            )
            snapshot_copy = snapshot.model_copy(
                update={"restaurant_id": str(restaurant.id), "restaurant_name": restaurant.name}
            )
            draft_rev = svc.persist_draft_revision(
                restaurant_id=restaurant.id,
                menu_id=menu.id,
                menu_snapshot=snapshot_copy,
                change_reason="Seed Cafe Stories dev preview",
                actor=DEV_EMAIL,
            )
            approved_rev = svc.review_and_approve_revision(
                restaurant_id=restaurant.id,
                menu_id=menu.id,
                revision_id=draft_rev.id,
                reviewer=DEV_EMAIL,
                allow_unresolved_ambiguities=True,
            )
            svc.publish_revision(
                restaurant_id=restaurant.id,
                menu_id=menu.id,
                revision_id=approved_rev.id,
                actor=DEV_EMAIL,
            )

        print(
            f"Mobile preview seed ready: restaurant={restaurant.slug} "
            f"items={len(snapshot.all_items())} owner={DEV_EMAIL}"
        )

    engine.dispose()


if __name__ == "__main__":
    main()
