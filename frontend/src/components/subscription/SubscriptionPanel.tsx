'use client';

/**
 * Slice B — subscription frontend on its own /dashboard/subscription
 * route (separate from guest Billing, per Suraj's split):
 *   R154 usage dashboard · R143 plan comparison · R147 upgrade/downgrade
 *   · trial/expiry banners (30-day Starter-level trial, a state not a plan)
 *
 * Fixture data only until Slice A's entitlement contract freezes; pricing
 * is TBD and no prices are invented. Modern Gastronomy, zero Carbon;
 * marigold is reserved for Ask Palate/AI/voice, so the trial banner uses
 * oat/paprika.
 */

import React, { useState } from 'react';
import { Check, Sparkles } from 'lucide-react';
import {
  FIXTURE_SUBSCRIPTION,
  INCLUDED_EVERYWHERE,
  SUBSCRIPTION_PLANS,
  TRIAL_DAYS,
  planById,
  planRank,
  type PlanId,
  type TrialState,
} from '@/lib/subscription/config';

const btnPrimary =
  'inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-paprika px-5 text-sm font-bold text-white transition hover:bg-paprika-dark sm:w-auto';
const btnGhost =
  'inline-flex min-h-11 w-full items-center justify-center rounded-xl border-[1.5px] border-paprika px-5 text-sm font-bold text-paprika transition hover:bg-oat sm:w-auto';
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
          {used}
          {cap !== null ? <span className="text-text-muted"> / {cap}</span> : null}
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

export function TrialBanner({
  state,
  daysLeft,
  onChoosePlan,
}: {
  state: TrialState;
  daysLeft: number;
  onChoosePlan: () => void;
}) {
  if (state === 'none') return null;
  if (state === 'expired') {
    return (
      <div
        role="alert"
        className="flex flex-col gap-3 rounded-2xl bg-espresso p-4 text-porcelain sm:flex-row sm:items-center sm:justify-between sm:p-5"
      >
        <div>
          <p className="font-display text-lg font-medium">Your trial has ended</p>
          <p className="mt-1 text-sm text-porcelain/80">
            Choose a plan to keep ordering live. Your guest menu stays visible in the meantime.
          </p>
        </div>
        <button type="button" onClick={onChoosePlan} className={btnPrimary}>
          Choose a plan
        </button>
      </div>
    );
  }
  const ending = state === 'ending';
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
          {daysLeft} of {TRIAL_DAYS} days left · no card is charged automatically
        </p>
      </div>
      <button type="button" onClick={onChoosePlan} className={ending ? btnPrimary : btnGhost}>
        Choose a plan
      </button>
    </div>
  );
}

const ENTITLEMENT_ROWS: Array<[string, (p: (typeof SUBSCRIPTION_PLANS)[number]) => string]> = [
  ['Outlets', (p) => p.entitlements.outlets],
  ['Tables & QR', (p) => p.entitlements.tablesQr],
  ['Analytics', (p) => p.entitlements.analytics],
  ['CRM', (p) => p.entitlements.crm],
  ['Kitchen', (p) => p.entitlements.kitchen],
  ['AI agent', (p) => p.entitlements.aiAgent],
  ['Support', (p) => p.entitlements.support],
  ['Commission', (p) => `${p.commissionPercent}%`],
];

export function SubscriptionPanel() {
  const usage = FIXTURE_SUBSCRIPTION;
  const [currentPlanId, setCurrentPlanId] = useState<PlanId>(usage.planId);
  const [pendingPlanId, setPendingPlanId] = useState<PlanId | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [bannerPreview, setBannerPreview] = useState<TrialState>(usage.trialState);

  const currentPlan = planById(currentPlanId);
  const pendingPlan = pendingPlanId ? planById(pendingPlanId) : null;
  const isDowngrade =
    pendingPlan !== null && planRank(pendingPlan.id) < planRank(currentPlanId);

  function confirmChange() {
    if (!pendingPlan) return;
    setCurrentPlanId(pendingPlan.id);
    setNotice(
      `Fixture only: plan would change to ${pendingPlan.name}. No charge was made and no backend call happened — pricing and proration are still TBD.`
    );
    setPendingPlanId(null);
  }

  return (
    <div className="space-y-6" data-testid="subscription-panel">
      <div
        role="note"
        className="rounded-2xl border border-border bg-oat/60 px-4 py-3 text-xs leading-5 text-espresso"
      >
        <strong>Preview with sample data.</strong> Numbers below are fixtures until the
        subscription backend contract is finalised. Pricing is TBD; there is no free plan —
        Starter, Professional and Enterprise only.
      </div>

      <TrialBanner
        state={bannerPreview}
        daysLeft={bannerPreview === 'ending' ? 3 : usage.trialDaysLeft}
        onChoosePlan={() =>
          document.getElementById('subscription-plans')?.scrollIntoView({ behavior: 'smooth' })
        }
      />
      {/* Dev-only: NODE_ENV check is compile-time in Next.js, so this toggle is stripped from production builds and never reaches users. */}
      {process.env.NODE_ENV !== 'production' && (
        <div className="flex flex-wrap items-center gap-2 text-xs text-text-muted">
        <span className="font-semibold">Preview banner:</span>
        {(['active', 'ending', 'expired'] as TrialState[]).map((s) => (
          <button
            key={s}
            type="button"
            aria-pressed={bannerPreview === s}
            onClick={() => setBannerPreview(s)}
            className={`min-h-8 rounded-full px-3 font-semibold capitalize transition ${
              bannerPreview === s
                ? 'bg-espresso text-porcelain'
                : 'border border-border bg-surface text-espresso hover:bg-oat'
            }`}
          >
            {s}
          </button>
        ))}
        </div>
      )}

      {notice && (
        <div role="status" className="rounded-2xl border border-herb/30 bg-herb/10 px-4 py-3 text-sm text-espresso">
          {notice}
        </div>
      )}

      {/* R154 — usage dashboard */}
      <section aria-label="Subscription usage" className="rounded-3xl border border-border bg-surface p-5">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">Usage</p>
        <div className="mt-2 flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-display text-2xl font-medium text-espresso">
            {currentPlan.name} plan
          </h2>
          <p className="text-sm text-text-muted">{usage.renewalLabel}</p>
        </div>
        <div className="mt-5 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
          <UsageBar label="Outlets" used={usage.outletsUsed} cap={usage.outletsCap} />
          <UsageBar label="Tables / QR" used={usage.tablesUsed} cap={usage.tablesCap} />
          <div>
            <p className="flex items-center gap-1.5 text-xs font-semibold text-text-muted">
              <Sparkles className="h-3.5 w-3.5 text-marigold" aria-hidden />
              Ask Palate searches
            </p>
            <p className="mt-1 text-sm font-bold text-espresso tabular-nums">
              {usage.askPalateSearchesThisMonth.toLocaleString('en-IN')}
              <span className="ml-2 font-semibold text-herb">Unlimited</span>
            </p>
            <p className="mt-1 text-xs text-text-muted">Shown for insight only — never capped.</p>
          </div>
          <div>
            <p className="text-xs font-semibold text-text-muted">Commission</p>
            <p className="mt-1 text-sm font-bold text-espresso tabular-nums">
              {currentPlan.commissionPercent}%
            </p>
            <p className="mt-1 text-xs text-text-muted">Gateway fees are separate.</p>
          </div>
        </div>
      </section>

      {/* R143 — plan comparison */}
      <section id="subscription-plans" aria-label="Plan comparison" className="scroll-mt-6">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">Plans</p>
        <h2 className="mt-1 font-display text-2xl font-medium text-espresso">Compare plans</h2>
        <p className="mt-2 text-sm text-text-muted">
          Every plan starts with a {TRIAL_DAYS}-day Starter-level trial. Included everywhere:{' '}
          {INCLUDED_EVERYWHERE.join(' · ')}.
        </p>

        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
          {SUBSCRIPTION_PLANS.map((plan) => {
            const isCurrent = plan.id === currentPlanId;
            return (
              <article
                key={plan.id}
                className={`rounded-3xl border bg-surface p-5 ${
                  plan.recommended ? 'border-2 border-paprika' : 'border-border'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <h3 className="font-display text-xl font-medium text-espresso">{plan.name}</h3>
                  {plan.recommended && (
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
                  {plan.priceLabel}
                </p>
                <ul className="mt-4 space-y-2 text-sm text-espresso">
                  {ENTITLEMENT_ROWS.map(([label, get]) => (
                    <li key={label} className="flex gap-2">
                      <Check className="mt-0.5 h-4 w-4 shrink-0 text-herb" aria-hidden />
                      <span>
                        <span className="text-text-muted">{label}: </span>
                        {get(plan)}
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
                      onClick={() => {
                        setPendingPlanId(plan.id);
                        setNotice(null);
                      }}
                      className={plan.recommended ? btnPrimary : btnGhost}
                    >
                      {planRank(plan.id) > planRank(currentPlanId)
                        ? `Upgrade to ${plan.name}`
                        : `Downgrade to ${plan.name}`}
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      </section>

      {/* R147 — upgrade / downgrade confirmation */}
      {pendingPlan && (
        <section
          aria-label="Confirm plan change"
          className="rounded-3xl border border-paprika/40 bg-surface p-5"
          data-testid="plan-change-confirm"
        >
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">
            {isDowngrade ? 'Downgrade' : 'Upgrade'}
          </p>
          <h2 className="mt-1 font-display text-2xl font-medium text-espresso">
            {currentPlan.name} → {pendingPlan.name}
          </h2>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[520px] border-collapse text-sm">
              <thead>
                <tr className="border-b border-border text-left">
                  <th className="py-2 pr-3 font-semibold text-text-muted" />
                  <th className="py-2 pr-3 font-semibold text-espresso">{currentPlan.name} (current)</th>
                  <th className="py-2 font-semibold text-espresso">{pendingPlan.name}</th>
                </tr>
              </thead>
              <tbody>
                {ENTITLEMENT_ROWS.map(([label, get]) => (
                  <tr key={label} className="border-b border-border/70">
                    <td className="py-2 pr-3 text-text-muted">{label}</td>
                    <td className="py-2 pr-3 text-espresso">{get(currentPlan)}</td>
                    <td className="py-2 font-semibold text-espresso">{get(pendingPlan)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {isDowngrade && (
            <ul className="mt-4 list-disc space-y-1.5 pl-5 text-sm leading-6 text-espresso">
              <li>Features above the {pendingPlan.name} tier turn off at the change date.</li>
              <li>Resolve any over-cap outlets or tables first — nothing is deleted silently.</li>
              <li>Your guest menu stays live throughout.</li>
              <li>No surprise auto-charge; pricing and proration rules are still TBD.</li>
            </ul>
          )}
          {!isDowngrade && (
            <p className="mt-4 text-sm leading-6 text-espresso">
              New entitlements apply once the change is confirmed. Pricing and proration rules
              are still TBD, so no charge is made in this preview.
            </p>
          )}

          <div className="mt-5 flex flex-col gap-3 sm:flex-row">
            <button type="button" onClick={confirmChange} className={btnPrimary}>
              Confirm {isDowngrade ? 'downgrade' : 'upgrade'} (fixture)
            </button>
            <button type="button" onClick={() => setPendingPlanId(null)} className={btnGhost}>
              Keep {currentPlan.name}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}
