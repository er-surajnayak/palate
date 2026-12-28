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
    return null;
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
