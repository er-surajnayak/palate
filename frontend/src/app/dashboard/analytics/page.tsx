'use client';

import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Activity, Eye, QrCode, Users, UtensilsCrossed } from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
import { useAuth } from '@/context/AuthContext';
import { apiFetch, type RestaurantAnalyticsSummaryResponse } from '@/lib/api-client';

const WINDOWS = [7, 30, 90] as const;
const number = (value: number) => value.toLocaleString('en-IN');

function AnalyticsContent() {
  const { activeRestaurant } = useAuth();
  const [days, setDays] = useState<number>(30);
  const restaurantId = activeRestaurant?.id;
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['restaurant-analytics', restaurantId, days],
    enabled: Boolean(restaurantId),
    queryFn: ({ signal }) => apiFetch<RestaurantAnalyticsSummaryResponse>(
      `/api/v1/restaurants/${restaurantId}/analytics/summary?days=${days}`, { signal },
    ),
  });
  const series = data?.daily_series ?? [];
  const peak = Math.max(0, ...series.map((point) => point.qr_visits + point.menu_views));
  const hasActivity = Boolean(data && (data.total_qr_visits > 0 || data.total_menu_views > 0));
  const rows = [...(data?.table_breakdown ?? [])].sort((a, b) => b.qr_visits - a.qr_visits);
  const maxVisits = rows[0]?.qr_visits ?? 0;
  const cards = [
    { label: 'QR visits', value: data?.total_qr_visits ?? 0, icon: QrCode },
    { label: 'Menu views', value: data?.total_menu_views ?? 0, icon: Eye },
    { label: 'Unique sessions', value: data?.unique_sessions ?? 0, icon: Users },
    { label: 'Active tables', value: data?.active_tables_count ?? 0, icon: UtensilsCrossed },
  ];

  return <div className="space-y-6">
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div><p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">Manager insights</p>
        <h1 className="mt-1 font-display text-3xl font-medium text-espresso sm:text-4xl">Analytics</h1>
        <p className="mt-2 text-sm text-text-muted">QR and menu engagement for {activeRestaurant?.name ?? 'your restaurant'}.</p></div>
      <div role="group" aria-label="Time window" className="inline-flex rounded-xl border border-border bg-surface p-1">
        {WINDOWS.map((windowDays) => <button key={windowDays} type="button" onClick={() => setDays(windowDays)}
          aria-pressed={days === windowDays}
          className={`min-h-10 rounded-lg px-3 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-paprika ${days === windowDays ? 'bg-paprika text-white' : 'text-espresso hover:bg-oat'}`}>{windowDays} days</button>)}
      </div>
    </div>
    <div className="flex gap-3 rounded-2xl border border-herb/25 bg-herb/5 px-4 py-3 text-sm text-espresso" role="note">
      <Activity className="mt-0.5 h-4 w-4 shrink-0 text-herb" aria-hidden />
      <p><strong>QR engagement signals</strong> — visits and menu views. Not orders, footfall, or revenue. {data?.disclaimer}</p>
    </div>
    {!activeRestaurant ? <div className="rounded-3xl border border-border bg-surface p-8 text-sm text-text-muted">Select or create a restaurant first.</div>
      : isError ? <div role="alert" className="rounded-3xl border border-border bg-surface p-8 text-sm text-espresso">Analytics could not be loaded. <button type="button" onClick={() => refetch()} className="font-semibold text-paprika underline">Try again</button></div>
      : isLoading ? <div role="status" className="rounded-3xl border border-border bg-surface p-8 text-sm text-text-muted">Loading analytics…</div>
      : <>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {cards.map(({ label, value, icon: Icon }) => <section key={label} className="min-w-0 rounded-3xl border border-border bg-surface p-5">
            <div className="flex items-center justify-between gap-2 text-sm text-text-muted"><span>{label}</span><Icon className="h-4 w-4 text-paprika" aria-hidden /></div>
            <p className="mt-4 font-display text-3xl font-medium text-espresso">{number(value)}{label === 'Active tables' && <span className="ml-1 font-sans text-sm text-text-muted">of {number(activeRestaurant.table_count ?? 0)}</span>}</p>
          </section>)}
        </div>
        <section aria-labelledby="guest-engagement-heading" className="min-w-0 rounded-3xl border border-border bg-surface p-5 sm:p-6">
          <h2 id="guest-engagement-heading" className="font-display text-xl font-medium text-espresso">Guest engagement</h2>
          <p className="mt-1 text-xs text-text-muted">Daily QR visits and menu views, UTC · last {days} days</p>
          {hasActivity && series.length > 0 ? <div className="mt-7 overflow-x-auto pb-2">
            <div className="flex min-w-max items-end gap-1.5 sm:gap-2" role="img" aria-label={`Daily QR visits and menu views over ${days} days`}>
              {series.map((point) => {
                const total = point.qr_visits + point.menu_views;
                const isPeak = total > 0 && total === peak;
                const height = peak ? Math.max(total > 0 ? 5 : 0, Math.round(total / peak * 100)) : 0;
                return <div key={point.date} className="flex w-8 flex-col items-center gap-2 sm:w-10" title={`${point.date}: ${point.qr_visits} QR visits, ${point.menu_views} menu views, ${point.unique_sessions} unique sessions`}>
                  <span className="text-[10px] font-semibold text-text-muted">{total || ''}</span>
                  <div className="flex h-36 w-full items-end"><div className={`w-full rounded-t-lg ${isPeak ? 'bg-paprika' : 'bg-oat'}`} style={{ height: `${height}%` }} /></div>
                  <span className={`text-[10px] font-semibold ${isPeak ? 'text-paprika' : 'text-text-muted'}`}>{point.date.slice(5)}</span>
                </div>;
              })}
            </div>
          </div> : <div className="mt-6 rounded-2xl bg-porcelain px-5 py-12 text-center"><p className="font-semibold text-espresso">No guest activity yet</p><p className="mt-1 text-sm text-text-muted">Share a table QR code to start seeing visits and menu views here.</p></div>}
        </section>
        <section aria-labelledby="table-breakdown-heading" className="min-w-0 rounded-3xl border border-border bg-surface p-5 sm:p-6">
          <h2 id="table-breakdown-heading" className="font-display text-xl font-medium text-espresso">Per-table breakdown</h2>
          <p className="mt-1 text-xs text-text-muted">Engagement attributed to each table in this window.</p>
          {rows.length === 0 ? <p className="mt-6 rounded-2xl bg-porcelain p-6 text-sm text-text-muted">No guest activity yet.</p> : <div className="mt-5 overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead><tr className="border-b border-border text-xs font-semibold uppercase tracking-wide text-text-muted"><th scope="col" className="pb-3 pr-4">Table</th><th scope="col" className="pb-3 pr-4">Visits</th><th scope="col" className="pb-3 pr-4">Views</th><th scope="col" className="pb-3 pr-4">Sessions</th><th scope="col" className="pb-3">Share of visits</th></tr></thead>
              <tbody>{rows.map((row, index) => <tr key={`${row.table_id ?? 'general'}-${index}`} className="border-b border-border/70 last:border-0">
                <td className="py-4 pr-4 font-semibold text-espresso">{row.table_name}<span className="ml-2 font-normal text-text-muted">{row.section}{row.is_archived ? ' · Archived' : ''}</span>{index === 0 && maxVisits > 0 && <span className="ml-2 inline-block rounded-full bg-herb/10 px-2 py-0.5 text-[10px] font-bold text-herb">Most scanned</span>}</td>
                <td className="py-4 pr-4">{number(row.qr_visits)}</td><td className="py-4 pr-4">{number(row.menu_views)}</td><td className="py-4 pr-4">{number(row.unique_sessions)}</td>
                <td className="py-4"><div className="h-2 w-28 overflow-hidden rounded-full bg-oat" title={`${data?.total_qr_visits ? Math.round(row.qr_visits / data.total_qr_visits * 100) : 0}% of QR visits`}><div className="h-full rounded-full bg-paprika" style={{ width: `${data?.total_qr_visits ? Math.min(100, row.qr_visits / data.total_qr_visits * 100) : 0}%` }} /></div></td>
              </tr>)}</tbody>
            </table>
          </div>}
        </section>
      </>}
  </div>;
}

export default function AnalyticsPage() {
  return <ManagerShell><AnalyticsContent /></ManagerShell>;
}
