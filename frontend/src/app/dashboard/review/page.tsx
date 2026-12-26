'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Check, CheckCheck, X } from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
import { MenuSubNav } from '@/components/menu/MenuSubNav';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type ChangeSetRecordResponse,
} from '@/lib/api-client';

function ReviewContent() {
  const queryClient = useQueryClient();
  const { activeRestaurant, activeMenu } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;
  const [applying, setApplying] = useState(false);

  const changeSetsQuery = useQuery({
    queryKey: ['change-sets', restId, menuId],
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<ChangeSetRecordResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets`,
        { signal }
      ),
  });

  const pendingChangeSets = useMemo(
    () => (changeSetsQuery.data ?? []).filter((cs) => !cs.applied),
    [changeSetsQuery.data]
  );
  const activeCs = pendingChangeSets[0] ?? null;
  const changes = useMemo(
    () =>
      (activeCs?.change_set.changes ?? []).filter((c) => c.change_type !== 'unchanged_item'),
    [activeCs]
  );

  const refreshAll = () => {
    queryClient.invalidateQueries({ queryKey: ['change-sets', restId, menuId] });
    queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
  };

  const handleAction = async (path: string, message: string) => {
    try {
      await apiFetch(path, { method: 'POST' });
      refreshAll();
      notify('success', message);
    } catch (err) {
      notify('error', 'Action failed', err instanceof ApiError ? err.message : undefined);
    }
  };

  const handleApply = async () => {
    if (!restId || !menuId || !activeCs) return;
    setApplying(true);
    try {
      await apiFetch(
        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/apply`,
        { method: 'POST' }
      );
      refreshAll();
      notify('success', 'Approved changes applied to draft');
    } catch (err) {
      notify('error', 'Apply failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setApplying(false);
    }
  };

  if (!activeRestaurant) return null;

  return (
    <div className="space-y-6">
      <header className="space-y-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
              Review changes
            </h1>
            <p className="mt-1.5 text-sm text-text-muted">
              Accept, check confidence flags, or reject extracted items before adding to draft.
            </p>
          </div>
          {activeCs && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() =>
                  handleAction(
                    `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/approve-all`,
                    'All changes approved'
                  )
                }
                className="inline-flex min-h-10 items-center gap-1.5 rounded-full border border-espresso/25 bg-surface px-4 text-xs font-semibold text-espresso hover:bg-oat"
              >
                <CheckCheck className="h-3.5 w-3.5" aria-hidden />
                Approve all
              </button>
              <button
                type="button"
                disabled={applying}
                onClick={handleApply}
                className="inline-flex min-h-10 items-center rounded-full bg-herb px-5 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-50"
              >
                {applying ? 'Applying…' : `Add ${changes.length} to draft`}
              </button>
            </div>
          )}
        </div>
        <MenuSubNav active="review" pendingCount={changes.length} />
      </header>

      {!activeCs || changes.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-border bg-surface px-6 py-14 text-center">
          <p className="font-display text-2xl text-espresso">Nothing waiting for review</p>
          <p className="mt-1.5 text-sm text-text-muted">
            Import a menu or use voice dictation to generate draft change sets.
          </p>
          <Link
            href="/dashboard/menu"
            className="mt-5 inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-xs font-semibold text-white"
          >
            Back to menu
          </Link>
        </div>
      ) : (
        <div className="space-y-3">
          {changes.map((chg) => {
            const approved = chg.approval_status === 'approved';
            const rejected = chg.approval_status === 'rejected';
            const hasPriceChange = (chg.field_changes ?? []).some((fc) =>
              String(fc.field_path ?? '').includes('price')
            );
            const needsCheck =
              chg.change_type === 'ambiguous_match' ||
              chg.change_type === 'conflict' ||
              hasPriceChange;
            const displayName =
              chg.proposed_item?.original_name ?? chg.item_id ?? chg.change_id;

            return (
              <article
                key={chg.change_id}
                className={`flex flex-col gap-3 rounded-2xl border p-4 sm:flex-row sm:items-center sm:justify-between ${
                  rejected ? 'border-border/60 bg-oat/30 opacity-60' : 'border-border bg-surface'
                }`}
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-espresso">
                      {displayName}
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
                        needsCheck
                          ? 'bg-marigold/25 text-espresso'
                          : 'bg-herb/15 text-herb'
                      }`}
                    >
                      {needsCheck ? (
                        <>
                          <AlertTriangle className="h-3 w-3" aria-hidden />
                          {hasPriceChange ? 'Check price' : 'Possible duplicate'}
                        </>
                      ) : (
                        'High confidence'
                      )}
                    </span>
                  </div>
                  <p className="text-xs text-text-muted">
                    {chg.change_type.replace(/_/g, ' ')}
                    {chg.target_category_name ? ` · ${chg.target_category_name}` : ''}
                  </p>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  {(chg.change_type === 'ambiguous_match' || chg.change_type === 'conflict') && (
                    <>
                      {(chg.candidate_item_ids ?? []).length > 0 && (
                        <button
                          type="button"
                          onClick={() =>
                            apiFetch(
                              `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/changes/${chg.change_id}/resolve`,
                              {
                                method: 'POST',
                                body: JSON.stringify({
                                  action: 'select_existing',
                                  existing_item_id: chg.candidate_item_ids?.[0],
                                }),
                              }
                            )
                              .then(() => {
                                refreshAll();
                                notify('success', 'Linked to existing item');
                              })
                              .catch((err) =>
                                notify('error', 'Resolve failed', err instanceof ApiError ? err.message : undefined)
                              )
                          }
                          className="inline-flex min-h-8 items-center rounded-full border border-espresso/25 bg-surface px-3 text-xs font-semibold text-espresso hover:bg-oat"
                        >
                          Use existing
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() =>
                          apiFetch(
                            `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/changes/${chg.change_id}/resolve`,
                            {
                              method: 'POST',
                              body: JSON.stringify({ action: 'create_distinct' }),
                            }
                          )
                            .then(() => {
                              refreshAll();
                              notify('success', 'Marked as distinct dish');
                            })
                            .catch((err) =>
                              notify('error', 'Resolve failed', err instanceof ApiError ? err.message : undefined)
                            )
                        }
                        className="inline-flex min-h-8 items-center rounded-full border border-border bg-porcelain px-3 text-xs font-semibold text-espresso hover:bg-oat"
                      >
                        Create distinct
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    onClick={() =>
                      handleAction(
                        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/changes/${chg.change_id}/approve`,
                        'Change approved'
                      )
                    }
                    className={`inline-flex min-h-8 items-center gap-1 rounded-full px-3 text-xs font-semibold transition ${
                      approved
                        ? 'bg-herb text-white'
                        : 'border border-herb/40 bg-herb/10 text-herb hover:bg-herb/20'
                    }`}
                  >
                    <Check className="h-3.5 w-3.5" aria-hidden />
                    Accept
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      handleAction(
                        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/changes/${chg.change_id}/reject`,
                        'Change rejected'
                      )
                    }
                    className={`inline-flex min-h-8 items-center gap-1 rounded-full px-3 text-xs font-semibold transition ${
                      rejected
                        ? 'bg-paprika text-white'
                        : 'border border-border bg-porcelain text-text-muted hover:text-paprika'
                    }`}
                  >
                    <X className="h-3.5 w-3.5" aria-hidden />
                    Reject
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default function ReviewPage() {
  return (
    <ManagerShell>
      <ReviewContent />
    </ManagerShell>
  );
}
