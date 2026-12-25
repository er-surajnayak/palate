"""End-to-end backend tests for Chef KDS auth, strict RBAC, orders lifecycle, and real-time broker."""

from __future__ import annotations

import asyncio
from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from alembic import command
from alembic.config import Config
from backend.app.api.main import create_app
from backend.app.auth.dev_auth import DevAuthManager
from backend.app.auth.password_auth import provision_chef_account, verify_password
from backend.app.core.config import Settings
from backend.app.db.models import Restaurant, RestaurantMembership, UserProfile
from backend.app.schemas.menu import (
    AvailabilityStatus,
    DietaryType,
    MenuCategory,
    MenuItem,
    RestaurantMenu,
    SourceReference,
)
from backend.app.services.orders import OrderEventBroker
from backend.app.services.persistence import MenuLifecycleService


def _test_db_url() -> str:
    return Settings().test_database_url


def _migrate_and_session():
    db_url = _test_db_url()
    if not db_url:
        pytest.skip("TEST_DATABASE_URL is not configured.")
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = create_engine(db_url, pool_pre_ping=True)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, factory


def _seed_restaurant_and_chef(session):
    suffix = uuid.uuid4().hex[:8]
    owner_id = uuid.uuid4()
    owner_email = f"owner-{suffix}@palate.local"
    session.add(UserProfile(id=owner_id, email=owner_email, full_name="Owner", account_role="standard"))
    session.flush()

    svc = MenuLifecycleService(session)
    rest = svc.create_restaurant(
        name=f"KDS Bistro {suffix}",
        slug=f"kds-bistro-{suffix}",
        currency="INR",
        actor=owner_email,
    )
    session.add(RestaurantMembership(restaurant_id=rest.id, user_id=owner_id, role="owner"))
    menu = svc.create_menu(restaurant_id=rest.id, name="Main Menu", actor=owner_email)

    snapshot = RestaurantMenu(
        restaurant_id=str(rest.id),
        restaurant_name=rest.name,
        currency="INR",
        categories=[
            MenuCategory(
                category_id="cat-main",
                original_name="Mains",
                normalised_name="mains",
                items=[
                    MenuItem(
                        item_id="dosa-1",
                        original_name="Masala Dosa",
                        normalised_name="masala dosa",
                        base_price=Decimal("120.00"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=SourceReference(image_filename="seed.json", page_number=1),
                    ),
                    MenuItem(
                        item_id="biryani-1",
                        original_name="Paneer Biryani",
                        normalised_name="paneer biryani",
                        base_price=Decimal("300.00"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=SourceReference(image_filename="seed.json", page_number=1),
                    ),
                    MenuItem(
                        item_id="soldout-1",
                        original_name="Sold Out Special",
                        normalised_name="sold out special",
                        base_price=Decimal("200.00"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.UNAVAILABLE,
                        source=SourceReference(image_filename="seed.json", page_number=1),
                    ),
                ],
            )
        ],
    )
    draft_rev = svc.persist_draft_revision(
        restaurant_id=rest.id,
        menu_id=menu.id,
        menu_snapshot=snapshot,
        change_reason="Seed KDS test menu",
        actor=owner_email,
    )
    approved_rev = svc.review_and_approve_revision(
        restaurant_id=rest.id,
        menu_id=menu.id,
        revision_id=draft_rev.id,
        reviewer=owner_email,
        allow_unresolved_ambiguities=True,
    )
    svc.publish_revision(
        restaurant_id=rest.id,
        menu_id=menu.id,
        revision_id=approved_rev.id,
        actor=owner_email,
    )

    chef_email = f"chef-{suffix}@gmail.com"
    chef = provision_chef_account(
        session,
        email=chef_email,
        password="iwillcook",
        full_name="Kitchen Chef",
        restaurant_ids=[rest.id],
    )
    session.commit()
    return rest, menu, owner_id, owner_email, chef, chef_email


def test_chef_auth_rbac_order_lifecycle_and_privacy():
    engine, factory = _migrate_and_session()
    session = factory()
    try:
        rest, menu, owner_id, owner_email, chef, chef_email = _seed_restaurant_and_chef(session)
        assert chef.password_hash is not None
        assert "iwillcook" not in chef.password_hash
        assert verify_password("iwillcook", chef.password_hash) is True
        assert verify_password("wrong", chef.password_hash) is False

        dev_mgr = DevAuthManager()
        app = create_app(
            settings=Settings(PALATE_ENV="local", PALATE_ENABLE_DEV_AUTH=True),
            token_verifier=dev_mgr,
            session_factory=factory,
        )
        app.state.dev_auth_manager = dev_mgr
        client = TestClient(app)

        # 1. Invalid chef password rejected
        r_bad = client.post("/api/v1/auth/chef-login", json={"email": chef_email, "password": "wrong"})
        assert r_bad.status_code == 401

        # 2. Owner account cannot authenticate via chef-login
        r_owner_on_chef = client.post("/api/v1/auth/chef-login", json={"email": owner_email, "password": "iwillcook"})
        assert r_owner_on_chef.status_code == 401

        # 3. Chef cannot bypass password via dev-login
        r_dev_chef = client.post("/api/v1/auth/dev-login", json={"email": chef_email})
        assert r_dev_chef.status_code == 403

        # 4. Valid chef login succeeds
        r_login = client.post("/api/v1/auth/chef-login", json={"email": chef_email, "password": "iwillcook"})
        assert r_login.status_code == 200
        chef_token = r_login.json()["access_token"]
        assert r_login.json()["user"]["account_role"] == "chef"
        chef_hdr = {"Authorization": f"Bearer {chef_token}"}

        owner_token = dev_mgr.issue_token(email=owner_email, full_name="Owner", user_id=owner_id)["access_token"]
        owner_hdr = {"Authorization": f"Bearer {owner_token}"}

        # 5. Strict RBAC: Chef blocked from ALL owner endpoints with 403
        for method, path in [
            ("GET", "/api/v1/restaurants"),
            ("GET", f"/api/v1/restaurants/{rest.id}"),
            ("GET", f"/api/v1/restaurants/{rest.id}/menus"),
            ("GET", f"/api/v1/restaurants/{rest.id}/analytics/summary"),
            ("GET", f"/api/v1/restaurants/{rest.id}/orders"),
        ]:
            resp = client.request(method, path, headers=chef_hdr)
            assert resp.status_code == 403, f"Expected 403 for chef on {method} {path}, got {resp.status_code}"

        # Chef can list assigned chef restaurants
        r_chef_rests = client.get("/api/v1/chef/restaurants", headers=chef_hdr)
        assert r_chef_rests.status_code == 200
        assert any(r["id"] == str(rest.id) for r in r_chef_rests.json())

        # Owner blocked from chef endpoints
        assert client.get("/api/v1/chef/restaurants", headers=owner_hdr).status_code == 403

        # 6. Unavailable item rejected
        r_unavail = client.post(
            f"/api/v1/public/restaurants/{rest.slug}/orders",
            json={"table_number": "Table 7", "items": [{"item_id": "soldout-1", "quantity": 1}]},
        )
        assert r_unavail.status_code == 400

        # 7. Customer places order (idempotent on duplicate client_request_id)
        order_body = {
            "table_number": "Table 7",
            "customer_notes": "Serve hot",
            "client_request_id": f"req-{uuid.uuid4().hex}",
            "items": [
                {"item_id": "dosa-1", "quantity": 2, "specifications": "Extra spicy, no onion"},
                {"item_id": "biryani-1", "quantity": 1},
            ],
        }
        r_ord1 = client.post(f"/api/v1/public/restaurants/{rest.slug}/orders", json=order_body)
        assert r_ord1.status_code == 201
        ord_data = r_ord1.json()
        assert ord_data["total_minor"] == 54000  # 2 * 12000 + 30000 computed server-side
        order_id = ord_data["id"]

        r_ord_dup = client.post(f"/api/v1/public/restaurants/{rest.slug}/orders", json=order_body)
        assert r_ord_dup.status_code == 201
        assert r_ord_dup.json()["id"] == order_id

        # 8. Chef sees order with table number, items, qty, specs — ZERO price/currency/total fields
        r_chef_orders = client.get(f"/api/v1/chef/restaurants/{rest.id}/orders", headers=chef_hdr)
        assert r_chef_orders.status_code == 200
        chef_orders = r_chef_orders.json()
        assert len(chef_orders) == 1
        co = chef_orders[0]
        assert co["table_number"] == "Table 7"
        assert co["customer_notes"] == "Serve hot"
        assert co["items"][0]["quantity"] == 2
        assert co["items"][0]["specifications"] == "Extra spicy, no onion"
        for forbidden in ("currency", "total_minor", "unit_price_minor", "line_total_minor"):
            assert forbidden not in co
            for item in co["items"]:
                assert forbidden not in item

        # 9. PREPARING -> duplicate rejected (409) -> COMPLETE -> further transition rejected (409)
        r_prep = client.post(
            f"/api/v1/chef/restaurants/{rest.id}/orders/{order_id}/status",
            headers=chef_hdr,
            json={"action": "preparing"},
        )
        assert r_prep.status_code == 200
        assert r_prep.json()["status"] == "preparing"

        r_prep_dup = client.post(
            f"/api/v1/chef/restaurants/{rest.id}/orders/{order_id}/status",
            headers=chef_hdr,
            json={"action": "preparing"},
        )
        assert r_prep_dup.status_code == 409

        r_comp = client.post(
            f"/api/v1/chef/restaurants/{rest.id}/orders/{order_id}/status",
            headers=chef_hdr,
            json={"action": "complete"},
        )
        assert r_comp.status_code == 200
        assert r_comp.json()["status"] == "kitchen_completed"

        # Owner immediately sees kitchen_completed (NOT delivered/paid/closed)
        r_owner_orders = client.get(f"/api/v1/restaurants/{rest.id}/orders", headers=owner_hdr)
        assert r_owner_orders.status_code == 200
        assert r_owner_orders.json()[0]["status"] == "kitchen_completed"
        assert r_owner_orders.json()[0]["total_minor"] == 54000

        # Cannot transition out of kitchen_completed
        r_after_comp = client.post(
            f"/api/v1/chef/restaurants/{rest.id}/orders/{order_id}/status",
            headers=chef_hdr,
            json={"action": "reject"},
        )
        assert r_after_comp.status_code == 409

        # 10. Second order rejected with reason (preserved, never deleted)
        r_ord2 = client.post(
            f"/api/v1/public/restaurants/{rest.slug}/orders",
            json={"table_number": "Table 2", "items": [{"item_id": "biryani-1", "quantity": 1}]},
        )
        assert r_ord2.status_code == 201
        ord2_id = r_ord2.json()["id"]

        r_rej = client.post(
            f"/api/v1/chef/restaurants/{rest.id}/orders/{ord2_id}/status",
            headers=chef_hdr,
            json={"action": "reject", "rejection_reason": "Out of paneer"},
        )
        assert r_rej.status_code == 200
        assert r_rej.json()["status"] == "rejected"
        assert r_rej.json()["rejection_reason"] == "Out of paneer"

        owner_list = client.get(f"/api/v1/restaurants/{rest.id}/orders", headers=owner_hdr).json()
        assert len(owner_list) == 2
        rejected_row = next(o for o in owner_list if o["id"] == ord2_id)
        assert rejected_row["status"] == "rejected"
        assert rejected_row["rejection_reason"] == "Out of paneer"
    finally:
        session.close()
        engine.dispose()


def test_order_event_broker_fanout():
    async def _run():
        broker = OrderEventBroker()
        rid = uuid.uuid4()
        q1 = broker.subscribe(rid)
        q2 = broker.subscribe(rid)
        broker.publish(rid, {"event": "order_created", "order": {"id": "o1"}})
        e1 = await asyncio.wait_for(q1.get(), timeout=1.0)
        e2 = await asyncio.wait_for(q2.get(), timeout=1.0)
        assert e1["order"]["id"] == "o1"
        assert e2["order"]["id"] == "o1"
        broker.unsubscribe(rid, q1)
        broker.unsubscribe(rid, q2)

    asyncio.run(_run())
