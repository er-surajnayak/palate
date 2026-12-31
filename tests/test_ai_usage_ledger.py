"""Tests for Slice C ai_usage_ledger schema, repository, and credit accounting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

import pytest

from backend.app.core.config import Settings
from backend.app.services.subscriptions import (
    AgentActionWeights,
    ChargeReason,
    CreditConversionRates,
    CreditMeteringConfig,
    LedgerActionType,
    LedgerFeature,
    PlanCode,
    SubscriptionStatus,
    UsageUnits,
    calculate_ledger_charge,
    compute_period_key,
    compute_remaining_credits,
    load_entitlement_config,
)


@dataclass
class _SubStub:
    id: uuid.UUID
    plan_code: str = "starter"
    status: str = "active"
    trial_started_at: datetime | None = None
    trial_ends_at: datetime | None = None
    current_period_starts_at: datetime | None = None
    current_period_ends_at: datetime | None = None
    grace_ends_at: datetime | None = None


def _configured_config(
    *,
    weights: AgentActionWeights | None = None,
    schema_version: str = "1.0",
) -> object:
    base = load_entitlement_config(Settings(_env_file=None))
    metering = CreditMeteringConfig(
        conversion_status="configured",
        conversion_configured=True,
        charge_on_failure=False,
        soft_warn_threshold_ratio=0.8,
        hard_stop_when_credits_configured=True,
        agent_credits_status="config_default_tbd",
        agent_action_weights=weights or AgentActionWeights(),
        rates=CreditConversionRates(
            credits_per_1k_input_tokens=2.0,
            credits_per_1k_output_tokens=6.0,
            credits_per_embedding_item=0.5,
            credits_per_stt_second=0.25,
            credits_per_extraction_page=5.0,
        ),
    )
    return base.model_copy(update={"schema_version": schema_version, "credit_metering": metering})


# ---------------------------------------------------------------------------
# Pure unit tests: period_key, weights, zero reasons, TBD-safe remaining
# ---------------------------------------------------------------------------


def test_compute_period_key_monthly_cycle_and_no_rollover() -> None:
    sub_id = uuid.uuid4()
    cycle_start = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)
    cycle_end = datetime(2027, 1, 10, 0, 0, tzinfo=timezone.utc)
    sub = _SubStub(
        id=sub_id,
        status="active",
        current_period_starts_at=cycle_start,
        current_period_ends_at=cycle_end,
    )
    assert compute_period_key(sub, now=datetime(2026, 12, 15, tzinfo=timezone.utc)) == "cycle:2026-12-10"
    assert compute_period_key(sub, now=datetime(2027, 1, 5, tzinfo=timezone.utc)) == "cycle:2026-12-10"
    # Once past cycle_end, falls back to new calendar month (no rollover)
    assert compute_period_key(sub, now=datetime(2027, 1, 11, tzinfo=timezone.utc)) == "cal:2027-01"

    trial_sub = _SubStub(
        id=sub_id,
        status="trialing",
        trial_started_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        trial_ends_at=datetime(2026, 12, 31, tzinfo=timezone.utc),
    )
    assert compute_period_key(trial_sub, now=datetime(2026, 12, 15, tzinfo=timezone.utc)) == "trial:2026-12-01"


@pytest.mark.parametrize(
    ("action_type", "expected_credits"),
    [
        (LedgerActionType.CHAT, Decimal("3")),
        (LedgerActionType.VOICE_CHAT, Decimal("5")),
        (LedgerActionType.INSIGHT, Decimal("8")),
        (LedgerActionType.ACTION_EXECUTE, Decimal("2")),
    ],
)
def test_palate_agent_weights_and_config_version_at_record_time(
    action_type: LedgerActionType,
    expected_credits: Decimal,
) -> None:
    cfg = load_entitlement_config(Settings(_env_file=None))
    credits, reason, version = calculate_ledger_charge(
        feature=LedgerFeature.PALATE_AGENT,
        action_type=action_type,
        usage=UsageUnits(input_tokens=500, output_tokens=200),
        config=cfg,
    )
    assert credits == expected_credits
    assert reason == ChargeReason.ACTUAL
    assert version == cfg.schema_version

    custom_cfg = _configured_config(
        weights=AgentActionWeights(chat=10, voice_chat=20, insight=30, action_execute=4),
        schema_version="2.0-custom",
    )
    c2, r2, v2 = calculate_ledger_charge(
        feature=LedgerFeature.PALATE_AGENT,
        action_type=action_type,
        config=custom_cfg,
    )
    expected_custom = Decimal(getattr(custom_cfg.credit_metering.agent_action_weights, action_type.value))
    assert c2 == expected_custom
    assert r2 == ChargeReason.ACTUAL
    assert v2 == "2.0-custom"


@pytest.mark.parametrize(
    ("usage", "expected_reason"),
    [
        (UsageUnits(input_tokens=1000, deterministic=True), ChargeReason.ZERO_DETERMINISTIC),
        (UsageUnits(input_tokens=1000, cache_hit=True), ChargeReason.ZERO_CACHE_HIT),
        (UsageUnits(input_tokens=1000, idempotent_replay=True), ChargeReason.ZERO_IDEMPOTENT_REPLAY),
        (UsageUnits(input_tokens=1000, failed=True), ChargeReason.FAILED_NO_CHARGE),
    ],
)
def test_zero_charge_and_failed_reasons_always_zero(
    usage: UsageUnits,
    expected_reason: ChargeReason,
) -> None:
    cfg = _configured_config()
    for feature in (LedgerFeature.ASK_PALATE, LedgerFeature.PALATE_AGENT):
        credits, reason, _ = calculate_ledger_charge(
            feature=feature,
            action_type=LedgerActionType.CHAT if feature == LedgerFeature.PALATE_AGENT else None,
            usage=usage,
            config=cfg,
        )
        assert credits == Decimal("0")
        assert reason == expected_reason


def test_non_agent_features_tbd_safe_and_configured_conversion() -> None:
    tbd_cfg = load_entitlement_config(Settings(_env_file=None))
    credits, reason, version = calculate_ledger_charge(
        feature=LedgerFeature.ASK_PALATE,
        usage=UsageUnits(input_tokens=1200, output_tokens=300),
        config=tbd_cfg,
    )
    assert credits == Decimal("0")
    assert reason == ChargeReason.ACTUAL
    assert version == tbd_cfg.schema_version

    cfg = _configured_config()
    credits2, reason2, _ = calculate_ledger_charge(
        feature=LedgerFeature.ASK_PALATE,
        usage=UsageUnits(input_tokens=1000, output_tokens=500),
        config=cfg,
    )
    # 1k input * 2.0 + 0.5k output * 6.0 = 2 + 3 = 5
    assert credits2 == Decimal("5")
    assert reason2 == ChargeReason.ACTUAL


def test_remaining_credits_tbd_safe_and_trial_uses_starter() -> None:
    cfg = load_entitlement_config(Settings(_env_file=None))
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    trial_sub = _SubStub(
        id=uuid.uuid4(),
        plan_code="starter",
        status="trialing",
        trial_started_at=now - timedelta(days=2),
        trial_ends_at=now + timedelta(days=28),
    )
    balance = compute_remaining_credits(
        subscription=trial_sub,
        credits_used=Decimal("15"),
        agent_credits_used=Decimal("15"),
        config=cfg,
        now=now,
    )
    assert balance.plan_code == PlanCode.STARTER
    assert balance.effective_status == SubscriptionStatus.TRIALING
    assert balance.included_credits is None
    assert balance.remaining_credits is None
    assert balance.is_tbd is True
    assert balance.exhausted is False
    assert balance.soft_warning is False
    # Agent allowance uses Starter config/TBD default (100)
    assert balance.agent_allowance == 100
    assert balance.agent_remaining == Decimal("85")


# ---------------------------------------------------------------------------
# SQLAlchemy repository tests (run when sqlalchemy is available)
# ---------------------------------------------------------------------------


@pytest.fixture()
def db_session():
    sqlalchemy = pytest.importorskip("sqlalchemy")
    from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
    from sqlalchemy.ext.compiler import compiles
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from backend.app.db.models import Base

    @compiles(PG_UUID, "sqlite")
    def _compile_uuid_sqlite(type_, compiler, **kw):
        return "CHAR(36)"

    @compiles(JSONB, "sqlite")
    def _compile_jsonb_sqlite(type_, compiler, **kw):
        return "TEXT"

    engine = sqlalchemy.create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_repository_record_idempotent_replay_and_account_pooling(db_session) -> None:
    from backend.app.db.models import AccountSubscription, Restaurant, UserProfile
    from backend.app.services.subscriptions.ledger import AiUsageLedgerRepository

    owner = UserProfile(
        id=uuid.uuid4(),
        email="owner@palate.test",
        full_name="Owner",
        account_role="owner",
    )
    sub = AccountSubscription(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        plan_code="professional",
        status="active",
        current_period_starts_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        current_period_ends_at=datetime(2027, 1, 1, tzinfo=timezone.utc),
        pricing_status="tbd",
        version=1,
    )
    r1 = Restaurant(
        id=uuid.uuid4(),
        account_subscription_id=sub.id,
        name="Bistro One",
        slug="bistro-one",
    )
    r2 = Restaurant(
        id=uuid.uuid4(),
        account_subscription_id=sub.id,
        name="Bistro Two",
        slug="bistro-two",
    )
    db_session.add_all([owner, sub, r1, r2])
    db_session.commit()

    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    cfg = load_entitlement_config(Settings(_env_file=None))

    # Record palate_agent chat on restaurant 1 (weight = 3)
    res1 = AiUsageLedgerRepository.record_event(
        db_session,
        account_subscription_id=sub.id,
        restaurant_id=r1.id,
        feature=LedgerFeature.PALATE_AGENT,
        action_type=LedgerActionType.CHAT,
        idempotency_key="agent-req-1",
        usage=UsageUnits(input_tokens=200, output_tokens=100),
        provider="gemini",
        model="gemini-2.5-flash",
        latency_ms=420,
        attempts=1,
        config=cfg,
        now=now,
    )
    assert res1.replayed is False
    assert res1.credits_charged == Decimal("3")
    assert res1.charge_reason == ChargeReason.ACTUAL
    assert res1.entry.config_version == cfg.schema_version

    # Idempotent replay with same key returns 0 charge and existing row
    replay = AiUsageLedgerRepository.record_event(
        db_session,
        account_subscription_id=sub.id,
        restaurant_id=r1.id,
        feature=LedgerFeature.PALATE_AGENT,
        action_type=LedgerActionType.CHAT,
        idempotency_key="agent-req-1",
        config=cfg,
        now=now,
    )
    assert replay.replayed is True
    assert replay.credits_charged == Decimal("0")
    assert replay.charge_reason == ChargeReason.ZERO_IDEMPOTENT_REPLAY
    assert replay.entry.id == res1.entry.id

    # Record palate_agent insight on restaurant 2 (weight = 8) -> pooled at account level
    res2 = AiUsageLedgerRepository.record_event(
        db_session,
        account_subscription_id=sub.id,
        restaurant_id=r2.id,
        feature=LedgerFeature.PALATE_AGENT,
        action_type=LedgerActionType.INSIGHT,
        idempotency_key="agent-req-2",
        config=cfg,
        now=now,
    )
    assert res2.replayed is False
    assert res2.credits_charged == Decimal("8")

    # Failed call records 0 and does not add to total
    failed_res = AiUsageLedgerRepository.record_event(
        db_session,
        account_subscription_id=sub.id,
        restaurant_id=r2.id,
        feature=LedgerFeature.PALATE_AGENT,
        action_type=LedgerActionType.VOICE_CHAT,
        idempotency_key="agent-req-failed",
        usage=UsageUnits(failed=True),
        config=cfg,
        now=now,
    )
    assert failed_res.credits_charged == Decimal("0")
    assert failed_res.charge_reason == ChargeReason.FAILED_NO_CHARGE

    # Account-pooled balance: 3 + 8 + 0 = 11 used out of Professional 1000 agent allowance
    balance = AiUsageLedgerRepository.get_account_credit_balance(
        db_session,
        subscription=sub,
        config=cfg,
        now=now,
    )
    assert balance.period_key == "cycle:2026-12-01"
    assert balance.credits_used == Decimal("11")
    assert balance.remaining_credits is None  # TBD-safe
    assert balance.is_tbd is True
    assert balance.exhausted is False
    assert balance.agent_allowance == 1000
    assert balance.agent_credits_used == Decimal("11")
    assert balance.agent_remaining == Decimal("989")

    # Owner read-own list scoped to subscription
    events = AiUsageLedgerRepository.list_events_for_owner(
        db_session,
        account_subscription_id=sub.id,
    )
    assert len(events) == 3
