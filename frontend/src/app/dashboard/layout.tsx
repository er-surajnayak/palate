'use client';

import React from 'react';
import { PortalProviders } from '@/components/PortalProviders';
import { AppShell } from '@/components/AppShell';

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <PortalProviders>
      <AppShell>{children}</AppShell>
    </PortalProviders>
  );
}
