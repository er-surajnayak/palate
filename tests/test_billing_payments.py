"""Unit and PostgreSQL integration tests for offline billing, Cash/UPI/Card payment recording, refunds, RBAC, and RLS."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from alembic import command
from alembic.config import Config
from backend.app.api.main import create_app
from backend.app.api.routers.orders import ChefOrderResponse
from backend.app.auth.dev_auth import DevAuthManager
from backend.app.auth.password_auth import ChefAuthManager, CompositeTokenVerifier, provision_chef_account
from backend.app.core.config import Settings
from backend.app.db.models import AccountSubscription, Bill, RestaurantMembership, UserProfile
from backend.app.schemas.menu import (
    AvailabilityStatus,
    DietaryType,
    MenuCategory,
    MenuItem,
    RestaurantMenu,
    SourceReference,
)
from backend.app.services.billing import (
    BillStatus,
    BillingConflictError,
    BillingValidationError,
    PaymentMethod,
    PaymentStatus,
    compute_bill_totals,
    derive_bill_status,
    generate_bill_for_order,
    record_bill_payment,
    validate_payment_submission,
    validate_refund_submission,
)
from backend.app.services.orders import OrderItemInput, create_public_order
from backend.app.services.persistence import MenuLifecycleService


# ---------------------------------------------------------------------------
# Non-DB Unit Tests (run locally AND in CI)
# ---------------------------------------------------------------------------


def test_integer_bill_totals_tax_exclusive_and_inclusive():
    # Tax-exclusive: 1000.00 subtotal - 100.00 discount = 900.00
    # + 5% service charge (45.00) = 945.00 taxable
    # + CGST 2.5% (23.63 -> 2363) + SGST 2.5% (23.63 -> 2363) = 992.26 (99226 minor)
    res = compute_bill_totals(
        subtotal_minor=100000,
        discount_minor=10000,
        service_charge_bps=500,
        tax_components=[{"name": "CGST", "bps": 250}, {"name": "SGST", "bps": 250}],
        tax_inclusive=False,
    )
    assert res["service_charge_minor"] == 4500
    assert res["tax_breakdown"] == [
        {"name": "CGST", "bps": 250, "amount_minor": 2363},
        {"name": "SGST", "bps": 250, "amount_minor": 2363},
    ]
    assert res["tax_total_minor"] == 4726
    assert res["grand_total_minor"] == 99226

    # Tax-inclusive: grand total stays 1050.00 (105000), extracted 5% GST = 50.00 (2500 + 2500)
    inc = compute_bill_totals(
        subtotal_minor=105000,
        discount_minor=0,
        service_charge_bps=0,
        tax_components=[{"name": "CGST", "bps": 250}, {"name": "SGST", "bps": 250}],
        tax_inclusive=True,
    )
    assert inc["grand_total_minor"] == 105000
    assert inc["tax_total_minor"] == 5000
    assert sum(t["amount_minor"] for t in inc["tax_breakdown"]) == 5000

    # Invalid discount > subtotal rejected
    with pytest.raises(BillingValidationError, match="exceed the subtotal"):
        compute_bill_totals(subtotal_minor=10000, discount_minor=15000)


def test_bill_status_lifecycle_and_split_tender_math():
    # 0 paid -> finalized
    assert (
        derive_bill_status(
            current_status=BillStatus.FINALIZED.value,
            grand_total_minor=100000,
            gross_paid_minor=0,
            refunded_minor=0,
        )
        == BillStatus.FINALIZED
    )
    # 300 cash -> partially_paid
    assert (
        derive_bill_status(
            current_status=BillStatus.FINALIZED.value,
            grand_total_minor=100000,
            gross_paid_minor=30000,
            refunded_minor=0,
        )
        == BillStatus.PARTIALLY_PAID
    )
    # 300 cash + 500 UPI + 200 card = 1000 -> paid
    assert (
        derive_bill_status(
            current_status=BillStatus.PARTIALLY_PAID.value,
            grand_total_minor=100000,
            gross_paid_minor=100000,
            refunded_minor=0,
        )
        == BillStatus.PAID
    )
    # Full refund -> refunded
    assert (
        derive_bill_status(
            current_status=BillStatus.PAID.value,
            grand_total_minor=100000,
            gross_paid_minor=100000,
            refunded_minor=100000,
        )
        == BillStatus.REFUNDED
    )
    # Partial refund -> partially_paid
    assert (
        derive_bill_status(
            current_status=BillStatus.PAID.value,
            grand_total_minor=100000,
            gross_paid_minor=100000,
            refunded_minor=20000,
        )
        == BillStatus.PARTIALLY_PAID
    )
    # Void stays void
    assert (
        derive_bill_status(
            current_status=BillStatus.VOID.value,
            grand_total_minor=100000,
            gross_paid_minor=0,
            refunded_minor=0,
        )
        == BillStatus.VOID
    )


def test_payment_and_refund_validation_rules():
    assert (
        validate_payment_submission(
            bill_status="finalized",
            grand_total_minor=100000,
            net_paid_minor=0,
            amount_minor=30000,
            method="cash",
        )
        == PaymentMethod.CASH
    )
    assert (
        validate_payment_submission(
            bill_status="partially_paid",
            grand_total_minor=100000,
            net_paid_minor=30000,
            amount_minor=50000,
            method="upi_offline",
        )
        == PaymentMethod.UPI_OFFLINE
    )
    assert (
        validate_payment_submission(
            bill_status="partially_paid",
            grand_total_minor=100000,
            net_paid_minor=80000,
            amount_minor=20000,
            method="card_pos",
        )
        == PaymentMethod.CARD_POS
    )

    with pytest.raises(BillingValidationError, match="greater than zero"):
        validate_payment_submission(
            bill_status="finalized", grand_total_minor=10000, net_paid_minor=0, amount_minor=0, method="cash"
        )
    with pytest.raises(BillingValidationError, match="greater than zero"):
        validate_payment_submission(
            bill_status="finalized", grand_total_minor=10000, net_paid_minor=0, amount_minor=-500, method="cash"
        )
    with pytest.raises(BillingValidationError, match="exceeds outstanding"):
        validate_payment_submission(
            bill_status="partially_paid",
            grand_total_minor=10000,
            net_paid_minor=6000,
            amount_minor=4001,
            method="cash",
        )
    with pytest.raises(BillingConflictError, match="voided"):
        validate_payment_submission(
            bill_status="void", grand_total_minor=10000, net_paid_minor=0, amount_minor=1000, method="cash"
        )
    with pytest.raises(BillingConflictError, match="fully paid"):
        validate_payment_submission(
            bill_status="paid", grand_total_minor=10000, net_paid_minor=10000, amount_minor=1000, method="cash"
        )
    with pytest.raises(BillingValidationError, match="Unsupported payment method"):
        validate_payment_submission(
            bill_status="finalized", grand_total_minor=10000, net_paid_minor=0, amount_minor=1000, method="crypto"
        )

    # Refund validations
    validate_refund_submission(
        payment_status=PaymentStatus.RECORDED.value,
        payment_amount_minor=50000,
        already_refunded_for_payment=20000,
        amount_minor=30000,
        reason="Cancelled dessert",
    )
    with pytest.raises(BillingValidationError, match="exceeds refundable"):
        validate_refund_submission(
            payment_status="recorded",
            payment_amount_minor=50000,
            already_refunded_for_payment=20000,
            amount_minor=30001,
            reason="Over-refund",
        )
    with pytest.raises(BillingValidationError, match="reason is required"):
        validate_refund_submission(
            payment_status="recorded",
            payment_amount_minor=50000,
            already_refunded_for_payment=0,
            amount_minor=1000,
            reason="   ",
        )


def test_migration_0010_rls_and_tenant_safe_constraints():
    src = Path("alembic/versions/0010_billing_and_payments.py").read_text(encoding="utf-8")
    for table in ("restaurant_billing_configs", "bills", "payment_records", "refund_records"):
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;" in src
    assert '["restaurant_id", "bill_id"]' in src
    assert '["bills.restaurant_id", "bills.id"]' in src
    assert '["restaurant_id", "payment_record_id"]' in src
    assert "ck_payment_records_amount_positive" in src
    assert "uq_payment_records_rest_req" in src


def test_chef_order_response_excludes_all_billing_fields():
    fields = set(ChefOrderResponse.model_fields.keys())
    for forbidden in (
        "bill_id",
        "bill_number",
        "bill_status",
        "bill_grand_total_minor",
        "bill_paid_minor",
        "currency",
        "total_minor",
    ):
        assert forbidden not in fields


# ---------------------------------------------------------------------------
# PostgreSQL Integration Tests (run in CI Postgres 17 / local TEST_DATABASE_URL)
# ---------------------------------------------------------------------------


def _migrate_and_session():
    db_url = Settings().test_database_url
    if not db_url:
        pytest.skip("TEST_DATABASE_URL is not configured.")
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = create_engine(db_url, pool_pre_ping=True)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, factory


def _seed_restaurant_with_order(session, label: str, item_price: str = "1000"):
    suffix = uuid.uuid4().hex[:8]
    owner_id = uuid.uuid4()
    owner_email = f"owner-{label}-{suffix}@example.test"
    mgr_id = uuid.uuid4()
    mgr_email = f"mgr-{label}-{suffix}@example.test"
    staff_id = uuid.uuid4()
    staff_email = f"staff-{label}-{suffix}@example.test"
    session.add_all(
        [
            UserProfile(id=owner_id, email=owner_email, full_name=f"Owner {label}", account_role="standard"),
            UserProfile(id=mgr_id, email=mgr_email, full_name=f"Manager {label}", account_role="standard"),
            UserProfile(id=staff_id, email=staff_email, full_name=f"Staff {label}", account_role="standard"),
        ]
    )
    session.flush()

    svc = MenuLifecycleService(session)
    rest = svc.create_restaurant(
        name=f"Billing Test {label} {suffix}",
        slug=f"bill-{label}-{suffix}",
        currency="INR",
        timezone_name="Asia/Kolkata",
        actor=owner_email,
    )
    # A2.1: billing writes fail closed without a linked subscription; link an
    # active one in the fixture (test-only, no production bypass).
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
    session.add_all(
        [
            RestaurantMembership(restaurant_id=rest.id, user_id=owner_id, role="owner"),
            RestaurantMembership(restaurant_id=rest.id, user_id=mgr_id, role="manager"),
            RestaurantMembership(restaurant_id=rest.id, user_id=staff_id, role="staff"),
        ]
    )
    menu = svc.create_menu(restaurant_id=rest.id, name="Main Menu", actor=owner_email)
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
                        item_id="platter_1",
                        original_name="Signature Platter",
                        normalised_name="signature platter",
                        base_price=Decimal(item_price),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=src,
                    )
                ],
            )
        ],
    )
    draft = svc.persist_draft_revision(
        restaurant_id=rest.id,
        menu_id=menu.id,
        menu_snapshot=snap,
        change_reason="Seed billing test",
        actor=owner_email,
    )
    approved = svc.review_and_approve_revision(
        restaurant_id=rest.id,
        menu_id=menu.id,
        revision_id=draft.id,
        reviewer=owner_email,
        allow_unresolved_ambiguities=True,
    )
    svc.publish_revision(
        restaurant_id=rest.id,
        menu_id=menu.id,
        revision_id=approved.id,
        actor=owner_email,
    )
    order, _, _ = create_public_order(
        session,
        slug=rest.slug,
        table_number="Table 5",
        menu_id=menu.id,
        client_request_id=f"ord-{uuid.uuid4().hex}",
        items=[OrderItemInput(item_id="platter_1", quantity=1)],
    )
    km_email = f"km-{label}-{suffix}@example.test"
    km = provision_chef_account(
        session,
        email=km_email,
        password="test-kitchen-pass",
        full_name="Kitchen Manager",
        restaurant_ids=[rest.id],
    )
    session.commit()
    return {
        "rest": rest,
        "order": order,
        "owner_id": owner_id,
        "owner_email": owner_email,
        "mgr_id": mgr_id,
        "mgr_email": mgr_email,
        "staff_id": staff_id,
        "staff_email": staff_email,
        "km": km,
        "km_email": km_email,
    }


def test_postgres_integration_rls_enabled_on_billing_tables():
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
                  AND c.relname IN ('restaurant_billing_configs', 'bills', 'payment_records', 'refund_records')
                ORDER BY c.relname;
                """
            )
        ).fetchall()
        assert {name: bool(rls) for name, rls in rows} == {
            "bills": True,
            "payment_records": True,
            "refund_records": True,
            "restaurant_billing_configs": True,
        }
    finally:
        session.close()
        engine.dispose()


def test_postgres_integration_payments_split_tender_refunds_rbac_and_isolation():
    engine, factory = _migrate_and_session()
    session = factory()
    try:
        a = _seed_restaurant_with_order(session, "a", item_price="1000")
        b = _seed_restaurant_with_order(session, "b", item_price="500")

        dev_mgr = DevAuthManager()
        chef_mgr = ChefAuthManager(secret="b" * 40)
        app = create_app(
            settings=Settings(
                PALATE_ENV="local",
                PALATE_ENABLE_DEV_AUTH=True,
                PALATE_CHEF_JWT_SECRET="b" * 40,
            ),
            token_verifier=dev_mgr,
            session_factory=factory,
        )
        app.state.dev_auth_manager = dev_mgr
        app.state.chef_auth_manager = chef_mgr
        app.state.token_verifier = CompositeTokenVerifier(primary=dev_mgr, chef_verifier=chef_mgr)
        client = TestClient(app)

        def _hdr(email: str, uid: uuid.UUID) -> dict[str, str]:
            return {"Authorization": f"Bearer {dev_mgr.issue_token(email=email, user_id=uid)['access_token']}"}

        owner_a_hdr = _hdr(a["owner_email"], a["owner_id"])
        mgr_a_hdr = _hdr(a["mgr_email"], a["mgr_id"])
        staff_a_hdr = _hdr(a["staff_email"], a["staff_id"])
        owner_b_hdr = _hdr(b["owner_email"], b["owner_id"])
        km_a_tok = chef_mgr.issue_token(email=a["km_email"], user_id=a["km"].id)["access_token"]
        km_a_hdr = {"Authorization": f"Bearer {km_a_tok}"}

        rest_a_id = a["rest"].id
        ord_a_id = a["order"].id

        # Generate bill for Restaurant A order (₹1,000 = 100000 paise)
        r_bill = client.post(
            f"/api/v1/restaurants/{rest_a_id}/orders/{ord_a_id}/bill",
            headers=owner_a_hdr,
            json={},
        )
        assert r_bill.status_code == 201
        bill_a = r_bill.json()
        bill_a_id = bill_a["id"]
        assert bill_a["grand_total_minor"] == 100000
        assert bill_a["status"] == "finalized"

        # Chef (Kitchen Manager) MUST get 403 on all billing/payment endpoints
        assert client.get(f"/api/v1/restaurants/{rest_a_id}/bills", headers=km_a_hdr).status_code == 403
        assert client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/payments",
            headers=km_a_hdr,
            json={"method": "cash", "amount_minor": 10000},
        ).status_code == 403

        # Staff MUST get 403
        assert client.get(f"/api/v1/restaurants/{rest_a_id}/bills", headers=staff_a_hdr).status_code == 403

        # Owner B cross-tenant access MUST get 403
        assert client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/payments",
            headers=owner_b_hdr,
            json={"method": "cash", "amount_minor": 10000},
        ).status_code == 403

        # Manager cannot modify billing config (OWNER only)
        assert client.patch(
            f"/api/v1/restaurants/{rest_a_id}/billing-config",
            headers=mgr_a_hdr,
            json={"invoice_prefix": "NEW"},
        ).status_code == 403

        # Reject zero / negative / overpayment
        assert client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/payments",
            headers=owner_a_hdr,
            json={"method": "cash", "amount_minor": 0},
        ).status_code == 422
        assert client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/payments",
            headers=owner_a_hdr,
            json={"method": "cash", "amount_minor": 100001},
        ).status_code == 400

        # Split tender: Cash ₹300 + UPI ₹500 + Card ₹200 = ₹1,000 (Paid)
        idem_cash = f"cash-{uuid.uuid4().hex}"
        r_p1 = client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/payments",
            headers={**mgr_a_hdr, "Idempotency-Key": idem_cash},
            json={"method": "cash", "amount_minor": 30000, "notes": "Received at counter"},
        )
        assert r_p1.status_code == 201
        assert r_p1.json()["status"] == "partially_paid"
        assert r_p1.json()["paid_minor"] == 30000
        assert r_p1.json()["outstanding_minor"] == 70000

        # Duplicate idempotency key returns 200 without creating second payment
        r_p1_dup = client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/payments",
            headers={**mgr_a_hdr, "Idempotency-Key": idem_cash},
            json={"method": "cash", "amount_minor": 30000},
        )
        assert r_p1_dup.status_code == 200
        assert len(r_p1_dup.json()["payments"]) == 1

        r_p2 = client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/payments",
            headers=owner_a_hdr,
            json={
                "method": "upi_offline",
                "amount_minor": 50000,
                "reference_code": "UTR123456789",
                "notes": "Payment verified in merchant UPI app",
            },
        )
        assert r_p2.status_code == 201
        assert r_p2.json()["status"] == "partially_paid"
        assert r_p2.json()["paid_minor"] == 80000

        r_p3 = client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/payments",
            headers=owner_a_hdr,
            json={
                "method": "card_pos",
                "amount_minor": 20000,
                "reference_code": "POS-TRANSACTION-123",
                "notes": "Paid through card machine",
            },
        )
        assert r_p3.status_code == 201
        paid_bill = r_p3.json()
        assert paid_bill["status"] == "paid"
        assert paid_bill["paid_minor"] == 100000
        assert paid_bill["outstanding_minor"] == 0
        assert len(paid_bill["payments"]) == 3

        # Subsequent payment rejected
        assert client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/payments",
            headers=owner_a_hdr,
            json={"method": "cash", "amount_minor": 100},
        ).status_code == 409

        # Owner order response includes bill summary; Chef order response does NOT
        ord_res = client.get(f"/api/v1/restaurants/{rest_a_id}/orders", headers=owner_a_hdr)
        assert ord_res.status_code == 200
        assert ord_res.json()[0]["bill_status"] == "paid"
        kds_res = client.get(f"/api/v1/chef/restaurants/{rest_a_id}/orders", headers=km_a_hdr)
        assert kds_res.status_code == 200
        assert "bill_status" not in kds_res.json()[0]

        # Refund ₹200 card payment -> bill returns to partially_paid, payment record preserved as refunded
        card_payment_id = next(p["id"] for p in paid_bill["payments"] if p["method"] == "card_pos")
        r_ref_over = client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/refunds",
            headers=owner_a_hdr,
            json={"payment_record_id": card_payment_id, "amount_minor": 25000, "reason": "Too high"},
        )
        assert r_ref_over.status_code == 400

        r_ref = client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/refunds",
            headers=mgr_a_hdr,
            json={"payment_record_id": card_payment_id, "amount_minor": 20000, "reason": "Duplicate card swipe"},
        )
        assert r_ref.status_code == 201
        ref_bill = r_ref.json()
        assert ref_bill["status"] == "partially_paid"
        assert ref_bill["paid_minor"] == 80000
        assert ref_bill["refunded_minor"] == 20000
        assert len(ref_bill["payments"]) == 3
        assert next(p for p in ref_bill["payments"] if p["id"] == card_payment_id)["status"] == "refunded"

        # Billing config change does NOT alter frozen receipt_snapshot of historical bill
        assert client.patch(
            f"/api/v1/restaurants/{rest_a_id}/billing-config",
            headers=owner_a_hdr,
            json={
                "gstin": "29ABCDE1234F1Z5",
                "tax_components": [{"name": "CGST", "bps": 250}, {"name": "SGST", "bps": 250}],
            },
        ).status_code == 200
        hist = client.get(f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}", headers=owner_a_hdr).json()
        assert hist["receipt_snapshot"]["restaurant"]["gstin"] is None
        assert hist["tax_total_minor"] == 0

        # Voiding a bill with recorded payments is blocked
        assert client.post(
            f"/api/v1/restaurants/{rest_a_id}/bills/{bill_a_id}/void",
            headers=owner_a_hdr,
            json={"reason": "Test"},
        ).status_code == 409

        # Voiding an unpaid bill blocks subsequent payments
        b_bill = client.post(
            f"/api/v1/restaurants/{b['rest'].id}/orders/{b['order'].id}/bill",
            headers=owner_b_hdr,
            json={},
        ).json()
        assert client.post(
            f"/api/v1/restaurants/{b['rest'].id}/bills/{b_bill['id']}/void",
            headers=owner_b_hdr,
            json={"reason": "Order cancelled"},
        ).status_code == 200
        assert client.post(
            f"/api/v1/restaurants/{b['rest'].id}/bills/{b_bill['id']}/payments",
            headers=owner_b_hdr,
            json={"method": "cash", "amount_minor": 10000},
        ).status_code == 409
    finally:
        session.close()
        engine.dispose()


def test_postgres_integration_concurrent_payments_never_overpay():
    engine, factory = _migrate_and_session()
    session = factory()
    try:
        data = _seed_restaurant_with_order(session, "conc", item_price="1000")
        bill, _ = generate_bill_for_order(
            session,
            restaurant_id=data["rest"].id,
            order_id=data["order"].id,
            actor_email=data["owner_email"],
        )
        session.commit()

        def _pay(idx: int):
            s = factory()
            try:
                record_bill_payment(
                    s,
                    restaurant_id=data["rest"].id,
                    bill_id=bill.id,
                    method="cash",
                    amount_minor=60000,
                    actor_user_id=data["owner_id"],
                    actor_email=data["owner_email"],
                    client_request_id=f"conc-pay-{uuid.uuid4().hex}-{idx}",
                )
                s.commit()
                return "ok"
            except (BillingValidationError, BillingConflictError):
                s.rollback()
                return "rejected"
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = sorted(pool.map(_pay, range(2)))

        assert outcomes == ["ok", "rejected"]
        fresh = session.get(Bill, bill.id)
        session.refresh(fresh)
        assert fresh.paid_minor == 60000
        assert fresh.status == "partially_paid"
    finally:
        session.close()
        engine.dispose()
