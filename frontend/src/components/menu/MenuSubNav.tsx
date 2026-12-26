'use client';

import React from 'react';
import Link from 'next/link';

export type MenuSection = 'menu' | 'studio' | 'import' | 'review' | 'revisions';

const ITEMS: Array<{ key: MenuSection; label: string; href: string }> = [
  { key: 'menu', label: 'Menu', href: '/dashboard/menu' },
  { key: 'studio', label: 'AI Studio', href: '/dashboard/studio' },
  { key: 'import', label: 'Import', href: '/dashboard/import' },
  { key: 'review', label: 'Review', href: '/dashboard/review' },
  { key: 'revisions', label: 'Publish & History', href: '/dashboard/revisions' },
];

export function MenuSubNav({
  active,
  pendingCount = 0,
}: {
  active: MenuSection;
  pendingCount?: number;
}) {
  return (
    <nav
      aria-label="Menu management sections"
      className="flex gap-1 overflow-x-auto rounded-2xl border border-border bg-oat/55 p-1"
    >
      {ITEMS.map((item) => {
        const isActive = item.key === active;
        return (
          <Link
            key={item.key}
            href={item.href}
            aria-current={isActive ? 'page' : undefined}
            className={`inline-flex min-h-9 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-xl px-4 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso ${
              isActive
                ? 'bg-surface text-espresso shadow-xs'
                : 'text-text-muted hover:text-espresso'
            }`}
          >
            {item.label}
            {item.key === 'review' && pendingCount > 0 && (
              <span className="rounded-full bg-paprika px-1.5 py-0.5 text-[10px] font-bold text-white">
                {pendingCount}
              </span>
            )}
          </Link>
        );
      })}
    </nav>
  );
}
