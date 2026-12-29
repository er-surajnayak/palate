'use client';

import { Suspense } from 'react';
import { ManagerShell } from '@/components/ManagerShell';
import { SubscriptionContent } from '@/components/subscription/SubscriptionPage';

export default function SubscriptionPage() {
  return (
    <ManagerShell>
      <Suspense fallback={<p role="status" className="text-sm text-text-muted">Loading subscription…</p>}>
        <SubscriptionContent />
      </Suspense>
    </ManagerShell>
  );
}
