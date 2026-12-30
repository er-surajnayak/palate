'use client';

import React from 'react';
import { ManagerShell } from '@/components/ManagerShell';
import { SubscriptionPanel } from '@/components/subscription/SubscriptionPanel';
import { useAuth } from '@/context/AuthContext';

function SubscriptionContent() {
  const { activeRestaurant, canManageMenus } = useAuth();

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">
          Restaurant workspace
        </p>
        <h1 className="mt-1 font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
          Subscription
        </h1>
        <p className="mt-2 max-w-2xl text-sm text-text-muted">
          Your Palate plan, usage and trial for{' '}
          <span className="font-semibold text-espresso">
            {activeRestaurant?.name ?? 'this restaurant'}
          </span>
          . This is what your restaurant pays Palate — guest bills and payments live under
          Billing.
        </p>
      </header>

      {!canManageMenus ? (
        <div
          role="note"
          className="rounded-3xl border border-border bg-oat/50 p-6 text-sm text-espresso"
        >
          Owner or Manager role is required to view and manage your Palate subscription.
        </div>
      ) : (
        <SubscriptionPanel restaurantId={activeRestaurant?.id ?? null} tableCount={activeRestaurant?.table_count ?? null} />
      )}
    </div>
  );
}

export default function SubscriptionPage() {
  return (
    <ManagerShell>
      <SubscriptionContent />
    </ManagerShell>
  );
}
