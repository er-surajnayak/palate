'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Check, CheckCheck, Info, X } from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
import { MenuSubNav } from '@/components/menu/MenuSubNav';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type ChangeSetRecordResponse,
  type RevisionDetailResponse,
} from '@/lib/api-client';

function ReviewContent() {
  const queryClient = useQueryClient();
  const { activeRestaurant, activeMenu, refreshWorkspaces } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;
  const [applying, setApplying] = useState(false);
  const [confirmApplyOpen, setConfirmApplyOpen] = useState(false);

  // Same stale-workspace guard as the menu page: an import completed
  // elsewhere may not be reflected in activeMenu yet.
  const refreshedOnMountRef = useRef(false);
  useEffect(() => {
    if (!refreshedOnMountRef.current && restId && menuId && !activeMenu?.current_draft_revision_id) {
      refreshedOnMountRef.current = true;
      refreshWorkspaces().catch(() => {});
    }
  }, [restId, menuId, activeMenu?.current_draft_revision_id, refreshWorkspaces]);

  const changeSetsQuery = useQuery({
    queryKey: ['change-sets', restId, menuId],
    refetchOnMount: 'always',
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<ChangeSetRecordResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets`,
        { signal }
      ),
  });

  // create_new imports write straight into a draft revision with no
  // change-set, so the empty state needs the draft to explain itself.
  const draftQuery = useQuery({
    queryKey: ['menu-draft', restId, menuId],
    refetchOnMount: 'always',
    enabled: Boolean(restId && menuId && activeMenu?.current_draft_revision_id),
    queryFn: ({ signal }) =>
      apiFetch<RevisionDetailResponse>(`/api/v1/restaurants/${restId}/menus/${menuId}/draft`, {
        signal,
      }),
  });

  const draftItemCount = useMemo(() => {
    let count = 0;
    for (const cat of draftQuery.data?.snapshot?.categories ?? []) {
      count += (cat.items ?? []).filter((i) => !i.is_archived).length;
      for (const sub of cat.subcategories ?? []) {
        count += (sub.items ?? []).filter((i) => !i.is_archived).length;
      }
    }
    return count;
  }, [draftQuery.data]);

  const hasUnpublishedDraft =
    Boolean(activeMenu?.current_draft_revision_id) &&
    activeMenu?.current_draft_revision_id !== activeMenu?.current_published_revision_id;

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

  const approvedCount = useMemo(
    () => changes.filter((c) => c.approval_status === 'approved').length,
    [changes]
  );
  const pendingCount = useMemo(
    () => changes.filter((c) => c.approval_status === 'pending').length,
    [changes]
  );
  const rejectedCount = useMemo(
    () => changes.filter((c) => c.approval_status === 'rejected').length,
    [changes]
  );
  const approvedRemovals = useMemo(
    () =>
      changes.filter(
        (c) => c.approval_status === 'approved' && c.change_type === 'removal_candidate'
      ),
    [changes]
  );
  const unresolvedConflicts = useMemo(
    () =>
      changes.filter(
        (c) =>
          (c.change_type === 'conflict' || c.change_type === 'ambiguous_match') &&
          !c.resolution_action
      ),
    [changes]
  );

  const refreshAll = async () => {
    await refreshWorkspaces();
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['change-sets', restId, menuId] }),
      queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] }),
      queryClient.invalidateQueries({ queryKey: ['menu-revisions', restId, menuId] }),
    ]);
  };

  const handleAction = async (path: string, message: string) => {
    try {
      await apiFetch(path, { method: 'POST' });
      await refreshAll();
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
      setConfirmApplyOpen(false);
      await refreshAll();
      notify('success', 'Approved changes applied to draft');
    } catch (err) {
      notify('error', 'Apply failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setApplying(false);
    }
  };

  if (!activeRestaurant) return null;

  const canApply = unresolvedConflicts.length === 0 && approvedCount > 0 && !applying;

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
                  void handleAction(
                    `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/approve-all`,
                    'All valid changes approved'
                  )
                }
                className="inline-flex min-h-10 items-center gap-1.5 rounded-full border border-espresso/25 bg-surface px-4 text-xs font-semibold text-espresso hover:bg-oat"
              >
                <CheckCheck className="h-3.5 w-3.5" aria-hidden />
                Approve all
              </button>
              <button
                type="button"
                disabled={!canApply}
                onClick={() => setConfirmApplyOpen(true)}
                className="inline-flex min-h-10 items-center rounded-full bg-herb px-5 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-50"
              >
                {applying ? 'Applying…' : `Add ${approvedCount} approved to draft`}
              </button>
            </div>
          )}
        </div>
        <MenuSubNav active="review" pendingCount={changes.length} />
      </header>

      {activeCs && changes.length > 0 && unresolvedConflicts.length > 0 && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-2xl border border-paprika/40 bg-paprika/5 px-4 py-3 text-xs text-paprika"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <div>
            <p className="font-semibold">
              Resolve {unresolvedConflicts.length}{' '}
              {unresolvedConflicts.length === 1 ? 'conflict' : 'conflicts'} before applying
            </p>
            <p className="mt-0.5 text-paprika/90">
              Choose &ldquo;Use existing&rdquo; or &ldquo;Create distinct&rdquo; on flagged items below.
            </p>
          </div>
        </div>
      )}

      {activeCs && changes.length > 0 && unresolvedConflicts.length === 0 && approvedCount === 0 && pendingCount > 0 && (
        <div
          role="status"
          className="flex items-start gap-2.5 rounded-2xl border border-border bg-oat/55 px-4 py-3 text-xs text-espresso"
        >
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-text-muted" aria-hidden />
          <div>
            <p className="font-semibold">No changes approved yet</p>
            <p className="mt-0.5 text-text-muted">
              Click &ldquo;Approve all&rdquo; or accept individual items below before applying to draft.
            </p>
          </div>
        </div>
      )}

      {!activeCs || changes.length === 0 ? (
        hasUnpublishedDraft && draftItemCount > 0 ? (
          <div className="rounded-3xl border border-dashed border-border bg-surface px-6 py-14 text-center">
            <p className="font-display text-2xl text-espresso">Your imported menu is in draft</p>
            <p className="mx-auto mt-1.5 max-w-md text-sm text-text-muted">
              This import went straight into your draft menu ({draftItemCount}{' '}
              {draftItemCount === 1 ? 'dish' : 'dishes'}), so there are no change sets to approve
              here. Review the dishes in your menu, then publish when ready — guests don&rsquo;t
              see the draft until you do.
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
              <Link
                href="/dashboard/menu"
                className="inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-xs font-semibold text-white"
              >
                Review draft menu
              </Link>
              <Link
                href="/dashboard/revisions"
                className="inline-flex min-h-10 items-center rounded-full border border-espresso/25 bg-surface px-5 text-xs font-semibold text-espresso hover:bg-oat"
              >
                Publish
              </Link>
            </div>
          </div>
        ) : (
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
        )
      ) : (
        <div className="space-y-3">
          {changes.map((chg) => {
            const approved = chg.approval_status === 'approved';
            const rejected = chg.approval_status === 'rejected';
            const hasPriceChange = (chg.field_changes ?? []).some((fc) =>
              String(fc.field_path ?? '').includes('price')
            );
            const isConflict =
              chg.change_type === 'ambiguous_match' || chg.change_type === 'conflict';
            const needsCheck = (isConflict && !chg.resolution_action) || hasPriceChange;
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
                          ? 'border border-paprika/30 bg-paprika/10 text-paprika'
                          : 'bg-herb/15 text-herb'
                      }`}
                    >
                      {needsCheck ? (
                        <>
                          <AlertTriangle className="h-3 w-3" aria-hidden />
                          {hasPriceChange ? 'Check price' : 'Possible duplicate'}
                        </>
                      ) : chg.resolution_action ? (
                        `Resolved: ${chg.resolution_action.replace(/_/g, ' ')}`
                      ) : (
                        'High confidence'
                      )}
                    </span>
                    <span
                      className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold capitalize ${
                        approved
                          ? 'bg-herb/15 text-herb'
                          : rejected
                            ? 'bg-paprika/15 text-paprika'
                            : 'bg-oat text-espresso'
                      }`}
                    >
                      {chg.approval_status}
                    </span>
                  </div>
                  <p className="text-xs text-text-muted">
                    {chg.change_type.replace(/_/g, ' ')}
                    {chg.target_category_name ? ` · ${chg.target_category_name}` : ''}
                  </p>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  {isConflict && (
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
                                  selected_existing_item_id: chg.candidate_item_ids?.[0],
                                }),
                              }
                            )
                              .then(async () => {
                                await refreshAll();
                                notify('success', 'Linked to existing item');
                              })
                              .catch((err) =>
                                notify(
                                  'error',
                                  'Resolve failed',
                                  err instanceof ApiError ? err.message : undefined
                                )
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
                            .then(async () => {
                              await refreshAll();
                              notify('success', 'Marked as distinct dish');
                            })
                            .catch((err) =>
                              notify(
                                'error',
                                'Resolve failed',
                                err instanceof ApiError ? err.message : undefined
                              )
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
                      void handleAction(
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
                      void handleAction(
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

      {confirmApplyOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Confirm apply changes"
          className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/45 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-sm rounded-3xl border border-border bg-surface p-6 shadow-xl">
            <h2 className="font-display text-2xl font-medium text-espresso">
              Apply changes to draft?
            </h2>
            <p className="mt-2 text-sm text-text-muted">
              {approvedRemovals.length > 0 && (
                <span className="font-semibold text-paprika">
                  Warning: {approvedRemovals.length}{' '}
                  {approvedRemovals.length === 1 ? 'item' : 'items'} will be removed from the draft menu.{' '}
                </span>
              )}
              Apply {approvedCount} approved {approvedCount === 1 ? 'change' : 'changes'} to draft? (
              {pendingCount} pending will be skipped, {rejectedCount} rejected.)
            </p>
            <p className="mt-2 text-xs text-text-muted">
              This creates a new draft revision without altering your live published menu until you publish.
            </p>
            <div className="mt-6 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmApplyOpen(false)}
                className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={applying}
                onClick={() => void handleApply()}
                className="inline-flex min-h-10 items-center rounded-full bg-herb px-5 text-sm font-semibold text-white hover:brightness-110 disabled:opacity-50"
              >
                {applying ? 'Applying…' : `Apply ${approvedCount}`}
              </button>
            </div>
          </div>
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
