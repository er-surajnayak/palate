"""Idempotently provision a restaurant-scoped Kitchen Manager account in PostgreSQL.

All credentials and target restaurant scoping are required via environment variables
(fails closed with no hardcoded defaults and never prints secret values).

Required env vars:
    PALATE_CHEF_EMAIL             Email for the Kitchen Manager account
    PALATE_CHEF_PASSWORD          Password (>= 8 characters)
    PALATE_CHEF_RESTAURANT_ID     UUID of the target restaurant
      OR
    PALATE_CHEF_RESTAURANT_SLUG   Slug of the target active restaurant

Optional env vars:
    PALATE_CHEF_FULL_NAME         Display name (default: "Kitchen Manager")

Usage:
    python -m scripts.seed_chef_user
"""

from __future__ import annotations

import os
import sys
import uuid

from sqlalchemy import select

from backend.app.auth.password_auth import provision_chef_account
from backend.app.core.config import get_settings
from backend.app.db.models import Restaurant
from backend.app.db.session import create_db_engine, create_session_factory


def resolve_seed_inputs(environ: dict[str, str] | os._Environ[str] | None = None) -> tuple[str, str, str, uuid.UUID | None, str | None]:
    """Validate and extract required env vars without exposing secret values."""
    env = os.environ if environ is None else environ
    email = (env.get("PALATE_CHEF_EMAIL") or "").strip().lower()
    password = env.get("PALATE_CHEF_PASSWORD") or ""
    full_name = (env.get("PALATE_CHEF_FULL_NAME") or "Kitchen Manager").strip() or "Kitchen Manager"
    raw_rest_id = (env.get("PALATE_CHEF_RESTAURANT_ID") or "").strip()
    rest_slug = (env.get("PALATE_CHEF_RESTAURANT_SLUG") or "").strip()

    if not email or "@" not in email:
        raise ValueError("PALATE_CHEF_EMAIL is required and must be a valid email address.")
    if not password or len(password) < 8:
        raise ValueError("PALATE_CHEF_PASSWORD is required and must be at least 8 characters.")
    if not raw_rest_id and not rest_slug:
        raise ValueError(
            "Explicit restaurant scope is required: set PALATE_CHEF_RESTAURANT_ID or PALATE_CHEF_RESTAURANT_SLUG."
        )

    rest_id: uuid.UUID | None = None
    if raw_rest_id:
        try:
            rest_id = uuid.UUID(raw_rest_id)
        except ValueError as exc:
            raise ValueError("PALATE_CHEF_RESTAURANT_ID must be a valid UUID.") from exc

    return email, password, full_name, rest_id, (rest_slug or None)


def main() -> None:
    try:
        email, password, full_name, rest_id, rest_slug = resolve_seed_inputs()
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from None

    cfg = get_settings()
    if not cfg.database_url:
        print("ERROR: DATABASE_URL must be set.", file=sys.stderr)
        raise SystemExit(1)

    engine = create_db_engine(cfg)
    factory = create_session_factory(engine)
    session = factory()
    try:
        restaurant: Restaurant | None = None
        if rest_id is not None:
            restaurant = session.get(Restaurant, rest_id)
        elif rest_slug is not None:
            restaurant = session.scalar(
                select(Restaurant).where(Restaurant.slug == rest_slug, Restaurant.status == "active")
            )
        if restaurant is None:
            print("ERROR: Target restaurant not found (or inactive).", file=sys.stderr)
            raise SystemExit(1)

        profile = provision_chef_account(
            session,
            email=email,
            password=password,
            full_name=full_name,
            restaurant_ids=[restaurant.id],
        )
        session.commit()
        print(
            f"Kitchen Manager provisioned: id={profile.id} email={profile.email} "
            f"role={profile.account_role} restaurant_slug={restaurant.slug}"
        )
    except ValueError as exc:
        session.rollback()
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    finally:
        session.close()
        engine.dispose()


if __name__ == "__main__":
    main()
