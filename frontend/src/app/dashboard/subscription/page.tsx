'use client';

/**
 * Slice B shell (merged PR #32: own /dashboard/subscription route, separate
 * from guest Billing, ManagerShell sidebar item, non-Carbon boundary),
 * A3 wiring (merged PR #48: SubscriptionPanel on the real A2 contract —
 * banners, credit meter, plan comparison, PATCH upgrade/downgrade, events)
 * with Slice D lifecycle folded in as tabs: plan preview/schedule/excess,
 * add-ons, manual invoices and usage. One Subscription UI, no duplicate
 * config. Owner-only for now (manager/staff visibility is a gate decision);
 * enforced by the Slice D APIs and content.
 */

import { Suspense } from 'react';
import { ManagerShell } from '@/components/ManagerShell';
import { SubscriptionContent } from '@/components/subscription/SubscriptionPage';

export default function SubscriptionPage() {
  return (
    <ManagerShell>
      <Suspense
        fallback={
          <p role="status" className="text-sm text-text-muted">
            Loading subscription…
          </p>
        }
      >
        <SubscriptionContent />
      </Suspense>
    </ManagerShell>
  );
}
