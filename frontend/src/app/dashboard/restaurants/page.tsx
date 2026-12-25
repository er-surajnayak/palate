'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ChevronRight, Plus, Store } from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import { API_BASE_URL, type RestaurantResponse } from '@/lib/api-client';

/**
 * D3 restaurant portfolio + empty state (Figma frames 13/14/22).
 * Standalone Modern Gastronomy screen: the dashboard layout bypasses the
 * Carbon AppShell for this route, so this page renders its own top bar.
 * "Add a restaurant" links to /dashboard/onboarding (Antigravity's D3 slice).
 */

function formatMeta(r: RestaurantResponse): string {
  const location =
    [r.city, r.country].filter(Boolean).join(', ') || r.address?.trim() || '';
  const tables =
    typeof r.table_count === 'number'
      ? `${r.table_count} ${r.table_count === 1 ? 'table' : 'tables'}`
      : '';
  return [location, tables].filter(Boolean).join(' · ');
}

function publicationLabel(status: string | null | undefined): string | null {
  if (status === 'published') return 'Published';
  if (status === 'draft') return 'Draft';
  if (status === 'none') return 'No menu yet';
  return null;
}

function TopBar({ onSignOut }: { onSignOut: () => void }) {
  return (
    <header className="mx-auto flex w-full max-w-6xl items-center justify-between px-5 py-5 sm:px-8">
      <div className="flex items-baseline gap-3">
        <span className="font-display text-2xl font-semibold tracking-tight text-espresso">
          palate.
        </span>
        <span className="text-sm text-text-muted">Restaurant setup</span>
      </div>
      <button
        type="button"
        onClick={onSignOut}
        className="min-h-11 rounded-full px-3 text-sm font-semibold text-espresso transition hover:text-paprika focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
      >
        Sign out
      </button>
    </header>
  );
}

function SignedInFooter({
  email,
  onSignOut,
}: {
  email: string;
  onSignOut: () => void;
}) {
  return (
    <p className="mt-10 text-center text-sm text-text-muted">
      Signed in as {email}{' '}
      <button
        type="button"
        onClick={onSignOut}
        className="font-semibold text-paprika transition hover:text-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
      >
        Sign out
      </button>
    </p>
  );
}

function LoadingState() {
  return (
    <div
      role="status"
      aria-label="Loading your restaurants"
      className="mx-auto w-full max-w-xl px-5 pt-10 sm:px-8"
    >
      <div className="h-3 w-32 animate-pulse rounded-full bg-oat" />
      <div className="mt-4 h-10 w-72 max-w-full animate-pulse rounded-xl bg-oat" />
      <div className="mt-3 h-4 w-56 max-w-full animate-pulse rounded-full bg-oat" />
      <div className="mt-10 space-y-3">
        <div className="h-20 animate-pulse rounded-2xl bg-surface" />
        <div className="h-20 animate-pulse rounded-2xl bg-surface" />
      </div>
    </div>
  );
}

export default function RestaurantPortfolioPage() {
  const router = useRouter();
  const { ready, user, restaurants, setActiveRestaurantId, refreshWorkspaces, logout } =
    useAuth();
  const [loadError, setLoadError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const refreshedOnce = useRef(false);

  const signOut = useCallback(() => {
    logout();
    router.push('/login');
  }, [logout, router]);

  // Unauthenticated -> /login (AppShell normally does this; bypassed here).
  useEffect(() => {
    if (ready && !user) {
      router.replace('/login');
    }
  }, [ready, user, router]);

  // Refresh once on entry so counts/locations are current; failures surface
  // as a retryable banner instead of silently showing stale/empty data.
  useEffect(() => {
    if (!ready || !user || refreshedOnce.current) return;
    refreshedOnce.current = true;
    refreshWorkspaces().catch(() => {
      setLoadError('We could not load your restaurants. Check your connection and try again.');
    });
  }, [ready, user, refreshWorkspaces]);

  const retry = useCallback(async () => {
    setRetrying(true);
    try {
      await refreshWorkspaces();
      setLoadError(null);
    } catch {
      setLoadError('We could not load your restaurants. Check your connection and try again.');
    } finally {
      setRetrying(false);
    }
  }, [refreshWorkspaces]);

  if (!ready || !user) {
    return (
      <div className="min-h-dvh bg-porcelain font-sans text-espresso">
        <TopBar onSignOut={signOut} />
        <LoadingState />
      </div>
    );
  }

  const isEmpty = restaurants.length === 0;

  return (
    <div className="min-h-dvh bg-porcelain font-sans text-espresso">
      <TopBar onSignOut={signOut} />
      <main className="mx-auto w-full max-w-xl px-5 pb-16 pt-6 sm:px-8 sm:pt-10">
        {loadError && (
          <div
            role="alert"
            className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-paprika/30 bg-surface px-4 py-3 text-sm text-espresso"
          >
            <span>{loadError}</span>
            <button
              type="button"
              onClick={retry}
              disabled={retrying}
              className="min-h-11 rounded-full px-3 font-semibold text-paprika transition hover:text-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso disabled:opacity-50"
            >
              {retrying ? 'Retrying…' : 'Retry'}
            </button>
          </div>
        )}

        {isEmpty ? (
          <section aria-labelledby="empty-heading" className="pt-4 text-center sm:pt-10">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl border border-border bg-surface text-espresso">
              <Store size={24} strokeWidth={1.75} aria-hidden />
            </div>
            <p className="mt-6 text-xs font-semibold uppercase tracking-[0.18em] text-text-muted">
              Welcome to Palate
            </p>
            <h1
              id="empty-heading"
              className="mt-3 font-display text-4xl font-semibold tracking-tight sm:text-5xl"
            >
              Add your first restaurant
            </h1>
            <p className="mx-auto mt-4 max-w-md text-base leading-relaxed text-text-muted">
              Set up your tables and menu in a few minutes. Guests scan a QR code to
              order from their table.
            </p>
            <Link
              href="/dashboard/onboarding"
              className="mt-8 inline-flex min-h-12 w-full items-center justify-center rounded-full bg-paprika px-6 py-3 text-sm font-semibold text-white transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
            >
              Add a restaurant
            </Link>
          </section>
        ) : (
          <section aria-labelledby="portfolio-heading">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-text-muted">
              Your restaurants
            </p>
            <h1
              id="portfolio-heading"
              className="mt-3 font-display text-4xl font-semibold tracking-tight sm:text-5xl"
            >
              Choose a restaurant
            </h1>
            <p className="mt-3 text-base text-text-muted">
              Pick a workspace, or add another restaurant.
            </p>

            <ul className="mt-8 space-y-3">
              {restaurants.map((r) => {
                const meta = formatMeta(r);
                const status = publicationLabel(r.menu_publication_status);
                return (
                  <li key={r.id}>
                    <button
                      type="button"
                      onClick={() => {
                        setActiveRestaurantId(r.id);
                        router.push('/dashboard');
                      }}
                      className="flex min-h-20 w-full items-center gap-4 rounded-2xl border border-border bg-surface px-4 py-4 text-left shadow-[0_1px_2px_rgba(36,28,24,0.04)] transition hover:border-espresso/30 hover:bg-oat/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso sm:px-5"
                    >
                      {r.logo_url ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img
                          src={`${API_BASE_URL}${r.logo_url}`}
                          alt=""
                          className="h-12 w-12 shrink-0 rounded-xl border border-border object-cover"
                        />
                      ) : (
                        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-border bg-porcelain text-espresso">
                          <Store size={20} strokeWidth={1.75} aria-hidden />
                        </span>
                      )}
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-base font-semibold text-espresso">
                          {r.name}
                        </span>
                        {meta && (
                          <span className="mt-0.5 block truncate text-sm text-text-muted">
                            {meta}
                          </span>
                        )}
                        {status && (
                          <span className="mt-1 block text-xs font-medium text-herb">
                            {status}
                          </span>
                        )}
                      </span>
                      <ChevronRight
                        size={20}
                        className="shrink-0 text-text-muted"
                        aria-hidden
                      />
                    </button>
                  </li>
                );
              })}
              <li>
                <Link
                  href="/dashboard/onboarding"
                  className="flex min-h-20 w-full items-center gap-4 rounded-2xl border border-dashed border-espresso/30 bg-transparent px-4 py-4 transition hover:border-paprika hover:bg-oat/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso sm:px-5"
                >
                  <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-dashed border-espresso/30 text-paprika">
                    <Plus size={20} strokeWidth={2} aria-hidden />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-base font-semibold text-espresso">
                      Add a restaurant
                    </span>
                    <span className="mt-0.5 block text-sm text-text-muted">
                      Set up tables and menus in a few minutes
                    </span>
                  </span>
                </Link>
              </li>
            </ul>
          </section>
        )}

        <SignedInFooter email={user.email} onSignOut={signOut} />
      </main>
    </div>
  );
}
