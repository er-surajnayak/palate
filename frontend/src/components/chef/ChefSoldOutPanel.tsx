'use client';

import React, { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, CheckCircle2, RefreshCw, Search, UtensilsCrossed } from 'lucide-react';
import { ApiError, apiFetch } from '@/lib/api-client';

/**
 * K17 — Kitchen Manager sold-out surface.
 *
 * Self-contained panel (own fetch/toggle/search state) so chef/page.tsx only
 * needs one import + one element; keeps merge friction with the K12 sound
 * work on the same page to a minimum. Data is the price-free chef menu
 * projection; toggling reuses the scoped availability publish service via
 * the chef-scoped endpoint, so guests/manager see the change immediately.
 */

export type ChefMenuAvailability = 'unknown' | 'available' | 'unavailable' | 'seasonal';

export interface ChefMenuItem {
  menu_id: string;
  item_id: string;
  name: string;
  category_name: string | null;
  availability: ChefMenuAvailability;
}

interface ChefSoldOutPanelProps {
  restaurantId: string;
  onNotify?: (kind: 'success' | 'error', title: string, subtitle?: string) => void;
}

export function ChefSoldOutPanel({ restaurantId, onNotify }: ChefSoldOutPanelProps) {
  const queryClient = useQueryClient();
  const [query, setQuery] = useState('');
  const [busyItemId, setBusyItemId] = useState<string | null>(null);

  const itemsQuery = useQuery({
    queryKey: ['chef-menu-items', restaurantId],
    enabled: Boolean(restaurantId),
    queryFn: ({ signal }) =>
      apiFetch<ChefMenuItem[]>(`/api/v1/chef/restaurants/${restaurantId}/menu-items`, {
        signal,
      }),
  });
  // Defensive: a malformed payload must degrade to the empty state, never
  // crash the whole KDS page (mocked catch-all fixtures return {}).
  const items = useMemo(
    () => (Array.isArray(itemsQuery.data) ? itemsQuery.data : []),
    [itemsQuery.data]
  );
  const loading = itemsQuery.isLoading;
  const loadError = itemsQuery.isError
    ? itemsQuery.error instanceof ApiError
      ? itemsQuery.error.message
      : 'Unable to load menu dishes. Please try again.'
    : null;
  const load = () => itemsQuery.refetch();

  const soldOutCount = useMemo(
    () => items.filter((item) => item.availability === 'unavailable').length,
    [items]
  );

  const visibleItems = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const filtered = needle
      ? items.filter(
          (item) =>
            item.name.toLowerCase().includes(needle) ||
            (item.category_name ?? '').toLowerCase().includes(needle)
        )
      : items;
    // Sold-out dishes first so the kitchen can flip them back quickly.
    return [...filtered].sort((a, b) => {
      const rank = (item: ChefMenuItem) => (item.availability === 'unavailable' ? 0 : 1);
      return rank(a) - rank(b) || a.name.localeCompare(b.name);
    });
  }, [items, query]);

  const handleToggle = async (item: ChefMenuItem) => {
    const next = item.availability === 'unavailable' ? 'available' : 'unavailable';
    setBusyItemId(item.item_id);
    try {
      await apiFetch(
        `/api/v1/chef/restaurants/${restaurantId}/menus/${item.menu_id}/availability/publish`,
        {
          method: 'POST',
          body: JSON.stringify({
            updates: [{ item_id: item.item_id, availability: next }],
          }),
        }
      );
      queryClient.setQueryData<ChefMenuItem[]>(
        ['chef-menu-items', restaurantId],
        (prev) =>
          (Array.isArray(prev) ? prev : []).map((entry) =>
            entry.menu_id === item.menu_id && entry.item_id === item.item_id
              ? { ...entry, availability: next }
              : entry
          )
      );
      onNotify?.(
        'success',
        next === 'unavailable' ? `${item.name} marked sold out` : `${item.name} marked available`
      );
    } catch (err) {
      onNotify?.(
        'error',
        'Could not update dish',
        err instanceof ApiError ? err.message : 'Please try again.'
      );
      void load();
    } finally {
      setBusyItemId(null);
    }
  };

  return (
    <section
      aria-label="Menu sold out"
      className="mt-6 rounded-2xl border border-border bg-surface p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 font-display text-lg font-semibold text-espresso">
            <UtensilsCrossed size={18} strokeWidth={2} aria-hidden />
            Menu · Sold out
          </h2>
          <p className="mt-0.5 text-xs font-medium text-text-muted">
            {items.length} published dishes · {soldOutCount} sold out. Guests see changes
            immediately.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-border bg-porcelain px-3 text-xs font-semibold text-espresso transition hover:bg-oat"
        >
          <RefreshCw size={14} strokeWidth={2.2} aria-hidden />
          Refresh
        </button>
      </div>

      <div className="relative mt-4">
        <Search
          size={16}
          strokeWidth={2.2}
          aria-hidden
          className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-text-muted"
        />
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search dishes…"
          aria-label="Search dishes"
          className="min-h-10 w-full rounded-full border border-border bg-porcelain py-2 pl-9 pr-4 text-sm text-espresso outline-none transition placeholder:text-text-muted focus:border-paprika/50"
        />
      </div>

      {loading ? (
        <p className="py-8 text-center text-sm font-medium text-text-muted" aria-busy="true">
          Loading dishes…
        </p>
      ) : loadError ? (
        <div
          role="alert"
          className="mt-4 flex items-center gap-2 rounded-xl bg-paprika/10 px-4 py-3 text-sm font-medium text-paprika"
        >
          <AlertCircle size={16} strokeWidth={2.2} aria-hidden />
          <span>{loadError}</span>
        </div>
      ) : visibleItems.length === 0 ? (
        <p className="py-8 text-center text-sm font-medium text-text-muted">
          {items.length === 0
            ? 'No published menu yet. Ask your manager to publish the menu first.'
            : 'No dishes match your search.'}
        </p>
      ) : (
        <ul className="mt-4 grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
          {visibleItems.map((item) => {
            const isSoldOut = item.availability === 'unavailable';
            const isBusy = busyItemId === item.item_id;
            return (
              <li
                key={`${item.menu_id}:${item.item_id}`}
                className={`flex items-center justify-between gap-3 rounded-2xl border p-3.5 transition ${
                  isSoldOut ? 'border-border/80 bg-oat/25' : 'border-border bg-porcelain'
                }`}
              >
                <div className="min-w-0">
                  <p
                    className={`truncate text-sm font-semibold ${
                      isSoldOut ? 'text-text-muted line-through' : 'text-espresso'
                    }`}
                  >
                    {item.name}
                  </p>
                  <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] font-medium text-text-muted">
                    {item.category_name && <span>{item.category_name}</span>}
                    {isSoldOut ? (
                      <span className="rounded-full bg-paprika/15 px-2 py-0.5 text-[10px] font-bold text-paprika">
                        Sold out
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-herb/15 px-2 py-0.5 text-[10px] font-bold text-herb">
                        <CheckCircle2 size={11} strokeWidth={2.4} aria-hidden />
                        Available
                      </span>
                    )}
                  </p>
                </div>
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => void handleToggle(item)}
                  aria-label={
                    isSoldOut ? `Mark ${item.name} available` : `Mark ${item.name} sold out`
                  }
                  className={`inline-flex min-h-9 shrink-0 items-center rounded-full px-3.5 text-xs font-semibold transition disabled:opacity-60 ${
                    isSoldOut
                      ? 'bg-herb/15 text-herb hover:bg-herb/25'
                      : 'border border-border bg-surface text-text-muted hover:border-paprika/40 hover:text-paprika'
                  }`}
                >
                  {isBusy ? 'Updating…' : isSoldOut ? 'Mark Available' : 'Mark Sold Out'}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
