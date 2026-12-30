'use client';

/**
 * Premium visible-but-locked pattern (Suraj, 2026-12-30): premium features stay
 * visible on Starter with a lock + upgrade prompt, never hidden and never
 * fake-working. Backend entitlement enforcement remains the source of truth.
 */

import React from 'react';
import { ArrowRight, Lock } from 'lucide-react';
import { BoundaryLink as Link } from '@/components/BoundaryLink';

export function ProBadge({ label = 'PRO' }: { label?: string }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-marigold px-2 py-0.5 text-[10px] font-extrabold tracking-wide text-espresso">
      <Lock className="h-3 w-3" aria-hidden />
      {label}
    </span>
  );
}

export function LockedFeature({
  title,
  description,
  locked,
  children,
  testId,
}: {
  title: string;
  description: string;
  /** true = locked overlay; false = render children normally. */
  locked: boolean;
  children: React.ReactNode;
  testId?: string;
}) {
  if (!locked) return <>{children}</>;
  return (
    <section
      data-testid={testId ?? 'locked-feature'}
      aria-label={`${title} (premium, locked on your plan)`}
      className="relative overflow-hidden rounded-3xl border border-marigold/50 bg-gradient-to-br from-surface to-marigold/10"
    >
      <div aria-hidden className="pointer-events-none select-none opacity-55 blur-[3px]">
        {children}
      </div>
      <div className="absolute inset-0 grid place-items-center bg-porcelain/45 p-6 text-center">
        <div className="max-w-sm">
          <div className="mx-auto mb-3 grid h-11 w-11 place-items-center rounded-full bg-espresso text-marigold">
            <Lock className="h-5 w-5" aria-hidden />
          </div>
          <h3 className="font-display text-xl font-medium text-espresso">{title}</h3>
          <p className="mt-1.5 text-sm text-text-muted">{description}</p>
          <Link
            href="/dashboard/subscription"
            className="mt-4 inline-flex min-h-11 items-center gap-2 rounded-full bg-paprika px-5 text-sm font-bold text-white transition hover:brightness-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
          >
            Upgrade to unlock
            <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        </div>
      </div>
    </section>
  );
}
