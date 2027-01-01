"""Slice A2.1 expiry gating: guest ordering + billing writes blocked on
expired/read-only subscriptions, reads/export/guest menu preserved.

Reuses the A2 SQLite TestClient harness pattern (dev + chef auth). Orders and
bills are created while the 30-day Starter trial is live, then the
subscription state is forced in the DB and every write/read surface is
re-checked. No pricing is invented; plans stay Starter/Professional/
Enterprise with pricing TBD.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.main import create_app
from backend.app.auth.dependencies import get_db_session
from backend.app.auth.dev_auth import DevAuthManager
from backend.app.auth.password_auth import ChefAuthManager, CompositeTokenVerifier
from backend.app.core.config import Settings
from backend.app.db.models import (
    AccountSubscription,
    Base,
    Bill,
    Order,
    RestaurantMembership,
    UserProfile,
)
from backend.app.schemas.menu import (
    AvailabilityStatus,
    DietaryType,
    MenuCategory,
    MenuItem,
    RestaurantMenu,
    SourceReference,
)
from backend.app.services.persistence import MenuLifecycleService
from backend.app.services.subscriptions import set_entitlement_override


@compiles(PG_UUID, "sqlite")
def _compile_uuid_sqlite(_element, _compiler, **_kw):
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_element, _compiler, **_kw):
    return "JSON"


@pytest.fixture()
def a21_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    dev_auth = DevAuthManager()
    chef_secret = "slice-a21-test-chef-jwt-secret-key-32b"
    chef_auth = ChefAuthManager(secret=chef_secret)
    verifier = CompositeTokenVerifier(primary=dev_auth, chef_verifier=chef_auth)

    app = create_app(
        settings=Settings(
            _env_file=None,
            PALATE_ENV="local",
            PALATE_ENABLE_DEV_AUTH=True,
            PALATE_CHEF_JWT_SECRET=chef_secret,
        ),
        token_verifier=verifier,
        session_factory=SessionLocal,
    )

    def _override_db():
        s = SessionLocal()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    app.dependency_overrides[get_db_session] = _override_db

    def _hdr(email: str, *, role: str = "standard") -> tuple[uuid.UUID, dict[str, str]]:
        uid = uuid.uuid4()
        with SessionLocal() as s:
            s.add(
                UserProfile(
                    id=uid,
                    email=email,
                    full_name=email.split("@")[0],
                    account_role=role,
                    is_active=True,
                )
            )
            s.commit()
        if role == "chef":
            tok = chef_auth.issue_token(user_id=uid, email=email)["access_token"]
        else:
            tok = dev_auth.issue_token(user_id=uid, email=email)["access_token"]
        return uid, {"Authorization": f"Bearer {tok}"}

    with TestClient(app) as client:
        yield SimpleNamespace(
            client=client, app=app, session_factory=SessionLocal, make_user=_hdr
        )
    engine.dispose()


def _seed_live_restaurant(env, label: str) -> SimpleNamespace:
    """Owner + restaurant (lazy 30-day Starter trial) + published menu + chef."""
    client = env.client
    owner_id, owner_hdr = env.make_user(f"owner-{label}@a21.test")
    slug = f"a21-{label}-{uuid.uuid4().hex[:8]}"
    rest = client.post(
        "/api/v1/restaurants",
        headers=owner_hdr,
        json={"name": f"A21 {label}", "slug": slug, "currency": "INR"},
    )
    assert rest.status_code == 201, rest.text
    rest_id = rest.json()["id"]
    sub = client.get("/api/v1/subscription", headers=owner_hdr).json()
    assert sub["effective_status"] == "trialing"

    chef_id, chef_hdr = env.make_user(f"chef-{label}@a21.test", role="chef")
    with env.session_factory() as s:
        s.add(
            RestaurantMembership(
                restaurant_id=uuid.UUID(rest_id), user_id=chef_id, role="chef"
            )
        )
        svc = MenuLifecycleService(s)
        menu = svc.create_menu(
            restaurant_id=uuid.UUID(rest_id), name="Main Menu", actor=f"owner-{label}@a21.test"
        )
        snapshot = RestaurantMenu(
            restaurant_id=rest_id,
            restaurant_name=f"A21 {label}",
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
                            source=SourceReference(
                                image_filename="seed.json", page_number=1
                            ),
                        )
                    ],
                )
            ],
        )
        draft = svc.persist_draft_revision(
            restaurant_id=uuid.UUID(rest_id),
            menu_id=menu.id,
            menu_snapshot=snapshot,
            change_reason="Seed A2.1 test menu",
            actor=f"owner-{label}@a21.test",
        )
        approved = svc.review_and_approve_revision(
            restaurant_id=uuid.UUID(rest_id),
            menu_id=menu.id,
            revision_id=draft.id,
            reviewer=f"owner-{label}@a21.test",
            allow_unresolved_ambiguities=True,
        )
        svc.publish_revision(
            restaurant_id=uuid.UUID(rest_id),
            menu_id=menu.id,
            revision_id=approved.id,
            actor=f"owner-{label}@a21.test",
        )
        s.commit()
        menu_id = str(menu.id)

    return SimpleNamespace(
        owner_id=owner_id,
        owner_hdr=owner_hdr,
        chef_hdr=chef_hdr,
        rest_id=rest_id,
        slug=slug,
        menu_id=menu_id,
        sub_id=uuid.UUID(sub["id"]),
    )


def _place_guest_order(env, seed, table: str = "Table 1"):
    return env.client.post(
        f"/api/v1/public/restaurants/{seed.slug}/orders",
        json={
            "table_number": table,
            "menu_id": seed.menu_id,
            "items": [{"item_id": "burger_1", "quantity": 1}],
        },
    )


def _force_subscription(env, seed, **fields) -> None:
    with env.session_factory() as s:
        sub = s.get(AccountSubscription, seed.sub_id)
        assert sub is not None
        for key, value in fields.items():
            setattr(sub, key, value)
        s.commit()


def _assert_denied(resp, code: str, feature_key: str) -> None:
    assert resp.status_code == 403, resp.text
    body = resp.json()
    assert body["error"] == "entitlement_denied"
    assert body["code"] == code
    assert body["feature_key"] == feature_key
    assert body["upgrade_required"] is True


def test_trial_expired_blocks_ordering_and_billing_writes_reads_preserved(a21_env) -> None:
    env = a21_env
    seed = _seed_live_restaurant(env, "expired")
    client = env.client

    # --- While trialing: ordering + billing writes work ---
    order_resp = _place_guest_order(env, seed)
    assert order_resp.status_code == 201, order_resp.text
    order = order_resp.json()
    order_id = order["id"]
    item_id = order["items"][0]["id"]
    session_token = order_resp.headers["X-Palate-Order-Session"]
    guest_hdr = {"X-Palate-Order-Session": session_token}

    chef_status = client.post(
        f"/api/v1/chef/restaurants/{seed.rest_id}/orders/{order_id}/status",
        headers=seed.chef_hdr,
        json={"action": "preparing"},
    )
    assert chef_status.status_code == 200, chef_status.text

    bill_resp = client.post(
        f"/api/v1/restaurants/{seed.rest_id}/orders/{order_id}/bill",
        headers=seed.owner_hdr,
        json={},
    )
    assert bill_resp.status_code == 201, bill_resp.text
    bill = bill_resp.json()
    bill_id = bill["id"]
    assert bill["grand_total_minor"] > 0

    pay_resp = client.post(
        f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}/payments",
        headers=seed.owner_hdr,
        json={"method": "cash", "amount_minor": 1000},
    )
    assert pay_resp.status_code == 201, pay_resp.text
    payment_id = pay_resp.json()["payments"][0]["id"]

    cfg_resp = client.patch(
        f"/api/v1/restaurants/{seed.rest_id}/billing-config",
        headers=seed.owner_hdr,
        json={"tagline": "Trial tagline"},
    )
    assert cfg_resp.status_code == 200, cfg_resp.text

    # --- Expire the trial ---
    now = datetime.now(timezone.utc)
    _force_subscription(
        env,
        seed,
        trial_started_at=now - timedelta(days=31),
        trial_ends_at=now - timedelta(minutes=1),
    )

    # --- Guest ordering writes blocked ---
    _assert_denied(_place_guest_order(env, seed, "Table 2"), "TRIAL_EXPIRED", "live_guest_ordering_kds")
    _assert_denied(
        client.post(
            f"/api/v1/public/restaurants/{seed.slug}/orders/{order_id}/close",
            headers=guest_hdr,
            json={"table_number": "Table 1"},
        ),
        "TRIAL_EXPIRED",
        "live_guest_ordering_kds",
    )
    # Unknown slug keeps the existing 404, not an entitlement leak.
    missing = client.post(
        "/api/v1/public/restaurants/no-such-slug/orders",
        json={
            "table_number": "Table 1",
            "items": [{"item_id": "burger_1", "quantity": 1}],
        },
    )
    assert missing.status_code == 404

    # --- KDS / owner order writes blocked ---
    _assert_denied(
        client.post(
            f"/api/v1/chef/restaurants/{seed.rest_id}/orders/{order_id}/status",
            headers=seed.chef_hdr,
            json={"action": "complete"},
        ),
        "TRIAL_EXPIRED",
        "live_guest_ordering_kds",
    )
    _assert_denied(
        client.post(
            f"/api/v1/chef/restaurants/{seed.rest_id}/orders/{order_id}/items/{item_id}/status",
            headers=seed.chef_hdr,
            json={"action": "complete"},
        ),
        "TRIAL_EXPIRED",
        "live_guest_ordering_kds",
    )
    _assert_denied(
        client.post(
            f"/api/v1/restaurants/{seed.rest_id}/orders/{order_id}/close",
            headers=seed.owner_hdr,
        ),
        "TRIAL_EXPIRED",
        "live_guest_ordering_kds",
    )

    # --- Billing writes blocked ---
    billing_writes = [
        client.patch(
            f"/api/v1/restaurants/{seed.rest_id}/billing-config",
            headers=seed.owner_hdr,
            json={"tagline": "Nope"},
        ),
        client.post(
            f"/api/v1/restaurants/{seed.rest_id}/orders/{order_id}/bill",
            headers=seed.owner_hdr,
            json={},
        ),
        client.post(
            f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}/payments",
            headers=seed.owner_hdr,
            json={"method": "cash", "amount_minor": 1000},
        ),
        client.post(
            f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}/refunds",
            headers=seed.owner_hdr,
            json={
                "payment_record_id": payment_id,
                "amount_minor": 500,
                "reason": "expired refund attempt",
            },
        ),
        client.post(
            f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}/void",
            headers=seed.owner_hdr,
            json={"reason": "expired void attempt"},
        ),
        client.post(
            f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}/refresh",
            headers=seed.owner_hdr,
            json={},
        ),
        client.post(
            f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}/finalize",
            headers=seed.owner_hdr,
        ),
        client.post(
            f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}/split",
            headers=seed.owner_hdr,
            json={"mode": "equal", "num_ways": 2},
        ),
    ]
    for resp in billing_writes:
        _assert_denied(resp, "TRIAL_EXPIRED", "offline_billing_receipts_kot")

    # --- Reads / export / guest menu preserved ---
    assert client.get(f"/api/v1/public/restaurants/{seed.slug}").status_code == 200
    menu_resp = client.get(f"/api/v1/public/restaurants/{seed.slug}/menu")
    assert menu_resp.status_code == 200
    active = client.get(
        f"/api/v1/public/restaurants/{seed.slug}/orders/active?table_number=Table+1",
        headers=guest_hdr,
    )
    assert active.status_code == 200 and active.json()["id"] == order_id
    assert client.get(f"/api/v1/restaurants/{seed.rest_id}/orders", headers=seed.owner_hdr).status_code == 200
    assert client.get(f"/api/v1/chef/restaurants/{seed.rest_id}/orders", headers=seed.chef_hdr).status_code == 200
    assert client.get(f"/api/v1/restaurants/{seed.rest_id}/billing-config", headers=seed.owner_hdr).status_code == 200
    assert client.get(f"/api/v1/restaurants/{seed.rest_id}/bills", headers=seed.owner_hdr).status_code == 200
    assert client.get(f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}", headers=seed.owner_hdr).status_code == 200
    assert client.get(f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}/receipt", headers=seed.owner_hdr).status_code == 200
    receipt_pdf = client.get(
        f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}/receipt.pdf",
        headers=seed.owner_hdr,
    )
    assert receipt_pdf.status_code == 200
    assert receipt_pdf.headers["content-type"].startswith("application/pdf")
    guest_receipt = client.get(
        f"/api/v1/public/restaurants/{seed.slug}/orders/{order_id}/receipt",
        headers=guest_hdr,
    )
    assert guest_receipt.status_code == 200
    kot_pdf = client.get(
        f"/api/v1/restaurants/{seed.rest_id}/orders/{order_id}/kot.pdf",
        headers=seed.owner_hdr,
    )
    assert kot_pdf.status_code == 200

    # --- Nothing was deleted or mutated by the blocked writes ---
    with env.session_factory() as s:
        order_row = s.get(Order, uuid.UUID(order_id))
        bill_row = s.get(Bill, uuid.UUID(bill_id))
        assert order_row is not None and order_row.status != "closed"
        assert bill_row is not None and bill_row.paid_minor == 1000
        assert bill_row.status != "void"
        orders = s.scalars(select(Order).where(Order.restaurant_id == uuid.UUID(seed.rest_id))).all()
        assert len(orders) == 1  # blocked guest order created nothing


def test_suspended_blocks_writes_with_suspended_code(a21_env) -> None:
    env = a21_env
    seed = _seed_live_restaurant(env, "suspended")
    order_resp = _place_guest_order(env, seed)
    assert order_resp.status_code == 201, order_resp.text
    order_id = order_resp.json()["id"]

    _force_subscription(env, seed, status="suspended")

    _assert_denied(
        _place_guest_order(env, seed, "Table 9"),
        "SUBSCRIPTION_SUSPENDED",
        "live_guest_ordering_kds",
    )
    _assert_denied(
        env.client.post(
            f"/api/v1/restaurants/{seed.rest_id}/orders/{order_id}/bill",
            headers=seed.owner_hdr,
            json={},
        ),
        "SUBSCRIPTION_SUSPENDED",
        "offline_billing_receipts_kot",
    )
    assert env.client.get(f"/api/v1/public/restaurants/{seed.slug}/menu").status_code == 200


def test_canceled_inside_access_period_allows_writes_after_period_blocks(a21_env) -> None:
    env = a21_env
    seed = _seed_live_restaurant(env, "canceled")
    now = datetime.now(timezone.utc)

    _force_subscription(
        env,
        seed,
        status="canceled",
        current_period_ends_at=now + timedelta(days=5),
    )
    allowed = _place_guest_order(env, seed)
    assert allowed.status_code == 201, allowed.text

    _force_subscription(env, seed, current_period_ends_at=now - timedelta(minutes=1))
    _assert_denied(
        _place_guest_order(env, seed, "Table 3"),
        "SUBSCRIPTION_CANCELED",
        "live_guest_ordering_kds",
    )
    assert env.client.get(f"/api/v1/public/restaurants/{seed.slug}/menu").status_code == 200


def test_feature_override_off_blocks_only_that_surface(a21_env) -> None:
    env = a21_env
    seed = _seed_live_restaurant(env, "override")
    order_resp = _place_guest_order(env, seed)
    assert order_resp.status_code == 201, order_resp.text
    order_id = order_resp.json()["id"]

    with env.session_factory() as s:
        set_entitlement_override(
            s,
            subscription_id=seed.sub_id,
            feature_key="live_guest_ordering_kds",
            value=False,
            reason="A2.1 test override",
            created_by_email="operator@a21.test",
        )
        s.commit()

    _assert_denied(
        _place_guest_order(env, seed, "Table 4"),
        "FEATURE_NOT_ENTITLED",
        "live_guest_ordering_kds",
    )
    # Billing surface is unaffected by the ordering override.
    bill_resp = env.client.post(
        f"/api/v1/restaurants/{seed.rest_id}/orders/{order_id}/bill",
        headers=seed.owner_hdr,
        json={},
    )
    assert bill_resp.status_code == 201, bill_resp.text
    bill_id = bill_resp.json()["id"]

    with env.session_factory() as s:
        set_entitlement_override(
            s,
            subscription_id=seed.sub_id,
            feature_key="offline_billing_receipts_kot",
            value=False,
            reason="A2.1 test override",
            created_by_email="operator@a21.test",
        )
        s.commit()

    _assert_denied(
        env.client.post(
            f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}/payments",
            headers=seed.owner_hdr,
            json={"method": "cash", "amount_minor": 1000},
        ),
        "FEATURE_NOT_ENTITLED",
        "offline_billing_receipts_kot",
    )
    # Reads still preserved under overrides.
    assert env.client.get(f"/api/v1/public/restaurants/{seed.slug}/menu").status_code == 200
    assert (
        env.client.get(
            f"/api/v1/restaurants/{seed.rest_id}/bills/{bill_id}", headers=seed.owner_hdr
        ).status_code
        == 200
    )
