'use client';

import React, { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { ArrowLeft, Check, Pencil, Plus, Trash2, X } from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type RestaurantResponse,
  type TableResponse,
} from '@/lib/api-client';

type Step = 'details' | 'tables';

interface DraftTable {
  localId: string;
  name: string;
  seats: number;
  persistedId?: string;
  error?: string;
}

const DEFAULT_TABLES: DraftTable[] = [
  { localId: 'tbl-default-1', name: 'Table 1', seats: 2 },
  { localId: 'tbl-default-2', name: 'Table 2', seats: 4 },
  { localId: 'tbl-default-3', name: 'Table 3', seats: 6 },
];

function slugifyRestaurantName(name: string): string {
  const base = name
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 100);
  if (base.length >= 2) return base;
  return base ? `${base}-venue` : 'restaurant';
}

function generateLocalId(): string {
  return `tbl-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

function OnboardingTopBar({ onSignOut }: { onSignOut: () => void }) {
  return (
    <header className="sticky top-0 z-20 border-b border-border bg-porcelain/95 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-5 sm:px-8">
        <div className="flex min-w-0 items-center gap-3 sm:gap-4">
          <Link
            href="/dashboard/restaurants"
            className="shrink-0 font-display text-2xl font-semibold tracking-tight text-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
          >
            palate.
          </Link>
          <span className="h-4 w-px shrink-0 bg-border" aria-hidden />
          <span className="truncate text-sm font-medium text-text-muted">Restaurant setup</span>
        </div>
        <button
          type="button"
          onClick={onSignOut}
          className="shrink-0 rounded-full px-3.5 py-2 text-sm font-semibold text-espresso transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
        >
          Sign out
        </button>
      </div>
    </header>
  );
}

function OnboardingSidePanel({ step }: { step: Step }) {
  const isDetails = step === 'details';

  return (
    <aside className="hidden flex-col justify-between bg-oat px-8 py-12 md:flex lg:px-12 lg:py-14">
      <div>
        <h1 className="font-display text-3xl leading-[1.15] font-medium tracking-tight text-espresso lg:text-[2.25rem]">
          {isDetails ? "Let's get your restaurant ready." : 'Almost ready for guests.'}
        </h1>

        <ol className="mt-10 space-y-5" aria-label="Setup steps">
          <li className="flex items-center gap-3.5">
            <span
              className={`font-sans text-xs font-bold tracking-[0.12em] ${
                isDetails ? 'text-paprika' : 'text-text-muted'
              }`}
            >
              01
            </span>
            <span
              className={`text-sm font-semibold ${
                isDetails ? 'text-paprika' : 'text-text-muted'
              }`}
            >
              Restaurant details
            </span>
            {!isDetails && <Check className="ml-auto h-4 w-4 text-herb" aria-hidden />}
          </li>

          <li className="flex items-center gap-3.5">
            <span
              className={`font-sans text-xs font-bold tracking-[0.12em] ${
                !isDetails ? 'text-paprika' : 'text-text-muted'
              }`}
            >
              02
            </span>
            <span
              className={`text-sm font-semibold ${
                !isDetails ? 'text-paprika' : 'text-text-muted'
              }`}
            >
              Table setup
            </span>
          </li>
        </ol>
      </div>

      <p className="max-w-xs text-sm leading-6 text-text-muted">
        {isDetails
          ? 'You can finish the rest in your workspace. Nothing is published yet.'
          : 'You can change tables any time. QR codes are created when you finish.'}
      </p>
    </aside>
  );
}

function OnboardingPageInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { ready, user, logout, refreshWorkspaces, setActiveRestaurantId } = useAuth();
  const { notify } = useToast();

  const initialStepParam = searchParams.get('step');
  const initialRestaurantId = searchParams.get('restaurantId');

  const [step, setStep] = useState<Step>(
    initialStepParam === 'tables' && initialRestaurantId ? 'tables' : 'details'
  );
  const [restaurantId, setRestaurantId] = useState<string | null>(initialRestaurantId);
  const [resuming, setResuming] = useState<boolean>(Boolean(initialRestaurantId));

  // Step 1 form state
  const [name, setName] = useState('');
  const [city, setCity] = useState('');
  const [phone, setPhone] = useState('');
  const [nameError, setNameError] = useState<string | null>(null);
  const [detailsError, setDetailsError] = useState<string | null>(null);
  const [savingDetails, setSavingDetails] = useState(false);

  // Step 2 table state
  const [tables, setTables] = useState<DraftTable[]>(DEFAULT_TABLES);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [isAdding, setIsAdding] = useState(false);
  const [editorName, setEditorName] = useState('');
  const [editorSeats, setEditorSeats] = useState('4');
  const [editorError, setEditorError] = useState<string | null>(null);
  const [tablesError, setTablesError] = useState<string | null>(null);
  const [finishing, setFinishing] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const skipNextResumeIdRef = useRef<string | null>(null);

  useEffect(() => {
    if (ready && !user) {
      router.replace('/login');
    }
  }, [ready, user, router]);

  // Resume an existing restaurant when ?restaurantId=<id> is provided directly.
  useEffect(() => {
    if (!ready || !user || !initialRestaurantId) {
      return;
    }
    if (skipNextResumeIdRef.current === initialRestaurantId) {
      return;
    }

    let active = true;
    (async () => {
      try {
        const [rest, existingTables] = await Promise.all([
          apiFetch<RestaurantResponse>(`/api/v1/restaurants/${initialRestaurantId}`),
          apiFetch<TableResponse[]>(`/api/v1/restaurants/${initialRestaurantId}/tables`),
        ]);
        if (!active) return;
        setRestaurantId(rest.id);
        setName(rest.name || '');
        setCity(rest.city || '');
        setPhone(rest.phone || '');
        if (existingTables.length > 0) {
          setTables(
            existingTables.map((t) => ({
              localId: t.id,
              persistedId: t.id,
              name: t.name,
              seats: t.capacity ?? 4,
            }))
          );
        }
        if (initialStepParam === 'tables') {
          setStep('tables');
        }
      } catch (err) {
        if (!active) return;
        setDetailsError(
          err instanceof ApiError
            ? err.message
            : 'Could not load that restaurant setup. You can start a new one below.'
        );
        setRestaurantId(null);
        setStep('details');
      } finally {
        if (active) setResuming(false);
      }
    })();

    return () => {
      active = false;
    };
  }, [ready, user, initialRestaurantId, initialStepParam]);

  const totalSeats = useMemo(
    () => tables.reduce((sum, t) => sum + (Number.isFinite(t.seats) ? t.seats : 0), 0),
    [tables]
  );

  const handleSignOut = () => {
    logout();
    router.push('/login');
  };

  const createRestaurantWithUniqueSlug = async (payload: {
    name: string;
    city: string | null;
    phone: string | null;
  }): Promise<RestaurantResponse> => {
    const baseSlug = slugifyRestaurantName(payload.name);
    for (let attempt = 1; attempt <= 10; attempt += 1) {
      const candidateSlug = attempt === 1 ? baseSlug : `${baseSlug}-${attempt}`;
      try {
        return await apiFetch<RestaurantResponse>('/api/v1/restaurants', {
          method: 'POST',
          body: JSON.stringify({
            name: payload.name,
            slug: candidateSlug,
            currency: 'INR',
            city: payload.city,
            phone: payload.phone,
          }),
        });
      } catch (err) {
        if (err instanceof ApiError && err.status === 409 && attempt < 10) {
          continue;
        }
        throw err;
      }
    }
    throw new Error('Could not generate a unique restaurant link. Please try a different name.');
  };

  const handleDetailsSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setDetailsError(null);

    const trimmedName = name.trim();
    if (trimmedName.length < 2) {
      setNameError('Enter at least 2 characters for your restaurant name.');
      return;
    }
    setNameError(null);

    const trimmedCity = city.trim() || null;
    const trimmedPhone = phone.trim() || null;

    setSavingDetails(true);
    try {
      let saved: RestaurantResponse;
      if (restaurantId) {
        saved = await apiFetch<RestaurantResponse>(`/api/v1/restaurants/${restaurantId}`, {
          method: 'PATCH',
          body: JSON.stringify({
            name: trimmedName,
            city: trimmedCity,
            phone: trimmedPhone,
          }),
        });
      } else {
        saved = await createRestaurantWithUniqueSlug({
          name: trimmedName,
          city: trimmedCity,
          phone: trimmedPhone,
        });
      }

      skipNextResumeIdRef.current = saved.id;
      setRestaurantId(saved.id);
      setStep('tables');
      if (typeof window !== 'undefined') {
        window.history.replaceState(
          null,
          '',
          `/dashboard/onboarding?step=tables&restaurantId=${saved.id}`
        );
      }
    } catch (err) {
      setDetailsError(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : 'Could not save restaurant details. Please try again.'
      );
    } finally {
      setSavingDetails(false);
    }
  };

  const openAddEditor = () => {
    setTablesError(null);
    setEditorError(null);
    setEditingId(null);
    setIsAdding(true);
    const nextNum = tables.length + 1;
    setEditorName(`Table ${nextNum}`);
    setEditorSeats('4');
  };

  const openEditEditor = (row: DraftTable) => {
    setTablesError(null);
    setEditorError(null);
    setIsAdding(false);
    setEditingId(row.localId);
    setEditorName(row.name);
    setEditorSeats(String(row.seats));
  };

  const cancelEditor = () => {
    setIsAdding(false);
    setEditingId(null);
    setEditorError(null);
  };

  const validateEditor = (targetLocalId: string | null): { name: string; seats: number } | null => {
    const cleanName = editorName.trim();
    if (!cleanName) {
      setEditorError('Enter a table name.');
      return null;
    }
    const duplicate = tables.some(
      (t) =>
        t.localId !== targetLocalId && t.name.trim().toLowerCase() === cleanName.toLowerCase()
    );
    if (duplicate) {
      setEditorError(`"${cleanName}" is already in your list.`);
      return null;
    }
    const seatsNum = Number(editorSeats);
    if (!Number.isInteger(seatsNum) || seatsNum < 1 || seatsNum > 99) {
      setEditorError('Seats must be a whole number between 1 and 99.');
      return null;
    }
    setEditorError(null);
    return { name: cleanName, seats: seatsNum };
  };

  const handleSaveNewTable = () => {
    const valid = validateEditor(null);
    if (!valid) return;
    setTables((prev) => [
      ...prev,
      { localId: generateLocalId(), name: valid.name, seats: valid.seats },
    ]);
    setIsAdding(false);
    setEditorName('');
    setEditorSeats('4');
  };

  const handleSaveEditTable = async (row: DraftTable) => {
    const valid = validateEditor(row.localId);
    if (!valid) return;

    if (row.persistedId && restaurantId) {
      try {
        await apiFetch<TableResponse>(
          `/api/v1/restaurants/${restaurantId}/tables/${row.persistedId}`,
          {
            method: 'PATCH',
            body: JSON.stringify({ name: valid.name, capacity: valid.seats }),
          }
        );
      } catch (err) {
        setEditorError(
          err instanceof ApiError ? err.message : 'Could not update table. Please try again.'
        );
        return;
      }
    }

    setTables((prev) =>
      prev.map((t) =>
        t.localId === row.localId
          ? { ...t, name: valid.name, seats: valid.seats, error: undefined }
          : t
      )
    );
    setEditingId(null);
  };

  const handleRemoveTable = async (row: DraftTable) => {
    setTablesError(null);
    if (row.persistedId && restaurantId) {
      setDeletingId(row.localId);
      try {
        await apiFetch(`/api/v1/restaurants/${restaurantId}/tables/${row.persistedId}/archive`, {
          method: 'POST',
        });
      } catch (err) {
        setTablesError(
          err instanceof ApiError ? err.message : `Could not remove "${row.name}".`
        );
        setDeletingId(null);
        return;
      } finally {
        setDeletingId(null);
      }
    }
    setTables((prev) => prev.filter((t) => t.localId !== row.localId));
    if (editingId === row.localId) {
      setEditingId(null);
    }
  };

  const handleFinishSetup = async () => {
    setTablesError(null);
    if (editingId || isAdding) {
      setTablesError('Save or cancel the open table editor before finishing.');
      return;
    }
    if (!restaurantId) {
      setStep('details');
      setDetailsError('Please save your restaurant details first.');
      return;
    }
    if (tables.length < 1) {
      setTablesError('Add at least 1 table to finish setup.');
      return;
    }

    setFinishing(true);
    const pending = tables.filter((t) => !t.persistedId);
    const updatedTables = [...tables];
    const failedNames: string[] = [];

    for (const row of pending) {
      try {
        const created = await apiFetch<TableResponse>(
          `/api/v1/restaurants/${restaurantId}/tables`,
          {
            method: 'POST',
            body: JSON.stringify({
              name: row.name.trim(),
              capacity: row.seats,
              status: 'active',
            }),
          }
        );
        const idx = updatedTables.findIndex((t) => t.localId === row.localId);
        if (idx !== -1) {
          updatedTables[idx] = {
            ...updatedTables[idx],
            persistedId: created.id,
            error: undefined,
          };
        }
      } catch (err) {
        const message =
          err instanceof ApiError ? err.message : 'Failed to create table. Please try again.';
        const idx = updatedTables.findIndex((t) => t.localId === row.localId);
        if (idx !== -1) {
          updatedTables[idx] = { ...updatedTables[idx], error: message };
        }
        failedNames.push(row.name);
      }
    }

    setTables(updatedTables);

    if (failedNames.length > 0) {
      setFinishing(false);
      setTablesError(
        `Could not add ${failedNames.join(', ')}. Your restaurant and other tables are saved — fix or retry below.`
      );
      return;
    }

    try {
      await refreshWorkspaces();
      setActiveRestaurantId(restaurantId);
      notify('success', 'Restaurant ready', 'Your tables and QR codes are set up.');
      router.push('/dashboard');
    } catch {
      setFinishing(false);
      notify('success', 'Setup complete', 'Redirecting to your workspace.');
      router.push('/dashboard');
    }
  };

  if (!ready || !user || resuming) {
    return (
      <div className="flex min-h-screen flex-col bg-porcelain font-sans text-espresso">
        <OnboardingTopBar onSignOut={handleSignOut} />
        <main className="mx-auto flex w-full max-w-md flex-1 items-center justify-center px-6 py-16">
          <div className="flex items-center gap-3 text-sm font-medium text-text-muted">
            <span
              aria-hidden
              className="h-4 w-4 animate-spin rounded-full border-2 border-border border-t-paprika"
            />
            Loading setup…
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-porcelain font-sans text-espresso">
      <OnboardingTopBar onSignOut={handleSignOut} />

      <div className="mx-auto grid w-full max-w-6xl flex-1 grid-cols-1 md:grid-cols-[minmax(240px,1fr)_2fr]">
        <OnboardingSidePanel step={step} />

        <main className="flex flex-col justify-center px-5 py-10 sm:px-8 md:px-10 lg:px-16 lg:py-14">
          <div className="mx-auto w-full max-w-xl">
            {step === 'details' ? (
              <section aria-labelledby="onboarding-details-heading">
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-paprika">
                  Step 1 of 2
                </p>
                <h2
                  id="onboarding-details-heading"
                  className="mt-2 font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl"
                >
                  Restaurant details
                </h2>
                <p className="mt-2 text-base text-text-muted">Tell us where guests will dine.</p>

                {detailsError && (
                  <div
                    role="alert"
                    className="mt-6 rounded-xl border border-paprika/40 bg-paprika/5 px-4 py-3 text-sm font-medium text-paprika"
                  >
                    {detailsError}
                  </div>
                )}

                <form onSubmit={handleDetailsSubmit} noValidate className="mt-8 space-y-5">
                  <div>
                    <label
                      htmlFor="restaurant-name"
                      className="mb-2 block text-sm font-semibold text-espresso"
                    >
                      Restaurant name
                    </label>
                    <input
                      id="restaurant-name"
                      type="text"
                      required
                      value={name}
                      onChange={(e) => {
                        setName(e.target.value);
                        if (nameError) setNameError(null);
                      }}
                      placeholder="e.g. Cafe Stories"
                      aria-invalid={!!nameError}
                      aria-describedby={nameError ? 'restaurant-name-error' : undefined}
                      className={`min-h-12 w-full rounded-xl border bg-surface px-4 py-3 text-base text-espresso placeholder:text-text-muted/70 focus:outline-2 focus:outline-offset-1 ${
                        nameError
                          ? 'border-paprika focus:outline-paprika'
                          : 'border-border focus:border-paprika focus:outline-paprika/40'
                      }`}
                    />
                    {nameError && (
                      <p
                        id="restaurant-name-error"
                        role="alert"
                        className="mt-2 text-sm font-medium text-paprika"
                      >
                        {nameError}
                      </p>
                    )}
                  </div>

                  <div>
                    <label
                      htmlFor="restaurant-city"
                      className="mb-2 block text-sm font-semibold text-espresso"
                    >
                      City or locality
                    </label>
                    <input
                      id="restaurant-city"
                      type="text"
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      placeholder="e.g. Koramangala, Bengaluru"
                      className="min-h-12 w-full rounded-xl border border-border bg-surface px-4 py-3 text-base text-espresso placeholder:text-text-muted/70 focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="restaurant-phone"
                      className="mb-2 block text-sm font-semibold text-espresso"
                    >
                      Contact number{' '}
                      <span className="font-normal text-text-muted">(optional)</span>
                    </label>
                    <input
                      id="restaurant-phone"
                      type="tel"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                      placeholder="e.g. +91 98765 43210"
                      className="min-h-12 w-full rounded-xl border border-border bg-surface px-4 py-3 text-base text-espresso placeholder:text-text-muted/70 focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                    />
                  </div>

                  <div className="pt-3">
                    <button
                      type="submit"
                      disabled={savingDetails}
                      className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-full bg-paprika px-6 py-3 text-sm font-semibold text-white transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {savingDetails && (
                        <span
                          aria-hidden
                          className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white"
                        />
                      )}
                      {savingDetails ? 'Saving…' : 'Continue'}
                    </button>
                  </div>
                </form>

                <div className="mt-5">
                  <Link
                    href="/dashboard/restaurants"
                    className="inline-flex items-center gap-1.5 text-sm font-semibold text-text-muted transition hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
                  >
                    Cancel and return
                  </Link>
                </div>
              </section>
            ) : (
              <section aria-labelledby="onboarding-tables-heading">
                <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-[0.14em] text-paprika">
                      Step 2 of 2
                    </p>
                    <h2
                      id="onboarding-tables-heading"
                      className="mt-2 font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl"
                    >
                      Add your tables
                    </h2>
                    <p className="mt-2 text-base text-text-muted">
                      Start with a few. You can add more later.
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={openAddEditor}
                    disabled={finishing}
                    className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 self-start rounded-full bg-paprika px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso disabled:opacity-50 sm:self-auto"
                  >
                    <Plus className="h-4 w-4" aria-hidden />
                    Add table
                  </button>
                </div>

                {tablesError && (
                  <div
                    role="alert"
                    className="mt-6 rounded-xl border border-paprika/40 bg-paprika/5 px-4 py-3 text-sm font-medium text-paprika"
                  >
                    {tablesError}
                  </div>
                )}

                <div className="mt-7 space-y-3">
                  {tables.map((row) => {
                    const isEditing = editingId === row.localId;

                    if (isEditing) {
                      return (
                        <div
                          key={row.localId}
                          className="rounded-2xl border border-paprika/50 bg-surface p-4 shadow-xs"
                        >
                          <div className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_7rem]">
                            <div>
                              <label
                                htmlFor={`edit-name-${row.localId}`}
                                className="mb-1.5 block text-xs font-semibold text-espresso"
                              >
                                Table name
                              </label>
                              <input
                                id={`edit-name-${row.localId}`}
                                type="text"
                                value={editorName}
                                onChange={(e) => setEditorName(e.target.value)}
                                className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                              />
                            </div>
                            <div>
                              <label
                                htmlFor={`edit-seats-${row.localId}`}
                                className="mb-1.5 block text-xs font-semibold text-espresso"
                              >
                                Seats
                              </label>
                              <input
                                id={`edit-seats-${row.localId}`}
                                type="number"
                                min={1}
                                max={99}
                                value={editorSeats}
                                onChange={(e) => setEditorSeats(e.target.value)}
                                className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                              />
                            </div>
                          </div>
                          {editorError && (
                            <p role="alert" className="mt-2 text-xs font-medium text-paprika">
                              {editorError}
                            </p>
                          )}
                          <div className="mt-3 flex items-center justify-end gap-2">
                            <button
                              type="button"
                              onClick={cancelEditor}
                              className="inline-flex min-h-9 items-center gap-1 rounded-full px-3.5 text-xs font-semibold text-text-muted transition hover:bg-oat hover:text-espresso"
                            >
                              <X className="h-3.5 w-3.5" aria-hidden />
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={() => handleSaveEditTable(row)}
                              className="inline-flex min-h-9 items-center gap-1 rounded-full bg-paprika px-4 text-xs font-semibold text-white transition hover:bg-paprika-dark"
                            >
                              Save
                            </button>
                          </div>
                        </div>
                      );
                    }

                    return (
                      <div
                        key={row.localId}
                        className={`flex items-center justify-between gap-4 rounded-2xl border bg-surface px-5 py-4 ${
                          row.error ? 'border-paprika/60' : 'border-border'
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <p className="truncate text-sm font-semibold text-espresso">
                              {row.name}
                            </p>
                            {row.persistedId && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-herb/10 px-2 py-0.5 text-[11px] font-semibold text-herb">
                                <Check className="h-3 w-3" aria-hidden />
                                Saved
                              </span>
                            )}
                          </div>
                          <p className="mt-0.5 text-xs text-text-muted">Seats {row.seats}</p>
                          {row.error && (
                            <p role="alert" className="mt-1 text-xs font-medium text-paprika">
                              {row.error}
                            </p>
                          )}
                        </div>

                        <div className="flex shrink-0 items-center gap-2">
                          <button
                            type="button"
                            onClick={() => openEditEditor(row)}
                            disabled={finishing || deletingId === row.localId}
                            className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-espresso transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso disabled:opacity-50"
                          >
                            <Pencil className="h-3.5 w-3.5" aria-hidden />
                            Edit
                          </button>
                          <button
                            type="button"
                            aria-label={`Remove ${row.name}`}
                            onClick={() => handleRemoveTable(row)}
                            disabled={finishing || deletingId === row.localId}
                            className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted transition hover:bg-paprika/10 hover:text-paprika focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso disabled:opacity-50"
                          >
                            <Trash2 className="h-4 w-4" aria-hidden />
                          </button>
                        </div>
                      </div>
                    );
                  })}

                  {isAdding && (
                    <div className="rounded-2xl border border-paprika/50 bg-surface p-4 shadow-xs">
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_7rem]">
                        <div>
                          <label
                            htmlFor="new-table-name"
                            className="mb-1.5 block text-xs font-semibold text-espresso"
                          >
                            Table name
                          </label>
                          <input
                            id="new-table-name"
                            type="text"
                            autoFocus
                            value={editorName}
                            onChange={(e) => setEditorName(e.target.value)}
                            placeholder="e.g. Table 4"
                            className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                          />
                        </div>
                        <div>
                          <label
                            htmlFor="new-table-seats"
                            className="mb-1.5 block text-xs font-semibold text-espresso"
                          >
                            Seats
                          </label>
                          <input
                            id="new-table-seats"
                            type="number"
                            min={1}
                            max={99}
                            value={editorSeats}
                            onChange={(e) => setEditorSeats(e.target.value)}
                            className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                          />
                        </div>
                      </div>
                      {editorError && (
                        <p role="alert" className="mt-2 text-xs font-medium text-paprika">
                          {editorError}
                        </p>
                      )}
                      <div className="mt-3 flex items-center justify-end gap-2">
                        <button
                          type="button"
                          onClick={cancelEditor}
                          className="inline-flex min-h-9 items-center gap-1 rounded-full px-3.5 text-xs font-semibold text-text-muted transition hover:bg-oat hover:text-espresso"
                        >
                          <X className="h-3.5 w-3.5" aria-hidden />
                          Cancel
                        </button>
                        <button
                          type="button"
                          onClick={handleSaveNewTable}
                          className="inline-flex min-h-9 items-center gap-1 rounded-full bg-paprika px-4 text-xs font-semibold text-white transition hover:bg-paprika-dark"
                        >
                          Save
                        </button>
                      </div>
                    </div>
                  )}

                  {tables.length === 0 && !isAdding && (
                    <div className="rounded-2xl border border-dashed border-border bg-surface/60 px-5 py-8 text-center">
                      <p className="text-sm font-medium text-espresso">No tables yet</p>
                      <p className="mt-1 text-xs text-text-muted">
                        Add at least 1 table to finish setting up your restaurant.
                      </p>
                    </div>
                  )}
                </div>

                {/* Oat summary strip */}
                <div className="mt-6 flex flex-col gap-1 rounded-2xl bg-oat px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
                  <p className="text-sm font-semibold text-espresso">
                    {tables.length} {tables.length === 1 ? 'table' : 'tables'} · {totalSeats}{' '}
                    {totalSeats === 1 ? 'seat' : 'seats'}
                  </p>
                  <p className="text-xs font-medium text-text-muted">
                    QR codes will be ready after setup
                  </p>
                </div>

                <div className="mt-6">
                  <button
                    type="button"
                    onClick={handleFinishSetup}
                    disabled={finishing || tables.length < 1}
                    className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-full bg-paprika px-6 py-3 text-sm font-semibold text-white transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {finishing && (
                      <span
                        aria-hidden
                        className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white"
                      />
                    )}
                    {finishing ? 'Setting up tables…' : 'Finish setup'}
                  </button>
                </div>

                <div className="mt-5">
                  <button
                    type="button"
                    onClick={() => {
                      setTablesError(null);
                      setEditingId(null);
                      setIsAdding(false);
                      setStep('details');
                    }}
                    disabled={finishing}
                    className="inline-flex items-center gap-1.5 text-sm font-semibold text-text-muted transition hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso disabled:opacity-50"
                  >
                    <ArrowLeft className="h-4 w-4" aria-hidden />
                    Back
                  </button>
                </div>
              </section>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}

export default function OnboardingPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-porcelain font-sans text-sm text-text-muted">
          Loading setup…
        </div>
      }
    >
      <OnboardingPageInner />
    </Suspense>
  );
}
