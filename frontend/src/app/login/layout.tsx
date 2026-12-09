'use client';

import React from 'react';
import { PortalProviders } from '@/components/PortalProviders';

export default function LoginLayout({ children }: { children: React.ReactNode }) {
  return <PortalProviders>{children}</PortalProviders>;
}
