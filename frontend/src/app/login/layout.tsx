'use client';

import React from 'react';
import { AuthProvider } from '@/context/AuthContext';
import { ToastProvider } from '@/context/ToastContext';

/**
 * Auth routes use the Modern Gastronomy design system, not IBM Carbon.
 * Deliberately excludes PortalProviders' Carbon stylesheet/theme, whose
 * unlayered reset overrides Tailwind utilities on these pages.
 */
export default function LoginLayout({ children }: { children: React.ReactNode }) {
  return (
    <ToastProvider>
      <AuthProvider>{children}</AuthProvider>
    </ToastProvider>
  );
}
