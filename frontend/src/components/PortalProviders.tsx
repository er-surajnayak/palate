'use client';

import React from 'react';
import '@carbon/styles/css/styles.css';
import '@/styles/globals.scss';
import { AuthProvider } from '@/context/AuthContext';
import { PalateThemeProvider } from '@/context/ThemeContext';
import { ToastProvider } from '@/context/ToastContext';

export function PortalProviders({ children }: { children: React.ReactNode }) {
  return (
    <PalateThemeProvider>
      <ToastProvider>
        <AuthProvider>{children}</AuthProvider>
      </ToastProvider>
    </PalateThemeProvider>
  );
}
