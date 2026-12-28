'use client';

import React, { useEffect } from 'react';
import dynamic from 'next/dynamic';
import { usePathname, useRouter } from 'next/navigation';
import { AuthProvider, useAuth } from '@/context/AuthContext';
import { ToastProvider } from '@/context/ToastContext';
import { isNonCarbonRoute } from '@/lib/navigation-boundary';

// Lazy so standalone routes never load the Carbon stylesheet (see
// DashboardShell). ssr:false keeps its CSS out of the standalone bundle.
const DashboardShell = dynamic(() => import('@/components/DashboardShell'), {
  ssr: false,
});

function ChefRouteGuard({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { ready, user, isChef } = useAuth();

  useEffect(() => {
    if (ready && user && isChef) {
      router.replace('/chef');
    }
  }, [ready, user, isChef, router]);

  if (ready && user && isChef) {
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
  return <>{children}</>;
}

// D3/D4/D5/D6/D7 + Orders/Staff: Modern Gastronomy screens that bypass the
// Carbon AppShell and PortalProviders' Carbon stylesheet (whose unlayered reset
// overrides Tailwind utilities). Any remaining legacy Carbon sub-routes keep
// using DashboardShell unchanged.

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (isNonCarbonRoute(pathname)) {
    return (
      <ToastProvider>
        <AuthProvider>
          <ChefRouteGuard>{children}</ChefRouteGuard>
        </AuthProvider>
      </ToastProvider>
    );
  }
  return <DashboardShell>{children}</DashboardShell>;
}
