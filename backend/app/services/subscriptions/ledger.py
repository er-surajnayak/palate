"""Account-pooled AI usage ledger, idempotent recording, and credit balance repository.

This module is the Slice C (Ledger slice) source of truth for AI credit usage.
Pricing and general unit conversion rates remain TBD in config until finalized;
when unconfigured, raw usage is recorded and remaining credits remain null-safe
without hard-stopping.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, Any, Protocol, Sequence
import uuid

from backend.app.services.subscriptions.config import (
    EntitlementConfig,
    PlanCode,
    SubscriptionStatus,
    load_entitlement_config,
)
from backend.app.services.subscriptions.credits import UsageUnits, meter_usage
from backend.app.services.subscriptions.resolver import resolve_entitlements

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class LedgerFeature(str, Enum):
    """Canonical AI features metered in ``ai_usage_ledger``."""

    ASK_PALATE = "ask_palate"
    MENU_STUDIO = "menu_studio"
    VOICE_STT = "voice_stt"
    EXTRACTION = "extraction"
    EMBEDDINGS = "embeddings"
    AI_INSIGHTS = "ai_insights"
    PALATE_AGENT = "palate_agent"


class LedgerActionType(str, Enum):
    """Action sub-types for ``palate_agent`` (and optional for other features)."""

    CHAT = "chat"
    VOICE_CHAT = "voice_chat"
    INSIGHT = "insight"
    ACTION_EXECUTE = "action_execute"


class ChargeReason(str, Enum):
    """Canonical reason codes explaining why ``credits_charged`` was applied or zeroed."""

    ACTUAL = "actual"
    ZERO_DETERMINISTIC = "zero_deterministic"
    ZERO_CACHE_HIT = "zero_cache_hit"
    ZERO_IDEMPOTENT_REPLAY = "zero_idempotent_replay"
    FAILED_NO_CHARGE = "failed_no_charge"


class SubscriptionCycleLike(Protocol):
    id: uuid.UUID
    plan_code: str
    status: str
    trial_started_at: datetime | None
    trial_ends_at: datetime | None
    current_period_starts_at: datetime | None
    current_period_ends_at: datetime | None
    grace_ends_at: datetime | None


@dataclass(frozen=True)
class UsageRecordResult:
    """Result of an idempotent ``ai_usage_ledger`` write."""

    entry: Any
    replayed: bool
    credits_charged: Decimal
    charge_reason: ChargeReason


@dataclass(frozen=True)
class AccountCreditBalance:
    """Account-pooled credit usage and remaining balance for the active cycle."""

    account_subscription_id: uuid.UUID
    period_key: str
    plan_code: PlanCode
    effective_status: SubscriptionStatus
    credits_used: Decimal
    included_credits: int | None
    remaining_credits: Decimal | None
    credits_configured: bool
    is_tbd: bool
    soft_warning: bool
    exhausted: bool
    agent_allowance: int | None
    agent_credits_used: Decimal
    agent_remaining: Decimal | None
    agent_credits_status: str


def _normalize_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_period_key(
    subscription: SubscriptionCycleLike | None,
    *,
    now: datetime | None = None,
) -> str:
    """Compute the monthly subscription-cycle period key (no rollover).

    Preference order:
      1. Active billing cycle anchor ``cycle:YYYY-MM-DD`` when ``now`` is within
         ``[current_period_starts_at, current_period_ends_at)`` (or ends_at is null).
      2. Trial cycle anchor ``trial:YYYY-MM-DD`` when ``trial_started_at`` is set
         and ``now`` is before ``trial_ends_at`` (or ends_at is null).
      3. Calendar month fallback ``cal:YYYY-MM``.
    """
    now_utc = _normalize_utc(now)
    if subscription is not None:
        period_start = getattr(subscription, "current_period_starts_at", None)
        period_end = getattr(subscription, "current_period_ends_at", None)
        if period_start is not None:
            start_utc = _normalize_utc(period_start)
            end_utc = _normalize_utc(period_end) if period_end is not None else None
            if end_utc is None or (start_utc <= now_utc < end_utc):
                return f"cycle:{start_utc.strftime('%Y-%m-%d')}"

        trial_start = getattr(subscription, "trial_started_at", None)
        trial_end = getattr(subscription, "trial_ends_at", None)
        if trial_start is not None:
            t_start_utc = _normalize_utc(trial_start)
            t_end_utc = _normalize_utc(trial_end) if trial_end is not None else None
            if t_end_utc is None or (t_start_utc <= now_utc < t_end_utc):
                return f"trial:{t_start_utc.strftime('%Y-%m-%d')}"

    return f"cal:{now_utc.strftime('%Y-%m')}"


def _parse_feature(feature: LedgerFeature | str) -> LedgerFeature:
    if isinstance(feature, LedgerFeature):
        return feature
    return LedgerFeature(str(feature).strip().lower())


def _parse_action_type(action_type: LedgerActionType | str | None) -> LedgerActionType | None:
    if action_type is None:
        return None
    if isinstance(action_type, LedgerActionType):
        return action_type
    return LedgerActionType(str(action_type).strip().lower())


def calculate_ledger_charge(
    *,
    feature: LedgerFeature | str,
    action_type: LedgerActionType | str | None = None,
    usage: UsageUnits | None = None,
    config: EntitlementConfig | None = None,
) -> tuple[Decimal, ChargeReason, str]:
    """Compute ``(credits_charged, charge_reason, config_version)`` at record time.

    - Zero-charge invariants (replay, deterministic, cache hit, failed call) always
      resolve to ``0`` credits with the corresponding ``ChargeReason``.
    - ``palate_agent`` uses ``config.credit_metering.agent_action_weights``
      (defaults 3/5/8/2, TBD until finalized) and freezes the charge + ``config_version``.
    - Other features delegate to ``meter_usage``; when conversion rates are TBD
      (``conversion_configured=False``), ``0`` credits are charged safely.
    """
    cfg = config or load_entitlement_config()
    parsed_feature = _parse_feature(feature)
    parsed_action = _parse_action_type(action_type)
    units = usage or UsageUnits()
    config_version = cfg.schema_version

    if units.idempotent_replay:
        return Decimal("0"), ChargeReason.ZERO_IDEMPOTENT_REPLAY, config_version
    if units.deterministic:
        return Decimal("0"), ChargeReason.ZERO_DETERMINISTIC, config_version
    if units.cache_hit:
        return Decimal("0"), ChargeReason.ZERO_CACHE_HIT, config_version
    if units.failed and not cfg.credit_metering.charge_on_failure:
        return Decimal("0"), ChargeReason.FAILED_NO_CHARGE, config_version

    if parsed_feature == LedgerFeature.PALATE_AGENT:
        effective_action = parsed_action or LedgerActionType.CHAT
        weight = int(getattr(cfg.credit_metering.agent_action_weights, effective_action.value))
        return Decimal(weight), ChargeReason.ACTUAL, config_version

    metered = meter_usage(units, cfg.credit_metering)
    if metered.credits is None:
        # Conversion rates are TBD/unconfigured: record raw units with 0 credits safely.
        return Decimal("0"), ChargeReason.ACTUAL, config_version
    return Decimal(metered.credits), ChargeReason.ACTUAL, config_version


def compute_remaining_credits(
    *,
    subscription: SubscriptionCycleLike,
    credits_used: Decimal,
    agent_credits_used: Decimal = Decimal("0"),
    period_key: str | None = None,
    config: EntitlementConfig | None = None,
    overrides: Sequence[Any] = (),
    now: datetime | None = None,
) -> AccountCreditBalance:
    """Compute account-pooled remaining credits safely when plan credits are TBD.

    Never hard-stops when ``included_credits_monthly`` is ``None`` (TBD).
    """
    cfg = config or load_entitlement_config()
    now_utc = _normalize_utc(now)
    resolved = resolve_entitlements(
        subscription,
        overrides=overrides,
        config=cfg,
        now_utc=now_utc,
    )
    resolved_period = period_key or compute_period_key(subscription, now=now_utc)
    plan_def = cfg.plans[resolved.plan_code]
    included = plan_def.included_credits_monthly

    if included is None:
        remaining: Decimal | None = None
        is_tbd = True
        soft_warning = False
        exhausted = False
    else:
        included_dec = Decimal(included)
        remaining = max(Decimal("0"), included_dec - credits_used)
        is_tbd = False
        threshold = Decimal(str(cfg.credit_metering.soft_warn_threshold_ratio))
        exhausted = credits_used >= included_dec
        soft_warning = (
            included_dec > 0
            and (credits_used / included_dec) >= threshold
            and not exhausted
        )

    raw_agent_allowance = resolved.entitlements.get("agent_credits_monthly")
    agent_allowance = (
        raw_agent_allowance
        if isinstance(raw_agent_allowance, int) and not isinstance(raw_agent_allowance, bool)
        else None
    )
    agent_remaining = (
        max(Decimal("0"), Decimal(agent_allowance) - agent_credits_used)
        if agent_allowance is not None
        else None
    )

    return AccountCreditBalance(
        account_subscription_id=subscription.id,
        period_key=resolved_period,
        plan_code=resolved.plan_code,
        effective_status=resolved.effective_status,
        credits_used=credits_used,
        included_credits=included,
        remaining_credits=remaining,
        credits_configured=plan_def.credits_configured,
        is_tbd=is_tbd,
        soft_warning=soft_warning,
        exhausted=exhausted,
        agent_allowance=agent_allowance,
        agent_credits_used=agent_credits_used,
        agent_remaining=agent_remaining,
        agent_credits_status=cfg.credit_metering.agent_credits_status,
    )


class AiUsageLedgerRepository:
    """Transactional repository for ``ai_usage_ledger`` (service writes, owner read-own)."""

    @staticmethod
    def record_event(
        session: "Session",
        *,
        account_subscription_id: uuid.UUID,
        feature: LedgerFeature | str,
        idempotency_key: str,
        restaurant_id: uuid.UUID | None = None,
        action_type: LedgerActionType | str | None = None,
        usage: UsageUnits | None = None,
        provider: str | None = None,
        model: str | None = None,
        latency_ms: int | None = None,
        attempts: int | None = None,
        config: EntitlementConfig | None = None,
        period_key: str | None = None,
        now: datetime | None = None,
    ) -> UsageRecordResult:
        """Record an AI usage event idempotently.

        If ``idempotency_key`` already exists in ``ai_usage_ledger``, no duplicate row
        is written and the result reports ``replayed=True``, ``credits_charged=0``,
        and ``charge_reason=ChargeReason.ZERO_IDEMPOTENT_REPLAY``.
        """
        from sqlalchemy import select
        from sqlalchemy.exc import IntegrityError

        from backend.app.db.models import AccountSubscription, AiUsageLedger

        clean_key = (idempotency_key or "").strip()
        if not clean_key:
            raise ValueError("idempotency_key must be non-empty.")

        existing = session.execute(
            select(AiUsageLedger).where(AiUsageLedger.idempotency_key == clean_key)
        ).scalar_one_or_none()
        if existing is not None:
            return UsageRecordResult(
                entry=existing,
                replayed=True,
                credits_charged=Decimal("0"),
                charge_reason=ChargeReason.ZERO_IDEMPOTENT_REPLAY,
            )

        parsed_feature = _parse_feature(feature)
        parsed_action = _parse_action_type(action_type)
        units = usage or UsageUnits()
        now_utc = _normalize_utc(now)

        resolved_period_key = period_key
        if resolved_period_key is None:
            sub = session.execute(
                select(AccountSubscription).where(AccountSubscription.id == account_subscription_id)
            ).scalar_one_or_none()
            resolved_period_key = compute_period_key(sub, now=now_utc)

        credits_charged, charge_reason, config_version = calculate_ledger_charge(
            feature=parsed_feature,
            action_type=parsed_action,
            usage=units,
            config=config,
        )

        entry = AiUsageLedger(
            id=uuid.uuid4(),
            account_subscription_id=account_subscription_id,
            restaurant_id=restaurant_id,
            feature=parsed_feature.value,
            action_type=parsed_action.value if parsed_action is not None else None,
            input_tokens=units.input_tokens,
            output_tokens=units.output_tokens,
            embedding_items=units.embedding_items,
            stt_seconds=Decimal(str(units.stt_seconds)),
            extraction_pages=units.extraction_pages,
            credits_charged=credits_charged,
            config_version=config_version,
            charge_reason=charge_reason.value,
            idempotency_key=clean_key,
            provider=provider,
            model=model,
            latency_ms=latency_ms,
            attempts=attempts,
            period_key=resolved_period_key,
            created_at=now_utc,
        )

        try:
            with session.begin_nested():
                session.add(entry)
                session.flush()
        except IntegrityError:
            replayed_entry = session.execute(
                select(AiUsageLedger).where(AiUsageLedger.idempotency_key == clean_key)
            ).scalar_one()
            return UsageRecordResult(
                entry=replayed_entry,
                replayed=True,
                credits_charged=Decimal("0"),
                charge_reason=ChargeReason.ZERO_IDEMPOTENT_REPLAY,
            )

        return UsageRecordResult(
            entry=entry,
            replayed=False,
            credits_charged=credits_charged,
            charge_reason=charge_reason,
        )

    @staticmethod
    def sum_period_credits(
        session: "Session",
        *,
        account_subscription_id: uuid.UUID,
        period_key: str,
        feature: LedgerFeature | str | None = None,
    ) -> Decimal:
        """Sum account-pooled ``credits_charged`` for a subscription and period."""
        from sqlalchemy import func, select

        from backend.app.db.models import AiUsageLedger

        stmt = select(func.coalesce(func.sum(AiUsageLedger.credits_charged), 0)).where(
            AiUsageLedger.account_subscription_id == account_subscription_id,
            AiUsageLedger.period_key == period_key,
        )
        if feature is not None:
            parsed_feature = _parse_feature(feature)
            stmt = stmt.where(AiUsageLedger.feature == parsed_feature.value)

        total = session.execute(stmt).scalar_one()
        return Decimal(str(total or 0))

    @classmethod
    def get_account_credit_balance(
        cls,
        session: "Session",
        *,
        subscription: SubscriptionCycleLike,
        config: EntitlementConfig | None = None,
        overrides: Sequence[Any] = (),
        period_key: str | None = None,
        now: datetime | None = None,
    ) -> AccountCreditBalance:
        """Return account-pooled credit usage and TBD-safe remaining balance."""
        now_utc = _normalize_utc(now)
        resolved_period = period_key or compute_period_key(subscription, now=now_utc)
        total_used = cls.sum_period_credits(
            session,
            account_subscription_id=subscription.id,
            period_key=resolved_period,
        )
        agent_used = cls.sum_period_credits(
            session,
            account_subscription_id=subscription.id,
            period_key=resolved_period,
            feature=LedgerFeature.PALATE_AGENT,
        )
        return compute_remaining_credits(
            subscription=subscription,
            credits_used=total_used,
            agent_credits_used=agent_used,
            period_key=resolved_period,
            config=config,
            overrides=overrides,
            now=now_utc,
        )

    @staticmethod
    def list_events_for_owner(
        session: "Session",
        *,
        account_subscription_id: uuid.UUID,
        period_key: str | None = None,
        restaurant_id: uuid.UUID | None = None,
        limit: int = 100,
    ) -> list[Any]:
        """Owner read-own ledger query scoped to ``account_subscription_id``."""
        from sqlalchemy import select

        from backend.app.db.models import AiUsageLedger

        stmt = (
            select(AiUsageLedger)
            .where(AiUsageLedger.account_subscription_id == account_subscription_id)
            .order_by(AiUsageLedger.created_at.desc())
            .limit(max(1, min(limit, 500)))
        )
        if period_key is not None:
            stmt = stmt.where(AiUsageLedger.period_key == period_key)
        if restaurant_id is not None:
            stmt = stmt.where(AiUsageLedger.restaurant_id == restaurant_id)
        return list(session.execute(stmt).scalars().all())
