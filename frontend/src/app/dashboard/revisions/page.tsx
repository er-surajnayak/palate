'use client';

import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, RefreshCw, RotateCcw, Rocket } from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
import { MenuSubNav } from '@/components/menu/MenuSubNav';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type RevisionDetailResponse,
  type RevisionSummaryResponse,
} from '@/lib/api-client';

interface EmbeddingStatusResponse {
  status?: string;
  total_items?: number;
  valid_items?: number;
  missing_items?: number;
  stale_items?: number;
}

type SnapshotLike = {
  categories?: Array<{
    items?: Array<{ is_archived?: boolean }>;
    subcategories?: Array<{ items?: Array<{ is_archived?: boolean }> }>;
  }>;
} | null;

function countActiveItems(snap?: SnapshotLike): number {
  if (!snap?.categories) return 0;
  let total = 0;
  for (const cat of snap.categories) {
    total += (cat.items ?? []).filter((i) => !i.is_archived).length;
    for (const sub of cat.subcategories ?? []) {
      total += (sub.items ?? []).filter((i) => !i.is_archived).length;
    }
  }
  return total;
}

function RevisionsContent() {
  const queryClient = useQueryClient();
  const { activeRestaurant, activeMenu, refreshWorkspaces } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [rollingBackId, setRollingBackId] = useState<string | null>(null);
  const [syncingEmbeddings, setSyncingEmbeddings] = useState(false);

  const revisionsQuery = useQuery({
    queryKey: ['menu-revisions', restId, menuId],
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<RevisionSummaryResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/revisions`,
        { signal }
      ),
  });

  const draftQuery = useQuery({
    queryKey: ['menu-draft', restId, menuId],
    enabled: Boolean(restId && menuId && activeMenu?.current_draft_revision_id),
    queryFn: ({ signal }) =>
      apiFetch<RevisionDetailResponse>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/draft`,
        { signal }
      ),
  });

  const publishedQuery = useQuery({
    queryKey: ['menu-published', restId, menuId],
    enabled: Boolean(restId && menuId && activeMenu?.current_published_revision_id),
    queryFn: ({ signal }) =>
      apiFetch<RevisionDetailResponse>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/published`,
        { signal }
      ),
  });

  const embeddingQuery = useQuery({
    queryKey: ['embedding-status', restId, menuId],
    enabled: Boolean(restId && menuId && activeMenu?.current_published_revision_id),
    queryFn: ({ signal }) =>
      apiFetch<EmbeddingStatusResponse>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/embedding-status`,
        { signal }
      ),
  });

  const draftItemCount = countActiveItems(draftQuery.data?.snapshot as SnapshotLike);
  const pubItemCount = countActiveItems(publishedQuery.data?.snapshot as SnapshotLike);

  const handleSyncEmbeddings = async () => {
    if (!restId || !menuId) return;
    setSyncingEmbeddings(true);
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/embedding-sync`, {
        method: 'POST',
      });
      await embeddingQuery.refetch();
      notify('success', 'AI search index synced');
    } catch (err) {
      notify('error', 'Sync failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setSyncingEmbeddings(false);
    }
  };

  const invalidateMenuQueries = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['menu-revisions', restId, menuId] }),
      queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] }),
      queryClient.invalidateQueries({ queryKey: ['menu-published', restId, menuId] }),
      queryClient.invalidateQueries({ queryKey: ['embedding-status', restId, menuId] }),
    ]);
  };

  const revisions = revisionsQuery.data ?? [];
  const latestDraft =
    revisions.find((r) => r.id === activeMenu?.current_draft_revision_id) ?? revisions[0];

  const handlePublish = async () => {
    if (!restId || !menuId || !latestDraft) return;
    setPublishing(true);
    try {
      // Review creates a NEW immutable 'reviewed' revision; publish must
      // target that revision, not the draft it was derived from. The
      // confirm modal is the owner's approval, so unresolved extraction
      // ambiguities are allowed through (pre-D7 default behaviour).
      let targetRevId = latestDraft.id;
      if (latestDraft.review_status !== 'reviewed') {
        const reviewed = await apiFetch<RevisionSummaryResponse>(
          `/api/v1/restaurants/${restId}/menus/${menuId}/revisions/${latestDraft.id}/review`,
          {
            method: 'POST',
            body: JSON.stringify({ allow_unresolved_ambiguities: true }),
          }
        );
        targetRevId = reviewed.id;
      }
      await apiFetch(
        `/api/v1/restaurants/${restId}/menus/${menuId}/revisions/${targetRevId}/publish`,
        { method: 'POST' }
      );
      setConfirmOpen(false);
      await refreshWorkspaces();
      await invalidateMenuQueries();
      notify('success', 'Menu published', 'Guests now see the latest version.');
    } catch (err) {
      notify('error', 'Publish failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setPublishing(false);
    }
  };

  const handleRollback = async (revisionId: string) => {
    if (!restId || !menuId) return;
    setRollingBackId(revisionId);
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/rollback`, {
        method: 'POST',
        body: JSON.stringify({ target_revision_id: revisionId }),
      });
      await refreshWorkspaces();
      await invalidateMenuQueries();
      notify('success', 'Menu rolled back');
    } catch (err) {
      notify('error', 'Rollback failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setRollingBackId(null);
    }
  };

  if (!activeRestaurant) return null;

  return (
    <div className="space-y-6">
      <header className="space-y-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
              Publish &amp; History
            </h1>
            <p className="mt-1.5 text-sm text-text-muted">
              Review versions, publish drafts live, or roll back safely any time.
            </p>
          </div>
          {latestDraft && (
            <button
              type="button"
              onClick={() => setConfirmOpen(true)}
              className="inline-flex min-h-11 shrink-0 items-center gap-2 rounded-full bg-herb px-5 text-sm font-semibold text-white transition hover:brightness-110"
            >
              <Rocket className="h-4 w-4" aria-hidden />
              Approve &amp; Publish Draft
            </button>
          )}
        </div>
        <MenuSubNav active="revisions" />
      </header>

      {/* Draft & Published summary strip */}
      {(draftQuery.data || activeMenu?.current_published_revision_id) && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {draftQuery.data && (
            <section
              aria-label="Current draft summary"
              className="rounded-2xl border border-border bg-surface px-5 py-4"
            >
              <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-text-muted">
                Current draft
              </p>
              <p className="mt-1 text-sm font-semibold text-espresso">
                Draft: Revision {draftQuery.data.revision_number} · {draftItemCount}{' '}
                {draftItemCount === 1 ? 'item' : 'items'}
              </p>
              <p className="mt-0.5 text-xs text-text-muted capitalize">
                Status: {draftQuery.data.review_status}
              </p>
            </section>
          )}

          {activeMenu?.current_published_revision_id && (
            <section
              aria-label="Published version and AI search index"
              className="flex flex-col gap-3 rounded-2xl border border-border bg-surface px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="space-y-0.5">
                <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-herb">
                  Live menu
                </p>
                <p className="text-sm font-semibold text-espresso">
                  {publishedQuery.data
                    ? `Live: Revision ${publishedQuery.data.revision_number} · ${pubItemCount} ${
                        pubItemCount === 1 ? 'item' : 'items'
                      }`
                    : 'Live menu active'}
                </p>
                <p className="text-xs text-text-muted">
                  {embeddingQuery.data
                    ? `AI search index: ${embeddingQuery.data.valid_items ?? 0}/${embeddingQuery.data.total_items ?? 0} synced${
                        (embeddingQuery.data.missing_items ?? 0) + (embeddingQuery.data.stale_items ?? 0) > 0
                          ? ` · ${(embeddingQuery.data.missing_items ?? 0) + (embeddingQuery.data.stale_items ?? 0)} pending`
                          : ''
                      }`
                    : embeddingQuery.isError
                      ? 'Could not load AI search index status.'
                      : 'Checking AI search index…'}
                </p>
              </div>
              <button
                type="button"
                disabled={syncingEmbeddings}
                onClick={() => void handleSyncEmbeddings()}
                className="inline-flex min-h-9 shrink-0 items-center justify-center gap-1.5 rounded-full border border-espresso/25 bg-porcelain px-4 text-xs font-semibold text-espresso hover:bg-oat disabled:opacity-50"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${syncingEmbeddings ? 'animate-spin' : ''}`}
                  aria-hidden
                />
                {syncingEmbeddings ? 'Syncing…' : 'Sync search index'}
              </button>
            </section>
          )}
        </div>
      )}

      {revisions.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-border bg-surface px-6 py-14 text-center">
          <p className="font-display text-2xl text-espresso">No versions yet</p>
          <p className="mt-1.5 text-sm text-text-muted">
            Import or add dishes to create your first menu revision.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {revisions.map((rev) => {
            const isPublished = rev.id === activeMenu?.current_published_revision_id;
            const isDraft = rev.id === activeMenu?.current_draft_revision_id;

            return (
              <article
                key={rev.id}
                className="flex flex-col gap-3 rounded-2xl border border-border bg-surface p-5 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-display text-lg font-medium text-espresso">
                      Revision {rev.revision_number}
                    </span>
                    {isPublished && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-herb/15 px-2.5 py-0.5 text-[11px] font-semibold text-herb">
                        <CheckCircle2 className="h-3 w-3" aria-hidden />
                        Published
                      </span>
                    )}
                    {isDraft && !isPublished && (
                      <span className="rounded-full bg-oat px-2.5 py-0.5 text-[11px] font-semibold text-espresso">
                        Draft
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-text-muted">
                    {rev.change_reason || 'Menu update'} · {new Date(rev.created_at).toLocaleString()}
                  </p>
                </div>

                {!isPublished && (
                  <button
                    type="button"
                    disabled={rollingBackId === rev.id}
                    onClick={() => void handleRollback(rev.id)}
                    className="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-full border border-border bg-porcelain px-4 text-xs font-semibold text-espresso hover:bg-oat disabled:opacity-50"
                  >
                    <RotateCcw className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                    {rollingBackId === rev.id ? 'Restoring…' : 'Restore'}
                  </button>
                )}
              </article>
            );
          })}
        </div>
      )}

      {confirmOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Confirm publish"
          className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/45 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-sm rounded-3xl border border-border bg-surface p-6 shadow-xl">
            <h2 className="font-display text-2xl font-medium text-espresso">Publish menu?</h2>
            <p className="mt-2 text-sm text-text-muted">
              Revision {latestDraft?.revision_number}
              {draftQuery.data
                ? ` (${draftItemCount} ${draftItemCount === 1 ? 'item' : 'items'})`
                : ''}{' '}
              will become live immediately on all guest QR menus.
            </p>
            <div className="mt-6 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmOpen(false)}
                className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={publishing}
                onClick={() => void handlePublish()}
                className="inline-flex min-h-10 items-center rounded-full bg-herb px-5 text-sm font-semibold text-white hover:brightness-110 disabled:opacity-50"
              >
                {publishing ? 'Publishing…' : 'Confirm & Publish'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function RevisionsPage() {
  return (
    <ManagerShell>
      <RevisionsContent />
    </ManagerShell>
  );
}
