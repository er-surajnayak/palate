"""Unit and PostgreSQL integration tests for guest receipt auto-generation, session auth, and SSE."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import os
from types import SimpleNamespace
import uuid

import pytest

from backend.app.api.routers.orders import _filter_guest_order_payload, _strip_owner_fields
from backend.app.services.billing import compute_bill_totals
from backend.app.services.orders.service import (
    OrderAuthError,
    OrderForbiddenError,
    _validate_order_session,
)


def _mock_session_with_order(order):
    return SimpleNamespace(scalar=lambda _stmt: order)


def _make_order(
    *,
    token: str = "valid-guest-token",
    status: str = "placed",
    closed_at=None,
    expires_delta: timedelta = timedelta(hours=6),
    table_key: str = "table 7",
):
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return SimpleNamespace(
        id=uuid.uuid4(),
        restaurant_id=uuid.uuid4(),
        table_key=table_key,
        status=status,
        closed_at=closed_at,
        customer_session_token_hash=digest,
        customer_session_expires_at=datetime.now(timezone.utc) + expires_delta,
        items=[],
    )


def test_validate_order_session_allow_closed_semantics():
    token = "guest-tok-abc123"
    closed_order = _make_order(
        token=token,
        status="closed",
        closed_at=datetime.now(timezone.utc),
    )
    sess = _mock_session_with_order(closed_order)

    # Default allow_closed=False rejects closed orders (active lookup & close mutations return 401)
    with pytest.raises(OrderAuthError):
        _validate_order_session(
            sess,
            restaurant_id=closed_order.restaurant_id,
            session_token=token,
        )

    # Read-only receipt/stream routes pass allow_closed=True and succeed for the matching order
    resolved = _validate_order_session(
        sess,
        restaurant_id=closed_order.restaurant_id,
        session_token=token,
        expected_order_id=closed_order.id,
        expected_table_key="table 7",
        allow_closed=True,
    )
    assert resolved.id == closed_order.id

    # Order-ID mismatch still fails with 403 even when allow_closed=True
    with pytest.raises(OrderForbiddenError):
        _validate_order_session(
            sess,
            restaurant_id=closed_order.restaurant_id,
            session_token=token,
            expected_order_id=uuid.uuid4(),
            allow_closed=True,
        )

    # Table mismatch still fails with 403
    with pytest.raises(OrderForbiddenError):
        _validate_order_session(
            sess,
            restaurant_id=closed_order.restaurant_id,
            session_token=token,
            expected_table_key="table 1",
            allow_closed=True,
        )


def test_validate_order_session_rejects_rejected_expired_and_wrong_token():
    token = "guest-tok-xyz"
    rejected_order = _make_order(token=token, status="rejected", closed_at=datetime.now(timezone.utc))
    with pytest.raises(OrderAuthError):
        _validate_order_session(
            _mock_session_with_order(rejected_order),
            restaurant_id=rejected_order.restaurant_id,
            session_token=token,
            allow_closed=True,
        )

    expired_order = _make_order(
        token=token,
        status="closed",
        closed_at=datetime.now(timezone.utc),
        expires_delta=timedelta(minutes=-1),
    )
    with pytest.raises(OrderAuthError):
        _validate_order_session(
            _mock_session_with_order(expired_order),
            restaurant_id=expired_order.restaurant_id,
            session_token=token,
            allow_closed=True,
        )

    open_order = _make_order(token=token, status="placed")
    with pytest.raises(OrderAuthError):
        _validate_order_session(
            _mock_session_with_order(open_order),
            restaurant_id=open_order.restaurant_id,
            session_token="different-token",
            allow_closed=True,
        )


def test_filter_guest_order_payload_hides_draft_and_void_bills():
    draft_payload = {
        "id": "ord-1",
        "bill_id": "bill-draft",
        "bill_number": "INV-0001",
        "bill_status": "draft",
        "bill_grand_total_minor": 50000,
        "bill_paid_minor": 0,
    }
    filtered_draft = _filter_guest_order_payload(draft_payload)
    assert filtered_draft["bill_id"] is None
    assert filtered_draft["bill_number"] is None
    assert filtered_draft["bill_status"] is None
    assert filtered_draft["bill_grand_total_minor"] is None
    assert filtered_draft["bill_paid_minor"] == 0

    void_payload = {**draft_payload, "bill_status": "void"}
    filtered_void = _filter_guest_order_payload(void_payload)
    assert filtered_void["bill_id"] is None

    finalized_payload = {**draft_payload, "bill_status": "finalized", "bill_paid_minor": 0}
    filtered_finalized = _filter_guest_order_payload(finalized_payload)
    assert filtered_finalized["bill_id"] == "bill-draft"
    assert filtered_finalized["bill_grand_total_minor"] == 50000

    paid_payload = {**draft_payload, "bill_status": "paid", "bill_paid_minor": 50000}
    filtered_paid = _filter_guest_order_payload(paid_payload)
    assert filtered_paid["bill_status"] == "paid"
    assert filtered_paid["bill_paid_minor"] == 50000


def test_strip_owner_fields_removes_bill_and_price_fields_for_kds():
    now_iso = datetime.now(timezone.utc).isoformat()
    owner_payload = {
        "id": "ord-1",
        "restaurant_id": "rest-1",
        "order_number": "ORD-0001",
        "table_number": "Table 3",
        "status": "closed",
        "is_active": False,
        "customer_notes": None,
        "rejection_reason": None,
        "version": 2,
        "created_at": now_iso,
        "updated_at": now_iso,
        "closed_at": now_iso,
        "closed_by": "owner@example.com",
        "currency": "INR",
        "total_minor": 60500,
        "bill_id": "bill-1",
        "bill_number": "INV-0001",
        "bill_status": "paid",
        "bill_grand_total_minor": 60000,
        "bill_paid_minor": 60000,
        "items": [
            {
                "id": "oi-1",
                "item_id": "d1",
                "item_name": "Paneer Tikka",
                "quantity": 2,
                "variant_label": "Full",
                "addon_labels": [],
                "combo_labels": [],
                "specifications": None,
                "status": "completed",
                "created_at": now_iso,
                "updated_at": now_iso,
                "unit_price_minor": 30250,
                "line_total_minor": 60500,
            }
        ],
    }
    stripped = _strip_owner_fields(owner_payload)
    forbidden = {
        "currency",
        "total_minor",
        "bill_id",
        "bill_number",
        "bill_status",
        "bill_grand_total_minor",
        "bill_paid_minor",
        "unit_price_minor",
        "line_total_minor",
    }
    assert forbidden.isdisjoint(stripped.keys())
    assert forbidden.isdisjoint(stripped["items"][0].keys())


def test_receipt_tax_and_totals_accuracy_exclusive_inclusive_and_rounding():
    # Exclusive CGST 2.5% + SGST 2.5% + 5% service charge + 10% discount + nearest_rupee rounding
    excl = compute_bill_totals(
        subtotal_minor=60500,
        discount_type="percent",
        discount_bps=1000,
        service_charge_bps=500,
        tax_components=[{"name": "CGST", "bps": 250}, {"name": "SGST", "bps": 250}],
        tax_inclusive=False,
        rounding_mode="nearest_rupee",
    )
    assert excl["discount_minor"] == 6050
    assert excl["service_charge_minor"] == 2723
    assert excl["tax_total_minor"] == sum(t["amount_minor"] for t in excl["tax_breakdown"])
    assert excl["grand_total_minor"] == (
        excl["subtotal_minor"]
        - excl["discount_minor"]
        + excl["service_charge_minor"]
        + excl["tax_total_minor"]
        + excl["round_off_minor"]
    )
    assert excl["grand_total_minor"] % 100 == 0

    # Inclusive GST 5% preserves tax-inclusive grand total
    incl = compute_bill_totals(
        subtotal_minor=52500,
        tax_components=[{"name": "CGST", "bps": 250}, {"name": "SGST", "bps": 250}],
        tax_inclusive=True,
        rounding_mode="none",
    )
    assert incl["grand_total_minor"] == 52500
    assert incl["tax_total_minor"] == 2500
    assert sum(t["amount_minor"] for t in incl["tax_breakdown"]) == 2500


# ---------------------------------------------------------------------------
# PostgreSQL Integration Tests (run in CI; skip locally when DB absent)
# ---------------------------------------------------------------------------


def _pg_env():
    db_url = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not db_url:
        pytest.skip("TEST_DATABASE_URL not configured")
    pytest.importorskip("psycopg")
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from alembic import command
    from alembic.config import Config
    from backend.app.api.main import create_app
    from backend.app.auth.dev_auth import DevAuthManager
    from backend.app.auth.password_auth import ChefAuthManager, CompositeTokenVerifier, provision_chef_account
    from backend.app.core.config import Settings
    from backend.app.db.models import AccountSubscription, RestaurantMembership, UserProfile
    from backend.app.schemas.menu import (
        AvailabilityStatus,
        DietaryType,
        MenuCategory,
        MenuItem,
        RestaurantMenu,
        SourceReference,
    )
    from backend.app.services.persistence import MenuLifecycleService

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = create_engine(db_url, pool_pre_ping=True)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    dev_mgr = DevAuthManager()
    chef_mgr = ChefAuthManager(secret="g" * 40)
    app = create_app(
        settings=Settings(
            palate_env="local",
            palate_enable_dev_auth=True,
            database_url=db_url,
            palate_chef_jwt_secret="g" * 40,
        ),
        token_verifier=dev_mgr,
        session_factory=factory,
    )
    app.state.dev_auth_manager = dev_mgr
    app.state.chef_auth_manager = chef_mgr
    app.state.token_verifier = CompositeTokenVerifier(primary=dev_mgr, chef_verifier=chef_mgr)
    client = TestClient(app)

    def seed():
        suffix = uuid.uuid4().hex[:8]
        owner_id = uuid.uuid4()
        owner_email = f"rcpt-owner-{suffix}@example.test"
        with factory() as s:
            s.add(UserProfile(id=owner_id, email=owner_email, full_name="Receipt Owner", account_role="standard"))
            s.flush()
            svc = MenuLifecycleService(s)
            rest = svc.create_restaurant(
                name=f"Receipt Garden {suffix}",
                slug=f"rcpt-garden-{suffix}",
                currency="INR",
                timezone_name="Asia/Kolkata",
                actor=owner_email,
            )
            # A2.1: ordering/billing writes fail closed without a linked
            # subscription; link an active one in the fixture (test-only).
            sub = AccountSubscription(
                id=uuid.uuid4(),
                owner_user_id=owner_id,
                plan_code="professional",
                status="active",
                pricing_status="tbd",
                version=1,
            )
            s.add(sub)
            s.flush()
            rest.account_subscription_id = sub.id
            s.add(RestaurantMembership(restaurant_id=rest.id, user_id=owner_id, role="owner"))
            menu = svc.create_menu(restaurant_id=rest.id, name="Main", actor=owner_email)
            src = SourceReference(image_filename="seed.json", page_number=1)
            snap = RestaurantMenu(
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
                                item_id="d_biryani",
                                original_name="Hyderabadi Dum Biryani",
                                normalised_name="hyderabadi dum biryani",
                                dietary_type=DietaryType.NON_VEG,
                                availability=AvailabilityStatus.AVAILABLE,
                                base_price=Decimal("400"),
                                source=src,
                            )
                        ],
                    )
                ],
            )
            draft_rev = svc.persist_draft_revision(
                restaurant_id=rest.id,
                menu_id=menu.id,
                menu_snapshot=snap,
                change_reason="Seed guest receipt test menu",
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
            km = provision_chef_account(
                s,
                email=f"km-{suffix}@example.test",
                password="kitchen-pass-1234",
                full_name="Chef KM",
                restaurant_ids=[rest.id],
            )
            s.commit()
            owner_hdr = {"Authorization": f"Bearer {dev_mgr.issue_token(user_id=owner_id, email=owner_email)['access_token']}"}
            chef_hdr = {"Authorization": f"Bearer {chef_mgr.issue_token(user_id=km.id, email=km.email, full_name=km.full_name)['access_token']}"}
            return rest, menu, owner_hdr, chef_hdr

    return engine, client, seed


def test_postgres_owner_close_auto_generates_receipt_and_preserves_session_for_receipt_only():
    engine, client, seed = _pg_env()
    try:
        rest, menu, owner_hdr, _ = seed()
        other_rest, _, _, _ = seed()

        # Configure GST & service charge
        assert client.patch(
            f"/api/v1/restaurants/{rest.id}/billing-config",
            headers=owner_hdr,
            json={
                "gstin": "29ABCDE1234F1Z5",
                "service_charge_bps": 500,
                "tax_components": [{"name": "CGST", "bps": 250}, {"name": "SGST", "bps": 250}],
                "rounding_mode": "nearest_rupee",
            },
        ).status_code == 200

        # Guest places order
        r_place = client.post(
            f"/api/v1/public/restaurants/{rest.slug}/orders",
            json={
                "table_number": "Table 5",
                "menu_id": str(menu.id),
                "client_request_id": f"ord-{uuid.uuid4().hex}",
                "items": [{"item_id": "d_biryani", "quantity": 2}],
            },
        )
        assert r_place.status_code == 201
        order_id = r_place.json()["id"]
        guest_tok = r_place.headers["X-Palate-Order-Session"]
        guest_hdr = {"X-Palate-Order-Session": guest_tok}

        # Owner closes WITHOUT pre-generating a bill -> finalized bill auto-generated
        r_close = client.post(f"/api/v1/restaurants/{rest.id}/orders/{order_id}/close", headers=owner_hdr)
        assert r_close.status_code == 200
        closed = r_close.json()
        assert closed["status"] == "closed"
        assert closed["bill_id"] is not None
        assert closed["bill_status"] == "finalized"
        assert closed["bill_grand_total_minor"] == 88200  # 800 + 40 svc + 42 GST

        # Active lookup and close mutation MUST return 401 now
        assert client.get(
            f"/api/v1/public/restaurants/{rest.slug}/orders/active?table_number=Table+5",
            headers=guest_hdr,
        ).status_code == 401
        assert client.post(
            f"/api/v1/public/restaurants/{rest.slug}/orders/{order_id}/close",
            headers=guest_hdr,
            json={"table_number": "Table 5"},
        ).status_code == 401

        # Read-only guest receipt JSON & PDF succeed with strict security headers
        r_rcpt = client.get(
            f"/api/v1/public/restaurants/{rest.slug}/orders/{order_id}/receipt",
            headers=guest_hdr,
        )
        assert r_rcpt.status_code == 200
        assert r_rcpt.headers["cache-control"] == "no-store"
        assert r_rcpt.headers["referrer-policy"] == "no-referrer"
        doc = r_rcpt.json()
        assert doc["grand_total_minor"] == 88200
        assert doc["service_charge_minor"] == 4000
        assert doc["tax_total_minor"] == 4200
        assert doc["restaurant"]["gstin"] == "29ABCDE1234F1Z5"

        r_pdf = client.get(
            f"/api/v1/public/restaurants/{rest.slug}/orders/{order_id}/receipt.pdf?paper=80mm",
            headers=guest_hdr,
        )
        assert r_pdf.status_code == 200
        assert r_pdf.content.startswith(b"%PDF")

        # Auth boundaries: wrong token -> 401, wrong order -> 403, cross-tenant -> 401
        assert client.get(
            f"/api/v1/public/restaurants/{rest.slug}/orders/{order_id}/receipt",
            headers={"X-Palate-Order-Session": "bad-token"},
        ).status_code == 401
        assert client.get(
            f"/api/v1/public/restaurants/{rest.slug}/orders/{uuid.uuid4()}/receipt",
            headers=guest_hdr,
        ).status_code == 403
        assert client.get(
            f"/api/v1/public/restaurants/{other_rest.slug}/orders/{order_id}/receipt",
            headers=guest_hdr,
        ).status_code == 401

        # New order on same table generates a brand-new ORD-0002
        r_next = client.post(
            f"/api/v1/public/restaurants/{rest.slug}/orders",
            json={
                "table_number": "Table 5",
                "menu_id": str(menu.id),
                "client_request_id": f"ord-{uuid.uuid4().hex}",
                "items": [{"item_id": "d_biryani", "quantity": 1}],
            },
        )
        assert r_next.status_code == 201
        assert r_next.json()["id"] != order_id
        assert r_next.json()["order_number"] == "ORD-0002"
    finally:
        engine.dispose()


def test_postgres_guest_close_draft_finalize_payment_and_rejected_order():
    engine, client, seed = _pg_env()
    try:
        rest, menu, owner_hdr, chef_hdr = seed()

        # 1. Guest closes order -> auto-generated finalized bill returned & readable
        r1 = client.post(
            f"/api/v1/public/restaurants/{rest.slug}/orders",
            json={
                "table_number": "Table 2",
                "menu_id": str(menu.id),
                "client_request_id": f"g1-{uuid.uuid4().hex}",
                "items": [{"item_id": "d_biryani", "quantity": 1}],
            },
        )
        oid1 = r1.json()["id"]
        tok1 = r1.headers["X-Palate-Order-Session"]
        r1_close = client.post(
            f"/api/v1/public/restaurants/{rest.slug}/orders/{oid1}/close",
            headers={"X-Palate-Order-Session": tok1},
            json={"table_number": "Table 2"},
        )
        assert r1_close.status_code == 200
        assert r1_close.json()["bill_id"] is not None
        assert r1_close.json()["bill_status"] == "finalized"
        assert client.get(
            f"/api/v1/public/restaurants/{rest.slug}/orders/{oid1}/receipt",
            headers={"X-Palate-Order-Session": tok1},
        ).status_code == 200

        # 2. Draft bill hidden from guest; finalizing reveals it; payment reflected; closing keeps bill
        r2 = client.post(
            f"/api/v1/public/restaurants/{rest.slug}/orders",
            json={
                "table_number": "Table 3",
                "menu_id": str(menu.id),
                "client_request_id": f"g2-{uuid.uuid4().hex}",
                "items": [{"item_id": "d_biryani", "quantity": 1}],
            },
        )
        oid2 = r2.json()["id"]
        tok2 = r2.headers["X-Palate-Order-Session"]
        r_draft = client.post(
            f"/api/v1/restaurants/{rest.id}/orders/{oid2}/bill",
            headers=owner_hdr,
            json={"as_draft": True},
        )
        assert r_draft.status_code == 201
        bill_id = r_draft.json()["id"]
        assert client.get(
            f"/api/v1/public/restaurants/{rest.slug}/orders/{oid2}/receipt",
            headers={"X-Palate-Order-Session": tok2},
        ).status_code == 404

        assert client.post(
            f"/api/v1/restaurants/{rest.id}/bills/{bill_id}/finalize",
            headers=owner_hdr,
        ).status_code == 200
        assert client.post(
            f"/api/v1/restaurants/{rest.id}/bills/{bill_id}/payments",
            headers=owner_hdr,
            json={"method": "cash", "amount_minor": 40000},
        ).status_code == 201
        r2_close = client.post(f"/api/v1/restaurants/{rest.id}/orders/{oid2}/close", headers=owner_hdr)
        assert r2_close.status_code == 200
        assert r2_close.json()["bill_id"] == bill_id
        assert r2_close.json()["bill_status"] == "paid"
        rcpt2 = client.get(
            f"/api/v1/public/restaurants/{rest.slug}/orders/{oid2}/receipt",
            headers={"X-Palate-Order-Session": tok2},
        ).json()
        assert rcpt2["has_payment_records"] is True
        assert rcpt2["paid_minor"] == 40000
        assert rcpt2["bill_status"] == "paid"

        # 3. Rejected order wipes token -> receipt returns 401
        r3 = client.post(
            f"/api/v1/public/restaurants/{rest.slug}/orders",
            json={
                "table_number": "Table 4",
                "menu_id": str(menu.id),
                "client_request_id": f"g3-{uuid.uuid4().hex}",
                "items": [{"item_id": "d_biryani", "quantity": 1}],
            },
        )
        oid3 = r3.json()["id"]
        tok3 = r3.headers["X-Palate-Order-Session"]
        assert client.post(
            f"/api/v1/chef/restaurants/{rest.id}/orders/{oid3}/status",
            headers=chef_hdr,
            json={"action": "reject", "rejection_reason": "Out of rice"},
        ).status_code == 200
        assert client.get(
            f"/api/v1/public/restaurants/{rest.slug}/orders/{oid3}/receipt",
            headers={"X-Palate-Order-Session": tok3},
        ).status_code == 401
    finally:
        engine.dispose()


def test_void_bill_publishes_order_updated_clearing_bill_fields():
    from backend.app.api.routers.billing import _commit_and_publish_bill_order_event

    now = datetime.now(timezone.utc)
    rest_id = uuid.uuid4()
    order_id = uuid.uuid4()
    order = SimpleNamespace(
        id=order_id,
        restaurant_id=rest_id,
        order_number="ORD-0077",
        table_number="Table 6",
        status="closed",
        customer_notes=None,
        rejection_reason=None,
        version=2,
        created_at=now,
        updated_at=now,
        preparing_at=None,
        completed_at=None,
        rejected_at=None,
        closed_at=now,
        closed_by="owner@example.test",
        currency="INR",
        total_minor=40000,
        items=[],
    )
    voided_bill = SimpleNamespace(
        id=uuid.uuid4(),
        bill_number="INV-0077",
        status="void",
        grand_total_minor=40000,
        paid_minor=0,
    )
    committed = False
    published: list[tuple[uuid.UUID, dict]] = []

    class FakeBroker:
        def publish(self, r_id, event):
            published.append((r_id, event))

    class FakeSession:
        def scalar(self, _stmt):
            return order

        def commit(self):
            nonlocal committed
            committed = True

    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(order_broker=FakeBroker())))
    _commit_and_publish_bill_order_event(
        req,
        FakeSession(),
        restaurant_id=rest_id,
        order_id=order_id,
        bill=voided_bill,
    )
    assert committed is True
    assert len(published) == 1
    pub_rest_id, event = published[0]
    assert pub_rest_id == rest_id
    assert event["event"] == "order_updated"
    ord_payload = event["order"]
    assert ord_payload["id"] == str(order_id)
    assert "bill_id" in ord_payload and ord_payload["bill_id"] is None
    assert "bill_number" in ord_payload and ord_payload["bill_number"] is None
    assert "bill_status" in ord_payload and ord_payload["bill_status"] is None
    assert "bill_grand_total_minor" in ord_payload and ord_payload["bill_grand_total_minor"] is None
    assert "bill_paid_minor" in ord_payload and ord_payload["bill_paid_minor"] == 0

    stripped = _strip_owner_fields(ord_payload)
    for forbidden in (
        "currency",
        "total_minor",
        "bill_id",
        "bill_number",
        "bill_status",
        "bill_grand_total_minor",
        "bill_paid_minor",
    ):
        assert forbidden not in stripped


def test_owner_reclose_does_not_regenerate_bill_when_did_close_is_false(monkeypatch):
    from backend.app.api.routers import orders as orders_router

    now = datetime.now(timezone.utc)
    rest_id = uuid.uuid4()
    order_id = uuid.uuid4()
    already_closed = SimpleNamespace(
        id=order_id,
        restaurant_id=rest_id,
        order_number="ORD-0088",
        table_number="Table 8",
        status="closed",
        customer_notes=None,
        rejection_reason=None,
        version=3,
        created_at=now,
        updated_at=now,
        preparing_at=None,
        completed_at=None,
        rejected_at=None,
        closed_at=now,
        closed_by="owner@example.test",
        currency="INR",
        total_minor=40000,
        items=[],
    )
    ensure_called = False
    published: list[tuple[uuid.UUID, dict]] = []

    class FakeBroker:
        def publish(self, r_id, event):
            published.append((r_id, event))

    class FakeSession:
        def scalars(self, _stmt):
            return SimpleNamespace(all=lambda: [])

        def commit(self):
            return None

    def fake_close_order(*_args, **_kwargs):
        return already_closed, False

    def fake_ensure(*_args, **_kwargs):
        nonlocal ensure_called
        ensure_called = True
        return None

    monkeypatch.setattr(orders_router, "close_order", fake_close_order)
    monkeypatch.setattr(orders_router, "ensure_finalized_bill_for_order", fake_ensure)

    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(order_broker=FakeBroker())))
    access = SimpleNamespace(restaurant_id=rest_id, user=SimpleNamespace(email="owner@example.test"))
    result = orders_router.close_owner_order(
        restaurant_id=rest_id,
        order_id=order_id,
        request=req,
        # A2.1: handler now receives EntitlementContext (dependency enforces
        # live_guest_ordering_kds); direct call passes a namespace stand-in.
        ent=SimpleNamespace(access=access),
        session=FakeSession(),
    )
    assert ensure_called is False
    assert published == []
    assert result["status"] == "closed"
    assert result.get("bill_id") is None


def test_postgres_void_bill_sse_and_owner_reclose_does_not_regenerate_bill():
    import asyncio

    engine, client, seed = _pg_env()
    try:
        rest, menu, owner_hdr, _ = seed()

        r_place = client.post(
            f"/api/v1/public/restaurants/{rest.slug}/orders",
            json={
                "table_number": "Table 9",
                "menu_id": str(menu.id),
                "client_request_id": f"void-{uuid.uuid4().hex}",
                "items": [{"item_id": "d_biryani", "quantity": 1}],
            },
        )
        assert r_place.status_code == 201
        order_id = r_place.json()["id"]
        guest_tok = r_place.headers["X-Palate-Order-Session"]
        guest_hdr = {"X-Palate-Order-Session": guest_tok}

        # Owner closes order -> bill_1 auto-generated
        r_close1 = client.post(
            f"/api/v1/restaurants/{rest.id}/orders/{order_id}/close",
            headers=owner_hdr,
        )
        assert r_close1.status_code == 200
        bill_1 = r_close1.json()["bill_id"]
        assert bill_1 is not None
        assert r_close1.json()["bill_status"] == "finalized"

        # Subscribe to broker after initial close
        async def _run_void_scenario():
            q = client.app.state.order_broker.subscribe(rest.id)
            try:
                # 1. Void bill_1 -> SSE order_updated clears bill fields; guest receipt 404
                r_void = client.post(
                    f"/api/v1/restaurants/{rest.id}/bills/{bill_1}/void",
                    headers=owner_hdr,
                    json={"reason": "Incorrect order line"},
                )
                assert r_void.status_code == 200
                assert r_void.json()["status"] == "void"

                void_evt = await asyncio.wait_for(q.get(), timeout=2.0)
                assert void_evt["event"] == "order_updated"
                void_ord = void_evt["order"]
                assert void_ord["id"] == order_id
                assert void_ord["bill_id"] is None
                assert void_ord["bill_number"] is None
                assert void_ord["bill_status"] is None
                assert void_ord["bill_grand_total_minor"] is None
                assert void_ord["bill_paid_minor"] == 0

                assert client.get(
                    f"/api/v1/public/restaurants/{rest.slug}/orders/{order_id}/receipt",
                    headers=guest_hdr,
                ).status_code == 404

                # 2. Owner re-closes order after void -> MUST NOT regenerate finalized bill or emit SSE
                r_close2 = client.post(
                    f"/api/v1/restaurants/{rest.id}/orders/{order_id}/close",
                    headers=owner_hdr,
                )
                assert r_close2.status_code == 200
                assert r_close2.json()["bill_id"] is None
                assert r_close2.json()["bill_status"] is None
                await asyncio.sleep(0.05)
                assert q.empty() is True
                assert client.get(
                    f"/api/v1/public/restaurants/{rest.slug}/orders/{order_id}/receipt",
                    headers=guest_hdr,
                ).status_code == 404
                bills_after_reclose = client.get(
                    f"/api/v1/restaurants/{rest.id}/bills",
                    headers=owner_hdr,
                ).json()["bills"]
                assert len(bills_after_reclose) == 1
                assert bills_after_reclose[0]["status"] == "void"

                # 3. Explicit Generate Bill creates bill_2, emits SSE, and guest receipt returns 200
                r_gen = client.post(
                    f"/api/v1/restaurants/{rest.id}/orders/{order_id}/bill",
                    headers=owner_hdr,
                    json={},
                )
                assert r_gen.status_code == 201
                bill_2 = r_gen.json()["id"]
                assert bill_2 != bill_1
                assert r_gen.json()["status"] == "finalized"

                gen_evt = await asyncio.wait_for(q.get(), timeout=2.0)
                assert gen_evt["event"] == "order_updated"
                assert gen_evt["order"]["bill_id"] == bill_2
                assert gen_evt["order"]["bill_status"] == "finalized"

                r_rcpt = client.get(
                    f"/api/v1/public/restaurants/{rest.slug}/orders/{order_id}/receipt",
                    headers=guest_hdr,
                )
                assert r_rcpt.status_code == 200
                assert r_rcpt.json()["bill_id"] == bill_2
            finally:
                client.app.state.order_broker.unsubscribe(rest.id, q)

        asyncio.run(_run_void_scenario())
    finally:
        engine.dispose()
