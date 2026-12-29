'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { ManagerShell } from '@/components/ManagerShell';
import { RestaurantProfileForm } from '@/components/RestaurantProfileForm';
import { SubscriptionSummaryCard } from '@/components/subscription/SubscriptionBits';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { apiFetch, ApiError, type MembershipResponse, type RestaurantResponse } from '@/lib/api-client';

const inputClass = 'mt-1.5 min-h-11 w-full min-w-0 rounded-xl border border-border bg-porcelain px-3.5 py-2.5 text-sm text-espresso outline-none focus:border-paprika focus:ring-2 focus:ring-paprika/20';

function SettingsContent() {
  const { activeRestaurant, canManageSettings, refreshWorkspaces } = useAuth();
  const { notify } = useToast();
  const [nameOverride, setNameOverride] = useState<string | null>(null);
  const [currencyOverride, setCurrencyOverride] = useState<string | null>(null);
  const [timezoneOverride, setTimezoneOverride] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const name = nameOverride ?? activeRestaurant?.name ?? '';
  const currency = currencyOverride ?? activeRestaurant?.currency ?? 'INR';
  const timezone = timezoneOverride ?? activeRestaurant?.timezone ?? 'Asia/Kolkata';
  const members = useQuery({
    queryKey: ['memberships', activeRestaurant?.id],
    enabled: Boolean(activeRestaurant?.id && canManageSettings),
    queryFn: ({ signal }) => apiFetch<MembershipResponse[]>(`/api/v1/restaurants/${activeRestaurant?.id}/memberships`, { signal }),
  });

  const saveGeneral = async () => {
    if (!activeRestaurant) return;
    setSaving(true);
    try {
      await apiFetch<RestaurantResponse>(`/api/v1/restaurants/${activeRestaurant.id}`, {
        method: 'PATCH', body: JSON.stringify({ name, currency, timezone }),
      });
      await refreshWorkspaces();
      notify('success', 'Restaurant settings updated');
    } catch (error) {
      notify('error', 'Failed to update settings', error instanceof ApiError ? error.message : undefined);
    } finally { setSaving(false); }
  };

  return <div className="space-y-6">
    <div><p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">Restaurant workspace</p>
      <h1 className="mt-1 font-display text-3xl font-medium text-espresso sm:text-4xl">Settings</h1>
      <p className="mt-2 text-sm text-text-muted">Complete your restaurant profile to clear the setup checklist.</p>
    </div>
    {!activeRestaurant ? <p className="rounded-3xl border border-border bg-surface p-8 text-sm text-text-muted">Select or create a restaurant first.</p>
      : <>
        {!canManageSettings && <div role="note" className="rounded-2xl border border-border bg-oat/40 p-4 text-sm text-espresso">Owner role required to change restaurant settings and view memberships.</div>}
        <RestaurantProfileForm key={activeRestaurant.id} restaurant={activeRestaurant} />
        {canManageSettings && <>
          <SubscriptionSummaryCard variant="settings" />
          <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6" aria-labelledby="general-heading">
            <h2 id="general-heading" className="font-display text-xl font-medium text-espresso">General settings</h2>
            <p className="mt-1 text-xs text-text-muted">Restaurant name, currency, and timezone.</p>
            <div className="mt-5 grid gap-4 sm:grid-cols-3">
              <label htmlFor="set-name" className="text-xs font-semibold text-espresso">Restaurant name<input id="set-name" value={name} onChange={(event) => setNameOverride(event.target.value)} className={inputClass} /></label>
              <label htmlFor="set-currency" className="text-xs font-semibold text-espresso">Currency<input id="set-currency" value={currency} onChange={(event) => setCurrencyOverride(event.target.value)} className={inputClass} /></label>
              <label htmlFor="set-tz" className="text-xs font-semibold text-espresso">Timezone<input id="set-tz" value={timezone} onChange={(event) => setTimezoneOverride(event.target.value)} className={inputClass} /></label>
            </div>
            <button type="button" onClick={() => void saveGeneral()} disabled={saving} className="mt-5 min-h-11 rounded-xl bg-paprika px-5 text-sm font-semibold text-white hover:bg-paprika-dark disabled:opacity-50">{saving ? 'Saving…' : 'Save settings'}</button>
          </section>
          <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6" aria-labelledby="members-heading">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 id="members-heading" className="font-display text-xl font-medium text-espresso">Members</h2>
                <p className="mt-1 text-xs text-text-muted">People with access to this restaurant.</p>
              </div>
              <Link href="/dashboard/staff" className="text-xs font-semibold text-paprika hover:text-paprika-dark">
                Manage Kitchen Managers in Staff →
              </Link>
            </div>
            {members.isLoading ? <p role="status" className="mt-5 text-sm text-text-muted">Loading members…</p>
              : members.isError ? <p role="alert" className="mt-5 text-sm text-paprika">Members could not be loaded. <button type="button" onClick={() => void members.refetch()} className="font-semibold underline">Try again</button></p>
              : members.data?.length ? <ul className="mt-5 divide-y divide-border">{members.data.map((member) => <li key={member.id} className="flex min-w-0 items-center justify-between gap-3 py-3 text-sm">
                <span className="min-w-0 break-all text-espresso">{member.email ?? member.user_id}</span>
                <span className="shrink-0 rounded-full bg-herb/10 px-3 py-1 text-xs font-bold capitalize text-herb">{member.role === 'chef' ? 'Kitchen Manager' : member.role}</span>
              </li>)}</ul> : <p className="mt-5 text-sm text-text-muted">No members found.</p>}
          </section>
        </>}
      </>}
  </div>;
}

export default function RestaurantSettingsPage() {
  return <ManagerShell><SettingsContent /></ManagerShell>;
}
