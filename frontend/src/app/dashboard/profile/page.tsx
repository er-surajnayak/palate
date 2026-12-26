'use client';

import { ManagerShell } from '@/components/ManagerShell';
import { RestaurantProfileForm } from '@/components/RestaurantProfileForm';
import { BoundaryLink as Link } from '@/components/BoundaryLink';
import { useAuth } from '@/context/AuthContext';

export default function RestaurantProfilePage() {
  const { activeRestaurant } = useAuth();
  return <ManagerShell><div className="space-y-6">
    <div><p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">Restaurant workspace</p>
      <h1 className="mt-1 font-display text-3xl font-medium text-espresso sm:text-4xl">Restaurant profile</h1>
      <p className="mt-2 text-sm text-text-muted">Complete your city, locality or contact number to clear the setup checklist.</p>
      <Link href="/dashboard/settings" className="mt-3 inline-block text-sm font-semibold text-paprika hover:underline">View settings and members</Link>
    </div>
    {activeRestaurant ? <RestaurantProfileForm key={activeRestaurant.id} restaurant={activeRestaurant} />
      : <p className="rounded-3xl border border-border bg-surface p-8 text-sm text-text-muted">Select or create a restaurant first.</p>}
  </div></ManagerShell>;
}
