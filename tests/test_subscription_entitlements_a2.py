"""Comprehensive unit, SQLite TestClient, and PostgreSQL 17 tests for Slice A2 routers & enforcement."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import io
import os
from types import SimpleNamespace
import uuid
import wave

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, func, select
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
    Restaurant,
    RestaurantMembership,
    UserProfile,
)
from backend.app.services.speech.stt_provider import TranscriptionResult
from backend.app.services.subscriptions import set_entitlement_override


# Test-only SQLite DDL compatibility shims (production models remain PostgreSQL JSONB/UUID)
@compiles(PG_UUID, "sqlite")
def _compile_uuid_sqlite(_element, _compiler, **_kw):
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_element, _compiler, **_kw):
    return "JSON"


class _FakeSttProvider:
    model_name = "whisper-large-v3-turbo"

    def transcribe(self, *, audio_bytes: bytes, filename: str, content_type: str, language=None, prompt=None):
        return TranscriptionResult(
            text="Add paneer tikka",
            language=language or "en",
            model=self.model_name,
            latency_ms=10.0,
        )


def _tiny_wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 1600)
    return buf.getvalue()


@pytest.fixture()
def a2_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    dev_auth = DevAuthManager()
    chef_secret = "slice-a2-test-chef-jwt-secret-key-32bytes"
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
    app.state.stt_provider = _FakeSttProvider()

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

    def _hdr(email: str, *, user_id: uuid.UUID | None = None, role: str = "standard") -> tuple[uuid.UUID, dict[str, str]]:
        uid = user_id or uuid.uuid4()
        with SessionLocal() as s:
            if s.get(UserProfile, uid) is None:
                s.add(UserProfile(id=uid, email=email, full_name=email.split("@")[0], account_role=role, is_active=True))
                s.commit()
        if role == "chef":
            tok = chef_auth.issue_token(user_id=uid, email=email)["access_token"]
        else:
            tok = dev_auth.issue_token(user_id=uid, email=email)["access_token"]
        return uid, {"Authorization": f"Bearer {tok}"}

    with TestClient(app) as client:
        yield SimpleNamespace(client=client, app=app, session_factory=SessionLocal, make_user=_hdr)
    engine.dispose()


def _create_rest(client: TestClient, headers: dict[str, str], name: str, slug: str | None = None):
    return client.post(
        "/api/v1/restaurants",
        headers=headers,
        json={"name": name, "slug": slug or f"rest-{uuid.uuid4().hex[:8]}", "currency": "INR"},
    )


def _upgrade_plan(client: TestClient, headers: dict[str, str], plan_code: str, *, idem: str | None = None):
    sub = client.get("/api/v1/subscription", headers=headers).json()
    req_hdrs = dict(headers)
    if idem:
        req_hdrs["Idempotency-Key"] = idem
    return client.patch(
        "/api/v1/subscription/plan",
        headers=req_hdrs,
        json={"plan_code": plan_code, "expected_version": sub["version"], "reason": f"switch_to_{plan_code}"},
    )


# ---------------------------------------------------------------------------
# SQLite TestClient Suite (runs locally AND in CI)
# ---------------------------------------------------------------------------


def test_plans_catalog_public_paid_only_30d_trial_and_tbd(a2_env) -> None:
    res = a2_env.client.get("/api/v1/plans")
    assert res.status_code == 200
    body = res.json()
    assert body["pricing_status"] == "tbd"
    assert body["credits_status"] == "tbd"
    assert body["trial_defaults"] == {
        "enabled": True,
        "duration_days": 30,
        "default_plan_code": "starter",
    }
    codes = [p["plan_code"] for p in body["plans"]]
    assert codes == ["starter", "professional", "enterprise"]
    assert "free" not in codes
    limits = {p["plan_code"]: p["entitlements"]["max_restaurants"] for p in body["plans"]}
    assert limits == {"starter": 1, "professional": 5, "enterprise": None}
    by_code = {p["plan_code"]: p["entitlements"] for p in body["plans"]}
    assert by_code["starter"]["ask_palate_ai_concierge"] is True
    assert by_code["starter"]["ai_menu_studio_voice"] is True
    assert by_code["starter"]["analytics_ask_palate_telemetry"] is True
    assert by_code["starter"]["max_ai_insights_per_hour"] == 2
    assert by_code["starter"]["bi_menu_engineering_forecasting"] is False
    assert by_code["professional"]["max_ai_insights_per_hour"] == 6
    assert by_code["enterprise"]["max_ai_insights_per_hour"] == 30
    for p in body["plans"]:
        assert p["pricing_status"] == "tbd"
        assert p["pricing_configured"] is False
        assert p["currency"] is None
        assert p["monthly_price_minor"] is None
        assert p["annual_price_minor"] is None
        assert p["credits_status"] == "tbd"
        assert p["credits_configured"] is False
        assert p["included_credits_monthly"] is None


def test_owner_subscription_lazy_30d_trial_and_events(a2_env) -> None:
    _, hdr = a2_env.make_user("owner1@a2.test")
    # Before init, events returns empty list cleanly
    pre_events = a2_env.client.get("/api/v1/subscription/events", headers=hdr)
    assert pre_events.status_code == 200
    assert pre_events.json()["total"] == 0

    r1 = a2_env.client.get("/api/v1/subscription", headers=hdr)
    assert r1.status_code == 200
    sub = r1.json()
    assert sub["plan_code"] == "starter"
    assert sub["status"] == "trialing"
    assert sub["effective_status"] == "trialing"
    assert sub["is_entitled_for_writes"] is True
    assert sub["trial_days_remaining"] in (29, 30)
    assert sub["pricing_status"] == "tbd"
    assert sub["pricing_configured"] is False
    assert sub["credits_status"] == "tbd"
    assert sub["credits_configured"] is False
    assert sub["usage"] == {"active_restaurants": 0, "archived_restaurants": 0, "max_restaurants": 1}
    assert "billing_reference" not in sub
    assert "owner_user_id" not in sub

    # Idempotent second call
    r2 = a2_env.client.get("/api/v1/subscription", headers=hdr)
    assert r2.status_code == 200
    assert r2.json()["id"] == sub["id"]
    assert r2.json()["version"] == 1

    # Events scoped strictly to caller
    events = a2_env.client.get("/api/v1/subscription/events", headers=hdr).json()
    assert events["total"] == 1
    assert events["items"][0]["event_type"] == "trial_started"

    _, other_hdr = a2_env.make_user("owner2@a2.test")
    assert a2_env.client.get("/api/v1/subscription/events", headers=other_hdr).json()["total"] == 0


def test_plan_change_free_rejected_idempotency_version_and_downgrade_guard(a2_env) -> None:
    _, hdr = a2_env.make_user("plan-change@a2.test")
    sub = a2_env.client.get("/api/v1/subscription", headers=hdr).json()

    # Free plan rejected with 422
    for bad in ("free", "FREE", "basic"):
        r_bad = a2_env.client.patch(
            "/api/v1/subscription/plan",
            headers=hdr,
            json={"plan_code": bad, "expected_version": sub["version"]},
        )
        assert r_bad.status_code == 422

    # Stale expected_version -> 409 CONCURRENCY_CONFLICT
    r_stale = a2_env.client.patch(
        "/api/v1/subscription/plan",
        headers=hdr,
        json={"plan_code": "professional", "expected_version": 99},
    )
    assert r_stale.status_code == 409
    assert r_stale.json()["code"] == "CONCURRENCY_CONFLICT"

    # Idempotent upgrade
    idem = f"idem-{uuid.uuid4().hex[:8]}"
    u1 = a2_env.client.patch(
        "/api/v1/subscription/plan",
        headers={**hdr, "Idempotency-Key": idem},
        json={"plan_code": "professional", "expected_version": 1},
    )
    assert u1.status_code == 200
    assert u1.json()["plan_code"] == "professional"
    assert u1.json()["version"] == 2

    u2 = a2_env.client.patch(
        "/api/v1/subscription/plan",
        headers={**hdr, "Idempotency-Key": idem},
        json={"plan_code": "professional", "expected_version": 1},
    )
    assert u2.status_code == 200
    assert u2.json()["version"] == 2

    # Create 2 restaurants on Pro, then try downgrade to Starter -> 409, zero deletion/archiving
    rest1 = _create_rest(a2_env.client, hdr, "One")
    rest2 = _create_rest(a2_env.client, hdr, "Two")
    assert rest1.status_code == 201 and rest2.status_code == 201

    down = a2_env.client.patch(
        "/api/v1/subscription/plan",
        headers=hdr,
        json={"plan_code": "starter", "expected_version": 2},
    )
    assert down.status_code == 409
    assert down.json()["code"] == "DOWNGRADE_EXCEEDS_RESTAURANT_LIMIT"
    assert down.json()["current_usage"] == 2
    assert down.json()["limit"] == 1

    listed = a2_env.client.get("/api/v1/restaurants", headers=hdr).json()
    assert len(listed) == 2
    assert all(r["status"] == "active" for r in listed)


def test_restaurant_quota_archive_unarchive_and_grandfathered_override(a2_env) -> None:
    _, hdr = a2_env.make_user("quota@a2.test")
    r1 = _create_rest(a2_env.client, hdr, "Starter 1")
    assert r1.status_code == 201
    r1_id = r1.json()["id"]

    # 2nd blocked on Starter
    r2_blocked = _create_rest(a2_env.client, hdr, "Starter 2")
    assert r2_blocked.status_code == 403
    assert r2_blocked.json()["code"] == "PLAN_LIMIT_REACHED"
    assert r2_blocked.json()["feature_key"] == "max_restaurants"
    assert r2_blocked.json()["current_usage"] == 1
    assert r2_blocked.json()["limit"] == 1

    # Archive r1 frees quota -> r2 succeeds; unarchiving r1 blocked while at limit
    arch = a2_env.client.patch(
        f"/api/v1/restaurants/{r1_id}",
        headers=hdr,
        json={"status": "archived"},
    )
    assert arch.status_code == 200 and arch.json()["status"] == "archived"

    r2 = _create_rest(a2_env.client, hdr, "Starter 2")
    assert r2.status_code == 201

    unarch_blocked = a2_env.client.patch(
        f"/api/v1/restaurants/{r1_id}",
        headers=hdr,
        json={"status": "active"},
    )
    assert unarch_blocked.status_code == 403
    assert unarch_blocked.json()["code"] == "PLAN_LIMIT_REACHED"

    # Grandfathered override (max_restaurants=3 on Starter) is honoured
    sub_id = uuid.UUID(a2_env.client.get("/api/v1/subscription", headers=hdr).json()["id"])
    with a2_env.session_factory() as s:
        set_entitlement_override(
            s,
            subscription_id=sub_id,
            feature_key="max_restaurants",
            value=3,
            reason="grandfather_pre_slice_a_restaurants",
            created_by_email="system",
        )
        s.commit()

    assert a2_env.client.patch(
        f"/api/v1/restaurants/{r1_id}", headers=hdr, json={"status": "active"}
    ).status_code == 200
    assert _create_rest(a2_env.client, hdr, "Grandfathered 3").status_code == 201
    r4 = _create_rest(a2_env.client, hdr, "Grandfathered 4")
    assert r4.status_code == 403 and r4.json()["code"] == "PLAN_LIMIT_REACHED"

    # Upgrade to Enterprise allows >5 (remove override first to test default unlimited)
    with a2_env.session_factory() as s:
        from backend.app.db.models import SubscriptionEntitlementOverride

        ov = s.scalar(
            select(SubscriptionEntitlementOverride).where(
                SubscriptionEntitlementOverride.subscription_id == sub_id,
                SubscriptionEntitlementOverride.feature_key == "max_restaurants",
            )
        )
        if ov is not None:
            s.delete(ov)
            s.commit()

    assert _upgrade_plan(a2_env.client, hdr, "enterprise").status_code == 200
    for idx in range(4):
        assert _create_rest(a2_env.client, hdr, f"Ent {idx}").status_code == 201


def test_trial_expired_readonly_export_allowed_and_no_deletion(a2_env) -> None:
    _, hdr = a2_env.make_user("expired@a2.test")
    rest = _create_rest(a2_env.client, hdr, "Expiring Bistro")
    assert rest.status_code == 201
    rest_id = rest.json()["id"]
    sub_id = uuid.UUID(a2_env.client.get("/api/v1/subscription", headers=hdr).json()["id"])

    # Force trial expiry in DB
    with a2_env.session_factory() as s:
        sub = s.get(AccountSubscription, sub_id)
        assert sub is not None
        sub.trial_started_at = datetime.now(timezone.utc) - timedelta(days=31)
        sub.trial_ends_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        s.commit()

    # Reads & data export stay ALLOWED (even on Starter!)
    assert a2_env.client.get("/api/v1/restaurants", headers=hdr).status_code == 200
    assert a2_env.client.get(f"/api/v1/restaurants/{rest_id}", headers=hdr).status_code == 200
    assert a2_env.client.get(f"/api/v1/restaurants/{rest_id}/menus", headers=hdr).status_code == 200
    assert a2_env.client.get(f"/api/v1/restaurants/{rest_id}/tables", headers=hdr).status_code == 200
    assert a2_env.client.get(f"/api/v1/restaurants/{rest_id}/analytics/revenue", headers=hdr).status_code == 200
    assert a2_env.client.get(f"/api/v1/restaurants/{rest_id}/analytics/ask-palate", headers=hdr).status_code == 200
    exp_csv = a2_env.client.get(
        f"/api/v1/restaurants/{rest_id}/analytics/export?category=revenue&format=csv",
        headers=hdr,
    )
    assert exp_csv.status_code == 200

    # Gated writes & self-service reactivation are BLOCKED
    r_new = _create_rest(a2_env.client, hdr, "Blocked New")
    assert r_new.status_code == 403 and r_new.json()["code"] == "TRIAL_EXPIRED"

    r_upd = a2_env.client.patch(f"/api/v1/restaurants/{rest_id}", headers=hdr, json={"name": "Nope"})
    assert r_upd.status_code == 403 and r_upd.json()["code"] == "TRIAL_EXPIRED"

    r_menu = a2_env.client.post(f"/api/v1/restaurants/{rest_id}/menus", headers=hdr, json={"name": "Blocked"})
    assert r_menu.status_code == 403 and r_menu.json()["code"] == "TRIAL_EXPIRED"

    r_tbl = a2_env.client.post(f"/api/v1/restaurants/{rest_id}/tables", headers=hdr, json={"name": "T1"})
    assert r_tbl.status_code == 403 and r_tbl.json()["code"] == "TRIAL_EXPIRED"

    r_studio = a2_env.client.post(f"/api/v1/restaurants/{rest_id}/studio/sessions", headers=hdr, json={})
    assert r_studio.status_code == 403 and r_studio.json()["code"] == "TRIAL_EXPIRED"

    r_insights = a2_env.client.post(
        f"/api/v1/restaurants/{rest_id}/analytics/ai-insights",
        headers=hdr,
        json={"days": 30},
    )
    assert r_insights.status_code == 403 and r_insights.json()["code"] == "TRIAL_EXPIRED"

    r_audio = a2_env.client.post(
        "/api/v1/audio/transcribe",
        headers=hdr,
        files={"file": ("d.wav", _tiny_wav(), "audio/wav")},
    )
    assert r_audio.status_code == 403 and r_audio.json()["code"] == "TRIAL_EXPIRED"

    r_plan = a2_env.client.patch(
        "/api/v1/subscription/plan",
        headers=hdr,
        json={"plan_code": "professional", "expected_version": 1},
    )
    assert r_plan.status_code == 403 and r_plan.json()["code"] == "ACTIVATION_REQUIRES_OPERATOR"

    # Zero deletion or archiving
    with a2_env.session_factory() as s:
        row = s.get(Restaurant, uuid.UUID(rest_id))
        assert row is not None and row.status == "active"


def test_feature_flags_and_quotas_on_pr22_and_ai_endpoints(a2_env) -> None:
    from decimal import Decimal
    from backend.app.db.models import Menu, MenuRevision
    from backend.app.schemas.menu import (
        AvailabilityStatus,
        DietaryType,
        MenuCategory,
        MenuItem,
        RestaurantMenu,
        SourceReference,
    )

    _, hdr = a2_env.make_user("flags@a2.test")
    rest = _create_rest(a2_env.client, hdr, "Flags Kitchen", slug="flags-kitchen")
    assert rest.status_code == 201
    rest_id = rest.json()["id"]

    # Seed a published menu so public Ask Palate session creation can succeed on Starter trial
    with a2_env.session_factory() as s:
        rid = uuid.UUID(rest_id)
        menu = Menu(id=uuid.uuid4(), restaurant_id=rid, name="Main Menu", status="active")
        s.add(menu)
        s.flush()
        snap = RestaurantMenu(
            restaurant_id=str(rid),
            restaurant_name="Flags Kitchen",
            currency="INR",
            categories=[
                MenuCategory(
                    category_id="mains",
                    original_name="Mains",
                    normalised_name="mains",
                    items=[
                        MenuItem(
                            item_id="dosa_1",
                            original_name="Masala Dosa",
                            normalised_name="masala dosa",
                            base_price=Decimal("120.00"),
                            dietary_type=DietaryType.VEG,
                            availability=AvailabilityStatus.AVAILABLE,
                            source=SourceReference(image_filename="seed.json", page_number=1),
                        )
                    ],
                )
            ],
        )
        rev = MenuRevision(
            id=uuid.uuid4(),
            restaurant_id=rid,
            menu_id=menu.id,
            revision_number=1,
            content_hash="a2-seed-hash",
            snapshot=snap.model_dump(mode="json"),
            review_status="reviewed",
            change_reason="seed",
        )
        s.add(rev)
        s.flush()
        menu.current_published_revision_id = rev.id
        s.commit()

    # Suraj Option A decision: Starter trial ALLOWS basic AI (Studio, Voice, Ask Palate, telemetry, 2 insights/hr)
    assert a2_env.client.post(f"/api/v1/restaurants/{rest_id}/studio/sessions", headers=hdr, json={}).status_code == 201
    assert a2_env.client.post(
        "/api/v1/audio/transcribe",
        headers=hdr,
        files={"file": ("d.wav", _tiny_wav(), "audio/wav")},
    ).status_code == 200
    assert a2_env.client.post("/api/v1/public/restaurants/flags-kitchen/conversations", json={}).status_code == 201
    assert a2_env.client.get(f"/api/v1/restaurants/{rest_id}/analytics/ask-palate", headers=hdr).status_code == 200

    # Decoupled AI insights allowed on Starter up to 2/hr; 3rd returns 429
    for _ in range(2):
        ai_starter = a2_env.client.post(
            f"/api/v1/restaurants/{rest_id}/analytics/ai-insights",
            headers=hdr,
            json={"days": 30},
        )
        assert ai_starter.status_code == 200
    ai_starter_3 = a2_env.client.post(
        f"/api/v1/restaurants/{rest_id}/analytics/ai-insights",
        headers=hdr,
        json={"days": 30},
    )
    assert ai_starter_3.status_code == 429

    # Starter STILL blocked (FEATURE_NOT_ENTITLED) on BI/Portfolio/active exports/scheduled reports
    for method, url, kwargs in [
        ("GET", "/api/v1/analytics/portfolio", {}),
        ("GET", f"/api/v1/restaurants/{rest_id}/analytics/dish-costs", {}),
        ("PUT", f"/api/v1/restaurants/{rest_id}/analytics/dish-costs/dosa_1", {"json": {"item_name": "Masala Dosa", "ingredient_cost_minor": 4000}}),
        ("GET", f"/api/v1/restaurants/{rest_id}/analytics/menu-engineering", {}),
        ("GET", f"/api/v1/restaurants/{rest_id}/analytics/forecast", {}),
        ("GET", f"/api/v1/restaurants/{rest_id}/analytics/export?category=revenue&format=csv", {}),
        ("GET", f"/api/v1/restaurants/{rest_id}/analytics/scheduled-reports", {}),
        ("POST", f"/api/v1/restaurants/{rest_id}/analytics/scheduled-reports", {"json": {"name": "Blocked", "report_category": "revenue", "export_format": "csv", "cadence": "weekly", "window_days": 7}}),
    ]:
        resp = a2_env.client.request(method, url, headers=hdr, **kwargs)
        assert resp.status_code == 403, f"Expected 403 for {method} {url}, got {resp.status_code}: {resp.text}"
        assert resp.json()["code"] == "FEATURE_NOT_ENTITLED"

    # Starter kitchen manager quota (max_kitchen_managers_per_restaurant = 2)
    for i in (1, 2):
        km = a2_env.client.post(
            f"/api/v1/restaurants/{rest_id}/kitchen-managers",
            headers=hdr,
            json={"email": f"km{i}@a2.test", "full_name": f"KM {i}", "password": "StrongPassword!1"},
        )
        assert km.status_code == 201
    km3 = a2_env.client.post(
        f"/api/v1/restaurants/{rest_id}/kitchen-managers",
        headers=hdr,
        json={"email": "km3@a2.test", "full_name": "KM 3", "password": "StrongPassword!1"},
    )
    assert km3.status_code == 403 and km3.json()["code"] == "PLAN_LIMIT_REACHED"

    # Starter table quota (max_tables_per_restaurant = 15)
    t_bulk = a2_env.client.post(
        f"/api/v1/restaurants/{rest_id}/tables/bulk",
        headers=hdr,
        json={"prefix": "Table", "starting_number": 1, "count": 15, "capacity": 4},
    )
    assert t_bulk.status_code == 201
    t_16 = a2_env.client.post(
        f"/api/v1/restaurants/{rest_id}/tables",
        headers=hdr,
        json={"name": "Table 16", "capacity": 4},
    )
    assert t_16.status_code == 403 and t_16.json()["code"] == "PLAN_LIMIT_REACHED"

    # Upgrade to Professional -> features unlocked + scheduled report quota (5) + AI insights dynamic cap (6/hr)
    assert _upgrade_plan(a2_env.client, hdr, "professional").status_code == 200
    assert a2_env.client.post(f"/api/v1/restaurants/{rest_id}/studio/sessions", headers=hdr, json={}).status_code == 201
    assert a2_env.client.post(
        "/api/v1/audio/transcribe",
        headers=hdr,
        files={"file": ("d.wav", _tiny_wav(), "audio/wav")},
    ).status_code == 200
    assert a2_env.client.get("/api/v1/analytics/portfolio", headers=hdr).status_code == 200
    assert a2_env.client.get(f"/api/v1/restaurants/{rest_id}/analytics/menu-engineering", headers=hdr).status_code == 200
    assert a2_env.client.get(f"/api/v1/restaurants/{rest_id}/analytics/export?category=revenue&format=csv", headers=hdr).status_code == 200

    for i in range(5):
        sr = a2_env.client.post(
            f"/api/v1/restaurants/{rest_id}/analytics/scheduled-reports",
            headers=hdr,
            json={"name": f"Report {i}", "report_category": "revenue", "export_format": "csv", "cadence": "weekly", "window_days": 7},
        )
        assert sr.status_code == 201
    sr6 = a2_env.client.post(
        f"/api/v1/restaurants/{rest_id}/analytics/scheduled-reports",
        headers=hdr,
        json={"name": "Report 6", "report_category": "revenue", "export_format": "csv", "cadence": "weekly", "window_days": 7},
    )
    assert sr6.status_code == 403 and sr6.json()["code"] == "PLAN_LIMIT_REACHED"

    # Dynamic AI insights hourly limit (Pro = 6/hr)
    for _ in range(6):
        ai_ok = a2_env.client.post(
            f"/api/v1/restaurants/{rest_id}/analytics/ai-insights",
            headers=hdr,
            json={"days": 30},
        )
        assert ai_ok.status_code == 200
    ai_7 = a2_env.client.post(
        f"/api/v1/restaurants/{rest_id}/analytics/ai-insights",
        headers=hdr,
        json={"days": 30},
    )
    assert ai_7.status_code == 429


def test_chef_blocked_cross_tenant_entitlements_and_missing_subscription_fail_closed(a2_env) -> None:
    _, owner_hdr = a2_env.make_user("owner-sec@a2.test")
    staff_id, staff_hdr = a2_env.make_user("staff-sec@a2.test")
    _, outsider_hdr = a2_env.make_user("outsider-sec@a2.test")
    chef_id, chef_hdr = a2_env.make_user("chef-sec@a2.test", role="chef")

    rest = _create_rest(a2_env.client, owner_hdr, "Sec Kitchen")
    assert rest.status_code == 201
    rest_id = rest.json()["id"]

    with a2_env.session_factory() as s:
        s.add(RestaurantMembership(restaurant_id=uuid.UUID(rest_id), user_id=staff_id, role="staff"))
        s.add(RestaurantMembership(restaurant_id=uuid.UUID(rest_id), user_id=chef_id, role="chef"))
        s.commit()

    # Chef blocked on all subscription & entitlements & account-scoped AI endpoints
    assert a2_env.client.get("/api/v1/subscription", headers=chef_hdr).status_code == 403
    assert a2_env.client.patch(
        "/api/v1/subscription/plan",
        headers=chef_hdr,
        json={"plan_code": "professional", "expected_version": 1},
    ).status_code == 403
    assert a2_env.client.get("/api/v1/subscription/events", headers=chef_hdr).status_code == 403
    assert a2_env.client.get(f"/api/v1/restaurants/{rest_id}/entitlements", headers=chef_hdr).status_code == 403
    assert a2_env.client.post(
        "/api/v1/audio/transcribe",
        headers=chef_hdr,
        files={"file": ("d.wav", _tiny_wav(), "audio/wav")},
    ).status_code == 403
    assert a2_env.client.get("/api/v1/analytics/portfolio", headers=chef_hdr).status_code == 403

    # Outsider blocked on restaurant entitlements
    assert a2_env.client.get(f"/api/v1/restaurants/{rest_id}/entitlements", headers=outsider_hdr).status_code == 403

    # Staff allowed — response never leaks owner PII, billing_reference, or sibling counts
    ent_res = a2_env.client.get(f"/api/v1/restaurants/{rest_id}/entitlements", headers=staff_hdr)
    assert ent_res.status_code == 200
    body = ent_res.json()
    for forbidden in (
        "owner_user_id",
        "owner_email",
        "billing_reference",
        "active_restaurants",
        "archived_restaurants",
        "usage",
    ):
        assert forbidden not in body

    # Missing account_subscription_id fails closed with 403 SUBSCRIPTION_REQUIRED
    orphan_id = uuid.uuid4()
    with a2_env.session_factory() as s:
        s.add(
            Restaurant(
                id=orphan_id,
                account_subscription_id=None,
                name="Orphan",
                slug=f"orphan-{uuid.uuid4().hex[:8]}",
                status="active",
            )
        )
        s.add(RestaurantMembership(restaurant_id=orphan_id, user_id=staff_id, role="owner"))
        s.commit()

    r_ent_orphan = a2_env.client.get(f"/api/v1/restaurants/{orphan_id}/entitlements", headers=staff_hdr)
    assert r_ent_orphan.status_code == 403 and r_ent_orphan.json()["code"] == "SUBSCRIPTION_REQUIRED"

    r_upd_orphan = a2_env.client.patch(f"/api/v1/restaurants/{orphan_id}", headers=staff_hdr, json={"name": "X"})
    assert r_upd_orphan.status_code == 403 and r_upd_orphan.json()["code"] == "SUBSCRIPTION_REQUIRED"

    r_menu_orphan = a2_env.client.post(f"/api/v1/restaurants/{orphan_id}/menus", headers=staff_hdr, json={"name": "M"})
    assert r_menu_orphan.status_code == 403 and r_menu_orphan.json()["code"] == "SUBSCRIPTION_REQUIRED"


# ---------------------------------------------------------------------------
# PostgreSQL 17 Integration Test (runs in CI Postgres 17)
# ---------------------------------------------------------------------------


def test_postgres_concurrent_http_restaurant_creation_at_starter_limit() -> None:
    db_url = os.getenv("TEST_DATABASE_URL") or Settings().test_database_url
    if not db_url or not db_url.startswith("postgresql"):
        pytest.skip("PostgreSQL TEST_DATABASE_URL not configured.")
    if "localhost" not in db_url and "127.0.0.1" not in db_url:
        if os.getenv("ALLOW_HOSTED_TEST_DB") != "1":
            raise RuntimeError("Refusing to run integration tests against non-local database.")

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_engine(db_url, pool_pre_ping=True, pool_size=6, max_overflow=6)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    dev_auth = DevAuthManager()
    app = create_app(
        settings=Settings(_env_file=None, PALATE_ENV="local", PALATE_ENABLE_DEV_AUTH=True),
        token_verifier=dev_auth,
        session_factory=factory,
    )

    owner_id = uuid.uuid4()
    owner_email = f"pg-race-{uuid.uuid4().hex[:8]}@a2.test"
    tok = dev_auth.issue_token(user_id=owner_id, email=owner_email)["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    with TestClient(app) as client:
        assert client.get("/api/v1/subscription", headers=hdr).status_code == 200

        def _post(idx: int) -> tuple[int, str | None]:
            r = client.post(
                "/api/v1/restaurants",
                headers=hdr,
                json={"name": f"Race {idx}", "slug": f"race-{idx}-{uuid.uuid4().hex[:8]}", "currency": "INR"},
            )
            return r.status_code, (r.json().get("code") if r.status_code >= 400 else None)

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(_post, [1, 2, 3]))

    statuses = sorted(s for s, _ in results)
    assert statuses == [201, 403, 403], f"Unexpected concurrent statuses: {results}"
    assert [c for s, c in results if s == 403] == ["PLAN_LIMIT_REACHED", "PLAN_LIMIT_REACHED"]

    with factory() as s:
        sub = s.scalar(select(AccountSubscription).where(AccountSubscription.owner_user_id == owner_id))
        assert sub is not None
        active_cnt = int(
            s.scalar(
                select(func.count(Restaurant.id)).where(
                    Restaurant.account_subscription_id == sub.id,
                    Restaurant.status != "archived",
                )
            )
            or 0
        )
        assert active_cnt == 1
    engine.dispose()
