'use client';

import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CalendarClock, Download, Loader2, Play, Sparkles, Trash2 } from 'lucide-react';
import {
  ApiError,
  apiFetch,
  apiFetchBlob,
  type AiBusinessInsightsResponse,
  type DemandForecastResponse,
  type MenuEngineeringResponse,
  type ScheduledReportConfigResponse,
} from '@/lib/api-client';
import { useToast } from '@/context/ToastContext';
import { formatReceiptMinor, parseCurrencyToMinor } from '@/components/billing/billing-utils';

const QUADRANT_LABELS: Record<string, { label: string; cls: string }> = {
  star: { label: 'Star', cls: 'bg-herb/15 text-herb border-herb/30' },
  plowhorse: { label: 'Plowhorse', cls: 'bg-oat text-espresso border-border' },
  puzzle: { label: 'Puzzle', cls: 'bg-[#F2A93B]/15 text-[#9B6308] border-[#F2A93B]/40' },
  dog: { label: 'Dog', cls: 'bg-paprika/10 text-paprika-dark border-paprika/30' },
  unclassified: { label: 'Uncosted', cls: 'bg-porcelain text-text-muted border-border' },
};

export function ReportsBiTab({
  restaurantId,
  days,
  dateFrom,
  dateTo,
  currency = 'INR',
}: {
  restaurantId: string;
  days: number;
  dateFrom?: string;
  dateTo?: string;
  currency?: string;
}) {
  const queryClient = useQueryClient();
  const { notify } = useToast();
  const rangeQs = new URLSearchParams({ days: String(days) });
  if (dateFrom) rangeQs.set('date_from', dateFrom);
  if (dateTo) rangeQs.set('date_to', dateTo);

  const engQuery = useQuery({
    queryKey: ['bi-menu-engineering', restaurantId, days, dateFrom, dateTo],
    queryFn: ({ signal }) =>
      apiFetch<MenuEngineeringResponse>(
        `/api/v1/restaurants/${restaurantId}/analytics/menu-engineering?${rangeQs.toString()}`,
        { signal }
      ),
  });

  const forecastQuery = useQuery({
    queryKey: ['bi-forecast', restaurantId],
    queryFn: ({ signal }) =>
      apiFetch<DemandForecastResponse>(`/api/v1/restaurants/${restaurantId}/analytics/forecast?horizon_days=7`, { signal }),
  });

  const schedQuery = useQuery({
    queryKey: ['bi-scheduled-reports', restaurantId],
    queryFn: ({ signal }) =>
      apiFetch<ScheduledReportConfigResponse[]>(`/api/v1/restaurants/${restaurantId}/analytics/scheduled-reports`, { signal }),
  });

  const [costDrafts, setCostDrafts] = useState<Record<string, string>>({});
  const [savingCostId, setSavingCostId] = useState<string | null>(null);
  const [insights, setInsights] = useState<AiBusinessInsightsResponse | null>(null);
  const [insightsLoading, setInsightsLoading] = useState(false);

  const [exportCat, setExportCat] = useState<'revenue' | 'items' | 'tables' | 'bills'>('revenue');
  const [exportFmt, setExportFmt] = useState<'csv' | 'xlsx' | 'pdf'>('csv');
  const [exporting, setExporting] = useState(false);

  const [schedName, setSchedName] = useState('');
  const [schedCat, setSchedCat] = useState<'revenue' | 'items' | 'tables' | 'bills'>('revenue');
  const [schedFmt, setSchedFmt] = useState<'csv' | 'xlsx' | 'pdf'>('csv');
  const [schedCadence, setSchedCadence] = useState<'daily' | 'weekly' | 'monthly'>('weekly');
  const [creatingSched, setCreatingSched] = useState(false);

  const handleSaveCost = async (itemId: string, itemName: string) => {
    const raw = costDrafts[itemId] ?? '';
    const minor = parseCurrencyToMinor(raw, currency);
    if (minor === null || minor < 0) {
      notify('error', 'Enter a valid ingredient cost');
      return;
    }
    setSavingCostId(itemId);
    try {
      await apiFetch(`/api/v1/restaurants/${restaurantId}/analytics/dish-costs/${encodeURIComponent(itemId)}`, {
        method: 'PUT',
        body: JSON.stringify({ item_name: itemName, ingredient_cost_minor: minor }),
      });
      await queryClient.invalidateQueries({ queryKey: ['bi-menu-engineering', restaurantId] });
      notify('success', `Saved ingredient cost for ${itemName}`);
    } catch (err) {
      notify('error', 'Could not save dish cost', err instanceof ApiError ? err.message : undefined);
    } finally {
      setSavingCostId(null);
    }
  };

  const handleGenerateInsights = async () => {
    setInsightsLoading(true);
    try {
      const res = await apiFetch<AiBusinessInsightsResponse>(
        `/api/v1/restaurants/${restaurantId}/analytics/ai-insights`,
        {
          method: 'POST',
          body: JSON.stringify({ days, date_from: dateFrom, date_to: dateTo }),
        }
      );
      setInsights(res);
    } catch (err) {
      notify('error', 'Could not generate insights', err instanceof ApiError ? err.message : undefined);
    } finally {
      setInsightsLoading(false);
    }
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      const exportQs = new URLSearchParams({ category: exportCat, format: exportFmt, days: String(days) });
      if (dateFrom) exportQs.set('date_from', dateFrom);
      if (dateTo) exportQs.set('date_to', dateTo);
      const blob = await apiFetchBlob(
        `/api/v1/restaurants/${restaurantId}/analytics/export?${exportQs.toString()}`
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `palate-${exportCat}-${days}d.${exportFmt}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      notify('success', `Downloaded ${exportCat.toUpperCase()} (${exportFmt.toUpperCase()})`);
    } catch (err) {
      notify('error', 'Export failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setExporting(false);
    }
  };

  const handleCreateSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (schedName.trim().length < 2) {
      notify('error', 'Enter a schedule name');
      return;
    }
    setCreatingSched(true);
    try {
      await apiFetch(`/api/v1/restaurants/${restaurantId}/analytics/scheduled-reports`, {
        method: 'POST',
        body: JSON.stringify({
          name: schedName.trim(),
          report_category: schedCat,
          export_format: schedFmt,
          cadence: schedCadence,
          window_days: schedCadence === 'daily' ? 1 : schedCadence === 'weekly' ? 7 : 30,
        }),
      });
      setSchedName('');
      await queryClient.invalidateQueries({ queryKey: ['bi-scheduled-reports', restaurantId] });
      notify('success', 'Scheduled report saved (in-app archive)');
    } catch (err) {
      notify('error', 'Could not create schedule', err instanceof ApiError ? err.message : undefined);
    } finally {
      setCreatingSched(false);
    }
  };

  const eng = engQuery.data;
  const fc = forecastQuery.data;
  const schedules = schedQuery.data ?? [];

  return (
    <div className="space-y-6">
      {/* Grounded AI Business Insights */}
      <section className="rounded-3xl border border-[#F2A93B]/35 bg-surface p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 font-display text-xl font-medium text-espresso">
              <Sparkles className="h-5 w-5 text-[#B87710]" aria-hidden />
              Grounded AI Business Insights
            </h2>
            <p className="mt-1 text-xs text-text-muted">Reuses Palate&apos;s configured Gemini/Groq provider grounded strictly in SQL analytics.</p>
          </div>
          <button
            type="button"
            disabled={insightsLoading}
            onClick={() => void handleGenerateInsights()}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-full bg-espresso px-5 text-xs font-semibold text-white hover:bg-paprika disabled:opacity-60"
          >
            {insightsLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : <Sparkles className="h-3.5 w-3.5 text-[#F2A93B]" aria-hidden />}
            Generate Insights
          </button>
        </div>

        {insights && (
          <div className="mt-4 space-y-4 rounded-2xl bg-porcelain p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold text-espresso">{insights.summary}</p>
              <span className="rounded-full border border-[#F2A93B]/40 bg-[#F2A93B]/15 px-2.5 py-0.5 text-[10px] font-bold uppercase text-[#9B6308]">
                {insights.source === 'ai_grounded' ? insights.model_name || 'AI Grounded' : 'Deterministic Fallback'}
              </span>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-text-muted">Verified Observations</p>
                <ul className="space-y-1.5 text-xs text-espresso">
                  {insights.observations.map((o, i) => (
                    <li key={i} className="rounded-lg bg-white px-3 py-2">
                      {o.statement} <span className="font-mono text-[10px] text-text-muted">({o.metric_key}={o.metric_value})</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-text-muted">Recommendations</p>
                <ul className="space-y-1.5 text-xs text-espresso">
                  {insights.recommendations.map((r, i) => (
                    <li key={i} className="rounded-lg bg-white px-3 py-2">
                      <span className="font-semibold">{r.title}</span>
                      <p className="mt-0.5 text-text-muted">{r.rationale}</p>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
            <p className="text-[11px] text-text-muted">{insights.disclaimer}</p>
          </div>
        )}
      </section>

      {/* Menu Engineering & Dish Costing */}
      <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
        <h2 className="font-display text-xl font-medium text-espresso">Menu Engineering &amp; Margin Analysis</h2>
        {eng?.empty_cost_notice && (
          <div role="note" className="mt-3 rounded-xl border border-paprika/30 bg-paprika/8 px-4 py-2.5 text-xs font-semibold text-paprika-dark">
            {eng.empty_cost_notice}
          </div>
        )}
        {eng && (
          <>
            <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
              {(['star', 'plowhorse', 'puzzle', 'dog'] as const).map((q) => (
                <div key={q} className={`rounded-2xl border px-3.5 py-2.5 ${QUADRANT_LABELS[q].cls}`}>
                  <p className="text-[11px] font-bold uppercase tracking-wide">{QUADRANT_LABELS[q].label}s</p>
                  <p className="mt-1 font-display text-2xl font-medium tabular-nums">{eng.quadrant_counts[q]}</p>
                </div>
              ))}
            </div>
            {eng.items.length === 0 ? (
              <p className="mt-5 rounded-2xl bg-porcelain p-6 text-center text-xs text-text-muted">No sold dishes in this period to analyze.</p>
            ) : (
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[740px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-border font-semibold uppercase tracking-wide text-text-muted">
                      <th className="pb-2.5 pr-4">Dish</th>
                      <th className="pb-2.5 pr-4 text-right">Sold</th>
                      <th className="pb-2.5 pr-4 text-right">Avg Price</th>
                      <th className="pb-2.5 pr-4">Ingredient Cost</th>
                      <th className="pb-2.5 pr-4 text-right">Unit Margin</th>
                      <th className="pb-2.5">Quadrant</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {eng.items.map((it) => {
                      const qMeta = QUADRANT_LABELS[it.quadrant] ?? QUADRANT_LABELS.unclassified;
                      return (
                        <tr key={it.item_id}>
                          <td className="py-2.5 pr-4 font-semibold text-espresso">{it.item_name}</td>
                          <td className="py-2.5 pr-4 text-right tabular-nums">{it.quantity_sold}</td>
                          <td className="py-2.5 pr-4 text-right tabular-nums">{formatReceiptMinor(it.avg_unit_price_minor, currency)}</td>
                          <td className="py-2.5 pr-4">
                            <div className="flex items-center gap-1.5">
                              <input
                                type="text"
                                inputMode="decimal"
                                placeholder={it.ingredient_cost_minor !== null ? String(it.ingredient_cost_minor / 100) : '0.00'}
                                value={costDrafts[it.item_id] ?? ''}
                                onChange={(e) => setCostDrafts((prev) => ({ ...prev, [it.item_id]: e.target.value }))}
                                className="w-24 rounded-lg border border-border bg-porcelain px-2 py-1 text-xs tabular-nums"
                              />
                              <button
                                type="button"
                                disabled={savingCostId === it.item_id}
                                onClick={() => void handleSaveCost(it.item_id, it.item_name)}
                                className="rounded-full border border-border bg-white px-2.5 py-1 text-[11px] font-semibold text-espresso hover:bg-oat"
                              >
                                Save
                              </button>
                            </div>
                          </td>
                          <td className="py-2.5 pr-4 text-right tabular-nums">
                            {it.unit_margin_minor !== null ? formatReceiptMinor(it.unit_margin_minor, currency) : '—'}
                          </td>
                          <td className="py-2.5">
                            <span className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-bold ${qMeta.cls}`}>
                              {qMeta.label}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </section>

      {/* Deterministic Demand Forecasting */}
      <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
        <h2 className="font-display text-xl font-medium text-espresso">Demand Forecast (Deterministic)</h2>
        {fc && !fc.eligible ? (
          <div className="mt-3 rounded-2xl border border-dashed border-border bg-porcelain p-5 text-xs text-espresso">
            <p className="font-semibold">More history needed ({fc.history_days} / {fc.min_required_days} days)</p>
            <p className="mt-1 text-text-muted">{fc.limitations[0]}</p>
          </div>
        ) : fc && (
          <div className="mt-4 space-y-3">
            <p className="text-xs text-text-muted">Confidence: <strong className="uppercase text-espresso">{fc.confidence}</strong> · Based on {fc.history_days} days of order history (estimates only, not actual sales).</p>
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-7">
              {fc.forecast_days.map((d) => (
                <div key={d.date} className="rounded-2xl border border-border bg-porcelain p-3 text-center">
                  <p className="text-[11px] font-bold text-text-muted">{d.weekday}</p>
                  <p className="text-[10px] text-text-muted">{d.date.slice(5)}</p>
                  <p className="mt-2 font-display text-2xl font-medium text-espresso tabular-nums">{d.expected_orders}</p>
                  <p className="text-[10px] text-text-muted">range {d.low_orders}–{d.high_orders}</p>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Downloadable & Scheduled Reports */}
      <section className="grid gap-5 lg:grid-cols-2">
        <div className="space-y-4 rounded-3xl border border-border bg-surface p-5">
          <div>
            <h2 className="font-display text-lg font-medium text-espresso">Downloadable Reports</h2>
            <p className="text-xs text-text-muted">Export real SQL reports in CSV, XLSX, or A4 PDF.</p>
          </div>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <label className="font-semibold text-espresso">
              Category
              <select value={exportCat} onChange={(e) => setExportCat(e.target.value as typeof exportCat)} className="mt-1 min-h-10 w-full rounded-xl border border-border bg-porcelain px-3">
                <option value="revenue">Revenue</option>
                <option value="items">Items / Dishes</option>
                <option value="tables">Tables</option>
                <option value="bills">Bills</option>
              </select>
            </label>
            <label className="font-semibold text-espresso">
              Format
              <select value={exportFmt} onChange={(e) => setExportFmt(e.target.value as typeof exportFmt)} className="mt-1 min-h-10 w-full rounded-xl border border-border bg-porcelain px-3 uppercase">
                <option value="csv">CSV</option>
                <option value="xlsx">Excel (XLSX)</option>
                <option value="pdf">PDF</option>
              </select>
            </label>
          </div>
          <button
            type="button"
            disabled={exporting}
            onClick={() => void handleExport()}
            className="inline-flex min-h-10 items-center gap-2 rounded-full bg-paprika px-5 text-xs font-semibold text-white hover:bg-paprika-dark disabled:opacity-60"
          >
            {exporting ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : <Download className="h-3.5 w-3.5" aria-hidden />}
            Download Report
          </button>
        </div>

        <div className="space-y-4 rounded-3xl border border-border bg-surface p-5">
          <div>
            <h2 className="flex items-center gap-2 font-display text-lg font-medium text-espresso">
              <CalendarClock className="h-4 w-4 text-paprika" aria-hidden />
              Scheduled Reports
            </h2>
            <p className="text-xs text-text-muted">In-app execution archive (no paid email provider enabled).</p>
          </div>
          <form onSubmit={(e) => void handleCreateSchedule(e)} className="flex flex-wrap gap-2 text-xs">
            <input type="text" value={schedName} onChange={(e) => setSchedName(e.target.value)} placeholder="Weekly Revenue Summary" className="min-h-9 flex-1 rounded-xl border border-border bg-porcelain px-3" />
            <select value={schedCat} onChange={(e) => setSchedCat(e.target.value as typeof schedCat)} className="min-h-9 rounded-xl border border-border bg-porcelain px-2">
              <option value="revenue">Revenue</option>
              <option value="items">Items</option>
              <option value="tables">Tables</option>
              <option value="bills">Bills</option>
            </select>
            <select value={schedFmt} onChange={(e) => setSchedFmt(e.target.value as typeof schedFmt)} className="min-h-9 rounded-xl border border-border bg-porcelain px-2 uppercase">
              <option value="csv">CSV</option>
              <option value="xlsx">XLSX</option>
              <option value="pdf">PDF</option>
            </select>
            <select value={schedCadence} onChange={(e) => setSchedCadence(e.target.value as typeof schedCadence)} className="min-h-9 rounded-xl border border-border bg-porcelain px-2">
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
            </select>
            <button type="submit" disabled={creatingSched} className="min-h-9 rounded-full bg-espresso px-4 font-semibold text-white hover:bg-paprika">
              Add
            </button>
          </form>

          {schedules.length === 0 ? (
            <p className="text-xs text-text-muted">No scheduled reports configured yet.</p>
          ) : (
            <ul className="space-y-2 text-xs">
              {schedules.map((s) => (
                <li key={s.id} className="flex items-center justify-between gap-2 rounded-xl border border-border bg-porcelain px-3 py-2">
                  <div className="min-w-0">
                    <p className="truncate font-semibold text-espresso">{s.name}</p>
                    <p className="text-[11px] text-text-muted">{s.cadence} · {s.report_category} · {s.export_format.toUpperCase()} {s.last_run_at ? `· Last run ${new Date(s.last_run_at).toLocaleDateString()}` : ''}</p>
                  </div>
                  <div className="flex shrink-0 gap-1">
                    <button
                      type="button"
                      aria-label={`Run ${s.name} now`}
                      onClick={async () => {
                        await apiFetch(`/api/v1/restaurants/${restaurantId}/analytics/scheduled-reports/${s.id}/run-now`, { method: 'POST' });
                        await queryClient.invalidateQueries({ queryKey: ['bi-scheduled-reports', restaurantId] });
                        notify('success', `Executed ${s.name}`);
                      }}
                      className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-border bg-white text-espresso hover:bg-oat"
                    >
                      <Play className="h-3 w-3" aria-hidden />
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete ${s.name}`}
                      onClick={async () => {
                        await apiFetch(`/api/v1/restaurants/${restaurantId}/analytics/scheduled-reports/${s.id}`, { method: 'DELETE' });
                        await queryClient.invalidateQueries({ queryKey: ['bi-scheduled-reports', restaurantId] });
                      }}
                      className="inline-flex h-7 w-7 items-center justify-center rounded-full text-text-muted hover:bg-paprika/10 hover:text-paprika"
                    >
                      <Trash2 className="h-3 w-3" aria-hidden />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </div>
  );
}
