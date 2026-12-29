'use client';

import React, { useMemo, useState } from 'react';
import { BoundaryLink as Link } from '@/components/BoundaryLink';
import { useQuery } from '@tanstack/react-query';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  Circle,
  RefreshCw,
  UtensilsCrossed,
  WifiOff,
  X,
} from 'lucide-react';
import { CurrentOrdersPanel } from '@/components/CurrentOrdersPanel';
import { ManagerShell } from '@/components/ManagerShell';
import { SubscriptionSummaryCard } from '@/components/subscription/SubscriptionBits';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type ChangeSetRecordResponse,
  type IngestionJobResponse,
  type RestaurantAnalyticsSummaryResponse,
  type RevisionDetailResponse,
  type TableResponse,
} from '@/lib/api-client';

function formatShortDay(isoDate: string): string {
  const parsed = new Date(`${isoDate}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return isoDate.slice(5);
  return parsed.toLocaleDateString('en-US', { weekday: 'short', timeZone: 'UTC' });
}

function buildLast7Days(
  series: RestaurantAnalyticsSummaryResponse['daily_series']
): Array<{ date: string; label: string; total: number; qr: number; views: number }> {
  const byDate = new Map((series ?? []).map((pt) => [pt.date, pt]));
  const result: Array<{ date: string; label: string; total: number; qr: number; views: number }> =
    [];
  const now = new Date();
  for (let offset = 6; offset >= 0; offset -= 1) {
    const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() - offset));
    const key = d.toISOString().slice(0, 10);
    const point = byDate.get(key);
    const qr = point?.qr_visits ?? 0;
    const views = point?.menu_views ?? 0;
    result.push({
      date: key,
      label: formatShortDay(key),
      total: qr + views,
      qr,
      views,
    });
  }
  return result;
}

function OverviewContent() {
  const { activeRestaurant, activeMenu, menus, canManageMenus, refreshWorkspaces } = useAuth();
  const { notify } = useToast();

  const [menuModalOpen, setMenuModalOpen] = useState(false);
  const [newMenuName, setNewMenuName] = useState('Main Menu');
  const [menuError, setMenuError] = useState<string | null>(null);
  const [creatingMenu, setCreatingMenu] = useState(false);

  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;

  const analyticsQuery = useQuery({
    queryKey: ['analytics-summary', restId, 7],
    enabled: Boolean(restId),
    queryFn: ({ signal }) =>
      apiFetch<RestaurantAnalyticsSummaryResponse>(
        `/api/v1/restaurants/${restId}/analytics/summary?days=7`,
        { signal }
      ),
  });

  const tablesQuery = useQuery({
    queryKey: ['restaurant-tables', restId],
    enabled: Boolean(restId),
    queryFn: ({ signal }) =>
      apiFetch<TableResponse[]>(`/api/v1/restaurants/${restId}/tables`, { signal }),
  });

  const draftQuery = useQuery({
    queryKey: ['menu-draft', restId, menuId],
    enabled: Boolean(restId && menuId && activeMenu?.current_draft_revision_id),
    queryFn: ({ signal }) =>
      apiFetch<RevisionDetailResponse>(`/api/v1/restaurants/${restId}/menus/${menuId}/draft`, {
        signal,
      }),
  });

  const changeSetsQuery = useQuery({
    queryKey: ['change-sets', restId, menuId],
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<ChangeSetRecordResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets`,
        { signal }
      ),
  });

  const jobsQuery = useQuery({
    queryKey: ['ingestion-jobs', restId, menuId],
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<IngestionJobResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/ingestion-jobs`,
        { signal }
      ),
  });

  const hasError =
    analyticsQuery.isError ||
    tablesQuery.isError ||
    draftQuery.isError ||
    changeSetsQuery.isError ||
    jobsQuery.isError;

  const hasCachedOnError =
    (analyticsQuery.isError && analyticsQuery.data !== undefined) ||
    (tablesQuery.isError && tablesQuery.data !== undefined) ||
    (draftQuery.isError && draftQuery.data !== undefined);

  const isRetrying =
    analyticsQuery.isFetching ||
    tablesQuery.isFetching ||
    draftQuery.isFetching ||
    changeSetsQuery.isFetching ||
    jobsQuery.isFetching;

  const handleRetry = () => {
    void analyticsQuery.refetch();
    void tablesQuery.refetch();
    if (menuId && activeMenu?.current_draft_revision_id) void draftQuery.refetch();
    if (menuId) {
      void changeSetsQuery.refetch();
      void jobsQuery.refetch();
    }
  };

  const handleCreateMenu = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!restId) return;
    const trimmed = newMenuName.trim();
    if (!trimmed) {
      setMenuError('Enter a menu name.');
      return;
    }
    setMenuError(null);
    setCreatingMenu(true);
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/menus`, {
        method: 'POST',
        body: JSON.stringify({ name: trimmed }),
      });
      await refreshWorkspaces();
      setMenuModalOpen(false);
      setNewMenuName('Main Menu');
      notify('success', 'Menu created');
    } catch (err) {
      setMenuError(err instanceof ApiError ? err.message : 'Could not create menu.');
    } finally {
      setCreatingMenu(false);
    }
  };

  const days = useMemo(
    () => buildLast7Days(analyticsQuery.data?.daily_series ?? []),
    [analyticsQuery.data?.daily_series]
  );

  if (!activeRestaurant) return null;

  // Derived real menu signals
  const snapshot = draftQuery.data?.snapshot;
  const allItems = snapshot
    ? (snapshot.categories ?? []).flatMap((c) => [
        ...(c.items ?? []),
        ...(c.subcategories ?? []).flatMap((s) => s.items ?? []),
      ])
    : [];
  const activeItems = allItems.filter((i) => !i.is_archived);
  const unavailableCount = activeItems.filter((i) => i.availability === 'unavailable').length;
  const menuItemCount = draftQuery.data ? activeItems.length : (activeRestaurant.menu_item_count ?? 0);

  // Derived real table signals
  const tablesList = tablesQuery.data;
  const tableCount = tablesList ? tablesList.length : (activeRestaurant.table_count ?? 0);
  const activeQrCount = tablesList
    ? tablesList.filter((t) => t.status === 'active').length
    : (activeRestaurant.active_qr_count ?? 0);
  const inactiveQrTables = Math.max(0, tableCount - activeQrCount);

  // Derived real setup completion (3 steps)
  const isProfileComplete = Boolean(
    activeRestaurant.name?.trim() &&
      (activeRestaurant.city?.trim() ||
        activeRestaurant.address?.trim() ||
        activeRestaurant.phone?.trim())
  );
  const isMenuPublished =
    activeRestaurant.menu_publication_status === 'published' ||
    menus.some((m) => Boolean(m.current_published_revision_id));
  const hasDraftMenu =
    activeRestaurant.menu_publication_status === 'draft' ||
    menus.some((m) => Boolean(m.current_draft_revision_id));
  const isTablesReady = tableCount > 0;

  const setupSteps = [
    {
      id: 'profile',
      title: 'Add restaurant details',
      description: isProfileComplete
        ? [activeRestaurant.city, activeRestaurant.phone].filter(Boolean).join(' · ') ||
          'Profile details saved'
        : 'Add your city, locality, or contact number so guests can recognize you.',
      done: isProfileComplete,
      href: '/dashboard/profile',
      cta: isProfileComplete ? 'Review' : 'Complete profile',
    },
    {
      id: 'menu',
      title: 'Publish your menu',
      description: isMenuPublished
        ? `${menuItemCount} ${menuItemCount === 1 ? 'item' : 'items'} live for guests`
        : hasDraftMenu
          ? 'You have a draft menu ready to review and publish.'
          : 'Create or import a menu to go live.',
      done: isMenuPublished,
      href: hasDraftMenu ? '/dashboard/revisions' : canManageMenus ? '/dashboard/import' : '/dashboard/menu',
      cta: isMenuPublished ? 'Manage menu' : hasDraftMenu ? 'Publish menu' : 'Add menu',
    },
    {
      id: 'tables',
      title: 'Set up tables & QR codes',
      description: isTablesReady
        ? `${tableCount} ${tableCount === 1 ? 'table' : 'tables'} · ${activeQrCount} QR ready`
        : 'Add at least one dining table to generate guest QR codes.',
      done: isTablesReady,
      href: isTablesReady
        ? '/dashboard/tables'
        : `/dashboard/onboarding?step=tables&restaurantId=${activeRestaurant.id}`,
      cta: isTablesReady ? 'View tables' : 'Add tables',
    },
  ];

  const completedSteps = setupSteps.filter((s) => s.done).length;
  const isSetupIncomplete = completedSteps < 3 || !isMenuPublished;
  const progressPercent = Math.round((completedSteps / setupSteps.length) * 100);

  // Derived real attention signals (only shown when non-empty)
  const pendingChangesCount = (changeSetsQuery.data ?? [])
    .filter((cs) => !cs.applied)
    .reduce(
      (sum, cs) =>
        sum + (cs.change_set.changes ?? []).filter((c) => c.change_type !== 'unchanged_item').length,
      0
    );
  const needsReviewJobsCount = (jobsQuery.data ?? []).filter((j) =>
    ['needs_review', 'failed'].includes(j.status)
  ).length;

  const attentionItems: Array<{
    id: string;
    title: string;
    detail: string;
    href: string;
    cta: string;
  }> = [];

  if (pendingChangesCount > 0 && canManageMenus) {
    attentionItems.push({
      id: 'pending-changes',
      title: `${pendingChangesCount} pending menu ${pendingChangesCount === 1 ? 'change' : 'changes'}`,
      detail: 'Review and approve before publishing updates to guests.',
      href: '/dashboard/review',
      cta: 'Review',
    });
  }
  if (needsReviewJobsCount > 0 && canManageMenus) {
    attentionItems.push({
      id: 'ingestion-review',
      title: `${needsReviewJobsCount} menu ${needsReviewJobsCount === 1 ? 'import needs' : 'imports need'} review`,
      detail: 'Check extracted items and resolve any warnings.',
      href: '/dashboard/import',
      cta: 'Open import',
    });
  }
  if (unavailableCount > 0) {
    attentionItems.push({
      id: 'unavailable-items',
      title: `${unavailableCount} unavailable ${unavailableCount === 1 ? 'item' : 'items'}`,
      detail: 'Marked out of stock on your active menu.',
      href: '/dashboard/menu',
      cta: 'Update menu',
    });
  }
  if (inactiveQrTables > 0) {
    attentionItems.push({
      id: 'inactive-qr',
      title: `${inactiveQrTables} ${inactiveQrTables === 1 ? 'table' : 'tables'} without active QR`,
      detail: 'Activate tables so guests can scan and browse.',
      href: '/dashboard/tables',
      cta: 'Manage tables',
    });
  }

  const qrVisits = analyticsQuery.data?.total_qr_visits ?? 0;
  const menuViews = analyticsQuery.data?.total_menu_views ?? 0;
  const peakTotal = Math.max(0, ...days.map((d) => d.total));
  const hasAnyEngagement = peakTotal > 0;

  return (
    <div className="space-y-7">
      {/* Header */}
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <nav aria-label="Breadcrumb" className="mb-2 flex items-center gap-1.5 text-xs font-medium text-text-muted">
            <span>Manager</span>
            <ChevronRight className="h-3.5 w-3.5" aria-hidden />
            <span className="text-espresso">Overview</span>
          </nav>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
              Today at {activeRestaurant.name}
            </h1>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
                isMenuPublished ? 'bg-herb/15 text-herb' : 'bg-oat text-espresso'
              }`}
            >
              <span
                aria-hidden
                className={`h-1.5 w-1.5 rounded-full ${isMenuPublished ? 'bg-herb' : 'bg-text-muted'}`}
              />
              {isMenuPublished ? 'Live' : 'Draft'}
            </span>
            {hasCachedOnError && (
              <span className="inline-flex items-center gap-1 rounded-full border border-paprika/40 bg-paprika/5 px-2.5 py-0.5 text-[11px] font-semibold text-paprika">
                Cached · not current
              </span>
            )}
          </div>
          <p className="mt-1.5 text-sm text-text-muted sm:text-base">
            Welcome to your workspace.
          </p>
        </div>

        {canManageMenus && (
          <button
            type="button"
            onClick={() => {
              setMenuError(null);
              setMenuModalOpen(true);
            }}
            className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 self-start rounded-full border border-espresso/25 bg-surface px-5 py-2.5 text-sm font-semibold text-espresso transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso sm:self-auto"
          >
            <UtensilsCrossed className="h-4 w-4 text-text-muted" aria-hidden />
            New menu
          </button>
        )}
      </header>

      {/* Error / Offline banner (frame 20) */}
      {hasError && (
        <div
          role="alert"
          className="flex flex-col gap-3 rounded-2xl border border-paprika/40 bg-paprika/5 px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-start gap-3">
            <WifiOff className="mt-0.5 h-4 w-4 shrink-0 text-paprika" aria-hidden />
            <div>
              <p className="text-sm font-semibold text-espresso">
                {hasCachedOnError
                  ? 'Showing cached data — could not reach the server.'
                  : 'Could not load the latest workspace data.'}
              </p>
              <p className="mt-0.5 text-xs text-text-muted">
                Check your connection and retry to refresh live numbers.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleRetry}
            disabled={isRetrying}
            className="inline-flex min-h-10 shrink-0 items-center justify-center gap-2 self-start rounded-full bg-paprika px-4 text-xs font-semibold text-white transition hover:bg-paprika-dark disabled:opacity-60 sm:self-auto"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isRetrying ? 'animate-spin' : ''}`} aria-hidden />
            {isRetrying ? 'Retrying…' : 'Retry'}
          </button>
        </div>
      )}

      <SubscriptionSummaryCard />

      {/* Setup incomplete state (frames 18/19/26/28) */}
      {isSetupIncomplete && (
        <section
          aria-labelledby="setup-heading"
          className="rounded-3xl border border-border bg-surface p-6 sm:p-8"
        >
          <div className="flex flex-col gap-2 sm:flex-row sm:items-baseline sm:justify-between">
            <div>
              <h2
                id="setup-heading"
                className="font-display text-2xl font-medium tracking-tight text-espresso"
              >
                Get ready to publish
              </h2>
              <p className="mt-1 text-sm text-text-muted">
                Finish these steps so guests can scan and browse your menu.
              </p>
            </div>
            <p className="shrink-0 text-sm font-semibold text-herb">
              {completedSteps} of 3 complete
            </p>
          </div>

          {/* Left-to-right herb progress bar (fixes frame 18 mirror defect) */}
          <div
            role="progressbar"
            aria-valuenow={completedSteps}
            aria-valuemin={0}
            aria-valuemax={3}
            aria-label={`${completedSteps} of 3 setup steps complete`}
            className="mt-4 h-2.5 w-full overflow-hidden rounded-full bg-oat"
          >
            <div
              className="h-full rounded-full bg-herb transition-all duration-300"
              style={{ width: `${progressPercent}%` }}
            />
          </div>

          <ul className="mt-6 divide-y divide-border">
            {setupSteps.map((item) => (
              <li
                key={item.id}
                className="flex flex-col gap-3 py-4 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex items-start gap-3">
                  {item.done ? (
                    <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-herb" aria-hidden />
                  ) : (
                    <Circle className="mt-0.5 h-5 w-5 shrink-0 text-text-muted/60" aria-hidden />
                  )}
                  <div className="min-w-0">
                    <p
                      className={`text-sm font-semibold ${
                        item.done ? 'text-espresso/75' : 'text-espresso'
                      }`}
                    >
                      {item.title}
                    </p>
                    <p className="mt-0.5 text-xs text-text-muted">{item.description}</p>
                  </div>
                </div>
                <Link
                  href={item.href}
                  className={`inline-flex min-h-9 shrink-0 items-center justify-center gap-1 self-start rounded-full px-4 text-xs font-semibold transition sm:self-auto ${
                    item.done
                      ? 'border border-border bg-porcelain text-espresso hover:bg-oat'
                      : 'bg-paprika text-white hover:bg-paprika-dark'
                  }`}
                >
                  {item.cta}
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>

          <p className="mt-6 rounded-2xl bg-oat/70 px-4 py-3 text-xs font-medium text-text-muted">
            No orders yet. Publish your menu and set up table QR codes so guests can browse and
            place orders to your Kitchen Display.
          </p>
        </section>
      )}

      {/* 4 Real KPI Cards (frame 17 layout, real signals only) */}
      <section aria-label="Workspace metrics" className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
        <div className="rounded-2xl border border-border bg-surface p-5">
          <p className="text-xs font-semibold text-text-muted">QR visits</p>
          <p className="mt-2 font-display text-3xl font-medium tracking-tight text-espresso">
            {analyticsQuery.isLoading && !analyticsQuery.data ? '—' : qrVisits.toLocaleString()}
          </p>
          <p className="mt-1 text-xs text-text-muted">Last 7 days</p>
        </div>

        <div className="rounded-2xl border border-border bg-surface p-5">
          <p className="text-xs font-semibold text-text-muted">Menu views</p>
          <p className="mt-2 font-display text-3xl font-medium tracking-tight text-espresso">
            {analyticsQuery.isLoading && !analyticsQuery.data ? '—' : menuViews.toLocaleString()}
          </p>
          <p className="mt-1 text-xs text-text-muted">Last 7 days</p>
        </div>

        <div className="rounded-2xl border border-border bg-surface p-5">
          <p className="text-xs font-semibold text-text-muted">Tables</p>
          <p className="mt-2 font-display text-3xl font-medium tracking-tight text-espresso">
            {tablesQuery.isLoading && !tablesQuery.data ? '—' : tableCount}
          </p>
          <p className="mt-1 text-xs text-text-muted">
            {activeQrCount} QR ready
          </p>
        </div>

        <div className="rounded-2xl border border-border bg-surface p-5">
          <p className="text-xs font-semibold text-text-muted">Menu items</p>
          <p className="mt-2 font-display text-3xl font-medium tracking-tight text-espresso">
            {draftQuery.isLoading && !draftQuery.data ? '—' : menuItemCount}
          </p>
          <p className="mt-1 text-xs text-text-muted">
            {unavailableCount} unavailable
          </p>
        </div>
      </section>

      {/* Engagement chart + right column */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.6fr_1fr]">
        {/* Guest engagement bar chart from daily_series */}
        <section
          aria-labelledby="engagement-heading"
          className="rounded-3xl border border-border bg-surface p-6"
        >
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2
                id="engagement-heading"
                className="font-display text-xl font-medium tracking-tight text-espresso"
              >
                Guest engagement
              </h2>
              <p className="mt-0.5 text-xs text-text-muted">
                QR visits and menu views over the last 7 days
              </p>
            </div>
            <Link
              href="/dashboard/analytics"
              className="shrink-0 text-xs font-semibold text-paprika transition hover:text-paprika-dark"
            >
              Full analytics
            </Link>
          </div>

          {hasAnyEngagement ? (
            <div className="mt-8 grid grid-cols-7 items-end gap-2 sm:gap-3" role="img" aria-label="7-day guest engagement bar chart">
              {days.map((day) => {
                const isPeak = day.total === peakTotal && day.total > 0;
                const heightPct = peakTotal > 0 ? Math.max(10, Math.round((day.total / peakTotal) * 100)) : 8;
                return (
                  <div key={day.date} className="flex flex-col items-center gap-2">
                    <span className="text-[11px] font-semibold text-text-muted">
                      {day.total}
                    </span>
                    <div className="flex h-36 w-full items-end justify-center">
                      <div
                        title={`${day.date}: ${day.qr} QR visits, ${day.views} menu views`}
                        className={`w-full max-w-10 rounded-t-xl transition-all ${
                          isPeak ? 'bg-paprika' : 'bg-oat'
                        }`}
                        style={{ height: `${heightPct}%` }}
                      />
                    </div>
                    <span
                      className={`text-[11px] font-semibold ${
                        isPeak ? 'text-paprika' : 'text-text-muted'
                      }`}
                    >
                      {day.label}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="mt-6 flex flex-col items-center justify-center rounded-2xl bg-porcelain px-6 py-12 text-center">
              <p className="text-sm font-semibold text-espresso">No guest activity yet</p>
              <p className="mt-1 max-w-xs text-xs text-text-muted">
                Share a table QR code to start seeing visits and menu views here.
              </p>
            </div>
          )}
        </section>

        {/* Right column: Needs attention (hidden if empty) + Kitchen quick card */}
        <div className="space-y-5">
          {attentionItems.length > 0 && (
            <section
              aria-labelledby="attention-heading"
              className="rounded-3xl border border-border bg-surface p-6"
            >
              <div className="flex items-center gap-2">
                <AlertCircle className="h-4 w-4 text-paprika" aria-hidden />
                <h2
                  id="attention-heading"
                  className="font-display text-xl font-medium tracking-tight text-espresso"
                >
                  Needs attention
                </h2>
              </div>
              <ul className="mt-4 divide-y divide-border">
                {attentionItems.map((item) => (
                  <li key={item.id} className="flex items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-espresso">{item.title}</p>
                      <p className="mt-0.5 text-xs text-text-muted">{item.detail}</p>
                    </div>
                    <Link
                      href={item.href}
                      className="shrink-0 text-xs font-semibold text-paprika transition hover:text-paprika-dark"
                    >
                      {item.cta}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section
            aria-labelledby="kitchen-access-heading"
            className="rounded-3xl border border-border bg-oat/55 p-6"
          >
            <h2
              id="kitchen-access-heading"
              className="font-display text-xl font-medium tracking-tight text-espresso"
            >
              Kitchen Display
            </h2>
            <p className="mt-2 text-sm leading-6 text-text-muted">
              Guest orders go directly to your Kitchen Display. Add or manage scoped Kitchen
              Manager accounts in Staff.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              <Link
                href="/dashboard/orders"
                className="inline-flex min-h-9 items-center gap-1 rounded-full bg-paprika px-4 text-xs font-semibold text-white transition hover:bg-paprika-dark"
              >
                Open Live orders
                <ArrowRight className="h-3.5 w-3.5" aria-hidden />
              </Link>
              <Link
                href="/dashboard/staff"
                className="inline-flex min-h-9 items-center rounded-full border border-border bg-surface px-4 text-xs font-semibold text-espresso transition hover:bg-oat"
              >
                Manage Staff
              </Link>
            </div>
          </section>
        </div>
      </div>

      {/* Live Current Orders synced with Kitchen Display */}
      <CurrentOrdersPanel restaurantId={activeRestaurant.id} />

      {/* Create Menu modal (Modern Gastronomy, zero Carbon) */}
      {menuModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Create Menu"
          className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/40 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md rounded-3xl border border-border bg-surface p-6 shadow-xl">
            <div className="flex items-center justify-between gap-4">
              <h2 className="font-display text-2xl font-medium text-espresso">Create Menu</h2>
              <button
                type="button"
                aria-label="Close modal"
                onClick={() => setMenuModalOpen(false)}
                className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted transition hover:bg-oat hover:text-espresso"
              >
                <X className="h-4 w-4" aria-hidden />
              </button>
            </div>
            <form onSubmit={handleCreateMenu} className="mt-5 space-y-4">
              <div>
                <label
                  htmlFor="new-menu-name"
                  className="mb-2 block text-sm font-semibold text-espresso"
                >
                  Menu Name
                </label>
                <input
                  id="new-menu-name"
                  type="text"
                  autoFocus
                  value={newMenuName}
                  onChange={(e) => {
                    setNewMenuName(e.target.value);
                    if (menuError) setMenuError(null);
                  }}
                  placeholder="e.g. Main Menu"
                  className="min-h-12 w-full rounded-xl border border-border bg-porcelain px-4 py-3 text-base text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                />
                {menuError && (
                  <p role="alert" className="mt-2 text-xs font-medium text-paprika">
                    {menuError}
                  </p>
                )}
              </div>
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setMenuModalOpen(false)}
                  className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-text-muted transition hover:bg-oat hover:text-espresso"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creatingMenu}
                  className="inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-sm font-semibold text-white transition hover:bg-paprika-dark disabled:opacity-60"
                >
                  {creatingMenu ? 'Creating…' : 'Create'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

export default function DashboardOverviewPage() {
  return (
    <ManagerShell>
      <OverviewContent />
    </ManagerShell>
  );
}
