'use client';

import React from 'react';
import { PortalProviders } from '@/components/PortalProviders';
import { AppShell } from '@/components/AppShell';

/**
 * Carbon dashboard shell, lazy-loaded by the dashboard layout so standalone
 * Modern Gastronomy routes (e.g. /dashboard/restaurants) never pull in
 * PortalProviders' Carbon stylesheet, whose unlayered reset overrides
 * Tailwind utilities.
 */
export default function DashboardShell({ children }: { children: React.ReactNode }) {
  return (
    <PortalProviders>
      <AppShell>{children}</AppShell>
    </PortalProviders>
  );
}
