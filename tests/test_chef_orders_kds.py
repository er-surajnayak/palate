"""Unit and PostgreSQL integration tests for Kitchen Manager auth, Staff CRUD, tenant isolation, RLS, and orders."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import time
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from alembic import command
from alembic.config import Config
from backend.app.api.main import create_app
from backend.app.api.routers.menus import chef_menu_items_from_snapshot
from backend.app.api.routers.orders import _strip_owner_fields
from backend.app.auth.dev_auth import DevAuthManager
from backend.app.auth.jwt_verifier import AuthenticationError
from backend.app.auth.password_auth import (
    ChefAuthManager,
    CompositeTokenVerifier,
    hash_password,
    provision_chef_account,
    verify_password,
)
from backend.app.core.config import Settings
from backend.app.db.models import (
    Order,
    OrderItem,
    Restaurant,
    RestaurantMembership,
    RestaurantTable,
    UserProfile,
)
from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    AvailabilityStatus,
    DietaryType,
    MenuCategory,
    MenuItem,
    MenuSubcategory,
    PriceVariant,
    RestaurantMenu,
    SourceReference,
)
from backend.app.services.orders import (
    OrderEventBroker,
    OrderItemInput,
    OrderValidationError,
    create_public_order,
    serialize_chef_order,
)
from backend.app.services.orders.service import _build_order_items, _derive_order_status, _recompute_order_total
from backend.app.services.persistence import MenuLifecycleService
from scripts.seed_chef_user import resolve_seed_inputs

_FORBIDDEN_CHEF_KEYS = {
    "currency",
    "total",
    "total_minor",
    "unit_price",
    "unit_price_minor",
    "line_total",
    "line_total_minor",
    "discount",
    "tax",
    "payment",
}


# ---------------------------------------------------------------------------
# Non-DB Unit Tests (run locally AND in CI)
# ---------------------------------------------------------------------------


def test_seed_chef_script_fails_closed_without_env_vars():
    src = Path("scripts/seed_chef_user.py").read_text(encoding="utf-8")
    assert "chef@gmail.com" not in src
    assert "iwillcook" not in src

    with pytest.raises(ValueError, match="PALATE_CHEF_EMAIL"):
        resolve_seed_inputs({})

    with pytest.raises(ValueError, match="PALATE_CHEF_PASSWORD"):
        resolve_seed_inputs({"PALATE_CHEF_EMAIL": "km@example.test"})

    with pytest.raises(ValueError, match="at least 8 characters"):
        resolve_seed_inputs(
            {
                "PALATE_CHEF_EMAIL": "km@example.test",
                "PALATE_CHEF_PASSWORD": "short",
                "PALATE_CHEF_RESTAURANT_SLUG": "demo",
            }
        )

    with pytest.raises(ValueError, match="Explicit restaurant scope"):
        resolve_seed_inputs(
            {
                "PALATE_CHEF_EMAIL": "km@example.test",
                "PALATE_CHEF_PASSWORD": "strong-test-password",
            }
        )

    email, pw, name, rest_id, slug = resolve_seed_inputs(
        {
            "PALATE_CHEF_EMAIL": "KM@Example.test",
            "PALATE_CHEF_PASSWORD": "strong-test-password",
            "PALATE_CHEF_RESTAURANT_SLUG": "bistro-a",
        }
    )
    assert email == "km@example.test"
    assert pw == "strong-test-password"
    assert name == "Kitchen Manager"
    assert rest_id is None
    assert slug == "bistro-a"


def test_provision_chef_account_rejects_empty_restaurant_ids():
    with pytest.raises(ValueError, match="explicit restaurant_id"):
        provision_chef_account(
            None,  # type: ignore[arg-type]
            email="km@example.test",
            password="strong-test-password",
            restaurant_ids=None,
        )

    with pytest.raises(ValueError, match="explicit restaurant_id"):
        provision_chef_account(
            None,  # type: ignore[arg-type]
            email="km@example.test",
            password="strong-test-password",
            restaurant_ids=[],
        )

    with pytest.raises(ValueError, match="single restaurant"):
        provision_chef_account(
            None,  # type: ignore[arg-type]
            email="km@example.test",
            password="strong-test-password",
            restaurant_ids=[uuid.uuid4(), uuid.uuid4()],
        )


def test_chef_auth_manager_and_composite_verifier():
    with pytest.raises(ValueError, match="at least 32"):
        ChefAuthManager(secret="too-short")

    secret = "k" * 40
    chef_mgr = ChefAuthManager(secret=secret, ttl_seconds=600)
    dev_mgr = DevAuthManager()
    composite = CompositeTokenVerifier(primary=dev_mgr, chef_verifier=chef_mgr)

    uid = uuid.uuid4()
    issued = chef_mgr.issue_token(email="km@example.test", full_name="Kitchen Lead", user_id=uid)
    claims = composite.verify(issued["access_token"])
    assert claims.user_id == uid
    assert claims.role == "chef"

    # Owner/dev token routes to primary verifier, NOT chef_mgr
    dev_issued = dev_mgr.issue_token(email="owner@example.test", full_name="Owner")
    dev_claims = composite.verify(dev_issued["access_token"])
    assert dev_claims.email == "owner@example.test"

    # Wrong secret fails closed
    other_mgr = ChefAuthManager(secret="x" * 40)
    with pytest.raises(AuthenticationError):
        other_mgr.verify(issued["access_token"])

    # Password hashing uses random salt and verifies constant-time
    h1 = hash_password("unique-secret-pass")
    h2 = hash_password("unique-secret-pass")
    assert h1 != h2
    assert "unique-secret-pass" not in h1
    assert verify_password("unique-secret-pass", h1) is True
    assert verify_password("wrong-pass", h1) is False


def test_server_side_order_pricing_and_structural_validation():
    src = SourceReference(image_filename="menu.json", page_number=1)
    rest_id = uuid.uuid4()
    snapshot = RestaurantMenu(
        restaurant_id=str(rest_id),
        restaurant_name="Pricing Fixture Bistro",
        currency="INR",
        categories=[
            MenuCategory(
                category_id="drinks",
                original_name="Beverages",
                normalised_name="beverages",
                items=[
                    MenuItem(
                        item_id="tea_1",
                        original_name="Peach Iced Tea",
                        normalised_name="peach iced tea",
                        base_price=None,
                        price_variants=[
                            PriceVariant(variant_id="v_reg", label="Regular", price=Decimal("90")),
                            PriceVariant(variant_id="v_lg", label="Large", price=Decimal("130")),
                        ],
                        addon_groups=[
                            AddOnGroup(
                                group_id="g_top",
                                name="Add-ons",
                                min_selections=0,
                                max_selections=2,
                                options=[
                                    AddOnOption(
                                        addon_id="a_mint",
                                        original_name="Fresh Mint",
                                        normalised_name="fresh mint",
                                        price_delta=Decimal("15"),
                                    ),
                                    AddOnOption(
                                        addon_id="a_soldout",
                                        original_name="Lychee Pearls",
                                        normalised_name="lychee pearls",
                                        price_delta=Decimal("25"),
                                        availability=AvailabilityStatus.UNAVAILABLE,
                                    ),
                                ],
                            )
                        ],
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=src,
                    ),
                    MenuItem(
                        item_id="out_1",
                        original_name="Sold Out Cake",
                        normalised_name="sold out cake",
                        base_price=Decimal("200"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.UNAVAILABLE,
                        source=src,
                    ),
                ],
            )
        ],
    )
    now = datetime.now(timezone.utc)

    # Valid variant + addon -> server computes 130 + 15 = 145 INR (14500 minor) * 2 = 29000
    items = _build_order_items(
        restaurant_id=rest_id,
        menu_snapshot=snapshot,
        currency="INR",
        inputs=[
            OrderItemInput(
                item_id="tea_1",
                quantity=2,
                variant_id="v_lg",
                addon_ids=["a_mint"],
                specifications="Less ice",
            )
        ],
        start_sort_order=0,
        now=now,
    )
    assert len(items) == 1
    assert items[0].unit_price_minor == 14500
    assert items[0].line_total_minor == 29000
    assert items[0].variant_label == "Large"
    assert items[0].addon_labels == ["Fresh Mint"]

    # Missing required variant rejected
    with pytest.raises(OrderValidationError, match="missing_required_variant"):
        _build_order_items(
            restaurant_id=rest_id,
            menu_snapshot=snapshot,
            currency="INR",
            inputs=[OrderItemInput(item_id="tea_1", quantity=1)],
            start_sort_order=0,
            now=now,
        )

    # Unavailable add-on rejected
    with pytest.raises(OrderValidationError, match="unavailable_addon"):
        _build_order_items(
            restaurant_id=rest_id,
            menu_snapshot=snapshot,
            currency="INR",
            inputs=[OrderItemInput(item_id="tea_1", quantity=1, variant_id="v_reg", addon_ids=["a_soldout"])],
            start_sort_order=0,
            now=now,
        )

    # Invalid add-on rejected even when base variant price is valid!
    with pytest.raises(OrderValidationError, match="invalid_addon"):
        _build_order_items(
            restaurant_id=rest_id,
            menu_snapshot=snapshot,
            currency="INR",
            inputs=[OrderItemInput(item_id="tea_1", quantity=1, variant_id="v_reg", addon_ids=["fake_id"])],
            start_sort_order=0,
            now=now,
        )

    # Duplicate add-on rejected
    with pytest.raises(OrderValidationError, match="duplicate_addon"):
        _build_order_items(
            restaurant_id=rest_id,
            menu_snapshot=snapshot,
            currency="INR",
            inputs=[
                OrderItemInput(item_id="tea_1", quantity=1, variant_id="v_reg", addon_ids=["a_mint", "a_mint"])
            ],
            start_sort_order=0,
            now=now,
        )

    # Unavailable dish rejected
    with pytest.raises(OrderValidationError, match="unavailable"):
        _build_order_items(
            restaurant_id=rest_id,
            menu_snapshot=snapshot,
            currency="INR",
            inputs=[OrderItemInput(item_id="out_1", quantity=1)],
            start_sort_order=0,
            now=now,
        )


def test_order_status_derivation_and_chef_privacy_projection():
    now = datetime.now(timezone.utc)
    rest_id = uuid.uuid4()
    order_id = uuid.uuid4()
    it_ok = OrderItem(
        id=uuid.uuid4(),
        order_id=order_id,
        restaurant_id=rest_id,
        item_id="i1",
        item_name="Paneer Tikka",
        quantity=1,
        unit_price_minor=22000,
        line_total_minor=22000,
        addon_labels=[],
        combo_labels=[],
        status="completed",
        created_at=now,
        updated_at=now,
    )
    it_rej = OrderItem(
        id=uuid.uuid4(),
        order_id=order_id,
        restaurant_id=rest_id,
        item_id="i2",
        item_name="Soup",
        quantity=1,
        unit_price_minor=12000,
        line_total_minor=12000,
        addon_labels=[],
        combo_labels=[],
        status="rejected",
        created_at=now,
        updated_at=now,
    )
    order = Order(
        id=order_id,
        restaurant_id=rest_id,
        table_number="Table 4",
        table_key="table 4",
        order_number="ORD-0001",
        status=_derive_order_status([it_ok, it_rej]).value,
        currency="INR",
        total_minor=_recompute_order_total([it_ok, it_rej]),
        version=1,
        created_at=now,
        updated_at=now,
        items=[it_ok, it_rej],
    )
    assert order.status == "kitchen_completed"
    assert order.total_minor == 22000  # rejected item excluded

    chef_proj = serialize_chef_order(order)
    assert _FORBIDDEN_CHEF_KEYS.isdisjoint(chef_proj.keys())
    for item_proj in chef_proj["items"]:
        assert _FORBIDDEN_CHEF_KEYS.isdisjoint(item_proj.keys())

    stripped = _strip_owner_fields(
        {**chef_proj, "currency": "INR", "total_minor": 22000, "items": [{**chef_proj["items"][0], "unit_price_minor": 22000, "line_total_minor": 22000}]}
    )
    assert _FORBIDDEN_CHEF_KEYS.isdisjoint(stripped.keys())
    assert _FORBIDDEN_CHEF_KEYS.isdisjoint(stripped["items"][0].keys())


def test_migrations_0007_0008_enable_rls_on_order_tables():
    m7 = Path("alembic/versions/0007_chef_auth_and_orders.py").read_text(encoding="utf-8")
    m8 = Path("alembic/versions/0008_running_table_orders.py").read_text(encoding="utf-8")
    assert "ALTER TABLE orders ENABLE ROW LEVEL SECURITY" in m7
    assert "ALTER TABLE order_items ENABLE ROW LEVEL SECURITY" in m7
    assert "ALTER TABLE order_submissions ENABLE ROW LEVEL SECURITY" in m8


def test_order_event_broker_tenant_isolation():
    async def _run():
        broker = OrderEventBroker()
        rest_a = uuid.uuid4()
        rest_b = uuid.uuid4()
        q_a = broker.subscribe(rest_a)
        q_b = broker.subscribe(rest_b)
        broker.publish(rest_a, {"event": "order_created", "order": {"order_number": "ORD-0001"}})
        evt = await asyncio.wait_for(q_a.get(), timeout=1.0)
        assert evt["order"]["order_number"] == "ORD-0001"
        assert q_b.empty() is True
        broker.unsubscribe(rest_a, q_a)
        broker.unsubscribe(rest_b, q_b)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# PostgreSQL Integration Tests (run in CI Postgres 17 / local TEST_DATABASE_URL)
# ---------------------------------------------------------------------------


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


def _seed_restaurant(session, label: str):
    suffix = uuid.uuid4().hex[:8]
    owner_id = uuid.uuid4()
    owner_email = f"owner-{label}-{suffix}@example.test"
    session.add(UserProfile(id=owner_id, email=owner_email, full_name=f"Owner {label}", account_role="standard"))
    session.flush()

    svc = MenuLifecycleService(session)
    rest = svc.create_restaurant(
        name=f"Kitchen Test {label} {suffix}",
        slug=f"kds-{label}-{suffix}",
        currency="INR",
        timezone_name="Asia/Kolkata",
        actor=owner_email,
    )
    from backend.app.db.models import AccountSubscription

    sub = AccountSubscription(
        id=uuid.uuid4(),
        owner_user_id=owner_id,
        plan_code="professional",
        status="active",
        pricing_status="tbd",
        version=1,
    )
    session.add(sub)
    session.flush()
    rest.account_subscription_id = sub.id
    session.add(RestaurantMembership(restaurant_id=rest.id, user_id=owner_id, role="owner"))
    menu = svc.create_menu(restaurant_id=rest.id, name="Main Menu", actor=owner_email)

    src = SourceReference(image_filename="seed.json", page_number=1)
    snapshot = RestaurantMenu(
        restaurant_id=str(rest.id),
        restaurant_name=rest.name,
        currency="INR",
        categories=[
            MenuCategory(
                category_id="mains",
                original_name="Mains",
                normalised_name="mains",
                items=[
                    MenuItem(
                        item_id="burger_1",
                        original_name="Garden Burger",
                        normalised_name="garden burger",
                        base_price=Decimal("250"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=src,
                    ),
                    MenuItem(
                        item_id="tea_1",
                        original_name="Peach Iced Tea",
                        normalised_name="peach iced tea",
                        base_price=None,
                        price_variants=[
                            PriceVariant(variant_id="v_reg", label="Regular", price=Decimal("90")),
                            PriceVariant(variant_id="v_lg", label="Large", price=Decimal("130")),
                        ],
                        addon_groups=[
                            AddOnGroup(
                                group_id="g_top",
                                name="Add-ons",
                                options=[
                                    AddOnOption(
                                        addon_id="a_mint",
                                        original_name="Fresh Mint",
                                        normalised_name="fresh mint",
                                        price_delta=Decimal("15"),
                                    )
                                ],
                            )
                        ],
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=src,
                    ),
                    MenuItem(
                        item_id="unavail_1",
                        original_name="Sold Out Tart",
                        normalised_name="sold out tart",
                        base_price=Decimal("180"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.UNAVAILABLE,
                        source=src,
                    ),
                ],
            )
        ],
    )
    draft_rev = svc.persist_draft_revision(
        restaurant_id=rest.id,
        menu_id=menu.id,
        menu_snapshot=snapshot,
        change_reason="Seed test menu",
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
    session.commit()
    return rest, menu, owner_id, owner_email


def test_postgres_integration_rls_enabled_on_order_tables():
    engine, factory = _migrate_and_session()
    session = factory()
    try:
        rows = session.execute(
            text(
                """
                SELECT c.relname, c.relrowsecurity
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public'
                  AND c.relname IN ('orders', 'order_items', 'order_submissions')
                ORDER BY c.relname;
                """
            )
        ).fetchall()
        found = {name: bool(rls) for name, rls in rows}
        assert found == {
            "order_items": True,
            "order_submissions": True,
            "orders": True,
        }
    finally:
        session.close()
        engine.dispose()


def test_postgres_integration_km_crud_tenant_isolation_and_order_lifecycle():
    engine, factory = _migrate_and_session()
    session = factory()
    try:
        rest_a, menu_a, owner_a_id, owner_a_email = _seed_restaurant(session, "a")
        rest_b, menu_b, owner_b_id, owner_b_email = _seed_restaurant(session, "b")

        # Add a staff member on Restaurant A (must get 403 on KM management)
        staff_id = uuid.uuid4()
        staff_email = f"staff-a-{uuid.uuid4().hex[:6]}@example.test"
        session.add(UserProfile(id=staff_id, email=staff_email, full_name="Staff A", account_role="standard"))
        session.flush()
        session.add(RestaurantMembership(restaurant_id=rest_a.id, user_id=staff_id, role="staff"))
        session.commit()

        dev_mgr = DevAuthManager()
        chef_mgr = ChefAuthManager(secret="z" * 40)
        app = create_app(
            settings=Settings(
                PALATE_ENV="local",
                PALATE_ENABLE_DEV_AUTH=True,
                PALATE_CHEF_JWT_SECRET="z" * 40,
            ),
            token_verifier=dev_mgr,
            session_factory=factory,
        )
        app.state.dev_auth_manager = dev_mgr
        app.state.chef_auth_manager = chef_mgr
        app.state.token_verifier = CompositeTokenVerifier(primary=dev_mgr, chef_verifier=chef_mgr)
        client = TestClient(app)

        owner_a_hdr = {
            "Authorization": f"Bearer {dev_mgr.issue_token(email=owner_a_email, user_id=owner_a_id)['access_token']}"
        }
        owner_b_hdr = {
            "Authorization": f"Bearer {dev_mgr.issue_token(email=owner_b_email, user_id=owner_b_id)['access_token']}"
        }
        staff_a_hdr = {
            "Authorization": f"Bearer {dev_mgr.issue_token(email=staff_email, user_id=staff_id)['access_token']}"
        }

        # Staff cannot manage Kitchen Managers
        assert client.get(f"/api/v1/restaurants/{rest_a.id}/kitchen-managers", headers=staff_a_hdr).status_code == 403

        # Owner A adds Kitchen Manager A via Manager Staff endpoint
        km_a_email = f"km-a-{uuid.uuid4().hex[:6]}@example.test"
        km_a_pw = "temp-pass-1234"
        r_add = client.post(
            f"/api/v1/restaurants/{rest_a.id}/kitchen-managers",
            headers=owner_a_hdr,
            json={"full_name": "Arjun Kitchen", "email": km_a_email, "password": km_a_pw},
        )
        assert r_add.status_code == 201
        km_a = r_add.json()
        assert km_a["restaurant_id"] == str(rest_a.id)
        assert km_a["role"] == "chef"

        # Cross-tenant guard: Owner B cannot list/add/reset/revoke Restaurant A's KMs
        assert client.get(f"/api/v1/restaurants/{rest_a.id}/kitchen-managers", headers=owner_b_hdr).status_code == 403
        assert client.post(
            f"/api/v1/restaurants/{rest_a.id}/kitchen-managers/{km_a['user_id']}/reset-password",
            headers=owner_b_hdr,
            json={"password": "hijack-password"},
        ).status_code == 403
        assert client.delete(
            f"/api/v1/restaurants/{rest_a.id}/kitchen-managers/{km_a['user_id']}",
            headers=owner_b_hdr,
        ).status_code == 403

        # Cannot reuse Restaurant A's KM email for Restaurant B
        assert client.post(
            f"/api/v1/restaurants/{rest_b.id}/kitchen-managers",
            headers=owner_b_hdr,
            json={"full_name": "Hijack Attempt", "email": km_a_email, "password": "other-password"},
        ).status_code == 409

        # Cannot reuse Owner email for Kitchen Manager
        assert client.post(
            f"/api/v1/restaurants/{rest_a.id}/kitchen-managers",
            headers=owner_a_hdr,
            json={"full_name": "Owner Reuse", "email": owner_a_email, "password": "other-password"},
        ).status_code == 409

        # KM A cannot bypass via dev-login
        assert client.post("/api/v1/auth/dev-login", json={"email": km_a_email}).status_code == 403

        # KM A logs in via dedicated chef-login -> scoped strictly to Restaurant A
        r_km_login = client.post("/api/v1/auth/chef-login", json={"email": km_a_email, "password": km_a_pw})
        assert r_km_login.status_code == 200
        km_a_token = r_km_login.json()["access_token"]
        assert [r["id"] for r in r_km_login.json()["restaurants"]] == [str(rest_a.id)]
        km_a_hdr = {"Authorization": f"Bearer {km_a_token}"}

        # KM A blocked from Restaurant B AND blocked from owner endpoints
        assert client.get(f"/api/v1/chef/restaurants/{rest_b.id}/orders", headers=km_a_hdr).status_code == 403
        assert client.get(f"/api/v1/restaurants/{rest_a.id}/orders", headers=km_a_hdr).status_code == 403
        assert client.get("/api/v1/restaurants", headers=km_a_hdr).status_code == 403

        # Guest places order on Restaurant A with tampered price fields (server MUST ignore client prices!)
        r_place_a = client.post(
            f"/api/v1/public/restaurants/{rest_a.slug}/orders",
            json={
                "table_number": "Table 7",
                "menu_id": str(menu_a.id),
                "client_request_id": f"req-{uuid.uuid4().hex}",
                "items": [
                    {
                        "item_id": "tea_1",
                        "variant_id": "v_lg",
                        "addon_ids": ["a_mint"],
                        "quantity": 1,
                        "unit_price_minor": 1,  # tampered!
                        "specifications": "Less sugar",
                    }
                ],
            },
        )
        assert r_place_a.status_code == 201
        order_a = r_place_a.json()
        token_a = r_place_a.headers.get("X-Palate-Order-Session")
        assert token_a
        assert order_a["total_minor"] == 14500  # authoritative 130 + 15 INR

        # Guest places order on Restaurant B
        r_place_b = client.post(
            f"/api/v1/public/restaurants/{rest_b.slug}/orders",
            json={
                "table_number": "Table 1",
                "menu_id": str(menu_b.id),
                "client_request_id": f"req-{uuid.uuid4().hex}",
                "items": [{"item_id": "burger_1", "quantity": 1}],
            },
        )
        assert r_place_b.status_code == 201
        order_b = r_place_b.json()

        # Guest token for Restaurant A / Table 7 cannot read/close Restaurant B or Table 2
        assert client.get(f"/api/v1/public/restaurants/{rest_a.slug}/orders/active?table_number=Table+7").status_code == 401
        assert client.get(
            f"/api/v1/public/restaurants/{rest_b.slug}/orders/active?table_number=Table+1",
            headers={"X-Palate-Order-Session": token_a},
        ).status_code == 401
        assert client.get(
            f"/api/v1/public/restaurants/{rest_a.slug}/orders/active?table_number=Table+2",
            headers={"X-Palate-Order-Session": token_a},
        ).status_code == 403
        assert client.post(
            f"/api/v1/public/restaurants/{rest_b.slug}/orders/{order_b['id']}/close",
            headers={"X-Palate-Order-Session": token_a},
            json={"table_number": "Table 1"},
        ).status_code == 401

        # KM A sees Restaurant A order with ZERO price fields
        r_kds = client.get(f"/api/v1/chef/restaurants/{rest_a.id}/orders", headers=km_a_hdr)
        assert r_kds.status_code == 200
        kds_orders = r_kds.json()
        assert len(kds_orders) == 1
        assert _FORBIDDEN_CHEF_KEYS.isdisjoint(kds_orders[0].keys())
        assert _FORBIDDEN_CHEF_KEYS.isdisjoint(kds_orders[0]["items"][0].keys())

        # KM A cannot transition Restaurant B order
        assert client.post(
            f"/api/v1/chef/restaurants/{rest_b.id}/orders/{order_b['id']}/status",
            headers=km_a_hdr,
            json={"action": "preparing"},
        ).status_code == 403

        # Per-item transition & append keeps sibling item untouched
        item1_id = kds_orders[0]["items"][0]["id"]
        assert client.post(
            f"/api/v1/chef/restaurants/{rest_a.id}/orders/{order_a['id']}/items/{item1_id}/status",
            headers=km_a_hdr,
            json={"action": "preparing"},
        ).status_code == 200

        r_append = client.post(
            f"/api/v1/public/restaurants/{rest_a.slug}/orders",
            headers={"X-Palate-Order-Session": token_a},
            json={
                "table_number": "table  7",
                "menu_id": str(menu_a.id),
                "client_request_id": f"req-{uuid.uuid4().hex}",
                "items": [{"item_id": "burger_1", "quantity": 1}],
            },
        )
        assert r_append.status_code == 201
        appended = r_append.json()
        assert appended["id"] == order_a["id"]
        assert appended["total_minor"] == 39500  # 14500 + 25000
        assert {it["status"] for it in appended["items"]} == {"preparing", "pending"}

        # Owner A closes order -> token_a invalidated immediately
        assert client.post(f"/api/v1/restaurants/{rest_a.id}/orders/{order_a['id']}/close", headers=owner_a_hdr).status_code == 200
        assert client.get(
            f"/api/v1/public/restaurants/{rest_a.slug}/orders/active?table_number=Table+7",
            headers={"X-Palate-Order-Session": token_a},
        ).status_code == 401

        # Password reset: old password 401, new password 200
        new_pw = "reset-pass-5678"
        assert client.post(
            f"/api/v1/restaurants/{rest_a.id}/kitchen-managers/{km_a['user_id']}/reset-password",
            headers=owner_a_hdr,
            json={"password": new_pw},
        ).status_code == 200
        assert client.post("/api/v1/auth/chef-login", json={"email": km_a_email, "password": km_a_pw}).status_code == 401
        assert client.post("/api/v1/auth/chef-login", json={"email": km_a_email, "password": new_pw}).status_code == 200

        # Revoke KM A -> login fails AND existing token blocked immediately
        assert client.delete(
            f"/api/v1/restaurants/{rest_a.id}/kitchen-managers/{km_a['user_id']}",
            headers=owner_a_hdr,
        ).status_code == 200
        assert client.post("/api/v1/auth/chef-login", json={"email": km_a_email, "password": new_pw}).status_code == 401
        assert client.get(f"/api/v1/chef/restaurants/{rest_a.id}/orders", headers=km_a_hdr).status_code == 403
    finally:
        session.close()
        engine.dispose()


def test_postgres_integration_concurrent_table_submissions_single_active_order():
    engine, factory = _migrate_and_session()
    session = factory()
    try:
        rest, menu, _, _ = _seed_restaurant(session, "conc")
        session.add(
            RestaurantTable(
                restaurant_id=rest.id,
                public_code=f"t{uuid.uuid4().hex[:6]}",
                name="Table 9",
                status="active",
                is_archived=False,
            )
        )
        session.commit()

        def _submit(idx: int):
            s = factory()
            try:
                order, event_type, _ = create_public_order(
                    s,
                    slug=rest.slug,
                    table_number="Table 9",
                    menu_id=menu.id,
                    client_request_id=f"conc-{uuid.uuid4().hex}-{idx}",
                    items=[OrderItemInput(item_id="burger_1", quantity=1)],
                )
                s.commit()
                return str(order.id), event_type
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(_submit, range(4)))

        assert len({oid for oid, _ in results}) == 1
        assert sum(1 for _, ev in results if ev == "order_created") == 1
        assert sum(1 for _, ev in results if ev == "order_updated") == 3
    finally:
        session.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# K17 — Kitchen Manager sold-out surface
# ---------------------------------------------------------------------------


def test_chef_menu_projection_is_price_free_and_skips_archived():
    src = SourceReference(image_filename="menu.json", page_number=1)
    menu_id = uuid.uuid4()
    snapshot = RestaurantMenu(
        restaurant_id=str(uuid.uuid4()),
        restaurant_name="Projection Bistro",
        currency="INR",
        categories=[
            MenuCategory(
                category_id="mains",
                original_name="Mains",
                normalised_name="mains",
                items=[
                    MenuItem(
                        item_id="burger_1",
                        original_name="Garden Burger",
                        normalised_name="garden burger",
                        base_price=Decimal("250"),
                        availability=AvailabilityStatus.AVAILABLE,
                        source=src,
                    ),
                    MenuItem(
                        item_id="old_1",
                        original_name="Retired Soup",
                        normalised_name="retired soup",
                        base_price=Decimal("120"),
                        availability=AvailabilityStatus.AVAILABLE,
                        is_archived=True,
                        source=src,
                    ),
                ],
                subcategories=[
                    MenuSubcategory(
                        subcategory_id="sides",
                        original_name="Sides",
                        normalised_name="sides",
                        items=[
                            MenuItem(
                                item_id="fries_1",
                                original_name="Masala Fries",
                                normalised_name="masala fries",
                                base_price=Decimal("99"),
                                availability=AvailabilityStatus.UNAVAILABLE,
                                source=src,
                            )
                        ],
                    )
                ],
            )
        ],
    )

    items = chef_menu_items_from_snapshot(menu_id, snapshot)

    assert [(i.item_id, i.category_name, i.availability) for i in items] == [
        ("burger_1", "Mains", AvailabilityStatus.AVAILABLE),
        ("fries_1", "Sides", AvailabilityStatus.UNAVAILABLE),
    ]
    for item in items:
        dumped = item.model_dump()
        assert set(dumped) == {"menu_id", "item_id", "name", "category_name", "availability"}
        assert _FORBIDDEN_CHEF_KEYS.isdisjoint(dumped)
        assert not any("price" in key for key in dumped)


def test_postgres_integration_chef_sold_out_toggle_and_isolation():
    engine, factory = _migrate_and_session()
    session = factory()
    try:
        rest_a, menu_a, owner_a_id, owner_a_email = _seed_restaurant(session, "k17a")
        rest_b, menu_b, _, _ = _seed_restaurant(session, "k17b")

        chef_id = uuid.uuid4()
        chef_email = f"km-k17-{uuid.uuid4().hex[:6]}@example.test"
        session.add(
            UserProfile(
                id=chef_id, email=chef_email, full_name="Kitchen Lead", account_role="chef"
            )
        )
        session.flush()
        session.add(
            RestaurantMembership(restaurant_id=rest_a.id, user_id=chef_id, role="chef")
        )
        session.commit()

        dev_mgr = DevAuthManager()
        chef_mgr = ChefAuthManager(secret="k" * 40)
        app = create_app(
            settings=Settings(
                PALATE_ENV="local",
                PALATE_ENABLE_DEV_AUTH=True,
                PALATE_CHEF_JWT_SECRET="k" * 40,
            ),
            token_verifier=dev_mgr,
            session_factory=factory,
        )
        app.state.dev_auth_manager = dev_mgr
        app.state.chef_auth_manager = chef_mgr
        app.state.token_verifier = CompositeTokenVerifier(
            primary=dev_mgr, chef_verifier=chef_mgr
        )
        client = TestClient(app)
        chef_hdr = {
            "Authorization": "Bearer "
            + chef_mgr.issue_token(email=chef_email, full_name="Kitchen Lead", user_id=chef_id)[
                "access_token"
            ]
        }
        owner_hdr = {
            "Authorization": "Bearer "
            + dev_mgr.issue_token(email=owner_a_email, user_id=owner_a_id)["access_token"]
        }

        # Chef lists own published dishes, price-free
        r_list = client.get(f"/api/v1/chef/restaurants/{rest_a.id}/menu-items", headers=chef_hdr)
        assert r_list.status_code == 200
        listed = {item["item_id"]: item for item in r_list.json()}
        assert listed["burger_1"]["availability"] == "available"
        assert listed["unavail_1"]["availability"] == "unavailable"
        for item in listed.values():
            assert set(item) == {"menu_id", "item_id", "name", "category_name", "availability"}
            assert not any("price" in key for key in item)

        # Cross-restaurant and non-chef access are both denied
        assert (
            client.get(f"/api/v1/chef/restaurants/{rest_b.id}/menu-items", headers=chef_hdr).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/chef/restaurants/{rest_b.id}/menus/{menu_b.id}/availability/publish",
                headers=chef_hdr,
                json={"updates": [{"item_id": "burger_1", "availability": "unavailable"}]},
            ).status_code
            == 403
        )
        assert (
            client.get(f"/api/v1/chef/restaurants/{rest_a.id}/menu-items", headers=owner_hdr).status_code
            == 403
        )

        # Kitchen may only flip available/unavailable, not seasonal
        assert (
            client.post(
                f"/api/v1/chef/restaurants/{rest_a.id}/menus/{menu_a.id}/availability/publish",
                headers=chef_hdr,
                json={"updates": [{"item_id": "burger_1", "availability": "seasonal"}]},
            ).status_code
            == 403
        )

        # Chef marks burger sold out; list reflects it and guests cannot order it
        r_toggle = client.post(
            f"/api/v1/chef/restaurants/{rest_a.id}/menus/{menu_a.id}/availability/publish",
            headers=chef_hdr,
            json={"updates": [{"item_id": "burger_1", "availability": "unavailable"}]},
        )
        assert r_toggle.status_code == 200
        r_list2 = client.get(f"/api/v1/chef/restaurants/{rest_a.id}/menu-items", headers=chef_hdr)
        assert {i["item_id"]: i["availability"] for i in r_list2.json()}["burger_1"] == "unavailable"

        r_guest = client.post(
            f"/api/v1/public/restaurants/{rest_a.slug}/orders",
            json={
                "table_number": "Table 3",
                "menu_id": str(menu_a.id),
                "client_request_id": f"req-{uuid.uuid4().hex}",
                "items": [{"item_id": "burger_1", "quantity": 1}],
            },
        )
        assert r_guest.status_code != 201

        # Chef marks it available again
        assert (
            client.post(
                f"/api/v1/chef/restaurants/{rest_a.id}/menus/{menu_a.id}/availability/publish",
                headers=chef_hdr,
                json={"updates": [{"item_id": "burger_1", "availability": "available"}]},
            ).status_code
            == 200
        )
        r_list3 = client.get(f"/api/v1/chef/restaurants/{rest_a.id}/menu-items", headers=chef_hdr)
        assert {i["item_id"]: i["availability"] for i in r_list3.json()}["burger_1"] == "available"
    finally:
        session.close()
        engine.dispose()
