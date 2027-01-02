"""Unit and PostgreSQL integration tests for Slice A1 subscription entitlements."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import uuid

from pydantic import ValidationError
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from alembic import command
from alembic.config import Config
from backend.app.api.main import create_app
from backend.app.core.config import Settings
from backend.app.db.models import (
    AccountSubscription,
    Restaurant,
    RestaurantMembership,
    SubscriptionEntitlementOverride,
    SubscriptionEvent,
    UserProfile,
)
from backend.app.services.subscriptions import (
    ALL_FEATURE_KEYS,
    BOOLEAN_FEATURE_KEYS,
    DEFAULT_ENTITLEMENTS_PATH,
    QUOTA_FEATURE_KEYS,
    EntitlementConfigError,
    EntitlementDeniedError,
    EntitlementErrorCode,
    PlanCode,
    SubscriptionConflictError,
    SubscriptionForbiddenError,
    SubscriptionMissingError,
    SubscriptionStatus,
    assert_feature_entitled,
    assert_quota_available,
    backfill_subscriptions_for_existing_restaurants,
    change_subscription_plan,
    count_subscription_restaurants,
    create_restaurant_under_subscription,
    ensure_owner_subscription,
    load_entitlement_config,
    parse_plan_code,
    project_restaurant_entitlements,
    resolve_effective_status,
    resolve_entitlements,
    resolve_restaurant_entitlements,
    set_entitlement_override,
    unarchive_restaurant_under_subscription,
)


@dataclass
class _SubStub:
    plan_code: str = "starter"
    status: str = "trialing"
    trial_ends_at: datetime | None = None
    current_period_ends_at: datetime | None = None
    grace_ends_at: datetime | None = None


@dataclass
class _OverrideStub:
    feature_key: str
    value_json: bool | int | None
    expires_at: datetime | None = None


def _default_raw_config() -> dict:
    return json.loads(DEFAULT_ENTITLEMENTS_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Non-DB Unit Tests (run locally AND in CI)
# ---------------------------------------------------------------------------


def test_default_config_frozen_contract_and_no_free_plan() -> None:
    cfg = load_entitlement_config(Settings(_env_file=None))
    assert cfg.schema_version == "1.0"
    assert cfg.pricing_status == "tbd"
    assert cfg.credits_status == "tbd"
    assert set(cfg.plans.keys()) == {
        PlanCode.STARTER,
        PlanCode.PROFESSIONAL,
        PlanCode.ENTERPRISE,
    }
    assert "free" not in {p.value for p in cfg.plans.keys()}
    assert cfg.trial_defaults.enabled is True
    assert cfg.trial_defaults.duration_days == 30
    assert cfg.trial_defaults.default_plan_code == PlanCode.STARTER

    assert cfg.plans[PlanCode.STARTER].entitlements.max_restaurants == 1
    assert cfg.plans[PlanCode.PROFESSIONAL].entitlements.max_restaurants == 5
    assert cfg.plans[PlanCode.ENTERPRISE].entitlements.max_restaurants is None

    # Suraj Option A decision (PR #35): Starter includes basic AI with limited quotas; BI stays Pro+.
    starter_ent = cfg.plans[PlanCode.STARTER].entitlements
    assert starter_ent.ask_palate_ai_concierge is True
    assert starter_ent.ai_menu_studio_voice is True
    assert starter_ent.analytics_ask_palate_telemetry is True
    assert starter_ent.max_ai_insights_per_hour == 2
    assert starter_ent.bi_menu_engineering_forecasting is False
    assert cfg.plans[PlanCode.PROFESSIONAL].entitlements.max_ai_insights_per_hour == 6
    assert cfg.plans[PlanCode.ENTERPRISE].entitlements.max_ai_insights_per_hour == 30

    for plan in cfg.plans.values():
        assert plan.pricing_status == "tbd"
        assert plan.pricing_configured is False
        assert plan.currency is None
        assert plan.monthly_price_minor is None
        assert plan.annual_price_minor is None
        assert plan.credits_status == "tbd"
        assert plan.credits_configured is False
        assert plan.included_credits_monthly is None
        assert set(plan.entitlements.model_dump().keys()) == ALL_FEATURE_KEYS
        assert len(QUOTA_FEATURE_KEYS) == 6  # + agent_credits_monthly (AI Agent v1)
        assert len(BOOLEAN_FEATURE_KEYS) == 13  # + palate_ai_agent (AI Agent v1)


@pytest.mark.parametrize("bad_plan", ["free", "FREE", "Free", " free ", "basic", "plus"])
def test_parse_plan_code_and_settings_reject_free_and_unknown(bad_plan: str) -> None:
    with pytest.raises(ValueError, match="Free plan|Unknown plan_code"):
        parse_plan_code(bad_plan)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, PALATE_SUBSCRIPTION_DEFAULT_TRIAL_PLAN=bad_plan)


def test_settings_rejects_nonpositive_trial_days_and_normalizes_paid_plan() -> None:
    with pytest.raises(ValidationError, match="PALATE_SUBSCRIPTION_TRIAL_DAYS"):
        Settings(_env_file=None, PALATE_SUBSCRIPTION_TRIAL_DAYS=0)
    s = Settings(_env_file=None, PALATE_SUBSCRIPTION_DEFAULT_TRIAL_PLAN="  Professional ")
    assert s.palate_subscription_default_trial_plan == "professional"


@pytest.mark.parametrize("free_key", ["free", "FREE", "Free"])
def test_loader_rejects_free_tier_in_override_json(free_key: str) -> None:
    raw = _default_raw_config()
    raw["plans"][free_key] = raw["plans"]["starter"]
    with pytest.raises(EntitlementConfigError, match="Free plan is prohibited"):
        load_entitlement_config(
            Settings(_env_file=None, PALATE_ENTITLEMENTS_JSON=json.dumps(raw))
        )

    raw_trial = _default_raw_config()
    raw_trial["trial_defaults"]["default_plan_code"] = free_key
    with pytest.raises(EntitlementConfigError, match="Free plan is prohibited"):
        load_entitlement_config(
            Settings(_env_file=None, PALATE_ENTITLEMENTS_JSON=json.dumps(raw_trial))
        )


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("pricing_status", "active_rate_card"),
        ("pricing_configured", True),
        ("currency", "INR"),
        ("monthly_price_minor", 99900),
        ("annual_price_minor", 999000),
        ("credits_status", "active"),
        ("credits_configured", True),
        ("included_credits_monthly", 100),
    ],
)
def test_loader_rejects_hardcoded_pricing_or_credits(field: str, bad_value) -> None:
    raw = _default_raw_config()
    raw["plans"]["starter"][field] = bad_value
    with pytest.raises(EntitlementConfigError):
        load_entitlement_config(
            Settings(_env_file=None, PALATE_ENTITLEMENTS_JSON=json.dumps(raw))
        )


def test_loader_precedence_and_type_validation(tmp_path: Path) -> None:
    file_raw = _default_raw_config()
    file_raw["plans"]["professional"]["entitlements"]["max_restaurants"] = 8
    cfg_path = tmp_path / "override.json"
    cfg_path.write_text(json.dumps(file_raw), encoding="utf-8")

    cfg_from_file = load_entitlement_config(
        Settings(_env_file=None, PALATE_ENTITLEMENTS_CONFIG_PATH=str(cfg_path))
    )
    assert cfg_from_file.plans[PlanCode.PROFESSIONAL].entitlements.max_restaurants == 8

    inline_raw = _default_raw_config()
    inline_raw["plans"]["professional"]["entitlements"]["max_restaurants"] = 12
    cfg_from_inline = load_entitlement_config(
        Settings(
            _env_file=None,
            PALATE_ENTITLEMENTS_CONFIG_PATH=str(cfg_path),
            PALATE_ENTITLEMENTS_JSON=json.dumps(inline_raw),
        )
    )
    assert cfg_from_inline.plans[PlanCode.PROFESSIONAL].entitlements.max_restaurants == 12

    # Missing tier rejected
    missing = _default_raw_config()
    del missing["plans"]["enterprise"]
    with pytest.raises(EntitlementConfigError):
        load_entitlement_config(
            Settings(_env_file=None, PALATE_ENTITLEMENTS_JSON=json.dumps(missing))
        )

    # Unknown key rejected
    unknown_key = _default_raw_config()
    unknown_key["plans"]["starter"]["entitlements"]["bogus_flag"] = True
    with pytest.raises(EntitlementConfigError):
        load_entitlement_config(
            Settings(_env_file=None, PALATE_ENTITLEMENTS_JSON=json.dumps(unknown_key))
        )

    # Negative quota rejected
    neg_quota = _default_raw_config()
    neg_quota["plans"]["starter"]["entitlements"]["max_restaurants"] = -1
    with pytest.raises(EntitlementConfigError):
        load_entitlement_config(
            Settings(_env_file=None, PALATE_ENTITLEMENTS_JSON=json.dumps(neg_quota))
        )

    # bool rejected for quota
    bool_quota = _default_raw_config()
    bool_quota["plans"]["starter"]["entitlements"]["max_restaurants"] = True
    with pytest.raises(EntitlementConfigError):
        load_entitlement_config(
            Settings(_env_file=None, PALATE_ENTITLEMENTS_JSON=json.dumps(bool_quota))
        )

    # int rejected for boolean flag
    int_bool = _default_raw_config()
    int_bool["plans"]["starter"]["entitlements"]["menu_management"] = 1
    with pytest.raises(EntitlementConfigError):
        load_entitlement_config(
            Settings(_env_file=None, PALATE_ENTITLEMENTS_JSON=json.dumps(int_bool))
        )


def test_create_app_fails_fast_on_bad_entitlements_and_keeps_openapi_unchanged() -> None:
    bad_raw = _default_raw_config()
    bad_raw["plans"]["free"] = bad_raw["plans"]["starter"]
    with pytest.raises(EntitlementConfigError, match="Free plan is prohibited"):
        create_app(
            settings=Settings(
                _env_file=None,
                PALATE_ENV="local",
                PALATE_ENABLE_DEV_AUTH=True,
                PALATE_ENTITLEMENTS_JSON=json.dumps(bad_raw),
            )
        )

    app = create_app(
        settings=Settings(_env_file=None, PALATE_ENV="local", PALATE_ENABLE_DEV_AUTH=True)
    )
    assert app.state.entitlement_config.pricing_status == "tbd"
    expected_openapi = json.loads(
        (Path(__file__).resolve().parents[1] / "frontend" / "openapi.json").read_text(
            encoding="utf-8"
        )
    )
    assert set(app.openapi()["paths"].keys()) == set(expected_openapi["paths"].keys())


def test_resolver_lazy_expiry_and_readonly_export_posture() -> None:
    cfg = load_entitlement_config(Settings(_env_file=None))
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)

    # Active trial (1 minute left -> rounds up to 1 day remaining)
    active_trial = _SubStub(
        plan_code="starter",
        status="trialing",
        trial_ends_at=now + timedelta(minutes=1),
    )
    r_active = resolve_entitlements(active_trial, [], cfg, now)
    assert r_active.effective_status == SubscriptionStatus.TRIALING
    assert r_active.is_entitled_for_writes is True
    assert r_active.trial_days_remaining == 1
    assert r_active.pricing_status == "tbd"
    assert r_active.credits_status == "tbd"
    assert_feature_entitled(r_active, "menu_management")
    assert_quota_available(r_active, "max_restaurants", current_usage=0)
    with pytest.raises(EntitlementDeniedError) as exc_info:
        assert_quota_available(r_active, "max_restaurants", current_usage=1)
    assert exc_info.value.code == EntitlementErrorCode.PLAN_LIMIT_REACHED
    assert exc_info.value.current_usage == 1
    assert exc_info.value.limit == 1

    # Expired trial (now == trial_ends_at)
    expired_trial = _SubStub(
        plan_code="professional",
        status="trialing",
        trial_ends_at=now,
    )
    r_exp = resolve_entitlements(
        expired_trial,
        [_OverrideStub(feature_key="ai_menu_studio_voice", value_json=True)],
        cfg,
        now,
    )
    assert r_exp.effective_status == SubscriptionStatus.TRIAL_EXPIRED
    assert r_exp.is_entitled_for_writes is False
    assert r_exp.read_only_access is True
    assert r_exp.data_export_allowed is True
    assert r_exp.plan_selection_allowed is True
    assert r_exp.trial_days_remaining == 0

    # Status gate wins even over active override enabling the feature
    with pytest.raises(EntitlementDeniedError) as exp_feat:
        assert_feature_entitled(r_exp, "ai_menu_studio_voice")
    assert exp_feat.value.code == EntitlementErrorCode.TRIAL_EXPIRED

    with pytest.raises(EntitlementDeniedError) as exp_quota:
        assert_quota_available(r_exp, "max_restaurants", current_usage=0)
    assert exp_quota.value.code == EntitlementErrorCode.TRIAL_EXPIRED

    # Read-only check still passes for features entitled on the plan
    assert_feature_entitled(r_exp, "menu_management", allow_read_only_on_expired=True)


def test_resolver_canceled_and_past_due_grace_semantics() -> None:
    cfg = load_entitlement_config(Settings(_env_file=None))
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)

    # Canceled with remaining paid period stays entitled until current_period_ends_at
    c_in = _SubStub(
        plan_code="professional",
        status="canceled",
        current_period_ends_at=now + timedelta(days=2),
    )
    r_c_in = resolve_entitlements(c_in, [], cfg, now)
    assert r_c_in.effective_status == SubscriptionStatus.CANCELED
    assert r_c_in.is_entitled_for_writes is True

    # Canceled past period end OR canceled trial (no period end) blocks writes, keeps read/export
    for sub in (
        _SubStub(plan_code="professional", status="canceled", current_period_ends_at=now),
        _SubStub(plan_code="starter", status="canceled", current_period_ends_at=None),
    ):
        r = resolve_entitlements(sub, [], cfg, now)
        assert r.is_entitled_for_writes is False
        assert r.read_only_access is True
        assert r.data_export_allowed is True
        with pytest.raises(EntitlementDeniedError) as exc:
            assert_quota_available(r, "max_restaurants", 0)
        assert exc.value.code == EntitlementErrorCode.SUBSCRIPTION_CANCELED

    # Past due in grace window -> entitled; past grace_ends_at -> suspended
    pd_in = _SubStub(
        plan_code="starter",
        status="past_due",
        grace_ends_at=now + timedelta(hours=6),
    )
    assert resolve_effective_status(pd_in, now) == SubscriptionStatus.PAST_DUE
    assert resolve_entitlements(pd_in, [], cfg, now).is_entitled_for_writes is True

    pd_out = _SubStub(plan_code="starter", status="past_due", grace_ends_at=now)
    r_pd_out = resolve_entitlements(pd_out, [], cfg, now)
    assert r_pd_out.effective_status == SubscriptionStatus.SUSPENDED
    assert r_pd_out.is_entitled_for_writes is False
    assert r_pd_out.read_only_access is True
    assert r_pd_out.data_export_allowed is True
    with pytest.raises(EntitlementDeniedError) as exc_s:
        assert_feature_entitled(r_pd_out, "menu_management")
    assert exc_s.value.code == EntitlementErrorCode.SUBSCRIPTION_SUSPENDED


def test_resolver_override_precedence_and_tenant_safe_projection() -> None:
    cfg = load_entitlement_config(Settings(_env_file=None))
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)

    # Starter raised to 3, Enterprise capped at 20, Starter set to unlimited (None), expired ignored
    starter = _SubStub(plan_code="starter", status="active")
    r_raised = resolve_entitlements(
        starter,
        [
            _OverrideStub("max_restaurants", 3, expires_at=now + timedelta(days=5)),
            _OverrideStub("bi_menu_engineering_forecasting", True, expires_at=now),  # expired!
        ],
        cfg,
        now,
    )
    assert r_raised.entitlements["max_restaurants"] == 3
    assert r_raised.entitlements["bi_menu_engineering_forecasting"] is False
    assert len(r_raised.active_overrides) == 1

    r_unlim = resolve_entitlements(
        starter,
        [_OverrideStub("max_restaurants", None)],
        cfg,
        now,
    )
    assert r_unlim.entitlements["max_restaurants"] is None
    assert_quota_available(r_unlim, "max_restaurants", current_usage=99)

    enterprise = _SubStub(plan_code="enterprise", status="active")
    r_capped = resolve_entitlements(
        enterprise,
        [_OverrideStub("max_restaurants", 20)],
        cfg,
        now,
    )
    assert r_capped.entitlements["max_restaurants"] == 20
    with pytest.raises(EntitlementDeniedError) as exc_cap:
        assert_quota_available(r_capped, "max_restaurants", current_usage=20)
    assert exc_cap.value.code == EntitlementErrorCode.PLAN_LIMIT_REACHED

    # Tenant-safe projection never exposes owner PII or sibling counts
    rest_id = uuid.uuid4()
    proj = project_restaurant_entitlements(rest_id, starter, r_raised)
    keys = set(proj.__dataclass_fields__.keys())
    for forbidden in (
        "owner_user_id",
        "owner_email",
        "billing_reference",
        "active_restaurants",
        "archived_restaurants",
    ):
        assert forbidden not in keys


def test_migration_0013_static_rls_and_constraints() -> None:
    import re

    src = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "0013_subscriptions_entitlements.py"
    ).read_text(encoding="utf-8")
    assert 'revision = "0013_subscriptions_entitlements"' in src
    assert len("0013_subscriptions_entitlements") <= 32
    assert 'down_revision = "0012_analytics_ai_bi"' in src
    assert "plan_code IN ('starter', 'professional', 'enterprise')" in src
    for table in (
        "account_subscriptions",
        "subscription_entitlement_overrides",
        "subscription_events",
    ):
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;" in src
    # Ignore Python comments when checking that zero permissive RLS policies are executed.
    code_only = "\n".join(line.split("#", 1)[0] for line in src.splitlines())
    assert re.search(r"\bCREATE\s+POLICY\b", code_only, flags=re.IGNORECASE) is None


# ---------------------------------------------------------------------------
# PostgreSQL Integration Tests (run in CI Postgres 17 / local TEST_DATABASE_URL)
# ---------------------------------------------------------------------------


def _pg_db_url() -> str:
    url = os.getenv("TEST_DATABASE_URL") or Settings().test_database_url
    if url and "localhost" not in url and "127.0.0.1" not in url:
        if os.getenv("ALLOW_HOSTED_TEST_DB") != "1":
            raise RuntimeError(
                "Refusing to run integration tests against non-local database without ALLOW_HOSTED_TEST_DB=1."
            )
    return url


def _migrate_and_session():
    db_url = _pg_db_url()
    if not db_url or not db_url.startswith("postgresql"):
        pytest.skip("PostgreSQL TEST_DATABASE_URL not configured.")
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = create_engine(db_url, pool_pre_ping=True)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return cfg, engine, factory


def _create_user(session, label: str, *, account_role: str = "standard") -> UserProfile:
    user = UserProfile(
        id=uuid.uuid4(),
        email=f"sub-a1-{label}-{uuid.uuid4().hex[:8]}@example.test",
        full_name=f"User {label}",
        account_role=account_role,
    )
    session.add(user)
    session.flush()
    return user


def test_postgres_rls_deny_all_on_subscription_tables() -> None:
    _, engine, factory = _migrate_and_session()
    session = factory()
    try:
        tables = (
            "account_subscriptions",
            "subscription_entitlement_overrides",
            "subscription_events",
        )
        rls_rows = session.execute(
            text(
                """
                SELECT c.relname, c.relrowsecurity
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public'
                  AND c.relname = ANY(:tables)
                ORDER BY c.relname;
                """
            ),
            {"tables": list(tables)},
        ).all()
        assert dict(rls_rows) == {t: True for t in tables}

        policy_count = session.execute(
            text(
                """
                SELECT COUNT(*)
                FROM pg_policies
                WHERE schemaname = 'public'
                  AND tablename = ANY(:tables);
                """
            ),
            {"tables": list(tables)},
        ).scalar_one()
        assert policy_count == 0
    finally:
        session.close()
        engine.dispose()


def test_postgres_db_checks_no_free_and_partial_unique_idempotency() -> None:
    _, engine, factory = _migrate_and_session()
    session = factory()
    try:
        owner = _create_user(session, "checks")
        session.commit()
        now = datetime.now(timezone.utc)

        # 'free' plan rejected by CHECK constraint
        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.add(
                    AccountSubscription(
                        id=uuid.uuid4(),
                        owner_user_id=owner.id,
                        plan_code="free",
                        status="trialing",
                    )
                )
                session.flush()

        # Invalid status rejected
        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.add(
                    AccountSubscription(
                        id=uuid.uuid4(),
                        owner_user_id=owner.id,
                        plan_code="starter",
                        status="unknown_status",
                    )
                )
                session.flush()

        # Reversed trial window rejected
        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.add(
                    AccountSubscription(
                        id=uuid.uuid4(),
                        owner_user_id=owner.id,
                        plan_code="starter",
                        status="trialing",
                        trial_started_at=now,
                        trial_ends_at=now,
                    )
                )
                session.flush()

        # version = 0 rejected
        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.add(
                    AccountSubscription(
                        id=uuid.uuid4(),
                        owner_user_id=owner.id,
                        plan_code="starter",
                        status="trialing",
                        version=0,
                    )
                )
                session.flush()

        # invalid pricing_status rejected
        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.add(
                    AccountSubscription(
                        id=uuid.uuid4(),
                        owner_user_id=owner.id,
                        plan_code="starter",
                        status="trialing",
                        pricing_status="hardcoded_99",
                    )
                )
                session.flush()

        sub, created = ensure_owner_subscription(session, owner.id)
        assert created is True
        session.commit()

        # Empty override reason rejected
        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.add(
                    SubscriptionEntitlementOverride(
                        id=uuid.uuid4(),
                        subscription_id=sub.id,
                        feature_key="max_restaurants",
                        value_json=2,
                        reason="   ",
                        created_by_email="system",
                    )
                )
                session.flush()

        # Invalid event_type rejected
        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.add(
                    SubscriptionEvent(
                        id=uuid.uuid4(),
                        subscription_id=sub.id,
                        event_type="invalid_event",
                        actor_email="system",
                    )
                )
                session.flush()

        # JSON null unlimited override satisfies NOT NULL as jsonb_typeof == 'null'
        ov = set_entitlement_override(
            session,
            subscription_id=sub.id,
            feature_key="max_restaurants",
            value=None,
            reason="enterprise_unlimited_test",
            created_by_email="system",
        )
        session.commit()
        json_type = session.execute(
            text("SELECT jsonb_typeof(value_json) FROM subscription_entitlement_overrides WHERE id = :id"),
            {"id": ov.id},
        ).scalar_one()
        assert json_type == "null"

        # Partial unique idempotency index allows multiple NULLs, rejects duplicate non-null
        session.add(
            SubscriptionEvent(
                id=uuid.uuid4(),
                subscription_id=sub.id,
                event_type="limit_denied",
                actor_email="system",
                idempotency_key=None,
            )
        )
        session.add(
            SubscriptionEvent(
                id=uuid.uuid4(),
                subscription_id=sub.id,
                event_type="limit_denied",
                actor_email="system",
                idempotency_key=None,
            )
        )
        session.flush()

        idem = f"dup-{uuid.uuid4().hex[:8]}"
        session.add(
            SubscriptionEvent(
                id=uuid.uuid4(),
                subscription_id=sub.id,
                event_type="status_changed",
                actor_email="system",
                idempotency_key=idem,
            )
        )
        session.flush()
        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.add(
                    SubscriptionEvent(
                        id=uuid.uuid4(),
                        subscription_id=sub.id,
                        event_type="status_changed",
                        actor_email="system",
                        idempotency_key=idem,
                    )
                )
                session.flush()
        session.rollback()
    finally:
        session.close()
        engine.dispose()


def test_postgres_limits_archive_downgrade_expiry_and_isolation() -> None:
    _, engine, factory = _migrate_and_session()
    session = factory()
    try:
        owner_a = _create_user(session, "owner-a")
        owner_b = _create_user(session, "owner-b")
        chef = _create_user(session, "chef", account_role="chef")
        session.commit()

        # Chef cannot own subscriptions
        with pytest.raises(SubscriptionForbiddenError) as chef_exc:
            ensure_owner_subscription(session, chef.id)
        assert chef_exc.value.code == EntitlementErrorCode.CHEF_FORBIDDEN

        # Starter allows 1 restaurant, rejects 2nd
        r1 = create_restaurant_under_subscription(
            session,
            owner_user_id=owner_a.id,
            name="A One",
            slug=f"a1-{uuid.uuid4().hex[:8]}",
            actor=owner_a.email,
        )
        session.commit()

        with pytest.raises(EntitlementDeniedError) as limit_exc:
            create_restaurant_under_subscription(
                session,
                owner_user_id=owner_a.id,
                name="A Two",
                slug=f"a2-{uuid.uuid4().hex[:8]}",
                actor=owner_a.email,
            )
        assert limit_exc.value.code == EntitlementErrorCode.PLAN_LIMIT_REACHED
        session.rollback()

        # Cross-account isolation: Owner B is unaffected by Owner A hitting Starter limit
        r_b = create_restaurant_under_subscription(
            session,
            owner_user_id=owner_b.id,
            name="B One",
            slug=f"b1-{uuid.uuid4().hex[:8]}",
            actor=owner_b.email,
        )
        session.commit()
        assert r_b.account_subscription_id != r1.account_subscription_id

        # Archiving r1 frees quota for r2; unarchiving r1 fails while at limit
        r1_row = session.get(Restaurant, r1.id)
        assert r1_row is not None
        r1_row.status = "archived"
        session.commit()

        r2 = create_restaurant_under_subscription(
            session,
            owner_user_id=owner_a.id,
            name="A Two Active",
            slug=f"a2a-{uuid.uuid4().hex[:8]}",
            actor=owner_a.email,
        )
        session.commit()

        with pytest.raises(EntitlementDeniedError) as unarch_exc:
            unarchive_restaurant_under_subscription(session, restaurant_id=r1.id)
        assert unarch_exc.value.code == EntitlementErrorCode.PLAN_LIMIT_REACHED
        session.rollback()

        # Upgrade to Professional (idempotent + optimistic version check)
        sub_a = session.get(AccountSubscription, r1.account_subscription_id)
        assert sub_a is not None
        with pytest.raises(SubscriptionConflictError) as ver_exc:
            change_subscription_plan(
                session,
                subscription_id=sub_a.id,
                target_plan_code="professional",
                expected_version=99,
                actor_user_id=owner_a.id,
                actor_email=owner_a.email,
            )
        assert ver_exc.value.code == EntitlementErrorCode.CONCURRENCY_CONFLICT

        idem_key = f"upg-{uuid.uuid4().hex[:8]}"
        sub_a = change_subscription_plan(
            session,
            subscription_id=sub_a.id,
            target_plan_code="professional",
            expected_version=1,
            actor_user_id=owner_a.id,
            actor_email=owner_a.email,
            idempotency_key=idem_key,
        )
        session.commit()
        assert sub_a.plan_code == "professional"
        assert sub_a.version == 2

        # Replay with same idempotency_key is a safe no-op
        replayed = change_subscription_plan(
            session,
            subscription_id=sub_a.id,
            target_plan_code="professional",
            expected_version=1,
            actor_user_id=owner_a.id,
            actor_email=owner_a.email,
            idempotency_key=idem_key,
        )
        assert replayed.version == 2

        # Unarchive r1 now succeeds; total active = 2; create 3 more -> 5 total; 6th rejected
        unarchive_restaurant_under_subscription(session, restaurant_id=r1.id)
        for idx in (3, 4, 5):
            create_restaurant_under_subscription(
                session,
                owner_user_id=owner_a.id,
                name=f"A {idx}",
                slug=f"a{idx}-{uuid.uuid4().hex[:8]}",
                actor=owner_a.email,
            )
        session.commit()
        assert count_subscription_restaurants(session, sub_a.id) == (5, 0)

        with pytest.raises(EntitlementDeniedError) as pro_lim:
            create_restaurant_under_subscription(
                session,
                owner_user_id=owner_a.id,
                name="A 6",
                slug=f"a6-{uuid.uuid4().hex[:8]}",
                actor=owner_a.email,
            )
        assert pro_lim.value.code == EntitlementErrorCode.PLAN_LIMIT_REACHED
        session.rollback()

        # Downgrade to Starter blocked (5 > 1), zero restaurants deleted or archived
        with pytest.raises(SubscriptionConflictError) as down_exc:
            change_subscription_plan(
                session,
                subscription_id=sub_a.id,
                target_plan_code="starter",
                expected_version=sub_a.version,
                actor_user_id=owner_a.id,
                actor_email=owner_a.email,
            )
        assert down_exc.value.code == EntitlementErrorCode.DOWNGRADE_EXCEEDS_RESTAURANT_LIMIT
        assert down_exc.value.current_usage == 5
        assert down_exc.value.limit == 1
        assert count_subscription_restaurants(session, sub_a.id) == (5, 0)

        # Enterprise unlimited allows 6th; explicit override caps at 6
        sub_a = change_subscription_plan(
            session,
            subscription_id=sub_a.id,
            target_plan_code="enterprise",
            expected_version=sub_a.version,
            actor_user_id=owner_a.id,
            actor_email=owner_a.email,
        )
        create_restaurant_under_subscription(
            session,
            owner_user_id=owner_a.id,
            name="A 6 Ent",
            slug=f"a6e-{uuid.uuid4().hex[:8]}",
            actor=owner_a.email,
        )
        set_entitlement_override(
            session,
            subscription_id=sub_a.id,
            feature_key="max_restaurants",
            value=6,
            reason="enterprise_cap_test",
            created_by_email="system",
        )
        session.commit()
        with pytest.raises(EntitlementDeniedError) as cap_exc:
            create_restaurant_under_subscription(
                session,
                owner_user_id=owner_a.id,
                name="A 7 Blocked",
                slug=f"a7-{uuid.uuid4().hex[:8]}",
                actor=owner_a.email,
            )
        assert cap_exc.value.code == EntitlementErrorCode.PLAN_LIMIT_REACHED
        session.rollback()

        # Trial expiry blocks writes & self-service reactivation; zero deletion/archiving
        sub_a = session.get(AccountSubscription, sub_a.id)
        assert sub_a is not None
        sub_a.status = "trialing"
        sub_a.trial_started_at = datetime.now(timezone.utc) - timedelta(days=15)
        sub_a.trial_ends_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        session.commit()

        with pytest.raises(EntitlementDeniedError) as exp_exc:
            create_restaurant_under_subscription(
                session,
                owner_user_id=owner_a.id,
                name="A Expired",
                slug=f"aexp-{uuid.uuid4().hex[:8]}",
                actor=owner_a.email,
            )
        assert exp_exc.value.code == EntitlementErrorCode.TRIAL_EXPIRED
        session.rollback()

        with pytest.raises(SubscriptionForbiddenError) as act_exc:
            change_subscription_plan(
                session,
                subscription_id=sub_a.id,
                target_plan_code="starter",
                expected_version=sub_a.version,
                actor_user_id=owner_a.id,
                actor_email=owner_a.email,
            )
        assert act_exc.value.code == EntitlementErrorCode.ACTIVATION_REQUIRES_OPERATOR

        assert count_subscription_restaurants(session, sub_a.id) == (6, 0)
        proj = resolve_restaurant_entitlements(session, restaurant_id=r2.id)
        assert proj.effective_status == SubscriptionStatus.TRIAL_EXPIRED
        assert proj.is_entitled_for_writes is False
        assert proj.read_only_access is True
        assert proj.data_export_allowed is True

        # Fail-closed when restaurant lacks account_subscription_id
        unlinked = Restaurant(
            id=uuid.uuid4(),
            account_subscription_id=None,
            name="Unlinked",
            slug=f"unlinked-{uuid.uuid4().hex[:8]}",
            status="archived",
        )
        session.add(unlinked)
        session.commit()
        with pytest.raises(SubscriptionMissingError):
            resolve_restaurant_entitlements(session, restaurant_id=unlinked.id)
        with pytest.raises(SubscriptionMissingError):
            unarchive_restaurant_under_subscription(session, restaurant_id=unlinked.id)
    finally:
        session.close()
        engine.dispose()


def test_postgres_concurrent_starter_creation_allows_exactly_one() -> None:
    _, engine, factory = _migrate_and_session()
    setup = factory()
    try:
        owner = _create_user(setup, "conc")
        sub, _ = ensure_owner_subscription(setup, owner.id)
        setup.commit()
        owner_id = owner.id
        sub_id = sub.id
    finally:
        setup.close()

    def _attempt(idx: int) -> str:
        s = factory()
        try:
            create_restaurant_under_subscription(
                s,
                owner_user_id=owner_id,
                name=f"Concurrent {idx}",
                slug=f"conc-{idx}-{uuid.uuid4().hex[:8]}",
            )
            s.commit()
            return "created"
        except EntitlementDeniedError as exc:
            s.rollback()
            return exc.code.value
        finally:
            s.close()

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = sorted(pool.map(_attempt, [1, 2]))
        assert results == ["PLAN_LIMIT_REACHED", "created"]

        verify = factory()
        try:
            assert count_subscription_restaurants(verify, sub_id) == (1, 0)
        finally:
            verify.close()
    finally:
        engine.dispose()


def test_postgres_idempotent_backfill_grandfathering_and_reversible_migration() -> None:
    cfg, engine, factory = _migrate_and_session()
    session = factory()
    try:
        owner = _create_user(session, "grandfathered")
        rest_ids = []
        for idx in range(3):
            r = Restaurant(
                id=uuid.uuid4(),
                account_subscription_id=None,
                name=f"Legacy {idx}",
                slug=f"legacy-{idx}-{uuid.uuid4().hex[:8]}",
                status="active",
            )
            session.add(r)
            session.flush()
            session.add(
                RestaurantMembership(
                    id=uuid.uuid4(),
                    restaurant_id=r.id,
                    user_id=owner.id,
                    role="owner",
                )
            )
            rest_ids.append(r.id)
        session.commit()

        first = backfill_subscriptions_for_existing_restaurants(session)
        session.commit()
        assert first["restaurants_linked"] >= 3
        assert first["overrides_created"] >= 1

        second = backfill_subscriptions_for_existing_restaurants(session)
        session.commit()
        assert second["subscriptions_created"] == 0
        assert second["restaurants_linked"] == 0
        assert second["overrides_created"] == 0

        sub = session.query(AccountSubscription).filter_by(owner_user_id=owner.id).one()
        assert count_subscription_restaurants(session, sub.id) == (3, 0)
        ov = (
            session.query(SubscriptionEntitlementOverride)
            .filter_by(subscription_id=sub.id, feature_key="max_restaurants")
            .one()
        )
        assert ov.value_json == 3
        assert ov.reason == "grandfather_pre_slice_a_restaurants"

        events = (
            session.query(SubscriptionEvent)
            .filter_by(subscription_id=sub.id, event_type="grandfathered")
            .all()
        )
        assert len(events) == 1

        with pytest.raises(EntitlementDeniedError) as fourth_exc:
            create_restaurant_under_subscription(
                session,
                owner_user_id=owner.id,
                name="Legacy 4 Blocked",
                slug=f"legacy-4-{uuid.uuid4().hex[:8]}",
            )
        assert fourth_exc.value.code == EntitlementErrorCode.PLAN_LIMIT_REACHED
        assert fourth_exc.value.current_usage == 3
        assert fourth_exc.value.limit == 3
        session.rollback()
    finally:
        session.close()

    # Verify reversible downgrade -> re-upgrade cleanly drops & recreates tables + RLS
    try:
        command.downgrade(cfg, "0012_analytics_ai_bi")
        with engine.connect() as conn:
            remaining = conn.execute(
                text(
                    """
                    SELECT tablename
                    FROM pg_tables
                    WHERE schemaname = 'public'
                      AND tablename IN (
                          'account_subscriptions',
                          'subscription_entitlement_overrides',
                          'subscription_events'
                      );
                    """
                )
            ).all()
            assert remaining == []
            col_exists = conn.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'restaurants'
                      AND column_name = 'account_subscription_id';
                    """
                )
            ).scalar_one()
            assert col_exists == 0
    finally:
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            rls_after = conn.execute(
                text(
                    """
                    SELECT c.relname, c.relrowsecurity
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public'
                      AND c.relname IN (
                          'account_subscriptions',
                          'subscription_entitlement_overrides',
                          'subscription_events'
                      );
                    """
                )
            ).all()
            assert dict(rls_after) == {
                "account_subscriptions": True,
                "subscription_entitlement_overrides": True,
                "subscription_events": True,
            }
        engine.dispose()
