'use client';

import React from 'react';
import dynamic from 'next/dynamic';
import { usePathname } from 'next/navigation';
import { AuthProvider } from '@/context/AuthContext';
import { ToastProvider } from '@/context/ToastContext';
import { isNonCarbonRoute } from '@/lib/navigation-boundary';

// Lazy so standalone routes never load the Carbon stylesheet (see
// DashboardShell). ssr:false keeps its CSS out of the standalone bundle.
const DashboardShell = dynamic(() => import('@/components/DashboardShell'), {
  ssr: false,
});

// D3/D4: restaurant selection (13/14/22), onboarding (15/16/23/24), and
// manager overview (/dashboard, 17–21/25–29) are Modern Gastronomy screens
// that bypass the Carbon AppShell and PortalProviders' Carbon stylesheet
// (whose unlayered reset overrides Tailwind utilities, as on /login).
// /dashboard matches exactly so sub-routes (menu, tables, analytics, etc.)
// keep using the Carbon DashboardShell unchanged.

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (isNonCarbonRoute(pathname)) {
    return (
      <ToastProvider>
        <AuthProvider>{children}</AuthProvider>
      </ToastProvider>
    );
  }
  return <DashboardShell>{children}</DashboardShell>;
}
