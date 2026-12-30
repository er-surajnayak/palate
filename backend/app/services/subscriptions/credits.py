"""Pure, deterministic AI credit metering and budget decision logic (zero DB imports)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
import math
from typing import Protocol

from backend.app.services.subscriptions.config import (
    CreditMeteringConfig,
    PlanCode,
    SubscriptionStatus,
)
from backend.app.services.subscriptions.resolver import (
    ResolvedEntitlements,
    status_denial_code,
)

_THOUSAND = Decimal("1000")


class TelemetryLike(Protocol):
    input_tokens: int
    output_tokens: int
    embedding_calls: int
    cache_hits: int
    llm_attempts: int


class CreditDecisionOutcome(str, Enum):
    """Outcome of evaluating an AI credit budget against resolved subscription state."""

    ALLOW = "allow"
    SOFT_WARN = "soft_warn"
    HARD_STOP = "hard_stop"
    READ_ONLY_BLOCKED = "read_only_blocked"
    UNCONFIGURED_TBD = "unconfigured_tbd"


@dataclass(frozen=True)
class UsageUnits:
    """Normalized AI usage units for pure credit conversion."""

    input_tokens: int = 0
    output_tokens: int = 0
    embedding_items: int = 0
    stt_seconds: float = 0.0
    extraction_pages: int = 0
    deterministic: bool = False
    cache_hit: bool = False
    idempotent_replay: bool = False
    failed: bool = False

    def __post_init__(self) -> None:
        if (
            self.input_tokens < 0
            or self.output_tokens < 0
            or self.embedding_items < 0
            or self.stt_seconds < 0
            or self.extraction_pages < 0
        ):
            raise ValueError("Usage units must be non-negative.")


@dataclass(frozen=True)
class MeteredCreditsResult:
    """Deterministic result of converting usage units into credits."""

    credits: int | None
    conversion_configured: bool
    zero_charge: bool
    zero_charge_reason: str | None
    failed_charged: bool
    breakdown: dict[str, int]


@dataclass(frozen=True)
class CreditBudgetDecision:
    """Pure soft-warn vs hard-stop decision for a subscription's AI credit budget."""

    outcome: CreditDecisionOutcome
    allowed: bool
    soft_warning: bool
    hard_stopped: bool
    reason_code: str
    detail: str
    plan_code: PlanCode
    effective_status: SubscriptionStatus
    credits_used: int
    pending_credits: int
    projected_credits: int
    credit_limit: int | None
    remaining_credits: int | None
    usage_ratio: float | None
    soft_warn_threshold_ratio: float


def usage_from_intelligence_telemetry(
    telemetry: TelemetryLike,
    *,
    deterministic: bool = False,
    idempotent_replay: bool = False,
    failed: bool = False,
) -> UsageUnits:
    """Build normalized UsageUnits from an IntelligenceTelemetry instance."""
    is_cache_hit = telemetry.cache_hits > 0 and telemetry.llm_attempts == 0
    return UsageUnits(
        input_tokens=max(0, int(telemetry.input_tokens or 0)),
        output_tokens=max(0, int(telemetry.output_tokens or 0)),
        embedding_items=max(0, int(telemetry.embedding_calls or 0)),
        deterministic=deterministic,
        cache_hit=is_cache_hit,
        idempotent_replay=idempotent_replay,
        failed=failed,
    )


def _zero_charge_reason(usage: UsageUnits, config: CreditMeteringConfig) -> str | None:
    if usage.deterministic:
        return "deterministic"
    if usage.cache_hit:
        return "cache_hit"
    if usage.idempotent_replay:
        return "idempotent_replay"
    if usage.failed and not config.charge_on_failure:
        return "failed_call_no_charge"
    return None


def _ceil_decimal(value: Decimal) -> int:
    if value <= 0:
        return 0
    return int(math.ceil(value))


def meter_usage(
    usage: UsageUnits,
    config: CreditMeteringConfig,
) -> MeteredCreditsResult:
    """Convert AI usage units to credits via config, enforcing zero-charge invariants."""
    zero_reason = _zero_charge_reason(usage, config)
    if zero_reason is not None:
        return MeteredCreditsResult(
            credits=0,
            conversion_configured=config.conversion_configured,
            zero_charge=True,
            zero_charge_reason=zero_reason,
            failed_charged=False,
            breakdown={
                "input_tokens": 0,
                "output_tokens": 0,
                "embedding_items": 0,
                "stt_seconds": 0,
                "extraction_pages": 0,
            },
        )

    has_any_usage = (
        usage.input_tokens > 0
        or usage.output_tokens > 0
        or usage.embedding_items > 0
        or usage.stt_seconds > 0
        or usage.extraction_pages > 0
    )
    if not has_any_usage:
        return MeteredCreditsResult(
            credits=0,
            conversion_configured=config.conversion_configured,
            zero_charge=True,
            zero_charge_reason="zero_usage",
            failed_charged=bool(usage.failed and config.charge_on_failure),
            breakdown={
                "input_tokens": 0,
                "output_tokens": 0,
                "embedding_items": 0,
                "stt_seconds": 0,
                "extraction_pages": 0,
            },
        )

    if not config.conversion_configured:
        return MeteredCreditsResult(
            credits=None,
            conversion_configured=False,
            zero_charge=False,
            zero_charge_reason=None,
            failed_charged=bool(usage.failed and config.charge_on_failure),
            breakdown={},
        )

    rates = config.rates
    raw_in = (
        (Decimal(usage.input_tokens) / _THOUSAND) * Decimal(str(rates.credits_per_1k_input_tokens))
        if usage.input_tokens > 0 and rates.credits_per_1k_input_tokens is not None
        else Decimal("0")
    )
    raw_out = (
        (Decimal(usage.output_tokens) / _THOUSAND) * Decimal(str(rates.credits_per_1k_output_tokens))
        if usage.output_tokens > 0 and rates.credits_per_1k_output_tokens is not None
        else Decimal("0")
    )
    raw_emb = (
        Decimal(usage.embedding_items) * Decimal(str(rates.credits_per_embedding_item))
        if usage.embedding_items > 0 and rates.credits_per_embedding_item is not None
        else Decimal("0")
    )
    raw_stt = (
        Decimal(str(usage.stt_seconds)) * Decimal(str(rates.credits_per_stt_second))
        if usage.stt_seconds > 0 and rates.credits_per_stt_second is not None
        else Decimal("0")
    )
    raw_ext = (
        Decimal(usage.extraction_pages) * Decimal(str(rates.credits_per_extraction_page))
        if usage.extraction_pages > 0 and rates.credits_per_extraction_page is not None
        else Decimal("0")
    )

    total = _ceil_decimal(raw_in + raw_out + raw_emb + raw_stt + raw_ext)
    breakdown = {
        "input_tokens": _ceil_decimal(raw_in),
        "output_tokens": _ceil_decimal(raw_out),
        "embedding_items": _ceil_decimal(raw_emb),
        "stt_seconds": _ceil_decimal(raw_stt),
        "extraction_pages": _ceil_decimal(raw_ext),
    }

    return MeteredCreditsResult(
        credits=total,
        conversion_configured=True,
        zero_charge=(total == 0),
        zero_charge_reason="zero_rate" if total == 0 else None,
        failed_charged=bool(usage.failed and config.charge_on_failure),
        breakdown=breakdown,
    )


def evaluate_credit_budget(
    resolved: ResolvedEntitlements,
    metering_config: CreditMeteringConfig,
    *,
    included_credits_monthly: int | None = None,
    credits_used: int = 0,
    pending_credits: int = 0,
    allow_read_only_on_expired: bool = False,
) -> CreditBudgetDecision:
    """Evaluate soft-warn vs hard-stop credit budget decision without DB side effects."""
    if credits_used < 0 or pending_credits < 0:
        raise ValueError("credits_used and pending_credits must be >= 0.")
    if included_credits_monthly is not None and included_credits_monthly < 0:
        raise ValueError("included_credits_monthly must be >= 0 or None.")

    projected = credits_used + pending_credits
    threshold = metering_config.soft_warn_threshold_ratio

    if not resolved.is_entitled_for_writes and not allow_read_only_on_expired:
        code = status_denial_code(resolved.effective_status).value
        return CreditBudgetDecision(
            outcome=CreditDecisionOutcome.READ_ONLY_BLOCKED,
            allowed=False,
            soft_warning=False,
            hard_stopped=True,
            reason_code=code,
            detail="Subscription is in read-only mode; credit-consuming AI writes are blocked.",
            plan_code=resolved.plan_code,
            effective_status=resolved.effective_status,
            credits_used=credits_used,
            pending_credits=pending_credits,
            projected_credits=projected,
            credit_limit=included_credits_monthly,
            remaining_credits=(
                max(0, included_credits_monthly - credits_used)
                if included_credits_monthly is not None
                else None
            ),
            usage_ratio=(
                round(projected / included_credits_monthly, 4)
                if included_credits_monthly and included_credits_monthly > 0
                else None
            ),
            soft_warn_threshold_ratio=threshold,
        )

    if included_credits_monthly is None or not metering_config.conversion_configured:
        return CreditBudgetDecision(
            outcome=CreditDecisionOutcome.UNCONFIGURED_TBD,
            allowed=True,
            soft_warning=False,
            hard_stopped=False,
            reason_code="CREDITS_TBD",
            detail="AI credit limits or conversion rates are TBD; execution allowed without credit block.",
            plan_code=resolved.plan_code,
            effective_status=resolved.effective_status,
            credits_used=credits_used,
            pending_credits=pending_credits,
            projected_credits=projected,
            credit_limit=included_credits_monthly,
            remaining_credits=None,
            usage_ratio=None,
            soft_warn_threshold_ratio=threshold,
        )

    remaining = max(0, included_credits_monthly - credits_used)
    usage_ratio = (
        round(projected / included_credits_monthly, 4)
        if included_credits_monthly > 0
        else (1.0 if projected > 0 else 0.0)
    )

    if projected > included_credits_monthly:
        if metering_config.hard_stop_when_credits_configured:
            return CreditBudgetDecision(
                outcome=CreditDecisionOutcome.HARD_STOP,
                allowed=False,
                soft_warning=False,
                hard_stopped=True,
                reason_code="CREDITS_EXHAUSTED",
                detail=(
                    f"Projected AI credit usage ({projected}) exceeds monthly allowance "
                    f"({included_credits_monthly}) for '{resolved.plan_code.value}'."
                ),
                plan_code=resolved.plan_code,
                effective_status=resolved.effective_status,
                credits_used=credits_used,
                pending_credits=pending_credits,
                projected_credits=projected,
                credit_limit=included_credits_monthly,
                remaining_credits=remaining,
                usage_ratio=usage_ratio,
                soft_warn_threshold_ratio=threshold,
            )
        return CreditBudgetDecision(
            outcome=CreditDecisionOutcome.SOFT_WARN,
            allowed=True,
            soft_warning=True,
            hard_stopped=False,
            reason_code="SOFT_WARN_THRESHOLD_REACHED",
            detail=(
                f"Projected AI credit usage ({projected}) exceeds monthly allowance "
                f"({included_credits_monthly}); soft-warn policy allows continuation."
            ),
            plan_code=resolved.plan_code,
            effective_status=resolved.effective_status,
            credits_used=credits_used,
            pending_credits=pending_credits,
            projected_credits=projected,
            credit_limit=included_credits_monthly,
            remaining_credits=remaining,
            usage_ratio=usage_ratio,
            soft_warn_threshold_ratio=threshold,
        )

    if included_credits_monthly > 0 and (projected / included_credits_monthly) >= threshold:
        return CreditBudgetDecision(
            outcome=CreditDecisionOutcome.SOFT_WARN,
            allowed=True,
            soft_warning=True,
            hard_stopped=False,
            reason_code="SOFT_WARN_THRESHOLD_REACHED",
            detail=(
                f"Projected AI credit usage ({projected}/{included_credits_monthly}) reached "
                f"the soft-warn threshold ({int(threshold * 100)}%)."
            ),
            plan_code=resolved.plan_code,
            effective_status=resolved.effective_status,
            credits_used=credits_used,
            pending_credits=pending_credits,
            projected_credits=projected,
            credit_limit=included_credits_monthly,
            remaining_credits=remaining,
            usage_ratio=usage_ratio,
            soft_warn_threshold_ratio=threshold,
        )

    return CreditBudgetDecision(
        outcome=CreditDecisionOutcome.ALLOW,
        allowed=True,
        soft_warning=False,
        hard_stopped=False,
        reason_code="OK",
        detail="AI credit usage is within monthly allowance.",
        plan_code=resolved.plan_code,
        effective_status=resolved.effective_status,
        credits_used=credits_used,
        pending_credits=pending_credits,
        projected_credits=projected,
        credit_limit=included_credits_monthly,
        remaining_credits=remaining,
        usage_ratio=usage_ratio,
        soft_warn_threshold_ratio=threshold,
    )
