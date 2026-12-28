'use client';

import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch, type DishAnalyticsResponse } from '@/lib/api-client';
import { formatReceiptMinor } from '@/components/billing/billing-utils';

export function DishesTab({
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
  const [offset, setOffset] = useState(0);
  const limit = 25;
  const qs = new URLSearchParams({ days: String(days), limit: String(limit), offset: String(offset) });
  if (dateFrom) qs.set('date_from', dateFrom);
  if (dateTo) qs.set('date_to', dateTo);

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['analytics-dishes', restaurantId, days, dateFrom, dateTo, offset],
    queryFn: ({ signal }) =>
      apiFetch<DishAnalyticsResponse>(
        `/api/v1/restaurants/${restaurantId}/analytics/dishes?${qs.toString()}`,
        { signal }
      ),
  });

  if (isLoading) return <div role="status" className="rounded-3xl border border-border bg-surface p-8 text-sm text-text-muted">Loading dish analytics…</div>;
  if (isError || !data) {
    return (
      <div role="alert" className="rounded-3xl border border-border bg-surface p-8 text-sm text-espresso">
        Could not load dish analytics.{' '}
        <button type="button" onClick={() => void refetch()} className="font-semibold text-paprika underline">
          Try again
        </button>
      </div>
    );
  }

  const cur = data.currency || 'INR';

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-2xl border border-border bg-surface p-4">
          <p className="text-xs font-semibold text-text-muted">Units Sold</p>
          <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">{data.total_quantity_sold}</p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-4">
          <p className="text-xs font-semibold text-text-muted">Dish Sales Revenue</p>
          <p className="mt-2 font-display text-2xl font-medium text-espresso tabular-nums">{formatReceiptMinor(data.total_revenue_minor, cur)}</p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-4">
          <p className="text-xs font-semibold text-text-muted">Rejected Units (Excluded)</p>
          <p className="mt-2 font-display text-3xl font-medium text-paprika tabular-nums">{data.total_rejected_quantity}</p>
        </div>
      </div>

      {data.category_performance.length > 0 && (
        <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
          <h2 className="font-display text-xl font-medium text-espresso">Category Performance</h2>
          <div className="mt-4 space-y-3">
            {data.category_performance.map((cat) => (
              <div key={cat.category} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-espresso">{cat.category}</span>
                  <span className="tabular-nums text-text-muted">
                    {cat.quantity_sold} sold · {formatReceiptMinor(cat.revenue_minor, cur)} ({(cat.revenue_share_bps / 100).toFixed(1)}%)
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-oat">
                  <div className="h-full rounded-full bg-paprika" style={{ width: `${Math.min(100, cat.revenue_share_bps / 100)}%` }} />
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-display text-xl font-medium text-espresso">Dish Sales Breakdown</h2>
            <p className="mt-1 text-xs text-text-muted">Rejected order items are excluded from sales and revenue.</p>
          </div>
        </div>
        {data.items.length === 0 ? (
          <div className="mt-6 rounded-2xl bg-porcelain px-5 py-12 text-center text-sm text-text-muted">
            No dish sales recorded in this period.
          </div>
        ) : (
          <>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead>
                  <tr className="border-b border-border text-xs font-semibold uppercase tracking-wide text-text-muted">
                    <th className="pb-2.5 pr-4">Dish</th>
                    <th className="pb-2.5 pr-4">Category</th>
                    <th className="pb-2.5 pr-4 text-right">Sold</th>
                    <th className="pb-2.5 pr-4 text-right">Rejected</th>
                    <th className="pb-2.5 pr-4 text-right">Revenue</th>
                    <th className="pb-2.5 text-right">Share</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {data.items.map((it) => (
                    <tr key={it.item_id}>
                      <td className="py-3 pr-4 font-semibold text-espresso">{it.item_name}</td>
                      <td className="py-3 pr-4 text-xs text-text-muted">{it.category}</td>
                      <td className="py-3 pr-4 text-right tabular-nums">{it.quantity_sold}</td>
                      <td className="py-3 pr-4 text-right tabular-nums text-paprika">{it.rejected_quantity}</td>
                      <td className="py-3 pr-4 text-right font-semibold tabular-nums">{formatReceiptMinor(it.revenue_minor, cur)}</td>
                      <td className="py-3 text-right text-xs tabular-nums text-text-muted">{(it.revenue_share_bps / 100).toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {data.total_items > limit && (
              <div className="mt-4 flex items-center justify-between text-xs text-text-muted">
                <span>Showing {offset + 1}–{Math.min(offset + limit, data.total_items)} of {data.total_items}</span>
                <div className="flex gap-2">
                  <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))} className="rounded-full border border-border px-3 py-1 font-semibold text-espresso disabled:opacity-40">Previous</button>
                  <button type="button" disabled={offset + limit >= data.total_items} onClick={() => setOffset(offset + limit)} className="rounded-full border border-border px-3 py-1 font-semibold text-espresso disabled:opacity-40">Next</button>
                </div>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}
