'use client';

import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Cpu, MessageSquare, Sparkles, TrendingUp } from 'lucide-react';
import { apiFetch, type AskPalateAnalyticsResponse } from '@/lib/api-client';

export function AskPalateTab({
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
    queryKey: ['analytics-ask-palate', restaurantId, days, dateFrom, dateTo],
    queryFn: ({ signal }) =>
      apiFetch<AskPalateAnalyticsResponse>(
        `/api/v1/restaurants/${restaurantId}/analytics/ask-palate?${qs.toString()}`,
        { signal }
      ),
  });

  if (isLoading) return <div role="status" className="rounded-3xl border border-border bg-surface p-8 text-sm text-text-muted">Loading Ask Palate telemetry…</div>;
  if (isError || !data) {
    return (
      <div role="alert" className="rounded-3xl border border-border bg-surface p-8 text-sm text-espresso">
        Could not load Ask Palate analytics.{' '}
        <button type="button" onClick={() => void refetch()} className="font-semibold text-paprika underline">
          Try again
        </button>
      </div>
    );
  }

  const totalTokens = data.prompt_tokens + data.completion_tokens;
  const estCostUsd = (data.estimated_cost_micros / 1_000_000).toFixed(4);
  const acceptPct = data.acceptance_rate_bps !== null ? `${(data.acceptance_rate_bps / 100).toFixed(1)}%` : '—';
  const convPct = data.conversion_rate_bps !== null ? `${(data.conversion_rate_bps / 100).toFixed(1)}%` : '—';

  return (
    <div className="space-y-5">
      <div role="note" className="flex items-start gap-3 rounded-2xl border border-[#F2A93B]/40 bg-[#F2A93B]/10 px-4 py-3 text-xs text-espresso">
        <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-[#B87710]" aria-hidden />
        <p><strong>AI telemetry &amp; cost transparency:</strong> Token usage and costs are recorded strictly from real configured Gemini/Groq provider responses. Queries are scrubbed of emails and phone numbers before storage.</p>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <div className="rounded-2xl border border-border bg-surface p-4">
          <div className="flex items-center justify-between text-xs font-semibold text-text-muted">
            <span>Conversation Turns</span>
            <MessageSquare className="h-4 w-4 text-[#B87710]" aria-hidden />
          </div>
          <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">{data.conversation_turns}</p>
          <p className="mt-1 text-xs text-text-muted">{data.unique_sessions} unique sessions</p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-4">
          <div className="flex items-center justify-between text-xs font-semibold text-text-muted">
            <span>Acceptance Rate</span>
            <Sparkles className="h-4 w-4 text-[#B87710]" aria-hidden />
          </div>
          <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">{acceptPct}</p>
          <p className="mt-1 text-xs text-text-muted">{data.recommendation_clicks} clicks · {data.shortlist_adds} shortlisted</p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-4">
          <div className="flex items-center justify-between text-xs font-semibold text-text-muted">
            <span>AI Order Conversion</span>
            <TrendingUp className="h-4 w-4 text-herb" aria-hidden />
          </div>
          <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">{data.order_conversions}</p>
          <p className="mt-1 text-xs text-text-muted">Rate: {convPct}</p>
        </div>
        <div className="rounded-2xl border border-border bg-surface p-4">
          <div className="flex items-center justify-between text-xs font-semibold text-text-muted">
            <span>AI Usage &amp; Cost</span>
            <Cpu className="h-4 w-4 text-[#B87710]" aria-hidden />
          </div>
          <p className="mt-2 font-display text-2xl font-medium text-espresso tabular-nums">${estCostUsd}</p>
          <p className="mt-1 text-xs text-text-muted">{totalTokens.toLocaleString()} tokens · {data.avg_latency_ms}ms avg</p>
        </div>
      </div>

      {data.conversation_turns === 0 ? (
        <div className="rounded-3xl border border-dashed border-border bg-porcelain px-6 py-12 text-center">
          <p className="font-semibold text-espresso">No Ask Palate conversations logged yet</p>
          <p className="mt-1 text-xs text-text-muted">Guest chats, dish recommendations, token costs, and verified conversions will appear here automatically.</p>
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-2">
          <section className="rounded-3xl border border-border bg-surface p-5">
            <h2 className="font-display text-lg font-medium text-espresso">Top Recommended Dishes</h2>
            <ul className="mt-3 space-y-2 text-sm">
              {data.top_recommended_dishes.map((d) => (
                <li key={d.item_id} className="flex justify-between border-b border-border/60 pb-2 last:border-0">
                  <span className="font-medium text-espresso">{d.item_name}</span>
                  <span className="font-semibold tabular-nums text-[#B87710]">{d.count}×</span>
                </li>
              ))}
              {data.top_recommended_dishes.length === 0 && <li className="text-xs text-text-muted">No recommendations served yet.</li>}
            </ul>
          </section>

          <section className="rounded-3xl border border-border bg-surface p-5">
            <h2 className="font-display text-lg font-medium text-espresso">Popular Guest Questions (Scrubbed)</h2>
            <ul className="mt-3 space-y-2 text-xs">
              {data.faq_clusters.map((f, idx) => (
                <li key={idx} className="flex justify-between gap-2 border-b border-border/60 pb-2 last:border-0">
                  <span className="text-espresso">&ldquo;{f.query}&rdquo;</span>
                  <span className="shrink-0 font-semibold tabular-nums text-text-muted">{f.count}×</span>
                </li>
              ))}
              {data.faq_clusters.length === 0 && <li className="text-text-muted">No FAQ patterns yet.</li>}
            </ul>
          </section>

          <section className="rounded-3xl border border-border bg-surface p-5">
            <h2 className="font-display text-lg font-medium text-espresso">Unfulfilled Requests</h2>
            <ul className="mt-3 space-y-2 text-xs">
              {data.unfulfilled_requests.map((u, idx) => (
                <li key={idx} className="flex justify-between gap-2 border-b border-border/60 pb-2 last:border-0">
                  <span className="text-espresso">{u.reason}</span>
                  <span className="shrink-0 font-semibold tabular-nums text-paprika">{u.count}</span>
                </li>
              ))}
              {data.unfulfilled_requests.length === 0 && <li className="text-text-muted">No unfulfilled requests recorded.</li>}
            </ul>
          </section>

          <section className="rounded-3xl border border-border bg-surface p-5">
            <h2 className="font-display text-lg font-medium text-espresso">Model Usage</h2>
            <ul className="mt-3 space-y-2 text-xs">
              {data.model_usage.map((m) => (
                <li key={m.model_name} className="flex items-center justify-between gap-2 border-b border-border/60 pb-2 last:border-0">
                  <div>
                    <p className="font-mono font-semibold text-espresso">{m.model_name}</p>
                    <p className="text-text-muted">{m.calls} calls · {(m.prompt_tokens + m.completion_tokens).toLocaleString()} tokens</p>
                  </div>
                  <span className="font-semibold tabular-nums text-espresso">${(m.estimated_cost_micros / 1_000_000).toFixed(4)}</span>
                </li>
              ))}
              {data.model_usage.length === 0 && <li className="text-text-muted">Only deterministic zero-token turns recorded.</li>}
            </ul>
          </section>
        </div>
      )}
    </div>
  );
}
