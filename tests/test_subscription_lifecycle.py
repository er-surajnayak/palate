"""Slice D subscription entitlement and downgrade-preview tests.

The numeric caps below are test fixtures only.  Production pricing and plan
limits remain TBD by Suraj and must be supplied through configuration.
"""

import pytest

from backend.app.services.subscriptions import (
    AddOnEntitlements,
    PlanCode,
    PlanEntitlements,
    SubscriptionState,
    SubscriptionValidationError,
    entitlements_for,
    parse_plan_code,
    preview_plan_change,
)


STARTER = PlanEntitlements(
    plan=PlanCode.STARTER,
    included_tables=10,
    included_outlets=1,
    features=frozenset({"qr_menu", "basic_analytics"}),
    commission_bps=100,
)
PROFESSIONAL = PlanEntitlements(
    plan=PlanCode.PROFESSIONAL,
    included_tables=30,
    included_outlets=3,
    features=frozenset({"qr_menu", "basic_analytics", "advanced_analytics"}),
    commission_bps=0,
)
ENTERPRISE = PlanEntitlements(
    plan=PlanCode.ENTERPRISE,
    included_tables=None,
    included_outlets=None,
    features=frozenset({"qr_menu", "advanced_analytics", "white_label"}),
    commission_bps=0,
)


def test_no_free_plan_trial_is_a_state():
    with pytest.raises(SubscriptionValidationError, match="does not have a free plan"):
        parse_plan_code("free")

    preview = preview_plan_change(
        current=STARTER,
        target=STARTER,
        state=SubscriptionState.TRIAL,
        table_ids=[f"table-{index}" for index in range(10)],
        outlet_ids=["outlet-1"],
    )
    assert preview.state is SubscriptionState.TRIAL
    assert not preview.requires_excess_resolution


def test_downgrade_reports_reversible_table_excess_without_deleting():
    table_ids = [f"table-{index}" for index in range(1, 26)]
    preview = preview_plan_change(
        current=PROFESSIONAL,
        target=STARTER,
        table_ids=table_ids,
        outlet_ids=["outlet-1"],
    )

    assert preview.is_downgrade
    assert preview.tables.used == 25
    assert preview.tables.allowance == 10
    assert preview.tables.excess == 15
    assert preview.tables.excess_ids == tuple(table_ids[10:])
    assert preview.lost_features == frozenset({"advanced_analytics"})


def test_paid_add_on_can_cover_downgrade_excess():
    preview = preview_plan_change(
        current=PROFESSIONAL,
        target=STARTER,
        table_ids=[f"table-{index}" for index in range(25)],
        outlet_ids=["outlet-1", "outlet-2"],
        add_ons=AddOnEntitlements(extra_tables=15, extra_outlets=1),
    )

    assert not preview.requires_excess_resolution
    assert preview.tables.allowance == 25
    assert preview.outlets.allowance == 2


def test_enterprise_custom_entitlements_are_uncapped():
    preview = preview_plan_change(
        current=PROFESSIONAL,
        target=ENTERPRISE,
        table_ids=[f"table-{index}" for index in range(100)],
        outlet_ids=[f"outlet-{index}" for index in range(20)],
    )

    assert preview.tables.allowance is None
    assert preview.outlets.allowance is None
    assert not preview.requires_excess_resolution
    assert preview.gained_features == frozenset({"white_label"})


def test_entitlement_lookup_requires_configuration():
    configuration = {PlanCode.STARTER: STARTER}
    assert entitlements_for("starter", configuration) is STARTER
    with pytest.raises(SubscriptionValidationError, match="No entitlement configuration"):
        entitlements_for("professional", configuration)


def test_duplicate_resource_ids_are_rejected():
    with pytest.raises(SubscriptionValidationError, match="table_ids must be unique"):
        preview_plan_change(
            current=PROFESSIONAL,
            target=STARTER,
            table_ids=["table-1", "table-1"],
        )



# ---------------------------------------------------------------------------
# API / persistence tests (SQLite harness; PostgreSQL RLS/migration in CI)
# ---------------------------------------------------------------------------

import uuid

from fastapi.testclient import TestClient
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
    Base,
    Restaurant,
    RestaurantMembership,
    RestaurantTable,
    SubscriptionAddOnCatalog,
    SubscriptionEntitlementConfig,
    UserProfile,
)


@compiles(PG_UUID, "sqlite")
def _compile_subscription_uuid_sqlite(_element, _compiler, **_kw):
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_subscription_jsonb_sqlite(_element, _compiler, **_kw):
    return "JSON"


def _subscription_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # Partial unique index uses PostgreSQL WHERE syntax; SQLite supports it too.
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    ids = {name: uuid.uuid4() for name in ("owner", "manager", "staff", "chef", "admin", "restaurant")}
    with SessionLocal() as session:
        session.add_all(
            [
                UserProfile(id=ids["owner"], email="owner@sub.test", account_role="standard"),
                UserProfile(id=ids["manager"], email="manager@sub.test", account_role="standard"),
                UserProfile(id=ids["staff"], email="staff@sub.test", account_role="standard"),
                UserProfile(id=ids["chef"], email="chef@sub.test", account_role="chef"),
                UserProfile(id=ids["admin"], email="admin@sub.test", account_role="platform_admin"),
                Restaurant(id=ids["restaurant"], name="Sub Test", slug=f"sub-{uuid.uuid4().hex[:8]}"),
            ]
        )
        session.flush()
        session.add_all(
            [
                RestaurantMembership(restaurant_id=ids["restaurant"], user_id=ids["owner"], role="owner"),
                RestaurantMembership(restaurant_id=ids["restaurant"], user_id=ids["manager"], role="manager"),
                RestaurantMembership(restaurant_id=ids["restaurant"], user_id=ids["staff"], role="staff"),
                RestaurantMembership(restaurant_id=ids["restaurant"], user_id=ids["chef"], role="chef"),
                RestaurantMembership(restaurant_id=ids["restaurant"], user_id=ids["admin"], role="owner"),
                SubscriptionEntitlementConfig(
                    plan_code="starter", version=1, included_tables=10, included_outlets=1,
                    features=["qr_menu"], commission_bps=100, price_minor=None, currency=None,
                ),
                SubscriptionEntitlementConfig(
                    plan_code="professional", version=1, included_tables=30, included_outlets=3,
                    features=["qr_menu", "advanced_analytics"], commission_bps=0,
                    price_minor=None, currency=None,
                ),
                SubscriptionEntitlementConfig(
                    plan_code="enterprise", version=1, included_tables=None, included_outlets=None,
                    features=["qr_menu", "advanced_analytics", "white_label"], commission_bps=0,
                    price_minor=None, currency=None,
                ),
                SubscriptionAddOnCatalog(
                    code="extra_tables_5", name="Extra tables", extra_tables=5,
                    extra_outlets=0, features=[], price_minor=None, currency=None,
                ),
            ]
        )
        for index in range(12):
            session.add(
                RestaurantTable(
                    restaurant_id=ids["restaurant"],
                    public_code=f"SUBT{index:02d}{uuid.uuid4().hex[:4]}",
                    name=f"Table {index + 1}",
                    sort_order=index,
                )
            )
        session.commit()

    dev_auth = DevAuthManager()
    chef_auth = ChefAuthManager(secret="s" * 40)
    app = create_app(
        settings=Settings(palate_env="local", palate_enable_dev_auth=True, palate_chef_jwt_secret="s" * 40),
        token_verifier=CompositeTokenVerifier(primary=dev_auth, chef_verifier=chef_auth),
        session_factory=SessionLocal,
    )

    def override_db():
        session = SessionLocal()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_db
    client = TestClient(app)

    def header(name):
        if name == "chef":
            token = chef_auth.issue_token(user_id=ids[name], email=f"{name}@sub.test")["access_token"]
        else:
            token = dev_auth.issue_token(user_id=ids[name], email=f"{name}@sub.test")["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return client, SessionLocal, ids, header


def test_subscription_api_trial_plan_addon_invoice_and_rbac():
    client, SessionLocal, ids, header = _subscription_client()
    base = f"/api/v1/restaurants/{ids['restaurant']}/subscription"

    for role in ("manager", "staff", "chef"):
        assert client.get(base, headers=header(role)).status_code == 403

    overview = client.post(f"{base}/trial", headers=header("owner"))
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["subscription"]["plan_code"] == "starter"
    assert body["subscription"]["state"] == "trial"
    assert body["usage"]["tables_used"] == 12
    assert body["usage"]["tables_excess"] == 2
    assert all(plan["price_minor"] is None for plan in body["plans"])

    preview = client.post(
        f"{base}/plan-preview", headers=header("owner"), json={"target_plan": "professional"}
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["pricing_status"] == "tbd"
    assert preview.json()["tables"]["excess"] == 0

    upgrade = client.post(
        f"{base}/plan-changes",
        headers=header("owner"),
        json={"target_plan": "professional", "client_request_id": "upgrade-1"},
    )
    assert upgrade.status_code == 201, upgrade.text
    applied = client.post(
        f"{base}/plan-changes/{upgrade.json()['id']}/apply", headers=header("owner"), json={}
    )
    assert applied.status_code == 200, applied.text
    assert client.get(base, headers=header("owner")).json()["subscription"]["plan_code"] == "professional"

    downgrade = client.post(
        f"{base}/plan-changes",
        headers=header("owner"),
        json={"target_plan": "starter", "client_request_id": "downgrade-1"},
    )
    assert downgrade.status_code == 201, downgrade.text
    assert downgrade.json()["status"] == "blocked_excess"
    excess_ids = downgrade.json()["excess_snapshot"]["tables"]["excess_ids"]
    assert len(excess_ids) == 2
    blocked = client.post(
        f"{base}/plan-changes/{downgrade.json()['id']}/apply", headers=header("owner"), json={}
    )
    assert blocked.status_code == 409
    applied_down = client.post(
        f"{base}/plan-changes/{downgrade.json()['id']}/apply",
        headers=header("owner"),
        json={"excess_resolution": {"keep_table_ids": [], "plan_hold_table_ids": excess_ids}},
    )
    assert applied_down.status_code == 200, applied_down.text
    with SessionLocal() as session:
        held = list(session.scalars(select(RestaurantTable).where(RestaurantTable.plan_hold_at.is_not(None))))
        assert {str(table.id) for table in held} == set(excess_ids)
        assert all(not table.is_archived for table in held)

    add_on = client.post(
        f"{base}/add-ons/requests",
        headers=header("owner"),
        json={"catalog_code": "extra_tables_5", "quantity": 1, "client_request_id": "addon-1"},
    )
    assert add_on.status_code == 201, add_on.text
    assert add_on.json()["status"] == "requested"
    assert client.post(
        f"{base}/add-ons/{add_on.json()['id']}/activate", headers=header("owner"), json={}
    ).status_code == 403
    activated = client.post(
        f"{base}/add-ons/{add_on.json()['id']}/activate",
        headers=header("admin"),
        json={"reason": "manual offline activation"},
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "active"
    assert client.get(base, headers=header("owner")).json()["usage"]["tables_allowance"] == 15

    invoice = client.post(
        f"{base}/invoices",
        headers=header("owner"),
        json={
            "issue": True,
            "client_request_id": "invoice-1",
            "line_items": [
                {"description": "Manual subscription period", "quantity": 1, "unit_amount_minor": 100000, "tax_bps": 1800}
            ],
        },
    )
    assert invoice.status_code == 201, invoice.text
    assert invoice.json()["total_minor"] == 118000
    invoice_id = invoice.json()["id"]
    payment = client.post(
        f"{base}/invoices/{invoice_id}/payments",
        headers=header("owner"),
        json={"method": "upi_offline", "amount_minor": 18000, "client_request_id": "pay-1"},
    )
    assert payment.status_code == 200, payment.text
    assert payment.json()["status"] == "partially_paid"
    duplicate = client.post(
        f"{base}/invoices/{invoice_id}/payments",
        headers=header("owner"),
        json={"method": "upi_offline", "amount_minor": 18000, "client_request_id": "pay-1"},
    )
    assert duplicate.json()["paid_minor"] == 18000
    paid = client.post(
        f"{base}/invoices/{invoice_id}/payments",
        headers=header("owner"),
        json={"method": "cash", "amount_minor": 100000, "client_request_id": "pay-2"},
    )
    assert paid.json()["status"] == "paid"
    assert client.post(
        f"{base}/invoices/{invoice_id}/payments",
        headers=header("owner"),
        json={"method": "cash", "amount_minor": 1},
    ).status_code == 409
