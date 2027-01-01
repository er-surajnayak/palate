'use client';

import React, { useEffect, useState } from 'react';
import { BoundaryLink as Link } from '@/components/BoundaryLink';
import { usePathname, useRouter } from 'next/navigation';
import {
  BarChart3,
  ChevronsUpDown,
  CreditCard,
  Hand,
  Crown,
  LayoutDashboard,
  LifeBuoy,
  LogOut,
  Menu,
  QrCode,
  Receipt,
  Settings,
  Users,
  UtensilsCrossed,
  X,
} from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import { PalateAgent } from '@/components/agent/PalateAgent';
import { ProBadge } from '@/components/subscription/LockedFeature';
import { useRestaurantEntitlements } from '@/lib/subscription/use-entitlements';

interface NavItem {
  label: string;
  href: string;
  icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
  matchExact?: boolean;
  matchPrefixes?: string[];
  /** Premium feature key: shows a PRO lock badge when the plan lacks it. */
  premiumFeatureKey?: string;
}

const ACTIVE_NAV_ITEMS: NavItem[] = [
  { label: 'Overview', href: '/dashboard', icon: LayoutDashboard, matchExact: true },
  {
    label: 'Menu management',
    href: '/dashboard/menu',
    icon: UtensilsCrossed,
    matchPrefixes: [
      '/dashboard/menu',
      '/dashboard/studio',
      '/dashboard/import',
      '/dashboard/review',
      '/dashboard/revisions',
    ],
  },
  {
    label: 'Tables & QR',
    href: '/dashboard/tables',
    icon: QrCode,
    matchPrefixes: ['/dashboard/tables', '/dashboard/qr'],
  },
  { label: 'Live orders', href: '/dashboard/orders', icon: Receipt },
  { label: 'Service requests', href: '/dashboard/service-requests', icon: Hand },
  { label: 'Analytics', href: '/dashboard/analytics', icon: BarChart3 },
  {
    label: 'BI Forecasting',
    href: '/dashboard/analytics?tab=reports-bi',
    icon: BarChart3,
    matchPrefixes: [],
    premiumFeatureKey: 'bi_menu_engineering_forecasting',
  },
  { label: 'Staff', href: '/dashboard/staff', icon: Users },
  { label: 'Billing', href: '/dashboard/billing', icon: CreditCard },
  { label: 'Subscription', href: '/dashboard/subscription', icon: Crown },
  { label: 'Settings', href: '/dashboard/settings', icon: Settings },
  { label: 'Help', href: '/dashboard/help', icon: LifeBuoy },
];

const SOON_NAV_ITEMS: Array<{
  label: string;
  icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
}> = [];

function roleLabel(role: string | null | undefined): string {
  if (role === 'owner') return 'Restaurant owner';
  if (role === 'manager') return 'Manager';
  if (role === 'staff') return 'Staff';
  return 'Restaurant owner';
}

function SidebarContent({
  pathname,
  restaurantName,
  restaurantMeta,
  userLabel,
  userRole,
  showBrand = true,
  onNavigate,
  onSignOut,
  hasFeature,
}: {
  pathname: string | null;
  restaurantName: string;
  restaurantMeta: string;
  userLabel: string;
  userRole: string;
  showBrand?: boolean;
  onNavigate?: () => void;
  onSignOut: () => void;
  hasFeature?: (key: string) => boolean | null;
}) {
  return (
    <div className="flex h-full flex-col justify-between">
      <div>
        {/* Brand */}
        {showBrand && (
          <div className="px-5 pt-6 pb-5">
            <Link
              href="/dashboard"
              onClick={onNavigate}
              className="flex items-baseline gap-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
            >
              <span className="font-display text-2xl font-semibold tracking-tight text-espresso">
                palate.
              </span>
              <span className="text-[10px] font-bold uppercase tracking-[0.14em] text-text-muted">
                Manager
              </span>
            </Link>
          </div>
        )}

        {/* Restaurant switcher card */}
        <div className={`px-4 pb-5 ${showBrand ? '' : 'pt-4'}`}>
          <Link
            href="/dashboard/restaurants"
            onClick={onNavigate}
            className="flex items-center justify-between gap-2 rounded-2xl border border-border bg-porcelain px-3.5 py-3 transition hover:border-espresso/30 hover:bg-oat/50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
          >
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-espresso">{restaurantName}</p>
              <p className="truncate text-xs text-text-muted">{restaurantMeta}</p>
            </div>
            <ChevronsUpDown className="h-4 w-4 shrink-0 text-text-muted" aria-hidden />
          </Link>
        </div>

        {/* Active nav */}
        <nav aria-label="Manager navigation" className="px-3">
          <ul className="space-y-1">
            {ACTIVE_NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isActive = item.matchExact
                ? pathname === item.href || pathname === `${item.href}/`
                : item.matchPrefixes
                  ? item.matchPrefixes.some((p) => pathname?.startsWith(p))
                  : pathname?.startsWith(item.href);

              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    onClick={onNavigate}
                    aria-current={isActive ? 'page' : undefined}
                    className={`flex min-h-11 items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso ${
                      isActive
                        ? 'bg-oat font-semibold text-paprika'
                        : 'font-medium text-espresso/85 hover:bg-oat/50 hover:text-espresso'
                    }`}
                  >
                    <Icon
                      className={`h-4 w-4 shrink-0 ${isActive ? 'text-paprika' : 'text-text-muted'}`}
                      aria-hidden
                    />
                    <span className="min-w-0 flex-1 truncate">{item.label}</span>
                    {item.premiumFeatureKey &&
                      hasFeature?.(item.premiumFeatureKey) === false && <ProBadge />}
                  </Link>
                </li>
              );
            })}
          </ul>

          {/* Coming soon section (hidden when empty) */}
          {SOON_NAV_ITEMS.length > 0 && (
            <div className="mt-6 border-t border-border pt-4">
              <p className="px-3.5 pb-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-text-muted">
                Coming soon
              </p>
              <ul className="space-y-1">
                {SOON_NAV_ITEMS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li key={item.label}>
                      <div
                        aria-disabled="true"
                        className="flex min-h-10 cursor-not-allowed items-center justify-between gap-2 rounded-xl px-3.5 py-2 text-sm font-medium text-text-muted/70"
                      >
                        <span className="flex min-w-0 items-center gap-3">
                          <Icon className="h-4 w-4 shrink-0 opacity-60" aria-hidden />
                          <span className="truncate">{item.label}</span>
                        </span>
                        <span className="shrink-0 rounded-full bg-oat/80 px-2 py-0.5 text-[10px] font-semibold text-text-muted">
                          Soon
                        </span>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </nav>
      </div>

      {/* Footer */}
      <div className="border-t border-border px-4 py-4">
        <div className="mb-3 px-1">
          <p className="truncate text-xs font-semibold text-espresso">{userRole}</p>
          <p className="truncate text-xs text-text-muted">{userLabel}</p>
        </div>
        <button
          type="button"
          onClick={onSignOut}
          className="flex min-h-10 w-full items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-semibold text-espresso/85 transition hover:bg-oat/60 hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
        >
          <LogOut className="h-4 w-4 text-text-muted" aria-hidden />
          Sign out
        </button>
      </div>
    </div>
  );
}

export function ManagerShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { ready, user, isChef, restaurants, activeRestaurant, logout } = useAuth();
  const { hasFeature } = useRestaurantEntitlements(activeRestaurant?.id);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    if (!ready) return;
    if (!user) {
      router.replace('/login');
      return;
    }
    if (isChef) {
      router.replace('/chef');
      return;
    }
    if (restaurants.length === 0 || !activeRestaurant) {
      router.replace('/dashboard/restaurants');
    }
  }, [ready, user, isChef, restaurants.length, activeRestaurant, router]);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobileMenuOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileMenuOpen]);

  const handleSignOut = () => {
    setMobileMenuOpen(false);
    logout();
    router.push('/login');
  };

  if (ready && isChef) {
    return (
      <div
        role="alert"
        data-testid="chef-access-denied"
        className="flex min-h-screen items-center justify-center bg-porcelain p-6 font-sans text-espresso"
      >
        <div className="max-w-md rounded-3xl border border-paprika/30 bg-surface p-8 text-center shadow-sm">
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">Access restricted</p>
          <h1 className="mt-2 font-display text-2xl font-medium text-espresso">Kitchen Manager account</h1>
          <p className="mt-2 text-sm text-text-muted">
            Kitchen Manager accounts cannot access billing, receipts management, or analytics.
            Redirecting to your Kitchen Display…
          </p>
        </div>
      </div>
    );
  }

  if (!ready || !user || !activeRestaurant) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-porcelain font-sans text-espresso">
        <div className="flex items-center gap-3 text-sm font-medium text-text-muted">
          <span
            aria-hidden
            className="h-4 w-4 animate-spin rounded-full border-2 border-border border-t-paprika"
          />
          Loading workspace…
        </div>
      </div>
    );
  }

  const restaurantMeta =
    [activeRestaurant.city, activeRestaurant.country].filter(Boolean).join(', ') ||
    'Switch restaurant';
  const userLabel = user.full_name?.trim() || user.email;
  const userRole = roleLabel(activeRestaurant.role);

  return (
    <div className="flex min-h-screen flex-col bg-porcelain font-sans text-espresso md:flex-row">
      {/* Desktop / tablet sidebar (~230px) */}
      <aside className="hidden w-[232px] shrink-0 border-r border-border bg-surface md:sticky md:top-0 md:block md:h-screen md:overflow-y-auto">
        <SidebarContent
          pathname={pathname}
          restaurantName={activeRestaurant.name}
          restaurantMeta={restaurantMeta}
          userLabel={userLabel}
          userRole={userRole}
          onSignOut={handleSignOut}
          hasFeature={hasFeature}
        />
      </aside>

      {/* Mobile top bar */}
      <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-border bg-surface/95 px-4 backdrop-blur md:hidden">
        <Link href="/dashboard" className="flex items-baseline gap-2">
          <span className="font-display text-2xl font-semibold tracking-tight text-espresso">
            palate.
          </span>
          <span className="text-[10px] font-bold uppercase tracking-[0.14em] text-text-muted">
            Manager
          </span>
        </Link>
        <button
          type="button"
          aria-label="Open navigation menu"
          aria-expanded={mobileMenuOpen}
          onClick={() => setMobileMenuOpen(true)}
          className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-border bg-porcelain text-espresso transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
        >
          <Menu className="h-5 w-5" aria-hidden />
        </button>
      </header>

      {/* Mobile full-screen nav drawer (frame 29) */}
      {mobileMenuOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Manager navigation"
          className="fixed inset-0 z-50 flex flex-col bg-surface md:hidden"
        >
          <div className="flex h-16 items-center justify-between border-b border-border px-4">
            <span className="flex items-baseline gap-2">
              <span className="font-display text-2xl font-semibold tracking-tight text-espresso">
                palate.
              </span>
              <span className="text-[10px] font-bold uppercase tracking-[0.14em] text-text-muted">
                Manager
              </span>
            </span>
            <button
              type="button"
              aria-label="Close navigation menu"
              onClick={() => setMobileMenuOpen(false)}
              className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-border bg-porcelain text-espresso transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
            >
              <X className="h-5 w-5" aria-hidden />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto">
            <SidebarContent
              pathname={pathname}
              restaurantName={activeRestaurant.name}
              restaurantMeta={restaurantMeta}
              userLabel={userLabel}
              userRole={userRole}
              showBrand={false}
              onNavigate={() => setMobileMenuOpen(false)}
              onSignOut={handleSignOut}
              hasFeature={hasFeature}
            />
          </div>
        </div>
      )}

      {/* Main content */}
      <main className="min-w-0 flex-1 px-5 py-7 pb-28 sm:px-8 md:px-8 lg:px-12 lg:py-10 lg:pb-28">
        <div className="mx-auto w-full max-w-5xl">{children}</div>
      </main>

      <PalateAgent restaurantId={activeRestaurant.id} />
    </div>
  );
}
