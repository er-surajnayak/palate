"""Pure unit tests for Slice C R146 entitlement config and AI credit metering foundation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json

import pytest

from backend.app.core.config import Settings
from backend.app.services.intelligence.schemas import IntelligenceTelemetry
from backend.app.services.subscriptions import (
    DEFAULT_ENTITLEMENTS_PATH,
    CreditConversionRates,
    CreditDecisionOutcome,
    CreditMeteringConfig,
    EntitlementConfigError,
    EntitlementDeniedError,
    EntitlementErrorCode,
    PlanCode,
    SubscriptionStatus,
    UsageUnits,
    assert_quota_available,
    evaluate_credit_budget,
    load_entitlement_config,
    meter_usage,
    parse_plan_code,
    resolve_entitlements,
    usage_from_intelligence_telemetry,
)


@dataclass
class _SubStub:
    plan_code: str = "starter"
    status: str = "active"
    trial_ends_at: datetime | None = None
    current_period_ends_at: datetime | None = None
    grace_ends_at: datetime | None = None


def _configured_metering(
    *,
    charge_on_failure: bool = False,
    soft_warn_threshold_ratio: float = 0.8,
    hard_stop_when_credits_configured: bool = True,
) -> CreditMeteringConfig:
    return CreditMeteringConfig(
        conversion_status="configured",
        conversion_configured=True,
        charge_on_failure=charge_on_failure,
        soft_warn_threshold_ratio=soft_warn_threshold_ratio,
        hard_stop_when_credits_configured=hard_stop_when_credits_configured,
        rates=CreditConversionRates(
            credits_per_1k_input_tokens=2.0,
            credits_per_1k_output_tokens=6.0,
            credits_per_embedding_item=0.5,
            credits_per_stt_second=0.25,
            credits_per_extraction_page=5.0,
        ),
    )


# ---------------------------------------------------------------------------
# Entitlement config, plan limits & no-free-tier invariants
# ---------------------------------------------------------------------------


def test_default_config_has_paid_tiers_tbd_credits_and_no_free_tier() -> None:
    cfg = load_entitlement_config(Settings(_env_file=None))
    assert cfg.pricing_status == "tbd"
    assert cfg.credits_status == "tbd"
    assert set(cfg.plans.keys()) == {
        PlanCode.STARTER,
        PlanCode.PROFESSIONAL,
        PlanCode.ENTERPRISE,
    }
    assert cfg.plans[PlanCode.STARTER].entitlements.max_restaurants == 1
    assert cfg.plans[PlanCode.PROFESSIONAL].entitlements.max_restaurants == 5
    assert cfg.plans[PlanCode.ENTERPRISE].entitlements.max_restaurants is None

    assert cfg.credit_metering.conversion_status == "tbd"
    assert cfg.credit_metering.conversion_configured is False
    assert cfg.credit_metering.charge_on_failure is False
    assert cfg.credit_metering.soft_warn_threshold_ratio == 0.8
    assert cfg.credit_metering.hard_stop_when_credits_configured is True
    assert cfg.credit_metering.rates.model_dump() == {
        "credits_per_1k_input_tokens": None,
        "credits_per_1k_output_tokens": None,
        "credits_per_embedding_item": None,
        "credits_per_stt_second": None,
        "credits_per_extraction_page": None,
    }

    with pytest.raises(ValueError, match="Free plan is prohibited"):
        parse_plan_code("free")


def test_tbd_metering_config_rejects_non_null_rates_or_configured_flag() -> None:
    raw = json.loads(DEFAULT_ENTITLEMENTS_PATH.read_text(encoding="utf-8"))
    raw["credit_metering"]["rates"]["credits_per_extraction_page"] = 3.0
    with pytest.raises(EntitlementConfigError):
        load_entitlement_config(
            Settings(_env_file=None, PALATE_ENTITLEMENTS_JSON=json.dumps(raw))
        )

    raw2 = json.loads(DEFAULT_ENTITLEMENTS_PATH.read_text(encoding="utf-8"))
    raw2["credit_metering"]["conversion_configured"] = True
    with pytest.raises(EntitlementConfigError):
        load_entitlement_config(
            Settings(_env_file=None, PALATE_ENTITLEMENTS_JSON=json.dumps(raw2))
        )


def test_plan_limits_for_max_restaurants() -> None:
    cfg = load_entitlement_config(Settings(_env_file=None))
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)

    starter = resolve_entitlements(_SubStub(plan_code="starter", status="active"), [], cfg, now)
    assert_quota_available(starter, "max_restaurants", current_usage=0, increment=1)
    with pytest.raises(EntitlementDeniedError) as exc_starter:
        assert_quota_available(starter, "max_restaurants", current_usage=1, increment=1)
    assert exc_starter.value.code == EntitlementErrorCode.PLAN_LIMIT_REACHED

    pro = resolve_entitlements(_SubStub(plan_code="professional", status="active"), [], cfg, now)
    assert_quota_available(pro, "max_restaurants", current_usage=4, increment=1)
    with pytest.raises(EntitlementDeniedError) as exc_pro:
        assert_quota_available(pro, "max_restaurants", current_usage=5, increment=1)
    assert exc_pro.value.code == EntitlementErrorCode.PLAN_LIMIT_REACHED

    ent = resolve_entitlements(_SubStub(plan_code="enterprise", status="active"), [], cfg, now)
    assert_quota_available(ent, "max_restaurants", current_usage=100, increment=1)


# ---------------------------------------------------------------------------
# Read-only expiry states (active / trial / expired-read-only)
# ---------------------------------------------------------------------------


def test_read_only_expiry_state_transitions() -> None:
    cfg = load_entitlement_config(Settings(_env_file=None))
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)

    active = resolve_entitlements(_SubStub(plan_code="professional", status="active"), [], cfg, now)
    assert active.effective_status == SubscriptionStatus.ACTIVE
    assert active.is_entitled_for_writes is True
    assert active.read_only_access is True

    trialing = resolve_entitlements(
        _SubStub(plan_code="starter", status="trialing", trial_ends_at=now + timedelta(days=3)),
        [],
        cfg,
        now,
    )
    assert trialing.effective_status == SubscriptionStatus.TRIALING
    assert trialing.is_entitled_for_writes is True
    assert trialing.trial_days_remaining == 3

    expired_trial = resolve_entitlements(
        _SubStub(plan_code="starter", status="trialing", trial_ends_at=now - timedelta(minutes=1)),
        [],
        cfg,
        now,
    )
    assert expired_trial.effective_status == SubscriptionStatus.TRIAL_EXPIRED
    assert expired_trial.is_entitled_for_writes is False
    assert expired_trial.read_only_access is True
    assert expired_trial.data_export_allowed is True
    assert expired_trial.plan_selection_allowed is True

    with pytest.raises(EntitlementDeniedError) as exc_expired:
        assert_quota_available(expired_trial, "max_restaurants", current_usage=0, increment=1)
    assert exc_expired.value.code == EntitlementErrorCode.TRIAL_EXPIRED


# ---------------------------------------------------------------------------
# Pure credit conversion & zero-charge rules
# ---------------------------------------------------------------------------


def test_credit_conversion_via_config_and_tbd_mode() -> None:
    tbd_cfg = load_entitlement_config(Settings(_env_file=None)).credit_metering
    usage = UsageUnits(
        input_tokens=1500,
        output_tokens=500,
        embedding_items=3,
        stt_seconds=8.0,
        extraction_pages=2,
    )
    tbd_result = meter_usage(usage, tbd_cfg)
    assert tbd_result.credits is None
    assert tbd_result.conversion_configured is False
    assert tbd_result.zero_charge is False

    cfg = _configured_metering()
    # 1500/1000 * 2.0 = 3.0
    # 500/1000 * 6.0 = 3.0
    # 3 * 0.5 = 1.5 (ceil -> 2)
    # 8.0 * 0.25 = 2.0
    # 2 * 5.0 = 10.0
    # sum = 19.5 -> ceil = 20
    res = meter_usage(usage, cfg)
    assert res.conversion_configured is True
    assert res.zero_charge is False
    assert res.credits == 20
    assert res.breakdown == {
        "input_tokens": 3,
        "output_tokens": 3,
        "embedding_items": 2,
        "stt_seconds": 2,
        "extraction_pages": 10,
    }


@pytest.mark.parametrize(
    ("flag_name", "expected_reason"),
    [
        ("deterministic", "deterministic"),
        ("cache_hit", "cache_hit"),
        ("idempotent_replay", "idempotent_replay"),
    ],
)
def test_zero_charge_for_deterministic_cache_hit_and_idempotent_replay(
    flag_name: str, expected_reason: str
) -> None:
    usage = UsageUnits(
        input_tokens=5000,
        output_tokens=2000,
        embedding_items=10,
        stt_seconds=30.0,
        extraction_pages=4,
        **{flag_name: True},
    )

    # Zero charge applies even under configured rates and TBD config
    for metering_cfg in (
        _configured_metering(),
        load_entitlement_config(Settings(_env_file=None)).credit_metering,
    ):
        res = meter_usage(usage, metering_cfg)
        assert res.credits == 0
        assert res.zero_charge is True
        assert res.zero_charge_reason == expected_reason
        assert res.failed_charged is False


def test_failed_calls_default_no_charge_and_configurable_charge() -> None:
    usage = UsageUnits(input_tokens=1000, output_tokens=500, failed=True)

    default_res = meter_usage(usage, _configured_metering(charge_on_failure=False))
    assert default_res.credits == 0
    assert default_res.zero_charge is True
    assert default_res.zero_charge_reason == "failed_call_no_charge"
    assert default_res.failed_charged is False

    charged_res = meter_usage(usage, _configured_metering(charge_on_failure=True))
    assert charged_res.credits == 5
    assert charged_res.zero_charge is False
    assert charged_res.failed_charged is True


def test_usage_from_intelligence_telemetry() -> None:
    cache_tel = IntelligenceTelemetry(
        architecture="adaptive_hybrid",
        strategy_used="cache",
        input_tokens=400,
        output_tokens=100,
        embedding_calls=0,
        cache_hits=1,
        llm_attempts=0,
    )
    cache_usage = usage_from_intelligence_telemetry(cache_tel)
    assert cache_usage.cache_hit is True
    assert meter_usage(cache_usage, _configured_metering()).credits == 0

    live_tel = IntelligenceTelemetry(
        architecture="adaptive_hybrid",
        strategy_used="hybrid",
        input_tokens=1000,
        output_tokens=500,
        embedding_calls=2,
        cache_hits=0,
        llm_attempts=1,
    )
    live_usage = usage_from_intelligence_telemetry(live_tel)
    assert live_usage.cache_hit is False
    # 1000/1k*2 + 500/1k*6 + 2*0.5 = 2 + 3 + 1 = 6
    assert meter_usage(live_usage, _configured_metering()).credits == 6


# ---------------------------------------------------------------------------
# Soft-warn vs hard-stop decision
# ---------------------------------------------------------------------------


def test_soft_warn_vs_hard_stop_and_read_only_decisions() -> None:
    ent_cfg = load_entitlement_config(Settings(_env_file=None))
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
    active = resolve_entitlements(_SubStub(plan_code="professional", status="active"), [], ent_cfg, now)

    # 1) TBD credits never block
    tbd_decision = evaluate_credit_budget(active, ent_cfg.credit_metering, credits_used=500, pending_credits=50)
    assert tbd_decision.outcome == CreditDecisionOutcome.UNCONFIGURED_TBD
    assert tbd_decision.allowed is True

    # 2) Below soft-warn threshold (70 / 100 < 0.8) -> ALLOW
    metering = _configured_metering(soft_warn_threshold_ratio=0.8, hard_stop_when_credits_configured=True)
    allow_decision = evaluate_credit_budget(
        active, metering, included_credits_monthly=100, credits_used=60, pending_credits=10
    )
    assert allow_decision.outcome == CreditDecisionOutcome.ALLOW
    assert allow_decision.allowed is True
    assert allow_decision.soft_warning is False
    assert allow_decision.hard_stopped is False
    assert allow_decision.remaining_credits == 40

    # 3) At/above soft-warn threshold (80 / 100 >= 0.8) -> SOFT_WARN
    warn_decision = evaluate_credit_budget(
        active, metering, included_credits_monthly=100, credits_used=75, pending_credits=5
    )
    assert warn_decision.outcome == CreditDecisionOutcome.SOFT_WARN
    assert warn_decision.allowed is True
    assert warn_decision.soft_warning is True
    assert warn_decision.hard_stopped is False
    assert warn_decision.reason_code == "SOFT_WARN_THRESHOLD_REACHED"

    # 4) Exceeding limit with hard_stop=True -> HARD_STOP
    stop_decision = evaluate_credit_budget(
        active, metering, included_credits_monthly=100, credits_used=95, pending_credits=10
    )
    assert stop_decision.outcome == CreditDecisionOutcome.HARD_STOP
    assert stop_decision.allowed is False
    assert stop_decision.hard_stopped is True
    assert stop_decision.reason_code == "CREDITS_EXHAUSTED"

    # 5) Exceeding limit with hard_stop=False -> SOFT_WARN (allowed)
    soft_only_metering = _configured_metering(
        soft_warn_threshold_ratio=0.8, hard_stop_when_credits_configured=False
    )
    soft_over_decision = evaluate_credit_budget(
        active, soft_only_metering, included_credits_monthly=100, credits_used=95, pending_credits=10
    )
    assert soft_over_decision.outcome == CreditDecisionOutcome.SOFT_WARN
    assert soft_over_decision.allowed is True
    assert soft_over_decision.soft_warning is True
    assert soft_over_decision.hard_stopped is False

    # 6) Expired trial -> READ_ONLY_BLOCKED even if credits remain
    expired = resolve_entitlements(
        _SubStub(plan_code="professional", status="trialing", trial_ends_at=now - timedelta(hours=1)),
        [],
        ent_cfg,
        now,
    )
    ro_decision = evaluate_credit_budget(
        expired, metering, included_credits_monthly=100, credits_used=0, pending_credits=1
    )
    assert ro_decision.outcome == CreditDecisionOutcome.READ_ONLY_BLOCKED
    assert ro_decision.allowed is False
    assert ro_decision.hard_stopped is True
    assert ro_decision.reason_code == EntitlementErrorCode.TRIAL_EXPIRED.value
