'use client';

import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ArrowRight, Crown, Lock } from 'lucide-react';
import { BoundaryLink as Link } from '@/components/BoundaryLink';
import { useAuth } from '@/context/AuthContext';
import {
  allowanceLabel,
  fetchSubscriptionOverview,
  formatDate,
  moneyLabel,
  planLabel,
  stateLabel,
} from '@/lib/subscription-client';

export const subscriptionQueryKey = (restId: string | undefined) =>
  ['subscription-overview', restId] as const;

export function useSubscriptionOverview(enabled = true) {
  const { activeRestaurant } = useAuth();
  const restId = activeRestaurant?.id;
  const isOwner = activeRestaurant?.role === 'owner';
  return useQuery({
    queryKey: subscriptionQueryKey(restId),
    enabled: Boolean(restId && isOwner && enabled),
    retry: false,
    queryFn: ({ signal }) => fetchSubscriptionOverview(restId as string, signal),
  });
}

export function UsageMeter({
  label,
  used,
  allowance,
  excess,
}: {
  label: string;
  used: number;
  allowance: number | null;
  excess: number;
}) {
  const pct =
    allowance === null || allowance === 0
      ? null
      : Math.min(100, Math.round((used / allowance) * 100));
  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-xs font-semibold text-text-muted">{label}</p>
        <p className="text-sm font-bold text-espresso tabular-nums">
          {used} <span className="font-medium text-text-muted">/ {allowanceLabel(allowance)}</span>
          {excess > 0 && <span className="ml-2 text-paprika">{excess} over</span>}
        </p>
      </div>
      <div
        role="progressbar"
        aria-label={`${label}: ${used} used of ${allowanceLabel(allowance)}`}
        aria-valuenow={pct ?? undefined}
        aria-valuemin={0}
        aria-valuemax={100}
        className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-oat"
      >
        <div
          className={`h-full rounded-full ${excess > 0 ? 'bg-paprika' : 'bg-herb'}`}
          style={{ width: pct === null ? '100%' : `${pct}%`, opacity: pct === null ? 0.35 : 1 }}
        />
      </div>
      {allowance === null && (
        <p className="mt-1 text-[11px] text-text-muted">Custom allowance — no configured cap.</p>
      )}
    </div>
  );
}

export function OwnerRequiredNote({ action = 'view subscription details' }: { action?: string }) {
  return (
    <section
      role="note"
      data-testid="subscription-owner-required"
      className="rounded-3xl border border-border bg-oat/40 p-6 sm:p-8"
    >
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-surface text-paprika">
          <Lock className="h-5 w-5" aria-hidden />
        </span>
        <div>
          <h2 className="font-display text-xl font-medium text-espresso">Owner access required</h2>
          <p className="mt-1 max-w-xl text-sm text-text-muted">
            Only the restaurant owner can {action}. Ask the owner to open Subscription from their
            account. Managers, staff and Kitchen Managers do not have access to plan, add-on or
            subscription invoice actions.
          </p>
        </div>
      </div>
    </section>
  );
}

/** Compact reflection card for dashboard overview + settings. Owner-only fetch. */
export function SubscriptionSummaryCard({ variant = 'dashboard' }: { variant?: 'dashboard' | 'settings' }) {
  const { activeRestaurant } = useAuth();
  const isOwner = activeRestaurant?.role === 'owner';
  const query = useSubscriptionOverview();
  if (!isOwner) return null;
  const data = query.data;
  const sub = data?.subscription;
  const urgent =
    sub?.state === 'past_due' ||
    (data?.usage.tables_excess ?? 0) > 0 ||
    (data?.usage.outlets_excess ?? 0) > 0 ||
    (data?.invoices_summary.overdue_count ?? 0) > 0;

  return (
    <section
      aria-labelledby={`subscription-summary-${variant}`}
      data-testid="subscription-summary-card"
      className={`rounded-3xl border p-5 sm:p-6 ${urgent ? 'border-paprika/40 bg-paprika/5' : 'border-border bg-surface'}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-oat text-paprika">
            {urgent ? <AlertTriangle className="h-5 w-5" aria-hidden /> : <Crown className="h-5 w-5" aria-hidden />}
          </span>
          <div>
            <h2 id={`subscription-summary-${variant}`} className="font-display text-xl font-medium text-espresso">
              Subscription
            </h2>
            {query.isLoading ? (
              <p role="status" className="mt-1 text-sm text-text-muted">Loading plan…</p>
            ) : query.isError || !data ? (
              <p className="mt-1 text-sm text-text-muted">
                Plan details could not be loaded here. Open Subscription to try again.
              </p>
            ) : !sub ? (
              <p className="mt-1 text-sm text-text-muted">
                No subscription yet. Start the {data.trial_duration_days}-day Starter trial when you are ready.
              </p>
            ) : (
              <p className="mt-1 text-sm text-text-muted">
                <span className="font-semibold text-espresso">{planLabel(sub.plan_code)}</span>
                {' · '}{stateLabel(sub.state)}
                {sub.state === 'trial' && sub.trial_ends_at
                  ? ` · trial ends ${formatDate(sub.trial_ends_at)}`
                  : sub.current_period_ends_at
                    ? ` · period ends ${formatDate(sub.current_period_ends_at)}`
                    : ''}
                {' · '}
                <span className="tabular-nums">
                  {data.usage.tables_used}/{allowanceLabel(data.usage.tables_allowance)} tables
                </span>
                {data.invoices_summary.outstanding_minor > 0 && (
                  <>
                    {' · '}
                    <span className="tabular-nums">
                      {moneyLabel(data.invoices_summary.outstanding_minor, data.invoices_summary.currency)} outstanding
                    </span>
                  </>
                )}
              </p>
            )}
            {data && (data.usage.tables_excess > 0 || data.usage.outlets_excess > 0) && (
              <p role="alert" className="mt-1 text-xs font-semibold text-paprika">
                Usage is over the configured allowance. Review excess — nothing is deleted automatically.
              </p>
            )}
            {sub?.state === 'past_due' && (
              <p role="alert" className="mt-1 text-xs font-semibold text-paprika">
                This subscription is past due. Check subscription invoices.
              </p>
            )}
          </div>
        </div>
        <Link
          href="/dashboard/subscription"
          className="inline-flex min-h-10 shrink-0 items-center gap-1.5 rounded-full border border-border bg-porcelain px-4 text-xs font-semibold text-espresso transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
        >
          Manage subscription <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
      </div>
    </section>
  );
}

/** Tables & QR reflection: usage / excess banner linking to subscription. */
export function TablesSubscriptionBanner() {
  const { activeRestaurant } = useAuth();
  const isOwner = activeRestaurant?.role === 'owner';
  const query = useSubscriptionOverview();
  if (!isOwner || query.isLoading || query.isError || !query.data) return null;
  const { usage, subscription } = query.data;
  const excess = usage.tables_excess;
  return (
    <section
      aria-label="Table plan usage"
      data-testid="tables-subscription-banner"
      className={`rounded-2xl border px-4 py-3.5 ${excess > 0 ? 'border-paprika/40 bg-paprika/5' : 'border-border bg-surface'}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-espresso">
            Table usage{' '}
            <span className="tabular-nums">
              {usage.tables_used} / {allowanceLabel(usage.tables_allowance)}
            </span>
            {subscription ? ` · ${planLabel(subscription.plan_code)} (${stateLabel(subscription.state)})` : ' · No subscription yet'}
          </p>
          <p className="mt-0.5 text-xs text-text-muted">
            {excess > 0
              ? `${excess} table${excess === 1 ? '' : 's'} over the configured allowance. Excess tables are never deleted automatically — choose which to keep or plan-hold in Subscription.`
              : usage.plan_held_table_ids.length > 0
                ? `${usage.plan_held_table_ids.length} table(s) are on plan-hold (reversible).`
                : 'Included tables plus any active add-ons count toward this allowance.'}
          </p>
        </div>
        <Link
          href="/dashboard/subscription?tab=usage"
          className="inline-flex min-h-10 shrink-0 items-center gap-1.5 rounded-full border border-border bg-porcelain px-4 text-xs font-semibold text-espresso transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
        >
          {excess > 0 ? 'Resolve excess' : 'View usage'} <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
      </div>
    </section>
  );
}
