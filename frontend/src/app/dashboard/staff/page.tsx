'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ChefHat,
  Check,
  Copy,
  Eye,
  EyeOff,
  KeyRound,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Users,
  X,
} from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type KitchenManagerResponse,
  type MembershipResponse,
} from '@/lib/api-client';

function generateTemporaryPassword(length = 12): string {
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789';
  const bytes = new Uint8Array(length);
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < length; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  return Array.from(bytes, (b) => alphabet[b % alphabet.length]).join('');
}

function formatRoleBadge(role: string): string {
  if (role === 'chef') return 'Kitchen Manager';
  if (role === 'owner') return 'Owner';
  if (role === 'manager') return 'Manager';
  return 'Staff';
}

interface OneTimeCredentials {
  heading: string;
  email: string;
  temporaryPassword: string;
}

const inputClass =
  'mt-1.5 min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2.5 text-sm text-espresso placeholder:text-text-muted/70 outline-none focus:border-paprika focus:ring-2 focus:ring-paprika/20';

function StaffContent() {
  const queryClient = useQueryClient();
  const { activeRestaurant, canManageMenus } = useAuth();
  const { notify } = useToast();

  const [addOpen, setAddOpen] = useState(false);
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showAddPw, setShowAddPw] = useState(true);
  const [formError, setFormError] = useState<string | null>(null);
  const [savingAdd, setSavingAdd] = useState(false);

  const [resetTarget, setResetTarget] = useState<KitchenManagerResponse | null>(null);
  const [resetPassword, setResetPassword] = useState('');
  const [showResetPw, setShowResetPw] = useState(true);
  const [resetError, setResetError] = useState<string | null>(null);
  const [savingReset, setSavingReset] = useState(false);

  const [revokeTarget, setRevokeTarget] = useState<KitchenManagerResponse | null>(null);
  const [revoking, setRevoking] = useState(false);
  const [revokeError, setRevokeError] = useState<string | null>(null);

  const [credentialsCard, setCredentialsCard] = useState<OneTimeCredentials | null>(null);
  const [copiedField, setCopiedField] = useState<string | null>(null);

  const restId = activeRestaurant?.id;

  const kitchenManagersQuery = useQuery({
    queryKey: ['kitchen-managers', restId],
    enabled: Boolean(restId && canManageMenus),
    queryFn: ({ signal }) =>
      apiFetch<KitchenManagerResponse[]>(`/api/v1/restaurants/${restId}/kitchen-managers`, {
        signal,
      }),
  });

  const membershipsQuery = useQuery({
    queryKey: ['memberships', restId],
    enabled: Boolean(restId && canManageMenus),
    queryFn: ({ signal }) =>
      apiFetch<MembershipResponse[]>(`/api/v1/restaurants/${restId}/memberships`, { signal }),
  });

  const copyText = async (label: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedField(label);
      window.setTimeout(() => setCopiedField((prev) => (prev === label ? null : prev)), 2000);
    } catch {
      notify('error', 'Could not copy to clipboard');
    }
  };

  const openAddModal = () => {
    setFullName('');
    setEmail('');
    setPassword(generateTemporaryPassword());
    setShowAddPw(true);
    setFormError(null);
    setAddOpen(true);
  };

  const handleAddKitchenManager = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!restId) return;
    const cleanName = fullName.trim();
    const cleanEmail = email.trim().toLowerCase();
    if (cleanName.length < 2) {
      setFormError('Enter the Kitchen Manager’s full name (at least 2 characters).');
      return;
    }
    if (!cleanEmail || !cleanEmail.includes('@')) {
      setFormError('Enter a valid email address.');
      return;
    }
    if (password.length < 8) {
      setFormError('Temporary password must be at least 8 characters.');
      return;
    }

    setFormError(null);
    setSavingAdd(true);
    try {
      await apiFetch<KitchenManagerResponse>(`/api/v1/restaurants/${restId}/kitchen-managers`, {
        method: 'POST',
        body: JSON.stringify({
          full_name: cleanName,
          email: cleanEmail,
          password,
        }),
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['kitchen-managers', restId] }),
        queryClient.invalidateQueries({ queryKey: ['memberships', restId] }),
      ]);
      setAddOpen(false);
      setCredentialsCard({
        heading: `Kitchen Manager added for ${activeRestaurant?.name ?? 'this restaurant'}`,
        email: cleanEmail,
        temporaryPassword: password,
      });
      setPassword('');
      notify('success', 'Kitchen Manager added');
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : 'Could not add Kitchen Manager.');
    } finally {
      setSavingAdd(false);
    }
  };

  const openResetModal = (km: KitchenManagerResponse) => {
    setResetTarget(km);
    setResetPassword(generateTemporaryPassword());
    setShowResetPw(true);
    setResetError(null);
  };

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!restId || !resetTarget) return;
    if (resetPassword.length < 8) {
      setResetError('New temporary password must be at least 8 characters.');
      return;
    }
    setResetError(null);
    setSavingReset(true);
    try {
      await apiFetch<KitchenManagerResponse>(
        `/api/v1/restaurants/${restId}/kitchen-managers/${resetTarget.user_id}/reset-password`,
        {
          method: 'POST',
          body: JSON.stringify({ password: resetPassword }),
        }
      );
      await queryClient.invalidateQueries({ queryKey: ['kitchen-managers', restId] });
      setCredentialsCard({
        heading: `Password reset for ${resetTarget.full_name || resetTarget.email}`,
        email: resetTarget.email,
        temporaryPassword: resetPassword,
      });
      setResetPassword('');
      setResetTarget(null);
      notify('success', 'Kitchen Manager password reset');
    } catch (err) {
      setResetError(err instanceof ApiError ? err.message : 'Could not reset password.');
    } finally {
      setSavingReset(false);
    }
  };

  const handleConfirmRevoke = async () => {
    if (!restId || !revokeTarget) return;
    setRevokeError(null);
    setRevoking(true);
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/kitchen-managers/${revokeTarget.user_id}`, {
        method: 'DELETE',
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['kitchen-managers', restId] }),
        queryClient.invalidateQueries({ queryKey: ['memberships', restId] }),
      ]);
      setRevokeTarget(null);
      notify('success', 'Kitchen Manager access revoked');
    } catch (err) {
      setRevokeError(err instanceof ApiError ? err.message : 'Could not revoke access.');
    } finally {
      setRevoking(false);
    }
  };

  const kitchenManagers = kitchenManagersQuery.data ?? [];
  const otherMembers = (membershipsQuery.data ?? []).filter((m) => m.role !== 'chef');
  const signInUrl =
    typeof window !== 'undefined' ? `${window.location.origin}/chef/login` : '/chef/login';

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">
            Restaurant workspace
          </p>
          <h1 className="mt-1 font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
            Staff &amp; Kitchen Managers
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-text-muted">
            Manage dedicated Kitchen Display accounts scoped strictly to{' '}
            <span className="font-semibold text-espresso">
              {activeRestaurant?.name ?? 'this restaurant'}
            </span>
            . Kitchen Managers can only see and update live orders for this kitchen — never prices
            or other restaurants.
          </p>
        </div>

        {canManageMenus && (
          <button
            type="button"
            onClick={openAddModal}
            className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 self-start rounded-full bg-paprika px-5 text-sm font-semibold text-white transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso sm:self-auto"
          >
            <Plus className="h-4 w-4" aria-hidden />
            Add kitchen manager
          </button>
        )}
      </header>

      {!canManageMenus ? (
        <div
          role="note"
          className="rounded-3xl border border-border bg-oat/50 p-6 text-sm text-espresso"
        >
          Manager or Owner role is required to add, reset, or revoke Kitchen Manager accounts.
        </div>
      ) : (
        <>
          {/* One-time credentials handoff card (cleared when dismissed) */}
          {credentialsCard && (
            <section
              role="status"
              aria-live="polite"
              className="rounded-3xl border border-herb/40 bg-herb/10 p-5 sm:p-6"
            >
              <div className="flex items-start justify-between gap-4">
                <div className="flex items-start gap-3">
                  <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-herb" aria-hidden />
                  <div>
                    <h2 className="font-display text-lg font-medium text-espresso">
                      {credentialsCard.heading}
                    </h2>
                    <p className="mt-0.5 text-xs font-medium text-text-muted">
                      Share these sign-in details securely with your Kitchen Manager now. This
                      temporary password will not be shown again.
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  aria-label="Dismiss credentials"
                  onClick={() => setCredentialsCard(null)}
                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-text-muted hover:bg-surface hover:text-espresso"
                >
                  <X className="h-4 w-4" aria-hidden />
                </button>
              </div>

              <div className="mt-4 grid gap-3 sm:grid-cols-3">
                <div className="rounded-2xl border border-border bg-surface p-3">
                  <p className="text-[11px] font-bold uppercase tracking-[0.1em] text-text-muted">
                    Sign-in URL
                  </p>
                  <div className="mt-1 flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-semibold text-espresso">/chef/login</span>
                    <button
                      type="button"
                      onClick={() => void copyText('url', signInUrl)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-full border border-border px-2.5 py-1 text-[11px] font-semibold text-espresso hover:bg-oat"
                    >
                      {copiedField === 'url' ? (
                        <Check className="h-3 w-3 text-herb" aria-hidden />
                      ) : (
                        <Copy className="h-3 w-3" aria-hidden />
                      )}
                      {copiedField === 'url' ? 'Copied' : 'Copy'}
                    </button>
                  </div>
                </div>

                <div className="rounded-2xl border border-border bg-surface p-3">
                  <p className="text-[11px] font-bold uppercase tracking-[0.1em] text-text-muted">
                    Email
                  </p>
                  <div className="mt-1 flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-semibold text-espresso">
                      {credentialsCard.email}
                    </span>
                    <button
                      type="button"
                      onClick={() => void copyText('email', credentialsCard.email)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-full border border-border px-2.5 py-1 text-[11px] font-semibold text-espresso hover:bg-oat"
                    >
                      {copiedField === 'email' ? (
                        <Check className="h-3 w-3 text-herb" aria-hidden />
                      ) : (
                        <Copy className="h-3 w-3" aria-hidden />
                      )}
                      {copiedField === 'email' ? 'Copied' : 'Copy'}
                    </button>
                  </div>
                </div>

                <div className="rounded-2xl border border-border bg-surface p-3">
                  <p className="text-[11px] font-bold uppercase tracking-[0.1em] text-text-muted">
                    Temporary password
                  </p>
                  <div className="mt-1 flex items-center justify-between gap-2">
                    <code className="truncate font-mono text-xs font-bold text-espresso">
                      {credentialsCard.temporaryPassword}
                    </code>
                    <button
                      type="button"
                      onClick={() => void copyText('pw', credentialsCard.temporaryPassword)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-full border border-border px-2.5 py-1 text-[11px] font-semibold text-espresso hover:bg-oat"
                    >
                      {copiedField === 'pw' ? (
                        <Check className="h-3 w-3 text-herb" aria-hidden />
                      ) : (
                        <Copy className="h-3 w-3" aria-hidden />
                      )}
                      {copiedField === 'pw' ? 'Copied' : 'Copy'}
                    </button>
                  </div>
                </div>
              </div>
            </section>
          )}

          {/* Kitchen Managers card */}
          <section
            aria-labelledby="km-heading"
            className="rounded-3xl border border-border bg-surface p-5 sm:p-6"
          >
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-herb/12 text-herb">
                  <ChefHat className="h-4.5 w-4.5" aria-hidden />
                </div>
                <div>
                  <h2 id="km-heading" className="font-display text-xl font-medium text-espresso">
                    Kitchen Managers
                  </h2>
                  <p className="text-xs text-text-muted">
                    Scoped only to {activeRestaurant?.name}. Sign in at{' '}
                    <Link href="/chef/login" className="font-semibold text-paprika hover:underline">
                      /chef/login
                    </Link>
                    .
                  </p>
                </div>
              </div>

              <button
                type="button"
                onClick={() => void copyText('header-url', signInUrl)}
                className="inline-flex min-h-9 shrink-0 items-center gap-1.5 self-start rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-espresso transition hover:bg-oat sm:self-auto"
              >
                {copiedField === 'header-url' ? (
                  <Check className="h-3.5 w-3.5 text-herb" aria-hidden />
                ) : (
                  <Copy className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                )}
                {copiedField === 'header-url' ? 'Sign-in link copied' : 'Copy sign-in link'}
              </button>
            </div>

            {kitchenManagersQuery.isLoading ? (
              <div className="mt-5 space-y-2.5" aria-busy="true">
                <div className="h-14 animate-pulse rounded-2xl bg-oat/60" />
                <div className="h-14 animate-pulse rounded-2xl bg-oat/50" />
              </div>
            ) : kitchenManagersQuery.isError ? (
              <p role="alert" className="mt-5 text-sm text-paprika">
                Could not load Kitchen Managers.{' '}
                <button
                  type="button"
                  onClick={() => void kitchenManagersQuery.refetch()}
                  className="font-semibold underline"
                >
                  Try again
                </button>
              </p>
            ) : kitchenManagers.length === 0 ? (
              <div className="mt-5 rounded-2xl border border-dashed border-border bg-porcelain px-5 py-8 text-center">
                <p className="text-sm font-semibold text-espresso">No Kitchen Managers yet</p>
                <p className="mx-auto mt-1 max-w-md text-xs leading-5 text-text-muted">
                  Add a Kitchen Manager to give your kitchen team direct access to incoming table
                  orders for {activeRestaurant?.name}. They will sign in at /chef/login without
                  seeing prices or manager settings.
                </p>
                <button
                  type="button"
                  onClick={openAddModal}
                  className="mt-4 inline-flex min-h-10 items-center gap-1.5 rounded-full bg-paprika px-4 text-xs font-semibold text-white transition hover:bg-paprika-dark"
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden />
                  Add kitchen manager
                </button>
              </div>
            ) : (
              <ul className="mt-5 divide-y divide-border">
                {kitchenManagers.map((km) => (
                  <li
                    key={km.user_id}
                    data-testid={`km-row-${km.email}`}
                    className="flex flex-col gap-3 py-4 first:pt-2 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="truncate text-sm font-semibold text-espresso">
                          {km.full_name || km.email}
                        </p>
                        <span className="inline-flex shrink-0 items-center rounded-full bg-herb/12 px-2.5 py-0.5 text-[11px] font-bold text-herb">
                          Kitchen Manager
                        </span>
                        {!km.is_active && (
                          <span className="inline-flex shrink-0 items-center rounded-full bg-oat px-2.5 py-0.5 text-[11px] font-semibold text-text-muted">
                            Inactive
                          </span>
                        )}
                      </div>
                      <p className="mt-0.5 truncate text-xs text-text-muted">{km.email}</p>
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => openResetModal(km)}
                        className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-espresso transition hover:bg-oat"
                      >
                        <KeyRound className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                        Reset password
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setRevokeError(null);
                          setRevokeTarget(km);
                        }}
                        className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-paprika/30 bg-paprika/5 px-3.5 text-xs font-semibold text-paprika transition hover:bg-paprika/15"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden />
                        Revoke
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Other restaurant members card */}
          <section
            aria-labelledby="team-members-heading"
            className="rounded-3xl border border-border bg-surface p-5 sm:p-6"
          >
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-oat text-espresso">
                <Users className="h-4.5 w-4.5" aria-hidden />
              </div>
              <div>
                <h2
                  id="team-members-heading"
                  className="font-display text-xl font-medium text-espresso"
                >
                  Owners, managers &amp; staff
                </h2>
                <p className="text-xs text-text-muted">
                  Workspace accounts with dashboard access to {activeRestaurant?.name}.
                </p>
              </div>
            </div>

            {membershipsQuery.isLoading ? (
              <p role="status" className="mt-5 text-sm text-text-muted">
                Loading members…
              </p>
            ) : otherMembers.length === 0 ? (
              <p className="mt-5 text-sm text-text-muted">No workspace members found.</p>
            ) : (
              <ul className="mt-5 divide-y divide-border">
                {otherMembers.map((member) => (
                  <li
                    key={member.id}
                    className="flex min-w-0 items-center justify-between gap-3 py-3 text-sm"
                  >
                    <span className="min-w-0 break-all text-espresso">
                      {member.email ?? member.user_id}
                    </span>
                    <span className="shrink-0 rounded-full bg-oat px-3 py-1 text-xs font-bold text-espresso">
                      {formatRoleBadge(member.role)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}

      {/* Add Kitchen Manager Modal */}
      {addOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Add kitchen manager"
          className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/40 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md rounded-3xl border border-border bg-surface p-6 shadow-xl">
            <div className="flex items-center justify-between gap-4">
              <div>
                <h2 className="font-display text-2xl font-medium text-espresso">
                  Add kitchen manager
                </h2>
                <p className="mt-0.5 text-xs text-text-muted">
                  Scoped strictly to {activeRestaurant?.name}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close dialog"
                onClick={() => setAddOpen(false)}
                className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted transition hover:bg-oat hover:text-espresso"
              >
                <X className="h-4 w-4" aria-hidden />
              </button>
            </div>

            {formError && (
              <div
                role="alert"
                className="mt-4 rounded-2xl border border-paprika/40 bg-paprika/10 px-4 py-3 text-xs font-medium text-paprika-dark"
              >
                {formError}
              </div>
            )}

            <form onSubmit={(e) => void handleAddKitchenManager(e)} className="mt-5 space-y-4">
              <div>
                <label htmlFor="km-name" className="text-xs font-semibold text-espresso">
                  Full name
                </label>
                <input
                  id="km-name"
                  type="text"
                  autoFocus
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="e.g. Arjun Rao"
                  className={inputClass}
                />
              </div>

              <div>
                <label htmlFor="km-email" className="text-xs font-semibold text-espresso">
                  Work email
                </label>
                <input
                  id="km-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="kitchen@restaurant.in"
                  className={inputClass}
                />
              </div>

              <div>
                <div className="flex items-center justify-between">
                  <label htmlFor="km-password" className="text-xs font-semibold text-espresso">
                    Temporary password
                  </label>
                  <button
                    type="button"
                    onClick={() => setPassword(generateTemporaryPassword())}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-paprika hover:text-paprika-dark"
                  >
                    <RefreshCw className="h-3 w-3" aria-hidden />
                    Generate
                  </button>
                </div>
                <div className="relative">
                  <input
                    id="km-password"
                    type={showAddPw ? 'text' : 'password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="At least 8 characters"
                    className={`${inputClass} pr-11 font-mono`}
                  />
                  <button
                    type="button"
                    aria-label={showAddPw ? 'Hide password' : 'Show password'}
                    onClick={() => setShowAddPw((s) => !s)}
                    className="absolute right-2.5 top-[calc(50%+3px)] -translate-y-1/2 rounded-lg p-1.5 text-text-muted hover:text-espresso"
                  >
                    {showAddPw ? (
                      <EyeOff className="h-4 w-4" aria-hidden />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden />
                    )}
                  </button>
                </div>
                <p className="mt-1.5 text-[11px] text-text-muted">
                  Minimum 8 characters. Shown once after creation so you can share it directly.
                </p>
              </div>

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setAddOpen(false)}
                  className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat hover:text-espresso"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingAdd}
                  className="inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-sm font-semibold text-white transition hover:bg-paprika-dark disabled:opacity-60"
                >
                  {savingAdd ? 'Adding…' : 'Create Kitchen Manager'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Reset Password Modal */}
      {resetTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Reset Kitchen Manager password"
          className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/40 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md rounded-3xl border border-border bg-surface p-6 shadow-xl">
            <div className="flex items-center justify-between gap-4">
              <div>
                <h2 className="font-display text-2xl font-medium text-espresso">Reset password</h2>
                <p className="mt-0.5 text-xs text-text-muted">{resetTarget.email}</p>
              </div>
              <button
                type="button"
                aria-label="Close dialog"
                onClick={() => setResetTarget(null)}
                className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted transition hover:bg-oat hover:text-espresso"
              >
                <X className="h-4 w-4" aria-hidden />
              </button>
            </div>

            {resetError && (
              <div
                role="alert"
                className="mt-4 rounded-2xl border border-paprika/40 bg-paprika/10 px-4 py-3 text-xs font-medium text-paprika-dark"
              >
                {resetError}
              </div>
            )}

            <form onSubmit={(e) => void handleResetPassword(e)} className="mt-5 space-y-4">
              <div>
                <div className="flex items-center justify-between">
                  <label htmlFor="km-reset-password" className="text-xs font-semibold text-espresso">
                    New temporary password
                  </label>
                  <button
                    type="button"
                    onClick={() => setResetPassword(generateTemporaryPassword())}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-paprika hover:text-paprika-dark"
                  >
                    <RefreshCw className="h-3 w-3" aria-hidden />
                    Generate
                  </button>
                </div>
                <div className="relative">
                  <input
                    id="km-reset-password"
                    type={showResetPw ? 'text' : 'password'}
                    autoFocus
                    value={resetPassword}
                    onChange={(e) => setResetPassword(e.target.value)}
                    placeholder="At least 8 characters"
                    className={`${inputClass} pr-11 font-mono`}
                  />
                  <button
                    type="button"
                    aria-label={showResetPw ? 'Hide password' : 'Show password'}
                    onClick={() => setShowResetPw((s) => !s)}
                    className="absolute right-2.5 top-[calc(50%+3px)] -translate-y-1/2 rounded-lg p-1.5 text-text-muted hover:text-espresso"
                  >
                    {showResetPw ? (
                      <EyeOff className="h-4 w-4" aria-hidden />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden />
                    )}
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setResetTarget(null)}
                  className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat hover:text-espresso"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingReset}
                  className="inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-sm font-semibold text-white transition hover:bg-paprika-dark disabled:opacity-60"
                >
                  {savingReset ? 'Resetting…' : 'Save new password'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Revoke Access Modal */}
      {revokeTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Revoke Kitchen Manager access"
          className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/40 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md rounded-3xl border border-border bg-surface p-6 shadow-xl">
            <h2 className="font-display text-2xl font-medium text-espresso">
              Revoke Kitchen Manager access?
            </h2>
            <p className="mt-2 text-sm leading-6 text-text-muted">
              <span className="font-semibold text-espresso">
                {revokeTarget.full_name || revokeTarget.email}
              </span>{' '}
              ({revokeTarget.email}) will immediately lose Kitchen Display access to{' '}
              <span className="font-semibold text-espresso">{activeRestaurant?.name}</span>.
            </p>
            {revokeError && (
              <div
                role="alert"
                className="mt-4 rounded-2xl border border-paprika/40 bg-paprika/10 px-4 py-3 text-xs font-medium text-paprika-dark"
              >
                {revokeError}
              </div>
            )}
            <div className="mt-6 flex items-center justify-end gap-2">
              <button
                type="button"
                disabled={revoking}
                onClick={() => setRevokeTarget(null)}
                className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat hover:text-espresso"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={revoking}
                onClick={() => void handleConfirmRevoke()}
                className="inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-sm font-semibold text-white transition hover:bg-paprika-dark disabled:opacity-60"
              >
                {revoking ? 'Revoking…' : 'Revoke access'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function StaffPage() {
  return (
    <ManagerShell>
      <StaffContent />
    </ManagerShell>
  );
}
