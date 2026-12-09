import React from 'react';
import type { Metadata } from 'next';
import '@/styles/customer.css';

export const metadata: Metadata = {
  title: 'Palate Menu',
  description: 'Explore dishes, dietary details, and build your meal shortlist.',
};

export default function CustomerMenuLayout({ children }: { children: React.ReactNode }) {
  return <div className="min-h-dvh bg-[var(--palate-bg)] text-[var(--palate-ink)]">{children}</div>;
}
