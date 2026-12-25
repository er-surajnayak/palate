'use client';

import React from 'react';
import dynamic from 'next/dynamic';
import { usePathname } from 'next/navigation';
import { AuthProvider } from '@/context/AuthContext';
import { ToastProvider } from '@/context/ToastContext';

// Lazy so standalone routes never load the Carbon stylesheet (see
// DashboardShell). ssr:false keeps its CSS out of the standalone bundle.
const DashboardShell = dynamic(() => import('@/components/DashboardShell'), {
  ssr: false,
});

// D3: restaurant selection (frames 13/14/22) is a standalone Modern
// Gastronomy screen with its own top bar, so it bypasses the Carbon
// AppShell and PortalProviders' Carbon stylesheet (whose unlayered reset
// overrides Tailwind utilities, as on /login). The page handles its own
// unauthenticated redirect.
const STANDALONE_ROUTES = ['/dashboard/restaurants'];

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (STANDALONE_ROUTES.includes(pathname)) {
    return (
      <ToastProvider>
        <AuthProvider>{children}</AuthProvider>
      </ToastProvider>
    );
  }
  return <DashboardShell>{children}</DashboardShell>;
}
