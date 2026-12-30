'use client';

/**
 * A3 — Slice B subscription page wired to the real backend:
 *   R154 usage · R143 plan comparison · R147 upgrade/downgrade
 *   · trial/expiry banners (30-day Starter-level trial, a state not a plan)
 * Data: GET /plans, GET /subscription, PATCH /subscription/plan,
 * GET /subscription/events, GET /restaurants/{id}/entitlements,
 * GET /restaurants/{id}/agent/credits. No fixtures, no invented pricing,
 * no free plan. Modern Gastronomy, zero Carbon; marigold only for AI.
 */

import React, { useState } from 'react';
import { Check, Sparkles } from 'lucide-react';
import { ApiError } from '@/lib/api-client';
import {
  ENTITLEMENT_LABELS,
  ENTITLEMENT_ROW_KEYS,
  INCLUDED_EVERYWHERE,
  formatEntitlementValue,
  planRank,
  priceLabel,
} from '@/lib/subscription/config';
import { useRestaurantEntitlements } from '@/lib/subscription/use-entitlements';
import {
  useAgentCredits,
  useChangePlan,
  usePlanCatalog,
  useSubscription,
  useSubscriptionEvents,
  type PlanCatalogEntry,
  type SubscriptionSummary,
} from '@/lib/subscription/use-subscription';
import { ProBadge } from '@/components/subscription/LockedFeature';

const btnPrimary =
  'inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-paprika px-5 text-sm font-bold text-white transition hover:bg-paprika-dark disabled:opacity-60 sm:w-auto';
const btnGhost =
  'inline-flex min-h-11 w-full items-center justify-center rounded-xl border-[1.5px] border-paprika px-5 text-sm font-bold text-paprika transition hover:bg-oat disabled:opacity-60 sm:w-auto';
const btnDisabled =
  'inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-oat px-5 text-sm font-bold text-text-muted sm:w-auto';

function UsageBar({ used, cap, label }: { used: number; cap: number | null; label: string }) {
  const pct = cap ? Math.min(100, Math.round((used / cap) * 100)) : 0;
  const warn = cap !== null && used >= cap;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-xs font-semibold text-text-muted">{label}</p>
        <p className="text-sm font-bold text-espresso tabular-nums">
          {used.toLocaleString('en-IN')}
          {cap !== null ? (
            <span className="text-text-muted"> / {cap.toLocaleString('en-IN')}</span>
          ) : (
            <span className="ml-2 font-semibold text-herb">Unlimited</span>
          )}
        </p>
      </div>
      {cap !== null && (
        <div
          className="mt-2 h-2 overflow-hidden rounded-full bg-oat"
          role="progressbar"
          aria-valuenow={used}
          aria-valuemax={cap}
          aria-label={label}
        >
          <div
            className={`h-full rounded-full ${warn ? 'bg-paprika' : 'bg-herb'}`}
            style={{ width: `${pct}%` }}
          />
        </div>
      )}
    </div>
  );
}

function StatusBanner({
  subscription,
  trialDays,
  onChoosePlan,
}: {
  subscription: SubscriptionSummary;
  trialDays: number;
  onChoosePlan: () => void;
}) {
  const status = subscription.effective_status;
  if (status === 'trialing') {
    const daysLeft = subscription.trial_days_remaining ?? trialDays;
    const ending = daysLeft <= 3;
    return (
      <div
        role="note"
        className={`flex flex-col gap-3 rounded-2xl border p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5 ${
          ending ? 'border-paprika bg-[#f9e8e2]' : 'border-paprika/40 bg-oat'
        }`}
      >
        <div>
          <p className="font-display text-lg font-medium text-espresso">
            {ending ? 'Your trial ends soon' : "You're on a trial"}{' '}
            <span className="ml-1 rounded-full bg-porcelain px-2.5 py-0.5 align-middle text-[11px] font-extrabold text-paprika">
              Starter-level
            </span>
          </p>
          <p className="mt-1 text-sm text-text-muted">
            {daysLeft} of {trialDays} days left · no card is charged automatically
          </p>
        </div>
        <button type="button" onClick={onChoosePlan} className={ending ? btnPrimary : btnGhost}>
          Choose a plan
        </button>
      </div>
    );
  }
  if (status === 'active') return null;
  const copy: Record<string, [string, string]> = {
    trial_expired: [
      'Your trial has ended',
      'Choose a plan to keep ordering live. Your guest menu stays visible in the meantime.',
    ],
    past_due: ['Payment past due', 'Choose a plan or contact us to restore full access.'],
    canceled: ['Subscription canceled', 'Choose a plan to reactivate your Palate subscription.'],
    suspended: ['Subscription suspended', 'Choose a plan or contact us to restore access.'],
  };
  const [title, body] = copy[status] ?? ['Subscription inactive', 'Choose a plan to continue.'];
  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-2xl bg-espresso p-4 text-porcelain sm:flex-row sm:items-center sm:justify-between sm:p-5"
    >
      <div>
        <p className="font-display text-lg font-medium">{title}</p>
        <p className="mt-1 text-sm text-porcelain/80">{body}</p>
      </div>
      <button type="button" onClick={onChoosePlan} className={btnPrimary}>
        Choose a plan
      </button>
    </div>
  );
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.detail as { message?: string } | string | undefined;
    if (typeof detail === 'object' && detail?.message) return detail.message;
    return error.message;
  }
  return 'Something went wrong. Please retry.';
}

export function SubscriptionPanel({
  restaurantId,
  tableCount,
}: {
  restaurantId: string | null;
  tableCount: number | null;
}) {
  const catalog = usePlanCatalog();
  const subscriptionQuery = useSubscription();
  const eventsQuery = useSubscriptionEvents();
  const entitlements = useRestaurantEntitlements(restaurantId);
  const credits = useAgentCredits(restaurantId);
  const changePlan = useChangePlan();
  const [pendingPlan, setPendingPlan] = useState<PlanCatalogEntry | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [changeError, setChangeError] = useState<string | null>(null);

  if (catalog.isLoading || subscriptionQuery.isLoading) {
    return (
      <div data-testid="subscription-panel" className="space-y-6" aria-busy="true">
        <div className="h-28 animate-pulse rounded-3xl bg-oat/70" />
        <div className="h-44 animate-pulse rounded-3xl bg-oat/70" />
        <p className="text-sm text-text-muted">Loading your subscription…</p>
      </div>
    );
  }

  if (catalog.isError || subscriptionQuery.isError || !catalog.data || !subscriptionQuery.data) {
    return (
      <div data-testid="subscription-panel" role="alert" className="rounded-3xl border border-paprika/40 bg-surface p-6">
        <h2 className="font-display text-xl font-medium text-espresso">
          Couldn&apos;t load your subscription
        </h2>
        <p className="mt-1 text-sm text-text-muted">
          {errorMessage(catalog.error ?? subscriptionQuery.error)}
        </p>
        <button
          type="button"
          className={`${btnPrimary} mt-4`}
          onClick={() => {
            void catalog.refetch();
            void subscriptionQuery.refetch();
          }}
        >
          Retry
        </button>
      </div>
    );
  }

  const subscription = subscriptionQuery.data;
  const plans = [...(catalog.data.plans ?? [])].sort((a, b) => planRank(a.plan_code) - planRank(b.plan_code));
  const currentPlan = plans.find((p) => p.plan_code === subscription.plan_code);
  const trialDays = catalog.data.trial_defaults?.duration_days ?? 30;
  const tablesCapRaw = subscription.entitlements?.max_tables_per_restaurant;
  const tablesCap = typeof tablesCapRaw === 'number' ? tablesCapRaw : null;
  const isDowngrade =
    pendingPlan !== null && planRank(pendingPlan.plan_code) < planRank(subscription.plan_code);
  const renewalLabel = subscription.trial_ends_at
    ? `Trial ends ${new Date(subscription.trial_ends_at).toLocaleDateString('en-IN')}`
    : subscription.current_period_ends_at
      ? `Renews ${new Date(subscription.current_period_ends_at).toLocaleDateString('en-IN')}`
      : `Status: ${(subscription.effective_status ?? 'unknown').replaceAll('_', ' ')}`;

  async function confirmChange() {
    if (!pendingPlan) return;
    setChangeError(null);
    try {
      const updated = await changePlan.mutateAsync({
        planCode: pendingPlan.plan_code,
        expectedVersion: subscription.version,
      });
      setNotice(
        `Plan changed to ${pendingPlan.display_name}. Pricing is still TBD, so no charge was made.`
      );
      setPendingPlan(null);
      void updated;
    } catch (error) {
      setChangeError(errorMessage(error));
      // Version conflict etc.: refresh so the next attempt uses fresh state.
      void subscriptionQuery.refetch();
    }
  }

  return (
    <div className="space-y-6" data-testid="subscription-panel">
      <StatusBanner
        subscription={subscription}
        trialDays={trialDays}
        onChoosePlan={() =>
          document.getElementById('subscription-plans')?.scrollIntoView({ behavior: 'smooth' })
        }
      />

      {notice && (
        <div role="status" className="rounded-2xl border border-herb/30 bg-herb/10 px-4 py-3 text-sm text-espresso">
          {notice}
        </div>
      )}

      {/* Usage */}
      <section aria-label="Subscription usage" className="rounded-3xl border border-border bg-surface p-5">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">Usage</p>
        <div className="mt-2 flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-display text-2xl font-medium text-espresso">
            {currentPlan?.display_name ?? subscription.plan_code} plan
          </h2>
          <p className="text-sm text-text-muted">{renewalLabel}</p>
        </div>
        <div className="mt-5 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
          <UsageBar
            label="Outlets"
            used={subscription.usage?.active_restaurants ?? 0}
            cap={subscription.usage?.max_restaurants ?? null}
          />
          {tableCount !== null && (
            <UsageBar label="Tables / QR" used={tableCount} cap={tablesCap} />
          )}
          <div>
            <p className="flex items-center gap-1.5 text-xs font-semibold text-text-muted">
              <Sparkles className="h-3.5 w-3.5 text-marigold" aria-hidden />
              Ask Palate AI search
            </p>
            <p className="mt-1 text-sm font-bold text-espresso">
              {subscription.entitlements?.ask_palate_ai_concierge ? (
                <span className="font-semibold text-herb">Unlimited</span>
              ) : (
                'Not included'
              )}
            </p>
            <p className="mt-1 text-xs text-text-muted">Guest search is never capped.</p>
          </div>
          <div>
            <p className="flex items-center gap-1.5 text-xs font-semibold text-text-muted">
              <Sparkles className="h-3.5 w-3.5 text-marigold" aria-hidden />
              AI agent credits
              {credits.isError && <ProBadge />}
            </p>
            {credits.isLoading ? (
              <p className="mt-1 text-sm text-text-muted">Loading…</p>
            ) : credits.data ? (
              <>
                <div className="mt-1">
                  <UsageBar label="" used={credits.data.used} cap={credits.data.allowance} />
                </div>
                <p className="mt-1 text-xs text-text-muted">
                  {credits.data.remaining !== null
                    ? `${credits.data.remaining.toLocaleString('en-IN')} left this month`
                    : 'Unlimited this month'}
                  {credits.data.exhausted ? ' · exhausted, upgrade for more' : ''}
                </p>
              </>
            ) : (
              <p className="mt-1 text-sm text-text-muted">
                Not available on your current plan. Upgrade to unlock.
              </p>
            )}
          </div>
        </div>
        {entitlements.isError && (
          <p className="mt-4 text-xs text-text-muted">
            Restaurant entitlements couldn&apos;t be refreshed; plan limits above are from your
            account subscription.
          </p>
        )}
      </section>

      {/* Plan comparison */}
      <section id="subscription-plans" aria-label="Plan comparison" className="scroll-mt-6">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">Plans</p>
        <h2 className="mt-1 font-display text-2xl font-medium text-espresso">Compare plans</h2>
        <p className="mt-2 text-sm text-text-muted">
          Every plan starts with a {trialDays}-day Starter-level trial. Pricing is TBD; there is
          no free plan. Included everywhere: {INCLUDED_EVERYWHERE.join(' · ')}.
        </p>

        {plans.length === 0 ? (
          <p className="mt-4 rounded-2xl border border-border bg-oat/50 p-4 text-sm text-espresso">
            No plans are available right now. Please retry later.
          </p>
        ) : (
          <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
            {plans.map((plan) => {
              const isCurrent = plan.plan_code === subscription.plan_code;
              const recommended = plan.plan_code === 'professional';
              return (
                <article
                  key={plan.plan_code}
                  className={`rounded-3xl border bg-surface p-5 ${
                    recommended ? 'border-2 border-paprika' : 'border-border'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="font-display text-xl font-medium text-espresso">
                      {plan.display_name}
                    </h3>
                    {recommended && (
                      <span className="rounded-full bg-[#f7e3dc] px-2.5 py-0.5 text-[11px] font-extrabold text-paprika">
                        Recommended
                      </span>
                    )}
                    {isCurrent && (
                      <span className="rounded-full bg-herb/15 px-2.5 py-0.5 text-[11px] font-extrabold text-herb">
                        Current
                      </span>
                    )}
                  </div>
                  <p className="mt-2 font-display text-3xl font-medium text-espresso">
                    {priceLabel(plan)}
                  </p>
                  <ul className="mt-4 space-y-2 text-sm text-espresso">
                    {ENTITLEMENT_ROW_KEYS.map((key) => (
                      <li key={key} className="flex gap-2">
                        <Check className="mt-0.5 h-4 w-4 shrink-0 text-herb" aria-hidden />
                        <span>
                          <span className="text-text-muted">{ENTITLEMENT_LABELS[key]}: </span>
                          {formatEntitlementValue(plan.entitlements?.[key])}
                        </span>
                      </li>
                    ))}
                  </ul>
                  <div className="mt-5">
                    {isCurrent ? (
                      <button type="button" disabled className={btnDisabled}>
                        Current plan
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={!subscription.plan_selection_allowed}
                        onClick={() => {
                          setPendingPlan(plan);
                          setNotice(null);
                          setChangeError(null);
                        }}
                        className={recommended ? btnPrimary : btnGhost}
                      >
                        {planRank(plan.plan_code) > planRank(subscription.plan_code)
                          ? `Upgrade to ${plan.display_name}`
                          : `Downgrade to ${plan.display_name}`}
                      </button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}
        {!subscription.plan_selection_allowed && (
          <p className="mt-3 text-sm text-text-muted">
            Plan changes are not available for your subscription right now. Please contact us.
          </p>
        )}
      </section>

      {/* Upgrade / downgrade confirmation */}
      {pendingPlan && currentPlan && (
        <section
          aria-label="Confirm plan change"
          className="rounded-3xl border border-paprika/40 bg-surface p-5"
          data-testid="plan-change-confirm"
        >
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">
            {isDowngrade ? 'Downgrade' : 'Upgrade'}
          </p>
          <h2 className="mt-1 font-display text-2xl font-medium text-espresso">
            {currentPlan.display_name} → {pendingPlan.display_name}
          </h2>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[520px] border-collapse text-sm">
              <thead>
                <tr className="border-b border-border text-left">
                  <th className="py-2 pr-3 font-semibold text-text-muted" />
                  <th className="py-2 pr-3 font-semibold text-espresso">
                    {currentPlan.display_name} (current)
                  </th>
                  <th className="py-2 font-semibold text-espresso">{pendingPlan.display_name}</th>
                </tr>
              </thead>
              <tbody>
                {ENTITLEMENT_ROW_KEYS.map((key) => (
                  <tr key={key} className="border-b border-border/70">
                    <td className="py-2 pr-3 text-text-muted">{ENTITLEMENT_LABELS[key]}</td>
                    <td className="py-2 pr-3 text-espresso">
                      {formatEntitlementValue(currentPlan.entitlements?.[key])}
                    </td>
                    <td className="py-2 font-semibold text-espresso">
                      {formatEntitlementValue(pendingPlan.entitlements?.[key])}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {isDowngrade && (
            <ul className="mt-4 list-disc space-y-1.5 pl-5 text-sm leading-6 text-espresso">
              <li>Features above the {pendingPlan.display_name} tier turn off at the change date.</li>
              <li>Resolve any over-cap outlets or tables first — nothing is deleted silently.</li>
              <li>Your guest menu stays live throughout.</li>
              <li>No surprise auto-charge; pricing and proration rules are still TBD.</li>
            </ul>
          )}
          {!isDowngrade && (
            <p className="mt-4 text-sm leading-6 text-espresso">
              New entitlements apply once the change is confirmed. Pricing and proration rules
              are still TBD, so no charge is made.
            </p>
          )}
          {changeError && (
            <p role="alert" className="mt-4 rounded-2xl border border-paprika/40 bg-[#f9e8e2] px-4 py-3 text-sm text-espresso">
              {changeError}
            </p>
          )}

          <div className="mt-5 flex flex-col gap-3 sm:flex-row">
            <button
              type="button"
              onClick={() => void confirmChange()}
              disabled={changePlan.isPending}
              className={btnPrimary}
            >
              {changePlan.isPending
                ? 'Changing plan…'
                : `Confirm ${isDowngrade ? 'downgrade' : 'upgrade'}`}
            </button>
            <button
              type="button"
              onClick={() => setPendingPlan(null)}
              disabled={changePlan.isPending}
              className={btnGhost}
            >
              Keep {currentPlan.display_name}
            </button>
          </div>
        </section>
      )}

      {/* Recent activity */}
      <section aria-label="Subscription activity" className="rounded-3xl border border-border bg-surface p-5">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">Activity</p>
        <h2 className="mt-1 font-display text-2xl font-medium text-espresso">Recent changes</h2>
        {eventsQuery.isLoading ? (
          <p className="mt-3 text-sm text-text-muted">Loading activity…</p>
        ) : eventsQuery.isError ? (
          <p className="mt-3 text-sm text-text-muted">Activity couldn&apos;t be loaded.</p>
        ) : !eventsQuery.data || (eventsQuery.data.items ?? []).length === 0 ? (
          <p className="mt-3 text-sm text-text-muted">No subscription changes yet.</p>
        ) : (
          <ul className="mt-3 space-y-2 text-sm text-espresso">
            {(eventsQuery.data.items ?? []).map((event) => (
              <li key={event.id} className="flex flex-wrap justify-between gap-2 border-b border-border/70 pb-2">
                <span className="capitalize">{event.event_type.replaceAll('_', ' ')}</span>
                <span className="text-text-muted">
                  {new Date(event.created_at).toLocaleString('en-IN')}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
