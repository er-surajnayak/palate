'use client';

import React from 'react';
import Link from 'next/link';
import { ChefHat } from 'lucide-react';
import { CurrentOrdersPanel } from '@/components/CurrentOrdersPanel';
import { ManagerShell } from '@/components/ManagerShell';
import { useAuth } from '@/context/AuthContext';

function OrdersContent() {
  const { activeRestaurant } = useAuth();

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">
            Restaurant workspace
          </p>
          <h1 className="mt-1 font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
            Live orders
          </h1>
          <p className="mt-2 text-sm text-text-muted">
            Incoming table orders synced in real time with your Kitchen Display. No online payment
            is collected — settle bills at the table or counter.
          </p>
        </div>
        <Link
          href="/dashboard/staff"
          className="inline-flex min-h-10 shrink-0 items-center gap-2 self-start rounded-full border border-border bg-surface px-4 text-xs font-semibold text-espresso transition hover:bg-oat sm:self-auto"
        >
          <ChefHat className="h-4 w-4 text-text-muted" aria-hidden />
          Manage Kitchen Managers
        </Link>
      </header>

      <CurrentOrdersPanel restaurantId={activeRestaurant?.id} />
    </div>
  );
}

export default function LiveOrdersPage() {
  return (
    <ManagerShell>
      <OrdersContent />
    </ManagerShell>
  );
}
