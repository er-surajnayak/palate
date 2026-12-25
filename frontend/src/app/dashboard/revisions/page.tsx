'use client';

import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  Checkbox,
  Modal,
  SkeletonText,
  Stack,
  StructuredListBody,
  StructuredListCell,
  StructuredListHead,
  StructuredListRow,
  StructuredListWrapper,
  Tag,
  Tile,
} from '@carbon/react';
import { CheckmarkOutline, Launch, Reset } from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type RevisionDetailResponse,
  type RevisionSummaryResponse,
} from '@/lib/api-client';

export default function RevisionsAndPublishPage() {
  const { activeRestaurant, activeMenu, canManageMenus, refreshWorkspaces } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [allowUnresolved, setAllowUnresolved] = useState(true);
  const [publishModalRev, setPublishModalRev] = useState<RevisionSummaryResponse | null>(null);
  const [rollbackTarget, setRollbackTarget] = useState<RevisionSummaryResponse | null>(null);

  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;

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
      apiFetch<RevisionDetailResponse>(`/api/v1/restaurants/${restId}/menus/${menuId}/draft`, {
        signal,
      }),
  });

  const pubQuery = useQuery({
    queryKey: ['menu-published', restId, menuId],
    enabled: Boolean(restId && menuId && activeMenu?.current_published_revision_id),
    queryFn: ({ signal }) =>
      apiFetch<RevisionDetailResponse>(`/api/v1/restaurants/${restId}/menus/${menuId}/published`, {
        signal,
      }),
  });

  const refreshAll = async () => {
    await refreshWorkspaces();
    await queryClient.invalidateQueries({ queryKey: ['menu-revisions', restId, menuId] });
    await queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
    await queryClient.invalidateQueries({ queryKey: ['menu-published', restId, menuId] });
  };

  const handleReviewAndPublish = async (rev: RevisionSummaryResponse) => {
    if (!restId || !menuId) return;
    try {
      let targetRevId = rev.id;
      if (rev.review_status !== 'reviewed') {
        const reviewed = await apiFetch<RevisionSummaryResponse>(
          `/api/v1/restaurants/${restId}/menus/${menuId}/revisions/${rev.id}/review`,
          {
            method: 'POST',
            body: JSON.stringify({ allow_unresolved_ambiguities: allowUnresolved }),
          }
        );
        targetRevId = reviewed.id;
      }
      await apiFetch(
        `/api/v1/restaurants/${restId}/menus/${menuId}/revisions/${targetRevId}/publish`,
        { method: 'POST' }
      );
      setPublishModalRev(null);
      await refreshAll();
      notify('success', 'Menu published', 'Customers now see the newly published revision.');
    } catch (err) {
      notify('error', 'Publication failed', err instanceof ApiError ? err.message : undefined);
    }
  };

  const handleRollback = async (rev: RevisionSummaryResponse) => {
    if (!restId || !menuId) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/rollback`, {
        method: 'POST',
        body: JSON.stringify({ target_revision_id: rev.id, publish: true }),
      });
      setRollbackTarget(null);
      await refreshAll();
      notify('success', `Rolled back to Revision ${rev.revision_number}`);
    } catch (err) {
      notify('error', 'Rollback failed', err instanceof ApiError ? err.message : undefined);
    }
  };

  const countActiveItems = (snap?: { categories?: Array<{ items?: Array<{ is_archived?: boolean }>; subcategories?: Array<{ items?: Array<{ is_archived?: boolean }> }> }> } | null): number => {
    if (!snap?.categories) return 0;
    let total = 0;
    for (const cat of snap.categories) {
      total += (cat.items ?? []).filter((i) => !i.is_archived).length;
      for (const sub of cat.subcategories ?? []) {
        total += (sub.items ?? []).filter((i) => !i.is_archived).length;
      }
    }
    return total;
  };

  const draftItemCount = countActiveItems(draftQuery.data?.snapshot);
  const pubItemCount = countActiveItems(pubQuery.data?.snapshot);
  const revisions = [...(revisionsQuery.data ?? [])].sort((a, b) => b.revision_number - a.revision_number);

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">Publication &amp; Version History</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            Customers continue seeing the current published revision until a new revision is approved and published.
          </p>
        </div>
        {activeRestaurant && (
          <Button
            as="a"
            href={`/m/${activeRestaurant.slug}`}
            target="_blank"
            kind="tertiary"
            size="sm"
            renderIcon={Launch}
          >
            Preview Live Customer Menu
          </Button>
        )}
      </div>

      <div className="palate-two-col" style={{ marginBottom: '1.5rem' }}>
        <Tile>
          <Stack gap={3}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h2 className="cds--type-productive-heading-02">Current Draft</h2>
              <Tag type="blue">DRAFT</Tag>
            </div>
            {draftQuery.isLoading ? (
              <SkeletonText lineCount={2} />
            ) : draftQuery.data ? (
              <>
                <p className="cds--type-body-01">
                  Revision <strong>#{draftQuery.data.revision_number}</strong> ·{' '}
                  <strong>{draftItemCount}</strong> items · Status:{' '}
                  <strong>{draftQuery.data.review_status}</strong>
                </p>
                {canManageMenus && (
                  <Button
                    size="sm"
                    renderIcon={CheckmarkOutline}
                    onClick={() => setPublishModalRev(draftQuery.data!)}
                  >
                    Approve &amp; Publish Draft
                  </Button>
                )}
              </>
            ) : (
              <p className="cds--type-body-01">No draft revision yet.</p>
            )}
          </Stack>
        </Tile>

        <Tile>
          <Stack gap={3}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h2 className="cds--type-productive-heading-02">Live Published Menu</h2>
              <Tag type="green">LIVE</Tag>
            </div>
            {pubQuery.isLoading ? (
              <SkeletonText lineCount={2} />
            ) : pubQuery.data ? (
              <p className="cds--type-body-01">
                Revision <strong>#{pubQuery.data.revision_number}</strong> ·{' '}
                <strong>{pubItemCount}</strong> items · Published{' '}
                {new Date(pubQuery.data.created_at).toLocaleString()}
              </p>
            ) : (
              <p className="cds--type-body-01" style={{ color: 'var(--cds-text-secondary)' }}>
                Not published yet. Approve and publish a draft to make it visible to customers.
              </p>
            )}
          </Stack>
        </Tile>
      </div>

      <Tile>
        <h2 className="cds--type-productive-heading-02" style={{ marginBottom: '1rem' }}>
          Revision Timeline
        </h2>
        {revisionsQuery.isLoading ? (
          <SkeletonText paragraph lineCount={4} />
        ) : (
          <StructuredListWrapper isCondensed>
            <StructuredListHead>
              <StructuredListRow head>
                <StructuredListCell head>Rev</StructuredListCell>
                <StructuredListCell head>Status</StructuredListCell>
                <StructuredListCell head>Reason</StructuredListCell>
                <StructuredListCell head>Created</StructuredListCell>
                <StructuredListCell head>Actions</StructuredListCell>
              </StructuredListRow>
            </StructuredListHead>
            <StructuredListBody>
              {revisions.map((rev) => {
                const isLive = rev.id === activeMenu?.current_published_revision_id;
                const isDraft = rev.id === activeMenu?.current_draft_revision_id;
                return (
                  <StructuredListRow key={rev.id}>
                    <StructuredListCell>
                      <strong>#{rev.revision_number}</strong>{' '}
                      {isLive && <Tag size="sm" type="green">LIVE</Tag>}{' '}
                      {isDraft && <Tag size="sm" type="blue">DRAFT</Tag>}
                    </StructuredListCell>
                    <StructuredListCell>{rev.review_status}</StructuredListCell>
                    <StructuredListCell>{rev.change_reason ?? '—'}</StructuredListCell>
                    <StructuredListCell>{new Date(rev.created_at).toLocaleString()}</StructuredListCell>
                    <StructuredListCell>
                      {canManageMenus && !isLive && (
                        <div style={{ display: 'flex', gap: '0.5rem' }}>
                          <Button size="sm" kind="ghost" onClick={() => setPublishModalRev(rev)}>
                            Publish
                          </Button>
                          {rev.review_status === 'reviewed' && (
                            <Button
                              size="sm"
                              kind="danger--ghost"
                              renderIcon={Reset}
                              onClick={() => setRollbackTarget(rev)}
                            >
                              Rollback Here
                            </Button>
                          )}
                        </div>
                      )}
                    </StructuredListCell>
                  </StructuredListRow>
                );
              })}
            </StructuredListBody>
          </StructuredListWrapper>
        )}
      </Tile>

      <Modal
        open={Boolean(publishModalRev)}
        modalHeading={`Publish Revision #${publishModalRev?.revision_number ?? ''}`}
        primaryButtonText="Confirm & Publish"
        secondaryButtonText="Cancel"
        onRequestClose={() => setPublishModalRev(null)}
        onRequestSubmit={() => publishModalRev && handleReviewAndPublish(publishModalRev)}
      >
        <Stack gap={4}>
          <p>
            Publishing will atomically update your live customer menu and QR code destination.
          </p>
          {publishModalRev?.review_status !== 'reviewed' && (
            <Checkbox
              id="allow-unresolved-check"
              labelText="Acknowledge unverified allergen/ambiguity flags for simulated/internal preview"
              checked={allowUnresolved}
              onChange={(_e, { checked }) => setAllowUnresolved(checked)}
            />
          )}
        </Stack>
      </Modal>

      <Modal
        open={Boolean(rollbackTarget)}
        modalHeading={`Roll back to Revision #${rollbackTarget?.revision_number ?? ''}`}
        primaryButtonText="Confirm Rollback"
        secondaryButtonText="Cancel"
        danger
        onRequestClose={() => setRollbackTarget(null)}
        onRequestSubmit={() => rollbackTarget && handleRollback(rollbackTarget)}
      >
        <p>
          Rollback creates a new auditable revision from Revision #{rollbackTarget?.revision_number} without deleting any history, and immediately updates the live menu.
        </p>
      </Modal>
    </div>
  );
}
