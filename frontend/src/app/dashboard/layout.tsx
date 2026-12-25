'use client';

import React from 'react';
import dynamic from 'next/dynamic';
import { usePathname } from 'next/navigation';
import { AuthProvider } from '@/context/AuthContext';
import { ToastProvider } from '@/context/ToastContext';

/**
 * Dynamically load Carbon's shell so non-Carbon Modern Gastronomy routes
 * (like /dashboard/onboarding) never receive Carbon's unlayered CSS reset.
 */
const CarbonDashboardShell = dynamic(() => import('@/components/DashboardShell'), {
  ssr: true,
});

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (pathname === '/dashboard/onboarding' || pathname?.startsWith('/dashboard/onboarding/')) {
    return (
      <ToastProvider>
        <AuthProvider>{children}</AuthProvider>
      </ToastProvider>
    );
  }
  return <CarbonDashboardShell>{children}</CarbonDashboardShell>;
}
