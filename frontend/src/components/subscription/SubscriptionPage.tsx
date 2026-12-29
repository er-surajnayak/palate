'use client';

import React, { useMemo, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  Check,
  Crown,
  FileText,
  Gauge,
  Layers,
  Plus,
  Receipt,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react';
import { BoundaryLink as Link } from '@/components/BoundaryLink';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { ApiError, type TableResponse, apiFetch } from '@/lib/api-client';
import {
  activateAddOn,
  allowanceLabel,
  applyPlanChange,
  cancelAddOn,
  cancelPlanChange,
  createInvoice,
  createPlanChange,
  featureLabel,
  fetchInvoice,
  fetchInvoices,
  formatDate,
  moneyLabel,
  newClientRequestId,
  planLabel,
  previewPlanChange,
  priceLabel,
  recordInvoicePayment,
  rejectAddOn,
  requestAddOn,
  startSubscriptionTrial,
  stateLabel,
  voidInvoice,
  type InvoicePaymentMethod,
  type PlanCode,
  type PlanPreview,
  type SubscriptionInvoice,
  type SubscriptionOverview,
} from '@/lib/subscription-client';
import {
  OwnerRequiredNote,
  UsageMeter,
  subscriptionQueryKey,
  useSubscriptionOverview,
} from './SubscriptionBits';

type Tab = 'overview' | 'plan' | 'invoices' | 'usage';
const TABS: Array<{ id: Tab; label: string; icon: typeof Crown }> = [
  { id: 'overview', label: 'Overview', icon: Crown },
  { id: 'plan', label: 'Plan & add-ons', icon: Layers },
  { id: 'invoices', label: 'Invoices', icon: Receipt },
  { id: 'usage', label: 'Usage', icon: Gauge },
];

const inputClass =
  'mt-1.5 min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2.5 text-sm text-espresso placeholder:text-text-muted/70 outline-none focus:border-paprika focus:ring-2 focus:ring-paprika/20';
const primaryBtn =
  'inline-flex min-h-11 items-center justify-center gap-2 rounded-full bg-paprika px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-paprika-dark disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso';
const secondaryBtn =
  'inline-flex min-h-11 items-center justify-center gap-2 rounded-full border border-border bg-porcelain px-5 py-2.5 text-sm font-semibold text-espresso transition hover:bg-oat disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso';
const cardClass = 'rounded-3xl border border-border bg-surface p-5 sm:p-6';

function errMsg(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback;
}
function toMinor(major: string): number {
  const n = Number(major);
  return Number.isFinite(n) ? Math.round(n * 100) : NaN;
}
function statusPill(status: string): string {
  if (['active', 'paid', 'applied'].includes(status)) return 'bg-herb/15 text-herb';
  if (['past_due', 'overdue', 'rejected', 'void', 'cancelled'].includes(status))
    return 'bg-paprika/10 text-paprika';
  return 'bg-oat text-espresso';
}
function Pill({ children, status }: { children: React.ReactNode; status: string }) {
  return (
    <span className={`inline-flex shrink-0 rounded-full px-2.5 py-1 text-[11px] font-bold ${statusPill(status)}`}>
      {children}
    </span>
  );
}

export function SubscriptionContent() {
  const { activeRestaurant, user } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const restId = activeRestaurant?.id;
  const role = activeRestaurant?.role;
  const isOwner = role === 'owner';
  const isPlatformAdmin = user?.account_role === 'platform_admin' || user?.account_role === 'admin';

  const searchParams = useSearchParams();
  const initialTab = searchParams.get('tab');
  const [tab, setTab] = useState<Tab>(
    initialTab === 'plan' || initialTab === 'invoices' || initialTab === 'usage'
      ? initialTab
      : 'overview',
  );
  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const overviewQuery = useSubscriptionOverview();
  const data = overviewQuery.data;
  const forbidden =
    overviewQuery.error instanceof ApiError && overviewQuery.error.status === 403;

  const invoicesQuery = useQuery({
    queryKey: ['subscription-invoices', restId],
    enabled: Boolean(restId && isOwner && tab === 'invoices'),
    retry: false,
    queryFn: ({ signal }) => fetchInvoices(restId as string, signal),
  });

  const refreshAll = async () => {
    await queryClient.invalidateQueries({ queryKey: subscriptionQueryKey(restId) });
    await queryClient.invalidateQueries({ queryKey: ['subscription-invoices', restId] });
  };

  const run = async (key: string, fn: () => Promise<void>, success?: string) => {
    setBusy(key);
    setActionError(null);
    try {
      await fn();
      await refreshAll();
      if (success) notify('success', success);
    } catch (err) {
      const msg = errMsg(err, 'Something went wrong. Please try again.');
      setActionError(msg);
      notify('error', msg);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">
          Restaurant workspace
        </p>
        <h1 className="mt-1 font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
          Subscription
        </h1>
        <p className="mt-2 max-w-2xl text-sm text-text-muted">
          Plan, trial, add-ons, usage and subscription invoices for{' '}
          <span className="font-semibold text-espresso">{activeRestaurant?.name ?? 'this restaurant'}</span>.
          Subscription invoices are separate from guest-order bills in Billing. Pricing is shown
          only where configured — otherwise it is to be confirmed.
        </p>
      </header>

      {!isOwner || forbidden ? (
        <OwnerRequiredNote />
      ) : overviewQuery.isLoading ? (
        <p role="status" className={`${cardClass} text-sm text-text-muted`}>
          Loading subscription…
        </p>
      ) : overviewQuery.isError || !data ? (
        <div role="alert" className="rounded-3xl border border-paprika/40 bg-paprika/5 p-6">
          <p className="text-sm font-semibold text-espresso">Subscription could not be loaded.</p>
          <p className="mt-1 text-sm text-text-muted">
            {errMsg(overviewQuery.error, 'Check your connection and try again.')}
          </p>
          <button type="button" className={`${secondaryBtn} mt-4`} onClick={() => void overviewQuery.refetch()}>
            <RefreshCw className="h-4 w-4" aria-hidden /> Retry
          </button>
        </div>
      ) : (
        <>
          <div
            role="tablist"
            aria-label="Subscription sections"
            className="flex max-w-full gap-1 overflow-x-auto rounded-full border border-border bg-surface p-1"
          >
            {TABS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={tab === id}
                onClick={() => setTab(id)}
                className={`inline-flex min-h-10 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-4 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso ${
                  tab === id ? 'bg-paprika text-white' : 'text-espresso hover:bg-oat'
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden /> {label}
              </button>
            ))}
          </div>

          {actionError && (
            <div role="alert" className="rounded-2xl border border-paprika/40 bg-paprika/5 px-4 py-3 text-sm text-paprika">
              {actionError}
            </div>
          )}

          {tab === 'overview' && (
            <OverviewTab data={data} busy={busy} run={run} restId={restId as string} goTab={setTab} />
          )}
          {tab === 'plan' && (
            <PlanTab
              data={data}
              busy={busy}
              run={run}
              restId={restId as string}
              isPlatformAdmin={isPlatformAdmin}
            />
          )}
          {tab === 'invoices' && (
            <InvoicesTab
              restId={restId as string}
              currency={activeRestaurant?.currency || 'INR'}
              invoices={invoicesQuery.data?.invoices ?? []}
              loading={invoicesQuery.isLoading}
              error={invoicesQuery.isError ? errMsg(invoicesQuery.error, 'Invoices could not be loaded.') : null}
              busy={busy}
              run={run}
              refreshAll={refreshAll}
            />
          )}
          {tab === 'usage' && <UsageTab data={data} goTab={setTab} />}
        </>
      )}
    </div>
  );
}

type RunFn = (key: string, fn: () => Promise<void>, success?: string) => Promise<void>;

function PendingPlanChangeCard({
  data,
  busy,
  run,
  restId,
}: {
  data: SubscriptionOverview;
  busy: string | null;
  run: RunFn;
  restId: string;
}) {
  const pending = data.pending_plan_change;
  if (!pending) return null;
  return (
    <section aria-labelledby="pending-plan-heading" className="rounded-3xl border border-paprika/30 bg-oat/40 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="pending-plan-heading" className="flex items-center gap-2 font-display text-xl font-medium text-espresso">
            <CalendarClock className="h-5 w-5 text-paprika" aria-hidden /> Pending plan change
          </h2>
          <p className="mt-1 text-sm text-text-muted">
            {planLabel(pending.from_plan)} →{' '}
            <span className="font-semibold text-espresso">{planLabel(pending.to_plan)}</span>
            {' · '}{stateLabel(pending.status)}
            {pending.effective_at ? ` · effective ${formatDate(pending.effective_at)}` : ' · effective when applied'}
          </p>
          <p className="mt-1 text-xs text-text-muted">
            Excess tables chosen for plan-hold stay reversible — they are not deleted.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy !== null}
            className={primaryBtn}
            onClick={() =>
              void run('apply-plan', async () => { await applyPlanChange(restId, pending.id); }, 'Plan change applied')
            }
          >
            {busy === 'apply-plan' ? 'Applying…' : 'Apply plan change'}
          </button>
          <button
            type="button"
            disabled={busy !== null}
            className={secondaryBtn}
            onClick={() =>
              void run('cancel-plan', async () => { await cancelPlanChange(restId, pending.id); }, 'Plan change cancelled')
            }
          >
            Cancel plan change
          </button>
        </div>
      </div>
    </section>
  );
}

function OverviewTab({
  data,
  busy,
  run,
  restId,
  goTab,
}: {
  data: SubscriptionOverview;
  busy: string | null;
  run: RunFn;
  restId: string;
  goTab: (t: Tab) => void;
}) {
  const sub = data.subscription;
  const activeAddOns = data.add_ons.activations.filter((a) => a.status === 'active');
  const requestedAddOns = data.add_ons.activations.filter((a) => a.status === 'requested');
  return (
    <div className="space-y-5">
      {!sub ? (
        <section aria-labelledby="trial-heading" className={cardClass}>
          <p className="text-xs font-bold uppercase tracking-[0.14em] text-paprika">No subscription yet</p>
          <h2 id="trial-heading" className="mt-1 font-display text-2xl font-medium text-espresso">
            Start your {data.trial_duration_days}-day Starter trial
          </h2>
          <p className="mt-2 max-w-xl text-sm text-text-muted">
            The trial gives Starter-level access for {data.trial_duration_days} days. It is a trial state, not a free plan.
            Plan pricing is to be confirmed — starting the trial does not charge you.
          </p>
          <button
            type="button"
            disabled={busy !== null}
            className={`${primaryBtn} mt-5`}
            onClick={() =>
              void run('trial', async () => { await startSubscriptionTrial(restId); }, 'Starter trial started')
            }
          >
            <Sparkles className="h-4 w-4" aria-hidden />
            {busy === 'trial' ? 'Starting trial…' : `Start ${data.trial_duration_days}-day Starter trial`}
          </button>
        </section>
      ) : (
        <section aria-labelledby="current-plan-heading" className={cardClass}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.14em] text-paprika">Current plan</p>
              <h2 id="current-plan-heading" className="mt-1 font-display text-3xl font-medium text-espresso">
                {planLabel(sub.plan_code)}
              </h2>
              <p className="mt-1 text-sm text-text-muted">
                {sub.state === 'trial' && sub.trial_ends_at
                  ? `Trial ends ${formatDate(sub.trial_ends_at)}`
                  : sub.current_period_ends_at
                    ? `Current period ends ${formatDate(sub.current_period_ends_at)}`
                    : 'No billing period dates configured yet.'}
                {sub.cancelled_at ? ` · Cancelled ${formatDate(sub.cancelled_at)}` : ''}
              </p>
            </div>
            <Pill status={sub.state}>{stateLabel(sub.state)}</Pill>
          </div>
          {sub.state === 'past_due' && (
            <p role="alert" className="mt-4 flex items-start gap-2 rounded-2xl border border-paprika/40 bg-paprika/5 px-4 py-3 text-sm text-espresso">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-paprika" aria-hidden />
              This subscription is past due. Review subscription invoices and record any offline payment.
            </p>
          )}
          <div className="mt-5 grid gap-5 sm:grid-cols-2">
            <UsageMeter label="Tables" used={data.usage.tables_used} allowance={data.usage.tables_allowance} excess={data.usage.tables_excess} />
            <UsageMeter label="Outlets" used={data.usage.outlets_used} allowance={data.usage.outlets_allowance} excess={data.usage.outlets_excess} />
          </div>
          {(data.usage.tables_excess > 0 || data.usage.outlets_excess > 0) && (
            <p role="alert" className="mt-4 text-sm font-semibold text-paprika">
              Usage is over the configured allowance. Nothing is deleted automatically — review
              excess or request an add-on.
            </p>
          )}
        </section>
      )}

      <PendingPlanChangeCard data={data} busy={busy} run={run} restId={restId} />

      <div className="grid gap-5 sm:grid-cols-3">
        <section aria-labelledby="ov-invoices" className={cardClass}>
          <h2 id="ov-invoices" className="text-xs font-semibold text-text-muted">Subscription invoices</h2>
          <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">
            {data.invoices_summary.open_count}
            <span className="ml-1 text-sm font-normal text-text-muted">open</span>
          </p>
          <p className="mt-1 text-xs text-text-muted tabular-nums">
            {data.invoices_summary.overdue_count} overdue ·{' '}
            {moneyLabel(data.invoices_summary.outstanding_minor, data.invoices_summary.currency)} outstanding
          </p>
          <button type="button" onClick={() => goTab('invoices')} className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-paprika hover:text-paprika-dark">
            View invoices <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </button>
        </section>
        <section aria-labelledby="ov-addons" className={cardClass}>
          <h2 id="ov-addons" className="text-xs font-semibold text-text-muted">Add-ons</h2>
          <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">
            {activeAddOns.length}
            <span className="ml-1 text-sm font-normal text-text-muted">active</span>
          </p>
          <p className="mt-1 text-xs text-text-muted">
            {requestedAddOns.length} awaiting manual activation
          </p>
          <button type="button" onClick={() => goTab('plan')} className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-paprika hover:text-paprika-dark">
            Plan &amp; add-ons <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </button>
        </section>
        <section aria-labelledby="ov-usage" className={cardClass}>
          <h2 id="ov-usage" className="text-xs font-semibold text-text-muted">Plan-held tables</h2>
          <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">
            {data.usage.plan_held_table_ids.length}
          </p>
          <p className="mt-1 text-xs text-text-muted">Reversible — held tables are not deleted.</p>
          <button type="button" onClick={() => goTab('usage')} className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-paprika hover:text-paprika-dark">
            View usage <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </button>
        </section>
      </div>
    </div>
  );
}

function PlanTab({
  data,
  busy,
  run,
  restId,
  isPlatformAdmin,
}: {
  data: SubscriptionOverview;
  busy: string | null;
  run: RunFn;
  restId: string;
  isPlatformAdmin: boolean;
}) {
  const { notify } = useToast();
  const currentPlan = data.subscription?.plan_code ?? null;
  const [preview, setPreview] = useState<PlanPreview | null>(null);
  const [previewBusy, setPreviewBusy] = useState<PlanCode | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [effectiveAt, setEffectiveAt] = useState('');
  const [planHoldIds, setPlanHoldIds] = useState<string[]>([]);
  const [addOnQty, setAddOnQty] = useState<Record<string, string>>({});
  const [addOnNote, setAddOnNote] = useState<Record<string, string>>({});

  const tablesQuery = useQuery({
    queryKey: ['restaurant-tables', restId, false],
    enabled: Boolean(preview?.requires_excess_resolution),
    retry: false,
    queryFn: ({ signal }) =>
      apiFetch<TableResponse[]>(`/api/v1/restaurants/${restId}/tables`, { signal }),
  });
  const allTables = useMemo(
    () => (tablesQuery.data ?? []).filter((t) => !t.is_archived),
    [tablesQuery.data],
  );
  const tableName = (id: string) => allTables.find((t) => t.id === id)?.name ?? id;

  const doPreview = async (target: PlanCode) => {
    setPreviewBusy(target);
    setPreviewError(null);
    try {
      const result = await previewPlanChange(restId, target);
      setPreview(result);
      setPlanHoldIds(result.tables.excess_ids);
      setEffectiveAt('');
    } catch (err) {
      setPreviewError(errMsg(err, 'Plan preview could not be loaded.'));
    } finally {
      setPreviewBusy(null);
    }
  };

  const excessNeeded = preview?.tables.excess ?? 0;
  const resolutionValid = !preview?.requires_excess_resolution || planHoldIds.length >= excessNeeded;

  const buildPayload = () => {
    if (!preview) return null;
    const keep = allTables.map((t) => t.id).filter((id) => !planHoldIds.includes(id));
    return {
      target_plan: preview.target_plan,
      effective_at: effectiveAt ? new Date(effectiveAt).toISOString() : null,
      excess_resolution: preview.requires_excess_resolution
        ? {
            keep_table_ids: keep.length
              ? keep
              : preview.tables.excess_ids.filter((id) => !planHoldIds.includes(id)),
            plan_hold_table_ids: planHoldIds,
          }
        : undefined,
      client_request_id: newClientRequestId('plan-change'),
    };
  };

  const schedule = () =>
    void run(
      'schedule-plan',
      async () => {
        const payload = buildPayload();
        if (!payload) return;
        await createPlanChange(restId, payload);
        setPreview(null);
      },
      'Plan change scheduled',
    );

  const applyNow = () =>
    void run(
      'apply-now-plan',
      async () => {
        const payload = buildPayload();
        if (!payload) return;
        const change = await createPlanChange(restId, { ...payload, effective_at: null });
        await applyPlanChange(restId, change.id);
        setPreview(null);
      },
      'Plan change applied',
    );

  return (
    <div className="space-y-5">
      <PendingPlanChangeCard data={data} busy={busy} run={run} restId={restId} />

      <section aria-labelledby="plans-heading" className="space-y-3">
        <div>
          <h2 id="plans-heading" className="font-display text-2xl font-medium text-espresso">Compare plans</h2>
          <p className="mt-1 text-sm text-text-muted">
            Allowances and features come from the configured plan matrix. Where pricing or a cap is
            not configured it is shown as to be confirmed or Custom — never estimated.
          </p>
        </div>
        {previewError && (
          <p role="alert" className="rounded-2xl border border-paprika/40 bg-paprika/5 px-4 py-3 text-sm text-paprika">
            {previewError}
          </p>
        )}
        <div className="grid gap-4 md:grid-cols-3">
          {data.plans.map((plan) => {
            const isCurrent = plan.plan_code === currentPlan;
            return (
              <article
                key={plan.plan_code}
                aria-labelledby={`plan-${plan.plan_code}`}
                className={`flex flex-col rounded-3xl border p-5 ${isCurrent ? 'border-paprika/50 bg-oat/40' : 'border-border bg-surface'}`}
              >
                <div className="flex items-start justify-between gap-2">
                  <h3 id={`plan-${plan.plan_code}`} className="font-display text-xl font-medium text-espresso">
                    {planLabel(plan.plan_code)}
                  </h3>
                  {isCurrent && <Pill status="active">Current</Pill>}
                  {!plan.is_active && <Pill status="cancelled">Inactive</Pill>}
                </div>
                <p className="mt-2 text-sm font-semibold text-espresso tabular-nums">
                  {priceLabel(plan.price_minor, plan.currency)}
                </p>
                <dl className="mt-3 space-y-1.5 text-sm text-text-muted">
                  <div className="flex justify-between gap-2">
                    <dt>Tables included</dt>
                    <dd className="font-semibold text-espresso tabular-nums">{allowanceLabel(plan.included_tables)}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt>Outlets included</dt>
                    <dd className="font-semibold text-espresso tabular-nums">{allowanceLabel(plan.included_outlets)}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt>Commission</dt>
                    <dd className="font-semibold text-espresso tabular-nums">
                      {plan.commission_bps === null ? 'To be confirmed' : `${(plan.commission_bps / 100).toFixed(2).replace(/\.?0+$/, '')}%`}
                    </dd>
                  </div>
                </dl>
                {plan.features.length > 0 && (
                  <ul className="mt-3 space-y-1 text-xs text-text-muted">
                    {plan.features.map((f) => (
                      <li key={f} className="flex items-start gap-1.5">
                        <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-herb" aria-hidden /> {featureLabel(f)}
                      </li>
                    ))}
                  </ul>
                )}
                <div className="mt-auto pt-4">
                  {isCurrent ? (
                    <p className="text-xs font-semibold text-text-muted">
                      {data.subscription?.state === 'trial' ? 'Your trial runs at this level.' : 'This is your current plan.'}
                    </p>
                  ) : (
                    <button
                      type="button"
                      disabled={previewBusy !== null || busy !== null || !plan.is_active}
                      className={secondaryBtn}
                      onClick={() => void doPreview(plan.plan_code)}
                    >
                      {previewBusy === plan.plan_code
                        ? 'Previewing…'
                        : `Preview ${planLabel(plan.plan_code)}`}
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
        {data.plans.length === 0 && (
          <p className={`${cardClass} text-sm text-text-muted`}>
            No plan configuration is available yet. Pricing and allowances are to be confirmed.
          </p>
        )}
      </section>

      {preview && (
        <section aria-labelledby="preview-heading" data-testid="plan-preview" className={cardClass}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 id="preview-heading" className="font-display text-2xl font-medium text-espresso">
                {preview.is_downgrade ? 'Downgrade' : 'Change'} to {planLabel(preview.target_plan)}
              </h2>
              <p className="mt-1 text-sm text-text-muted">
                From {planLabel(preview.current_plan)} ·{' '}
                {preview.pricing_status === 'tbd' || preview.target_price_minor === null
                  ? 'Pricing to be confirmed'
                  : priceLabel(preview.target_price_minor, preview.currency)}
              </p>
            </div>
            <button type="button" aria-label="Close plan preview" className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-border bg-porcelain text-espresso hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso" onClick={() => setPreview(null)}>
              <X className="h-4 w-4" aria-hidden />
            </button>
          </div>

          <div className="mt-5 grid gap-5 sm:grid-cols-2">
            <UsageMeter label="Tables on target plan" used={preview.tables.used} allowance={preview.tables.allowance} excess={preview.tables.excess} />
            <UsageMeter label="Outlets on target plan" used={preview.outlets.used} allowance={preview.outlets.allowance} excess={preview.outlets.excess} />
          </div>

          {(preview.gained_features.length > 0 || preview.lost_features.length > 0) && (
            <div className="mt-5 grid gap-4 sm:grid-cols-2 text-sm">
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wide text-herb">Features gained</h3>
                {preview.gained_features.length ? (
                  <ul className="mt-1.5 space-y-1 text-text-muted">
                    {preview.gained_features.map((f) => <li key={f}>{featureLabel(f)}</li>)}
                  </ul>
                ) : <p className="mt-1.5 text-text-muted">None</p>}
              </div>
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wide text-paprika">Features lost</h3>
                {preview.lost_features.length ? (
                  <ul className="mt-1.5 space-y-1 text-text-muted">
                    {preview.lost_features.map((f) => <li key={f}>{featureLabel(f)}</li>)}
                  </ul>
                ) : <p className="mt-1.5 text-text-muted">None</p>}
              </div>
            </div>
          )}

          {preview.outlets.excess > 0 && (
            <p role="alert" className="mt-4 rounded-2xl border border-paprika/40 bg-paprika/5 px-4 py-3 text-sm text-espresso">
              {preview.outlets.excess} outlet(s) would be over the target allowance. Outlets are
              never removed automatically — request an outlet add-on or contact Palate before
              applying this change.
            </p>
          )}

          {preview.requires_excess_resolution && (
            <fieldset className="mt-5 rounded-2xl border border-border bg-porcelain p-4">
              <legend className="px-1 text-sm font-semibold text-espresso">
                Choose tables to plan-hold ({planHoldIds.length} of at least {excessNeeded} needed)
              </legend>
              <p className="text-xs leading-5 text-text-muted">
                Excess tables are <strong>not deleted</strong>. Plan-held tables keep their QR link
                and history and can be restored if you upgrade or add capacity — the hold is
                reversible. Tables you do not select stay active (&ldquo;keep&rdquo;).
                Excess table IDs from the preview:{' '}
                <span className="break-all tabular-nums">{preview.tables.excess_ids.join(', ') || 'none'}</span>
              </p>
              {tablesQuery.isLoading ? (
                <p role="status" className="mt-3 text-sm text-text-muted">Loading tables…</p>
              ) : allTables.length > 0 ? (
                <ul className="mt-3 grid gap-2 sm:grid-cols-2">
                  {allTables.map((t) => {
                    const held = planHoldIds.includes(t.id);
                    return (
                      <li key={t.id}>
                        <label className={`flex min-h-11 cursor-pointer items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-sm ${held ? 'border-paprika/50 bg-paprika/5' : 'border-border bg-surface'}`}>
                          <span className="min-w-0">
                            <span className="block truncate font-semibold text-espresso">{t.name}</span>
                            <span className="block truncate text-[11px] text-text-muted">{t.id}</span>
                          </span>
                          <span className="flex shrink-0 items-center gap-2 text-xs font-semibold text-espresso">
                            {held ? 'Plan-hold' : 'Keep'}
                            <input
                              type="checkbox"
                              aria-label={`Plan-hold ${t.name}`}
                              checked={held}
                              onChange={(e) =>
                                setPlanHoldIds((prev) =>
                                  e.target.checked ? [...prev, t.id] : prev.filter((id) => id !== t.id),
                                )
                              }
                              className="h-4 w-4 accent-[#a83f28]"
                            />
                          </span>
                        </label>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <ul className="mt-3 space-y-2">
                  {preview.tables.excess_ids.map((id) => {
                    const held = planHoldIds.includes(id);
                    return (
                      <li key={id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-surface px-3.5 py-2.5 text-sm">
                        <span className="break-all text-espresso">{tableName(id)}</span>
                        <label className="flex items-center gap-2 text-xs font-semibold text-espresso">
                          {held ? 'Plan-hold' : 'Keep'}
                          <input
                            type="checkbox"
                            aria-label={`Plan-hold table ${id}`}
                            checked={held}
                            onChange={(e) =>
                              setPlanHoldIds((prev) =>
                                e.target.checked ? [...prev, id] : prev.filter((x) => x !== id),
                              )
                            }
                            className="h-4 w-4 accent-[#a83f28]"
                          />
                        </label>
                      </li>
                    );
                  })}
                </ul>
              )}
              {!resolutionValid && (
                <p role="alert" className="mt-3 text-xs font-semibold text-paprika">
                  Select at least {excessNeeded} table(s) to plan-hold, or request an add-on instead.
                </p>
              )}
            </fieldset>
          )}

          <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-end">
            <label htmlFor="plan-effective-at" className="text-xs font-semibold text-espresso">
              Effective date (optional, for scheduling)
              <input
                id="plan-effective-at"
                type="datetime-local"
                value={effectiveAt}
                onChange={(e) => setEffectiveAt(e.target.value)}
                className={inputClass}
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={busy !== null || !resolutionValid} className={primaryBtn} onClick={schedule}>
                {busy === 'schedule-plan' ? 'Scheduling…' : 'Schedule plan change'}
              </button>
              <button type="button" disabled={busy !== null || !resolutionValid} className={secondaryBtn} onClick={applyNow}>
                {busy === 'apply-now-plan' ? 'Applying…' : 'Apply now'}
              </button>
            </div>
          </div>
        </section>
      )}

      <section aria-labelledby="addons-heading" className="space-y-3">
        <div>
          <h2 id="addons-heading" className="font-display text-2xl font-medium text-espresso">Subscription add-ons</h2>
          <p className="mt-1 max-w-2xl text-sm text-text-muted">
            Paid subscription add-ons (extra tables/outlets or features) are separate from menu-item
            add-ons. Requests are activated manually by Palate — there is no self-serve payment or
            instant activation yet, and pricing is shown only where configured.
          </p>
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          {data.add_ons.catalog.map((item) => (
            <article key={item.code} aria-labelledby={`addon-${item.code}`} className={cardClass}>
              <div className="flex items-start justify-between gap-2">
                <h3 id={`addon-${item.code}`} className="font-display text-lg font-medium text-espresso">{item.name}</h3>
                {!item.is_active && <Pill status="cancelled">Inactive</Pill>}
              </div>
              {item.description && <p className="mt-1 text-sm text-text-muted">{item.description}</p>}
              <p className="mt-2 text-sm font-semibold text-espresso tabular-nums">
                {priceLabel(item.price_minor, item.currency)}
              </p>
              <p className="mt-1 text-xs text-text-muted tabular-nums">
                {item.extra_tables > 0 && `+${item.extra_tables} tables `}
                {item.extra_outlets > 0 && `+${item.extra_outlets} outlets `}
                {item.features.length > 0 && item.features.map(featureLabel).join(', ')}
              </p>
              <div className="mt-4 grid grid-cols-[110px_1fr] gap-3">
                <label htmlFor={`addon-qty-${item.code}`} className="text-xs font-semibold text-espresso">
                  Quantity
                  <input
                    id={`addon-qty-${item.code}`}
                    type="number"
                    min={1}
                    step={1}
                    value={addOnQty[item.code] ?? '1'}
                    onChange={(e) => setAddOnQty((p) => ({ ...p, [item.code]: e.target.value }))}
                    className={inputClass}
                  />
                </label>
                <label htmlFor={`addon-note-${item.code}`} className="text-xs font-semibold text-espresso">
                  Note (optional)
                  <input
                    id={`addon-note-${item.code}`}
                    value={addOnNote[item.code] ?? ''}
                    onChange={(e) => setAddOnNote((p) => ({ ...p, [item.code]: e.target.value }))}
                    className={inputClass}
                    placeholder="Why you need this"
                  />
                </label>
              </div>
              <button
                type="button"
                disabled={busy !== null || !item.is_active}
                className={`${primaryBtn} mt-4`}
                onClick={() => {
                  const qty = Number(addOnQty[item.code] ?? '1');
                  if (!Number.isInteger(qty) || qty < 1) {
                    notify('error', 'Quantity must be a whole number of at least 1.');
                    return;
                  }
                  void run(
                    `addon-${item.code}`,
                    async () => {
                      await requestAddOn(restId, {
                        catalog_code: item.code,
                        quantity: qty,
                        note: addOnNote[item.code]?.trim() || undefined,
                        client_request_id: newClientRequestId('add-on'),
                      });
                    },
                    'Add-on requested — awaiting manual activation',
                  );
                }}
              >
                {busy === `addon-${item.code}` ? 'Requesting…' : `Request ${item.name}`}
              </button>
            </article>
          ))}
        </div>
        {data.add_ons.catalog.length === 0 && (
          <p className={`${cardClass} text-sm text-text-muted`}>
            No add-ons are configured yet. Extra capacity pricing is to be confirmed.
          </p>
        )}

        <div className={cardClass}>
          <h3 className="font-display text-lg font-medium text-espresso">Your add-on requests</h3>
          {data.add_ons.activations.length === 0 ? (
            <p className="mt-2 text-sm text-text-muted">No add-on requests yet.</p>
          ) : (
            <ul className="mt-3 divide-y divide-border">
              {data.add_ons.activations.map((act) => {
                const catalog = data.add_ons.catalog.find((c) => c.code === act.catalog_code);
                return (
                  <li key={act.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                    <div className="min-w-0 text-sm">
                      <p className="font-semibold text-espresso">
                        {catalog?.name ?? act.catalog_code}{' '}
                        <span className="font-medium text-text-muted tabular-nums">× {act.quantity}</span>
                      </p>
                      <p className="text-xs text-text-muted">
                        Requested {formatDate(act.requested_at)}
                        {act.activated_at ? ` · Activated ${formatDate(act.activated_at)}` : ''}
                        {act.ends_at ? ` · Ends ${formatDate(act.ends_at)}` : ''}
                        {act.note ? ` · ${act.note}` : ''}
                      </p>
                      {act.status === 'requested' && (
                        <p className="mt-0.5 text-xs font-medium text-espresso">
                          Awaiting manual activation by Palate. No payment has been taken.
                        </p>
                      )}
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <Pill status={act.status}>{stateLabel(act.status)}</Pill>
                      {isPlatformAdmin && act.status === 'requested' && (
                        <>
                          <button type="button" disabled={busy !== null} className="inline-flex min-h-9 items-center rounded-full bg-herb px-3.5 text-xs font-semibold text-white disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
                            onClick={() => void run(`activate-${act.id}`, async () => { await activateAddOn(restId, act.id); }, 'Add-on activated')}>
                            Activate add-on
                          </button>
                          <button type="button" disabled={busy !== null} className="inline-flex min-h-9 items-center rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-espresso disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
                            onClick={() => void run(`reject-${act.id}`, async () => { await rejectAddOn(restId, act.id); }, 'Add-on request rejected')}>
                            Reject add-on
                          </button>
                        </>
                      )}
                      {(act.status === 'requested' || act.status === 'active') && (
                        <button type="button" disabled={busy !== null} className="inline-flex min-h-9 items-center rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-espresso disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
                          onClick={() => void run(`cancel-addon-${act.id}`, async () => { await cancelAddOn(restId, act.id); }, 'Add-on cancelled')}>
                          Cancel add-on
                        </button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
          {isPlatformAdmin && (
            <p className="mt-3 flex items-center gap-1.5 text-xs text-text-muted">
              <ShieldCheck className="h-3.5 w-3.5 text-herb" aria-hidden />
              Platform-admin manual activation controls are visible for your account.
            </p>
          )}
        </div>
      </section>
    </div>
  );
}

interface LineDraft {
  description: string;
  quantity: string;
  unitAmount: string;
  taxBps: string;
}

function InvoicesTab({
  restId,
  currency,
  invoices,
  loading,
  error,
  busy,
  run,
  refreshAll,
}: {
  restId: string;
  currency: string;
  invoices: SubscriptionInvoice[];
  loading: boolean;
  error: string | null;
  busy: string | null;
  run: RunFn;
  refreshAll: () => Promise<void>;
}) {
  const { notify } = useToast();
  const [showCreate, setShowCreate] = useState(false);
  const [lines, setLines] = useState<LineDraft[]>([
    { description: '', quantity: '1', unitAmount: '', taxBps: '0' },
  ]);
  const [invCurrency, setInvCurrency] = useState(currency);
  const [periodStart, setPeriodStart] = useState('');
  const [periodEnd, setPeriodEnd] = useState('');
  const [dueAt, setDueAt] = useState('');
  const [notes, setNotes] = useState('');
  const [issueNow, setIssueNow] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detailOverride, setDetailOverride] = useState<SubscriptionInvoice | null>(null);
  const [payMethod, setPayMethod] = useState<InvoicePaymentMethod>('cash');
  const [payAmount, setPayAmount] = useState('');
  const [payRef, setPayRef] = useState('');
  const [payNotes, setPayNotes] = useState('');
  const [voidReason, setVoidReason] = useState('');

  const detailQuery = useQuery({
    queryKey: ['subscription-invoice', restId, selectedId],
    enabled: Boolean(selectedId),
    retry: false,
    queryFn: ({ signal }) => fetchInvoice(restId, selectedId as string, signal),
  });
  const detail =
    detailOverride && detailOverride.id === selectedId
      ? detailOverride
      : (detailQuery.data ?? invoices.find((i) => i.id === selectedId) ?? null);

  const submitCreate = () => {
    const parsed = lines.map((l) => ({
      description: l.description.trim(),
      quantity: Number(l.quantity),
      unit_amount_minor: toMinor(l.unitAmount),
      tax_bps: Number(l.taxBps || '0'),
    }));
    if (
      parsed.some(
        (l) =>
          !l.description ||
          !Number.isFinite(l.quantity) ||
          l.quantity <= 0 ||
          !Number.isFinite(l.unit_amount_minor) ||
          l.unit_amount_minor < 0 ||
          !Number.isFinite(l.tax_bps) ||
          l.tax_bps < 0,
      )
    ) {
      notify('error', 'Each line needs a description, quantity and a manually entered amount.');
      return;
    }
    void run(
      'create-invoice',
      async () => {
        const created = await createInvoice(restId, {
          period_started_at: periodStart ? new Date(periodStart).toISOString() : null,
          period_ends_at: periodEnd ? new Date(periodEnd).toISOString() : null,
          due_at: dueAt ? new Date(dueAt).toISOString() : null,
          currency: invCurrency.trim().toUpperCase() || currency,
          line_items: parsed,
          notes: notes.trim() || undefined,
          issue: issueNow,
          client_request_id: newClientRequestId('invoice'),
        });
        setShowCreate(false);
        setLines([{ description: '', quantity: '1', unitAmount: '', taxBps: '0' }]);
        setNotes('');
        setDetailOverride(created);
        setSelectedId(created.id);
      },
      'Subscription invoice created',
    );
  };

  const submitPayment = () => {
    if (!detail) return;
    const amountMinor = toMinor(payAmount);
    if (!Number.isFinite(amountMinor) || amountMinor <= 0) {
      notify('error', 'Enter a payment amount greater than zero.');
      return;
    }
    if (amountMinor > detail.outstanding_minor) {
      notify('error', 'Payment amount exceeds the outstanding balance.');
      return;
    }
    void run(
      'record-payment',
      async () => {
        const updated = await recordInvoicePayment(restId, detail.id, {
          method: payMethod,
          amount_minor: amountMinor,
          reference_code: payRef.trim() || undefined,
          notes: payNotes.trim() || undefined,
          client_request_id: newClientRequestId('invoice-payment'),
        });
        setDetailOverride(updated);
        setPayAmount('');
        setPayRef('');
        setPayNotes('');
        await refreshAll();
      },
      'Payment recorded',
    );
  };

  return (
    <div className="space-y-5">
      <section aria-labelledby="invoices-heading" className={cardClass}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="invoices-heading" className="font-display text-2xl font-medium text-espresso">
              Subscription invoices
            </h2>
            <p className="mt-1 max-w-xl text-sm text-text-muted">
              Manual/offline first: amounts are entered by you and payments are recorded after you
              confirm them outside Palate. These are not guest-order bills.
            </p>
          </div>
          <button type="button" className={primaryBtn} onClick={() => setShowCreate((v) => !v)} aria-expanded={showCreate}>
            <Plus className="h-4 w-4" aria-hidden /> Create invoice manually
          </button>
        </div>

        {showCreate && (
          <form
            className="mt-5 space-y-4 rounded-2xl border border-border bg-porcelain p-4"
            onSubmit={(e) => {
              e.preventDefault();
              submitCreate();
            }}
          >
            <p className="text-xs text-text-muted">
              Enter amounts manually — Palate does not suggest subscription prices here.
            </p>
            {lines.map((line, idx) => (
              <div key={idx} className="grid gap-3 sm:grid-cols-[2fr_90px_140px_110px_auto]">
                <label htmlFor={`line-desc-${idx}`} className="text-xs font-semibold text-espresso">
                  Line description
                  <input
                    id={`line-desc-${idx}`}
                    value={line.description}
                    onChange={(e) =>
                      setLines((p) => p.map((l, i) => (i === idx ? { ...l, description: e.target.value } : l)))
                    }
                    className={inputClass}
                    placeholder="e.g. Subscription period"
                    required
                  />
                </label>
                <label htmlFor={`line-qty-${idx}`} className="text-xs font-semibold text-espresso">
                  Quantity
                  <input
                    id={`line-qty-${idx}`}
                    type="number"
                    min="0"
                    step="any"
                    value={line.quantity}
                    onChange={(e) =>
                      setLines((p) => p.map((l, i) => (i === idx ? { ...l, quantity: e.target.value } : l)))
                    }
                    className={inputClass}
                  />
                </label>
                <label htmlFor={`line-amount-${idx}`} className="text-xs font-semibold text-espresso">
                  Unit amount
                  <input
                    id={`line-amount-${idx}`}
                    type="number"
                    min="0"
                    step="0.01"
                    value={line.unitAmount}
                    onChange={(e) =>
                      setLines((p) => p.map((l, i) => (i === idx ? { ...l, unitAmount: e.target.value } : l)))
                    }
                    className={inputClass}
                    placeholder="0.00"
                    required
                  />
                </label>
                <label htmlFor={`line-tax-${idx}`} className="text-xs font-semibold text-espresso">
                  Tax (bps)
                  <input
                    id={`line-tax-${idx}`}
                    type="number"
                    min="0"
                    step="1"
                    value={line.taxBps}
                    onChange={(e) =>
                      setLines((p) => p.map((l, i) => (i === idx ? { ...l, taxBps: e.target.value } : l)))
                    }
                    className={inputClass}
                  />
                </label>
                <div className="flex items-end">
                  <button
                    type="button"
                    aria-label={`Remove line ${idx + 1}`}
                    disabled={lines.length === 1}
                    className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-border bg-surface text-espresso disabled:opacity-40"
                    onClick={() => setLines((p) => p.filter((_, i) => i !== idx))}
                  >
                    <X className="h-4 w-4" aria-hidden />
                  </button>
                </div>
              </div>
            ))}
            <button
              type="button"
              className="text-xs font-semibold text-paprika hover:text-paprika-dark"
              onClick={() => setLines((p) => [...p, { description: '', quantity: '1', unitAmount: '', taxBps: '0' }])}
            >
              + Add line item
            </button>
            <div className="grid gap-3 sm:grid-cols-4">
              <label htmlFor="inv-currency" className="text-xs font-semibold text-espresso">
                Currency
                <input id="inv-currency" value={invCurrency} onChange={(e) => setInvCurrency(e.target.value)} className={inputClass} />
              </label>
              <label htmlFor="inv-period-start" className="text-xs font-semibold text-espresso">
                Period start
                <input id="inv-period-start" type="date" value={periodStart} onChange={(e) => setPeriodStart(e.target.value)} className={inputClass} />
              </label>
              <label htmlFor="inv-period-end" className="text-xs font-semibold text-espresso">
                Period end
                <input id="inv-period-end" type="date" value={periodEnd} onChange={(e) => setPeriodEnd(e.target.value)} className={inputClass} />
              </label>
              <label htmlFor="inv-due" className="text-xs font-semibold text-espresso">
                Due date
                <input id="inv-due" type="date" value={dueAt} onChange={(e) => setDueAt(e.target.value)} className={inputClass} />
              </label>
            </div>
            <label htmlFor="inv-notes" className="block text-xs font-semibold text-espresso">
              Notes (optional)
              <input id="inv-notes" value={notes} onChange={(e) => setNotes(e.target.value)} className={inputClass} />
            </label>
            <label className="flex min-h-11 items-center gap-2 text-sm font-medium text-espresso">
              <input type="checkbox" checked={issueNow} onChange={(e) => setIssueNow(e.target.checked)} className="h-4 w-4 accent-[#a83f28]" />
              Issue invoice now (otherwise save as draft)
            </label>
            <button type="submit" disabled={busy !== null} className={primaryBtn}>
              {busy === 'create-invoice' ? 'Creating…' : 'Create subscription invoice'}
            </button>
          </form>
        )}

        {loading ? (
          <p role="status" className="mt-5 text-sm text-text-muted">Loading invoices…</p>
        ) : error ? (
          <p role="alert" className="mt-5 text-sm text-paprika">{error}</p>
        ) : invoices.length === 0 ? (
          <p className="mt-5 flex items-center gap-2 text-sm text-text-muted">
            <FileText className="h-4 w-4" aria-hidden /> No subscription invoices yet.
          </p>
        ) : (
          <ul className="mt-5 divide-y divide-border">
            {invoices.map((inv) => (
              <li key={inv.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="min-w-0 text-sm">
                  <p className="font-semibold text-espresso tabular-nums">{inv.invoice_number}</p>
                  <p className="text-xs text-text-muted tabular-nums">
                    Total {moneyLabel(inv.total_minor, inv.currency)} · Paid {moneyLabel(inv.paid_minor, inv.currency)} ·
                    Outstanding {moneyLabel(inv.outstanding_minor, inv.currency)}
                    {inv.due_at ? ` · Due ${formatDate(inv.due_at)}` : ''}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <Pill status={inv.status}>{stateLabel(inv.status)}</Pill>
                  <button
                    type="button"
                    className="inline-flex min-h-9 items-center rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-espresso hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
                    onClick={() => {
                      setDetailOverride(null);
                      setSelectedId(inv.id);
                    }}
                  >
                    View {inv.invoice_number}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {selectedId && (
        <section aria-labelledby="invoice-detail-heading" data-testid="invoice-detail" className={cardClass}>
          {detailQuery.isLoading && !detail ? (
            <p role="status" className="text-sm text-text-muted">Loading invoice…</p>
          ) : !detail ? (
            <p role="alert" className="text-sm text-paprika">Invoice could not be loaded.</p>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 id="invoice-detail-heading" className="font-display text-2xl font-medium text-espresso tabular-nums">
                    {detail.invoice_number}
                  </h2>
                  <p className="mt-1 text-sm text-text-muted tabular-nums">
                    {detail.period_started_at || detail.period_ends_at
                      ? `Period ${formatDate(detail.period_started_at)} – ${formatDate(detail.period_ends_at)} · `
                      : ''}
                    {detail.issued_at ? `Issued ${formatDate(detail.issued_at)} · ` : ''}
                    {detail.due_at ? `Due ${formatDate(detail.due_at)}` : ''}
                  </p>
                  {detail.notes && <p className="mt-1 text-sm text-text-muted">{detail.notes}</p>}
                </div>
                <Pill status={detail.status}>{stateLabel(detail.status)}</Pill>
              </div>

              <div className="mt-5 overflow-x-auto">
                <table className="w-full min-w-[520px] text-left text-sm">
                  <caption className="sr-only">Invoice line items</caption>
                  <thead>
                    <tr className="border-b border-border text-xs text-text-muted">
                      <th scope="col" className="py-2 pr-3 font-semibold">Description</th>
                      <th scope="col" className="py-2 pr-3 font-semibold">Qty</th>
                      <th scope="col" className="py-2 pr-3 font-semibold">Unit</th>
                      <th scope="col" className="py-2 pr-3 font-semibold">Tax</th>
                      <th scope="col" className="py-2 font-semibold">Total</th>
                    </tr>
                  </thead>
                  <tbody className="tabular-nums">
                    {detail.line_items.map((li) => (
                      <tr key={li.id} className="border-b border-border/60">
                        <td className="py-2.5 pr-3 text-espresso">{li.description}</td>
                        <td className="py-2.5 pr-3">{li.quantity}</td>
                        <td className="py-2.5 pr-3">{moneyLabel(li.unit_amount_minor, detail.currency)}</td>
                        <td className="py-2.5 pr-3">{moneyLabel(li.tax_minor, detail.currency)}</td>
                        <td className="py-2.5 font-semibold text-espresso">{moneyLabel(li.total_minor, detail.currency)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <dl className="mt-4 space-y-1 text-sm tabular-nums">
                <div className="flex justify-between"><dt className="text-text-muted">Subtotal</dt><dd>{moneyLabel(detail.subtotal_minor, detail.currency)}</dd></div>
                <div className="flex justify-between"><dt className="text-text-muted">Tax</dt><dd>{moneyLabel(detail.tax_total_minor, detail.currency)}</dd></div>
                <div className="flex justify-between font-semibold text-espresso"><dt>Total</dt><dd>{moneyLabel(detail.total_minor, detail.currency)}</dd></div>
                <div className="flex justify-between"><dt className="text-text-muted">Paid</dt><dd>{moneyLabel(detail.paid_minor, detail.currency)}</dd></div>
                <div className="flex justify-between font-semibold text-espresso"><dt>Outstanding</dt><dd>{moneyLabel(detail.outstanding_minor, detail.currency)}</dd></div>
              </dl>

              <h3 className="mt-6 font-display text-lg font-medium text-espresso">Payments</h3>
              {detail.payments.length === 0 ? (
                <p className="mt-1 text-sm text-text-muted">No payments recorded yet.</p>
              ) : (
                <ul className="mt-2 divide-y divide-border text-sm">
                  {detail.payments.map((p) => (
                    <li key={p.id} className="flex flex-wrap justify-between gap-2 py-2.5 tabular-nums">
                      <span className="text-espresso">
                        {stateLabel(p.method)} · {moneyLabel(p.amount_minor, detail.currency)}
                        {p.reference_code ? ` · Ref ${p.reference_code}` : ''}
                      </span>
                      <span className="text-xs text-text-muted">
                        {formatDate(p.recorded_at)}{p.recorded_by_email ? ` · ${p.recorded_by_email}` : ''}
                        {p.notes ? ` · ${p.notes}` : ''}
                      </span>
                    </li>
                  ))}
                </ul>
              )}

              {detail.status !== 'void' && detail.outstanding_minor > 0 && (
                <form
                  className="mt-6 space-y-3 rounded-2xl border border-border bg-porcelain p-4"
                  onSubmit={(e) => {
                    e.preventDefault();
                    submitPayment();
                  }}
                >
                  <h3 className="text-sm font-semibold text-espresso">Record manual payment</h3>
                  <p className="text-xs text-text-muted">
                    Record only after confirming the offline payment yourself. Palate does not
                    verify bank/UPI transfers automatically.
                  </p>
                  <div className="grid gap-3 sm:grid-cols-4">
                    <label htmlFor="pay-method" className="text-xs font-semibold text-espresso">
                      Payment method
                      <select id="pay-method" value={payMethod} onChange={(e) => setPayMethod(e.target.value as InvoicePaymentMethod)} className={inputClass}>
                        <option value="cash">Cash</option>
                        <option value="upi_offline">UPI (offline)</option>
                        <option value="card_pos">Card (POS)</option>
                        <option value="other">Other</option>
                      </select>
                    </label>
                    <label htmlFor="pay-amount" className="text-xs font-semibold text-espresso">
                      Payment amount
                      <input id="pay-amount" type="number" min="0" step="0.01" value={payAmount} onChange={(e) => setPayAmount(e.target.value)} className={inputClass} placeholder="0.00" required />
                    </label>
                    <label htmlFor="pay-ref" className="text-xs font-semibold text-espresso">
                      Reference (optional)
                      <input id="pay-ref" value={payRef} onChange={(e) => setPayRef(e.target.value)} className={inputClass} />
                    </label>
                    <label htmlFor="pay-notes" className="text-xs font-semibold text-espresso">
                      Payment notes (optional)
                      <input id="pay-notes" value={payNotes} onChange={(e) => setPayNotes(e.target.value)} className={inputClass} />
                    </label>
                  </div>
                  <button type="submit" disabled={busy !== null} className={primaryBtn}>
                    {busy === 'record-payment' ? 'Recording…' : 'Record payment'}
                  </button>
                </form>
              )}

              {detail.status !== 'void' && detail.status !== 'paid' && (
                <div className="mt-4 flex flex-col gap-3 rounded-2xl border border-border p-4 sm:flex-row sm:items-end">
                  <label htmlFor="void-reason" className="flex-1 text-xs font-semibold text-espresso">
                    Void reason (optional)
                    <input id="void-reason" value={voidReason} onChange={(e) => setVoidReason(e.target.value)} className={inputClass} />
                  </label>
                  <button
                    type="button"
                    disabled={busy !== null}
                    className={secondaryBtn}
                    onClick={() =>
                      void run(
                        'void-invoice',
                        async () => {
                          const updated = await voidInvoice(restId, detail.id, voidReason.trim() || undefined);
                          setDetailOverride(updated);
                          await refreshAll();
                        },
                        'Invoice voided',
                      )
                    }
                  >
                    {busy === 'void-invoice' ? 'Voiding…' : 'Void invoice'}
                  </button>
                </div>
              )}
              {detail.voided_at && (
                <p className="mt-3 text-xs text-text-muted">Voided {formatDate(detail.voided_at)}.</p>
              )}
            </>
          )}
        </section>
      )}
    </div>
  );
}

function UsageTab({ data, goTab }: { data: SubscriptionOverview; goTab: (t: Tab) => void }) {
  const activeAddOns = data.add_ons.activations.filter((a) => a.status === 'active');
  return (
    <div className="space-y-5">
      <section aria-labelledby="usage-heading" className={cardClass}>
        <h2 id="usage-heading" className="font-display text-2xl font-medium text-espresso">Usage</h2>
        <p className="mt-1 text-sm text-text-muted">
          {data.subscription
            ? `${planLabel(data.subscription.plan_code)} · ${stateLabel(data.subscription.state)}`
            : 'No subscription yet — allowances below reflect current configuration.'}{' '}
          Allowances include active add-ons where configured. A Custom allowance means no cap is
          configured.
        </p>
        <div className="mt-6 grid gap-6 sm:grid-cols-2">
          <UsageMeter label="Tables" used={data.usage.tables_used} allowance={data.usage.tables_allowance} excess={data.usage.tables_excess} />
          <UsageMeter label="Outlets" used={data.usage.outlets_used} allowance={data.usage.outlets_allowance} excess={data.usage.outlets_excess} />
        </div>
        {(data.usage.tables_excess > 0 || data.usage.outlets_excess > 0) && (
          <div role="alert" className="mt-5 rounded-2xl border border-paprika/40 bg-paprika/5 px-4 py-3 text-sm text-espresso">
            <p className="font-semibold">Over the configured allowance.</p>
            <p className="mt-0.5 text-text-muted">
              Excess is never deleted automatically. Preview a plan change to choose reversible
              plan-holds, or request an add-on.
            </p>
            <button type="button" onClick={() => goTab('plan')} className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-paprika hover:text-paprika-dark">
              Review plan &amp; add-ons <ArrowRight className="h-3.5 w-3.5" aria-hidden />
            </button>
          </div>
        )}
        <div className="mt-5 flex flex-wrap gap-2">
          <Link href="/dashboard/tables" className={secondaryBtn}>Tables &amp; QR</Link>
          <button type="button" onClick={() => goTab('plan')} className={secondaryBtn}>Request add-on</button>
        </div>
      </section>

      <section aria-labelledby="held-heading" className={cardClass}>
        <h2 id="held-heading" className="font-display text-xl font-medium text-espresso">Plan-held tables</h2>
        {data.usage.plan_held_table_ids.length === 0 ? (
          <p className="mt-2 text-sm text-text-muted">No tables are on plan-hold.</p>
        ) : (
          <>
            <p className="mt-1 text-sm text-text-muted">
              These tables are held by plan limits. The hold is reversible and their QR links and
              history are preserved.
            </p>
            <ul className="mt-3 space-y-1.5 text-sm text-espresso">
              {data.usage.plan_held_table_ids.map((id) => (
                <li key={id} className="break-all rounded-xl bg-oat/50 px-3.5 py-2 tabular-nums">{id}</li>
              ))}
            </ul>
          </>
        )}
      </section>

      <section aria-labelledby="usage-addons-heading" className={cardClass}>
        <h2 id="usage-addons-heading" className="font-display text-xl font-medium text-espresso">Active add-ons</h2>
        {activeAddOns.length === 0 ? (
          <p className="mt-2 text-sm text-text-muted">No active add-ons contributing capacity.</p>
        ) : (
          <ul className="mt-3 divide-y divide-border text-sm">
            {activeAddOns.map((a) => (
              <li key={a.id} className="flex flex-wrap justify-between gap-2 py-2.5">
                <span className="font-semibold text-espresso">
                  {data.add_ons.catalog.find((c) => c.code === a.catalog_code)?.name ?? a.catalog_code}
                </span>
                <span className="text-text-muted tabular-nums">× {a.quantity}{a.ends_at ? ` · ends ${formatDate(a.ends_at)}` : ''}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-xs text-text-muted">
          AI usage limits are not shown until capped vs unlimited AI search is decided.
        </p>
      </section>
    </div>
  );
}
