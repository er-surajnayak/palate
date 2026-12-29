'use client';

import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Clock, IndianRupee, ShoppingBag, TrendingUp } from 'lucide-react';
import { apiFetch, type RevenueAnalyticsResponse } from '@/lib/api-client';
import { formatReceiptMinor } from '@/components/billing/billing-utils';

export function RevenueTab({
  restaurantId,
  days,
  dateFrom,
  dateTo,
}: {
  restaurantId: string;
  days: number;
  dateFrom?: string;
  dateTo?: string;
}) {
  const qs = new URLSearchParams({ days: String(days) });
  if (dateFrom) qs.set('date_from', dateFrom);
  if (dateTo) qs.set('date_to', dateTo);

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['analytics-revenue', restaurantId, days, dateFrom, dateTo],
    queryFn: ({ signal }) =>
      apiFetch<RevenueAnalyticsResponse>(
        `/api/v1/restaurants/${restaurantId}/analytics/revenue?${qs.toString()}`,
        { signal }
      ),
  });

  if (isLoading) return <div role="status" className="rounded-3xl border border-border bg-surface p-8 text-sm text-text-muted">Loading revenue analytics…</div>;
  if (isError || !data) {
    return (
      <div role="alert" className="rounded-3xl border border-border bg-surface p-8 text-sm text-espresso">
        Could not load revenue analytics.{' '}
        <button type="button" onClick={() => void refetch()} className="font-semibold text-paprika underline">
          Try again
        </button>
      </div>
    );
  }

  const cur = data.currency || 'INR';
  const maxDaily = Math.max(1, ...data.daily_series.map((d) => Math.max(d.billed_revenue_minor, d.order_value_minor)));
  const maxHour = Math.max(1, ...data.peak_hours.map((h) => h.orders_count));
  const growthLabel =
    data.revenue_growth_bps === null
      ? 'No prior period'
      : `${data.revenue_growth_bps >= 0 ? '+' : ''}${(data.revenue_growth_bps / 100).toFixed(1)}% vs prior`;

  return (
    <div className="space-y-5">
      <div role="note" className="rounded-2xl border border-herb/25 bg-herb/5 px-4 py-3 text-xs text-espresso">
        <strong>Revenue distinction:</strong> Order value reflects non-rejected orders placed. Confirmed revenue reflects finalized bills only. {data.payment_tracking_note}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-3xl border border-border bg-surface p-5">
          <div className="flex items-center justify-between text-xs font-semibold text-text-muted">
            <span>Gross Billed Revenue</span>
            <IndianRupee className="h-4 w-4 text-paprika" aria-hidden />
          </div>
          <p className="mt-3 font-display text-2xl font-medium text-espresso tabular-nums">
            {formatReceiptMinor(data.gross_billed_minor, cur)}
          </p>
          <p className="mt-1 text-xs text-text-muted">{growthLabel}</p>
        </div>
        <div className="rounded-3xl border border-border bg-surface p-5">
          <div className="flex items-center justify-between text-xs font-semibold text-text-muted">
            <span>Order Value (Unbilled + Billed)</span>
            <ShoppingBag className="h-4 w-4 text-espresso" aria-hidden />
          </div>
          <p className="mt-3 font-display text-2xl font-medium text-espresso tabular-nums">
            {formatReceiptMinor(data.order_value_minor, cur)}
          </p>
          <p className="mt-1 text-xs text-text-muted">{data.total_orders} total · {data.rejected_orders} rejected</p>
        </div>
        <div className="rounded-3xl border border-border bg-surface p-5">
          <div className="flex items-center justify-between text-xs font-semibold text-text-muted">
            <span>Average Order Value</span>
            <TrendingUp className="h-4 w-4 text-herb" aria-hidden />
          </div>
          <p className="mt-3 font-display text-2xl font-medium text-espresso tabular-nums">
            {formatReceiptMinor(data.average_order_value_minor, cur)}
          </p>
          <p className="mt-1 text-xs text-text-muted">Avg bill {formatReceiptMinor(data.average_bill_value_minor, cur)}</p>
        </div>
        <div className="rounded-3xl border border-border bg-surface p-5">
          <div className="flex items-center justify-between text-xs font-semibold text-text-muted">
            <span>Existing Payment Records</span>
            <Clock className="h-4 w-4 text-text-muted" aria-hidden />
          </div>
          <p className="mt-3 font-display text-2xl font-medium text-espresso tabular-nums">
            {data.has_payment_records ? formatReceiptMinor(data.recorded_collections_minor, cur) : 'On hold'}
          </p>
          <p className="mt-1 text-xs text-text-muted">
            {data.has_payment_records ? 'Net of recorded refunds' : 'No new payment capture'}
          </p>
        </div>
      </div>

      {/* Daily Trend Chart (pure CSS bars) */}
      <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
        <h2 className="font-display text-xl font-medium text-espresso">Daily Order &amp; Billed Trend</h2>
        <p className="mt-1 text-xs text-text-muted">{data.date_from} to {data.date_to} · {data.timezone}</p>
        {data.total_orders === 0 && data.billed_orders === 0 ? (
          <div className="mt-6 rounded-2xl bg-porcelain px-5 py-12 text-center">
            <p className="font-semibold text-espresso">No order or billing activity in this window</p>
            <p className="mt-1 text-xs text-text-muted">Orders placed through QR menus and finalized bills will populate this trend automatically.</p>
          </div>
        ) : (
          <div className="mt-6 overflow-x-auto pb-2">
            <div className="flex min-w-max items-end gap-1.5 sm:gap-2">
              {data.daily_series.map((pt) => {
                const bPct = Math.round((pt.billed_revenue_minor / maxDaily) * 100);
                const oPct = Math.round((pt.order_value_minor / maxDaily) * 100);
                return (
                  <div
                    key={pt.date}
                    className="flex w-8 flex-col items-center gap-1.5 sm:w-10"
                    title={`${pt.date}: ${pt.orders_count} orders (${formatReceiptMinor(pt.order_value_minor, cur)}), billed ${formatReceiptMinor(pt.billed_revenue_minor, cur)}`}
                  >
                    <div className="flex h-36 w-full items-end gap-0.5">
                      <div className="w-1/2 rounded-t bg-oat" style={{ height: `${pt.order_value_minor > 0 ? Math.max(4, oPct) : 0}%` }} />
                      <div className="w-1/2 rounded-t bg-paprika" style={{ height: `${pt.billed_revenue_minor > 0 ? Math.max(4, bPct) : 0}%` }} />
                    </div>
                    <span className="text-[10px] font-semibold text-text-muted">{pt.date.slice(5)}</span>
                  </div>
                );
              })}
            </div>
            <div className="mt-3 flex gap-4 text-[11px] text-text-muted">
              <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-xs bg-oat" />Order value</span>
              <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-xs bg-paprika" />Finalized billed revenue</span>
            </div>
          </div>
        )}
      </section>

      {/* Peak Dining Hours */}
      <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
        <h2 className="font-display text-xl font-medium text-espresso">Peak Dining Hours</h2>
        <p className="mt-1 text-xs text-text-muted">Orders by hour in {data.timezone}</p>
        <div className="mt-5 grid grid-cols-12 gap-1.5 sm:grid-cols-24">
          {data.peak_hours.map((h) => {
            const pct = Math.round((h.orders_count / maxHour) * 100);
            return (
              <div key={h.hour} className="flex flex-col items-center gap-1" title={`${String(h.hour).padStart(2, '0')}:00 — ${h.orders_count} orders`}>
                <div className="flex h-20 w-full items-end rounded-t bg-porcelain">
                  <div className="w-full rounded-t bg-espresso/80" style={{ height: `${h.orders_count > 0 ? Math.max(8, pct) : 0}%` }} />
                </div>
                <span className="text-[9px] font-semibold text-text-muted">{h.hour}</span>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
