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

// D3: restaurant selection (frames 13/14/22) and onboarding (frames
// 15/16/23/24) are standalone Modern Gastronomy screens with their own
// top bar, so they bypass the Carbon AppShell and PortalProviders'
// Carbon stylesheet (whose unlayered reset overrides Tailwind utilities,
// as on /login). The pages handle their own unauthenticated redirect.
const STANDALONE_ROUTES = ['/dashboard/restaurants', '/dashboard/onboarding'];

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (
    STANDALONE_ROUTES.includes(pathname) ||
    STANDALONE_ROUTES.some((route) => pathname?.startsWith(`${route}/`))
  ) {
    return (
      <ToastProvider>
        <AuthProvider>{children}</AuthProvider>
      </ToastProvider>
    );
  }
  return <DashboardShell>{children}</DashboardShell>;
}
