"""Add account subscriptions, entitlement overrides, events ledger, and restaurants link with deny-all RLS."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0013_subscriptions_entitlements"
down_revision = "0012_analytics_ai_bi"
branch_labels = None
depends_on = None

_DEFAULT_BACKFILL_PLAN = "starter"
_DEFAULT_BACKFILL_TRIAL_DAYS = 14
_DEFAULT_STARTER_MAX_RESTAURANTS = 1


def _backfill_existing_restaurants(bind: sa.engine.Connection) -> None:
    """Idempotently link existing restaurants to owner subscriptions with grandfathering."""
    rows = bind.execute(
        sa.text(
            """
            SELECT r.id AS restaurant_id,
                   owner_pick.owner_user_id AS owner_user_id
            FROM restaurants r
            JOIN LATERAL (
                SELECT rm.user_id AS owner_user_id
                FROM restaurant_memberships rm
                JOIN user_profiles up ON up.id = rm.user_id
                WHERE rm.restaurant_id = r.id
                  AND rm.role = 'owner'
                  AND up.account_role != 'chef'
                ORDER BY rm.created_at ASC, rm.id ASC
                LIMIT 1
            ) owner_pick ON true
            WHERE r.account_subscription_id IS NULL
            ORDER BY owner_pick.owner_user_id ASC, r.id ASC
            """
        )
    ).mappings().all()

    if not rows:
        return

    owner_restaurants: dict[uuid.UUID, list[uuid.UUID]] = {}
    for row in rows:
        owner_restaurants.setdefault(row["owner_user_id"], []).append(row["restaurant_id"])

    now_utc = datetime.now(timezone.utc)
    trial_ends_at = now_utc + timedelta(days=_DEFAULT_BACKFILL_TRIAL_DAYS)

    for owner_user_id, restaurant_ids in owner_restaurants.items():
        candidate_sub_id = uuid.uuid4()
        bind.execute(
            sa.text(
                """
                INSERT INTO account_subscriptions (
                    id, owner_user_id, plan_code, status,
                    trial_started_at, trial_ends_at, pricing_status, version,
                    created_at, updated_at
                )
                VALUES (
                    :id, :owner_user_id, :plan_code, 'trialing',
                    :trial_started_at, :trial_ends_at, 'tbd', 1,
                    :now_utc, :now_utc
                )
                ON CONFLICT (owner_user_id) DO NOTHING
                """
            ),
            {
                "id": candidate_sub_id,
                "owner_user_id": owner_user_id,
                "plan_code": _DEFAULT_BACKFILL_PLAN,
                "trial_started_at": now_utc,
                "trial_ends_at": trial_ends_at,
                "now_utc": now_utc,
            },
        )
        sub_id = bind.execute(
            sa.text("SELECT id FROM account_subscriptions WHERE owner_user_id = :owner_user_id"),
            {"owner_user_id": owner_user_id},
        ).scalar_one()

        for rest_id in restaurant_ids:
            bind.execute(
                sa.text(
                    """
                    UPDATE restaurants
                    SET account_subscription_id = :sub_id
                    WHERE id = :rest_id AND account_subscription_id IS NULL
                    """
                ),
                {"sub_id": sub_id, "rest_id": rest_id},
            )

        active_count = int(
            bind.execute(
                sa.text(
                    """
                    SELECT COUNT(*)
                    FROM restaurants
                    WHERE account_subscription_id = :sub_id AND status != 'archived'
                    """
                ),
                {"sub_id": sub_id},
            ).scalar_one()
        )

        if active_count > _DEFAULT_STARTER_MAX_RESTAURANTS:
            bind.execute(
                sa.text(
                    """
                    INSERT INTO subscription_entitlement_overrides (
                        id, subscription_id, feature_key, value_json, reason,
                        expires_at, created_by_user_id, created_by_email,
                        created_at, updated_at
                    )
                    VALUES (
                        :id, :sub_id, 'max_restaurants', CAST(:value_json AS jsonb),
                        'grandfather_pre_slice_a_restaurants', NULL, NULL, 'system',
                        :now_utc, :now_utc
                    )
                    ON CONFLICT (subscription_id, feature_key) DO NOTHING
                    """
                ),
                {
                    "id": uuid.uuid4(),
                    "sub_id": sub_id,
                    "value_json": json.dumps(active_count),
                    "now_utc": now_utc,
                },
            )
            bind.execute(
                sa.text(
                    """
                    INSERT INTO subscription_events (
                        id, subscription_id, event_type, actor_user_id, actor_email,
                        idempotency_key, previous_state, new_state, reason, created_at
                    )
                    VALUES (
                        :id, :sub_id, 'grandfathered', NULL, 'system',
                        :idem_key, '{}'::jsonb, CAST(:new_state AS jsonb),
                        'grandfather_pre_slice_a_restaurants', :now_utc
                    )
                    ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "id": uuid.uuid4(),
                    "sub_id": sub_id,
                    "idem_key": f"backfill_grandfather_{sub_id}",
                    "new_state": json.dumps(
                        {
                            "plan_code": _DEFAULT_BACKFILL_PLAN,
                            "status": "trialing",
                            "pricing_status": "tbd",
                            "grandfathered_max_restaurants": active_count,
                        }
                    ),
                    "now_utc": now_utc,
                },
            )
        else:
            bind.execute(
                sa.text(
                    """
                    INSERT INTO subscription_events (
                        id, subscription_id, event_type, actor_user_id, actor_email,
                        idempotency_key, previous_state, new_state, reason, created_at
                    )
                    VALUES (
                        :id, :sub_id, 'trial_started', NULL, 'system',
                        :idem_key, '{}'::jsonb, CAST(:new_state AS jsonb),
                        'slice_a1_backfill_init', :now_utc
                    )
                    ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "id": uuid.uuid4(),
                    "sub_id": sub_id,
                    "idem_key": f"backfill_init_{sub_id}",
                    "new_state": json.dumps(
                        {
                            "plan_code": _DEFAULT_BACKFILL_PLAN,
                            "status": "trialing",
                            "pricing_status": "tbd",
                            "linked_restaurants": active_count,
                        }
                    ),
                    "now_utc": now_utc,
                },
            )


def upgrade() -> None:
    op.create_table(
        "account_subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_profiles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("plan_code", sa.String(length=32), nullable=False, server_default="starter"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="trialing"),
        sa.Column("trial_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("grace_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("canceled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pricing_status", sa.String(length=32), nullable=False, server_default="tbd"),
        sa.Column("billing_reference", sa.String(length=255), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("owner_user_id", name="uq_account_subs_owner_user"),
        sa.CheckConstraint(
            "plan_code IN ('starter', 'professional', 'enterprise')",
            name="ck_account_subs_plan_code",
        ),
        sa.CheckConstraint(
            "status IN ('trialing', 'active', 'past_due', 'trial_expired', 'canceled', 'suspended')",
            name="ck_account_subs_status",
        ),
        sa.CheckConstraint(
            "trial_ends_at IS NULL OR trial_started_at IS NULL OR trial_ends_at > trial_started_at",
            name="ck_account_subs_trial_window",
        ),
        sa.CheckConstraint(
            "current_period_ends_at IS NULL OR current_period_starts_at IS NULL "
            "OR current_period_ends_at > current_period_starts_at",
            name="ck_account_subs_period_window",
        ),
        sa.CheckConstraint(
            "pricing_status IN ('tbd', 'custom_quote', 'active_rate_card')",
            name="ck_account_subs_pricing_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_account_subs_version_pos"),
    )
    op.create_index(
        "ix_account_subs_status_trial_ends",
        "account_subscriptions",
        ["status", "trial_ends_at"],
    )

    op.create_table(
        "subscription_entitlement_overrides",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "subscription_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("account_subscriptions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("feature_key", sa.String(length=64), nullable=False),
        sa.Column("value_json", postgresql.JSONB(none_as_null=False), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_by_email", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("subscription_id", "feature_key", name="uq_sub_override_sub_feature"),
        sa.CheckConstraint("length(trim(reason)) > 0", name="ck_sub_override_reason_nonempty"),
    )
    op.create_index(
        "ix_sub_override_sub_expires",
        "subscription_entitlement_overrides",
        ["subscription_id", "expires_at"],
    )

    op.create_table(
        "subscription_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "subscription_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("account_subscriptions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("actor_email", sa.String(length=255), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column(
            "previous_state",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "new_state",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "event_type IN ('trial_started', 'trial_extended', 'trial_expired', 'plan_changed', "
            "'status_changed', 'override_set', 'override_removed', 'grandfathered', 'limit_denied')",
            name="ck_sub_events_type",
        ),
    )
    op.create_index(
        "uq_sub_events_sub_idem",
        "subscription_events",
        ["subscription_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "ix_sub_events_sub_created",
        "subscription_events",
        ["subscription_id", sa.text("created_at DESC")],
    )

    op.add_column(
        "restaurants",
        sa.Column("account_subscription_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_restaurants_account_subscription",
        "restaurants",
        "account_subscriptions",
        ["account_subscription_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_restaurants_subscription_status",
        "restaurants",
        ["account_subscription_id", "status"],
    )

    # Deny-all PostgREST RLS (zero permissive CREATE POLICY statements).
    op.execute("ALTER TABLE account_subscriptions ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE subscription_entitlement_overrides ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE subscription_events ENABLE ROW LEVEL SECURITY;")

    _backfill_existing_restaurants(op.get_bind())


def downgrade() -> None:
    op.drop_index("ix_restaurants_subscription_status", table_name="restaurants")
    op.drop_constraint("fk_restaurants_account_subscription", "restaurants", type_="foreignkey")
    op.drop_column("restaurants", "account_subscription_id")

    op.drop_index("ix_sub_events_sub_created", table_name="subscription_events")
    op.drop_index("uq_sub_events_sub_idem", table_name="subscription_events")
    op.drop_table("subscription_events")

    op.drop_index("ix_sub_override_sub_expires", table_name="subscription_entitlement_overrides")
    op.drop_table("subscription_entitlement_overrides")

    op.drop_index("ix_account_subs_status_trial_ends", table_name="account_subscriptions")
    op.drop_table("account_subscriptions")
