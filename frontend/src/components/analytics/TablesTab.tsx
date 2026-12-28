'use client';

import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch, type TableAnalyticsResponse } from '@/lib/api-client';
import { formatReceiptMinor } from '@/components/billing/billing-utils';

export function TablesTab({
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
    queryKey: ['analytics-tables', restaurantId, days, dateFrom, dateTo],
    queryFn: ({ signal }) =>
      apiFetch<TableAnalyticsResponse>(
        `/api/v1/restaurants/${restaurantId}/analytics/tables?${qs.toString()}`,
        { signal }
      ),
  });

  if (isLoading) return <div role="status" className="rounded-3xl border border-border bg-surface p-8 text-sm text-text-muted">Loading table analytics…</div>;
  if (isError || !data) {
    return (
      <div role="alert" className="rounded-3xl border border-border bg-surface p-8 text-sm text-espresso">
        Could not load table analytics.{' '}
        <button type="button" onClick={() => void refetch()} className="font-semibold text-paprika underline">
          Try again
        </button>
      </div>
    );
  }

  const cur = data.currency || 'INR';

  return (
    <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
      <h2 className="font-display text-xl font-medium text-espresso">Table Performance &amp; Turnover</h2>
      <p className="mt-1 text-xs text-text-muted">{data.date_from} to {data.date_to} · {data.timezone}</p>
      {data.tables.length === 0 ? (
        <div className="mt-6 rounded-2xl bg-porcelain px-5 py-12 text-center text-sm text-text-muted">
          No tables or table activity recorded in this window.
        </div>
      ) : (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[740px] text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs font-semibold uppercase tracking-wide text-text-muted">
                <th className="pb-2.5 pr-4">Table</th>
                <th className="pb-2.5 pr-4 text-right">Orders</th>
                <th className="pb-2.5 pr-4 text-right">Billed Revenue</th>
                <th className="pb-2.5 pr-4 text-right">Avg Bill</th>
                <th className="pb-2.5 pr-4 text-right">Turnover/day</th>
                <th className="pb-2.5 pr-4 text-right">Avg Duration</th>
                <th className="pb-2.5 text-right">QR Visits</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/70">
              {data.tables.map((t, idx) => (
                <tr key={t.table_id ?? `${t.table_name}-${idx}`}>
                  <td className="py-3 pr-4">
                    <span className="font-semibold text-espresso">{t.table_name}</span>
                    {t.section && <span className="ml-2 text-xs text-text-muted">{t.section}</span>}
                    {t.is_archived && <span className="ml-2 text-[10px] font-semibold uppercase text-text-muted">Archived</span>}
                  </td>
                  <td className="py-3 pr-4 text-right tabular-nums">{t.orders_count}</td>
                  <td className="py-3 pr-4 text-right font-semibold tabular-nums">{formatReceiptMinor(t.billed_revenue_minor, cur)}</td>
                  <td className="py-3 pr-4 text-right tabular-nums text-text-muted">{t.billed_count > 0 ? formatReceiptMinor(t.average_bill_minor, cur) : '—'}</td>
                  <td className="py-3 pr-4 text-right tabular-nums">{(t.turnover_per_day_x100 / 100).toFixed(2)}</td>
                  <td className="py-3 pr-4 text-right tabular-nums text-text-muted">{t.avg_dining_duration_minutes !== null ? `${t.avg_dining_duration_minutes}m` : '—'}</td>
                  <td className="py-3 text-right tabular-nums">{t.qr_visits}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
