"""Idempotently provision the dedicated Chef KDS account in PostgreSQL.

Usage:
    python -m scripts.seed_chef_user
"""

from __future__ import annotations

import os

from backend.app.auth.password_auth import provision_chef_account
from backend.app.core.config import get_settings
from backend.app.db.session import create_db_engine, create_session_factory


def main() -> None:
    email = os.environ.get("PALATE_CHEF_EMAIL", "chef@gmail.com").strip().lower()
    password = os.environ.get("PALATE_CHEF_PASSWORD", "iwillcook")
    full_name = os.environ.get("PALATE_CHEF_FULL_NAME", "Kitchen Chef")

    cfg = get_settings()
    engine = create_db_engine(cfg)
    factory = create_session_factory(engine)
    session = factory()
    try:
        profile = provision_chef_account(
            session,
            email=email,
            password=password,
            full_name=full_name,
        )
        session.commit()
        print(f"Chef account provisioned: id={profile.id} email={profile.email} role={profile.account_role}")
    finally:
        session.close()
        engine.dispose()


if __name__ == "__main__":
    main()
