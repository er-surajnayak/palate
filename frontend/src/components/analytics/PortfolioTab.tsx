'use client';

import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch, type PortfolioAnalyticsResponse } from '@/lib/api-client';
import { formatReceiptMinor } from '@/components/billing/billing-utils';

export function PortfolioTab({
  days,
  dateFrom,
  dateTo,
}: {
  days: number;
  dateFrom?: string;
  dateTo?: string;
}) {
  const qs = new URLSearchParams({ days: String(days) });
  if (dateFrom) qs.set('date_from', dateFrom);
  if (dateTo) qs.set('date_to', dateTo);

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['analytics-portfolio', days, dateFrom, dateTo],
    queryFn: ({ signal }) =>
      apiFetch<PortfolioAnalyticsResponse>(`/api/v1/analytics/portfolio?${qs.toString()}`, { signal }),
  });

  if (isLoading) return <div role="status" className="rounded-3xl border border-border bg-surface p-8 text-sm text-text-muted">Loading portfolio comparison…</div>;
  if (isError || !data) {
    return (
      <div role="alert" className="rounded-3xl border border-border bg-surface p-8 text-sm text-espresso">
        Could not load portfolio analytics.{' '}
        <button type="button" onClick={() => void refetch()} className="font-semibold text-paprika underline">
          Try again
        </button>
      </div>
    );
  }

  const maxRev = Math.max(1, ...data.restaurants.map((r) => r.billed_revenue_minor || r.order_value_minor));

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <div className="rounded-2xl border border-border bg-surface p-4">
          <p className="text-xs font-semibold text-text-muted">Authorized Outlets</p>
          <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">{data.restaurant_count}</p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-4">
          <p className="text-xs font-semibold text-text-muted">Combined Orders</p>
          <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">{data.total_orders}</p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-4">
          <p className="text-xs font-semibold text-text-muted">Combined Billed Revenue</p>
          <p className="mt-2 font-display text-2xl font-medium text-espresso tabular-nums">{formatReceiptMinor(data.total_billed_revenue_minor, 'INR')}</p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-4">
          <p className="text-xs font-semibold text-text-muted">Combined QR Visits</p>
          <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">{data.total_qr_visits}</p>
        </div>
      </div>

      <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
        <h2 className="font-display text-xl font-medium text-espresso">Outlet Comparison</h2>
        <p className="mt-1 text-xs text-text-muted">Includes only restaurants where you hold Owner or Manager access.</p>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[680px] text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs font-semibold uppercase tracking-wide text-text-muted">
                <th className="pb-2.5 pr-4">Restaurant</th>
                <th className="pb-2.5 pr-4 text-right">Orders</th>
                <th className="pb-2.5 pr-4 text-right">Billed Revenue</th>
                <th className="pb-2.5 pr-4 text-right">AOV</th>
                <th className="pb-2.5 pr-4 text-right">QR Visits</th>
                <th className="pb-2.5">Share</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/70">
              {data.restaurants.map((r) => {
                const pct = Math.min(100, Math.round(((r.billed_revenue_minor || r.order_value_minor) / maxRev) * 100));
                return (
                  <tr key={r.restaurant_id}>
                    <td className="py-3 pr-4">
                      <span className="font-semibold text-espresso">{r.name}</span>
                      {r.city && <span className="ml-2 text-xs text-text-muted">{r.city}</span>}
                    </td>
                    <td className="py-3 pr-4 text-right tabular-nums">{r.orders_count}</td>
                    <td className="py-3 pr-4 text-right font-semibold tabular-nums">{formatReceiptMinor(r.billed_revenue_minor, r.currency)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums text-text-muted">{formatReceiptMinor(r.average_order_value_minor, r.currency)}</td>
                    <td className="py-3 pr-4 text-right tabular-nums">{r.qr_visits}</td>
                    <td className="py-3">
                      <div className="h-2 w-24 overflow-hidden rounded-full bg-oat">
                        <div className="h-full rounded-full bg-paprika" style={{ width: `${pct}%` }} />
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
