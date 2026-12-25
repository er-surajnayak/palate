'use client';

import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  InlineNotification,
  Modal,
  Select,
  SelectItem,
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
import { Checkmark, Close } from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type ChangeApplicationResult,
  type ChangeSetRecordResponse,
  type MenuChangeItem,
} from '@/lib/api-client';

export default function ChangeReviewPage() {
  const { activeRestaurant, activeMenu, canManageMenus, refreshWorkspaces } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [selectedCsId, setSelectedCsId] = useState<string | null>(null);
  const [previewResult, setPreviewResult] = useState<ChangeApplicationResult | null>(null);
  const [confirmApplyOpen, setConfirmApplyOpen] = useState(false);

  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;

  const changeSetsQuery = useQuery({
    queryKey: ['change-sets', restId, menuId],
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<ChangeSetRecordResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets`,
        { signal }
      ),
  });

  if (!canManageMenus) {
    return (
      <InlineNotification
        kind="warning"
        lowContrast
        hideCloseButton
        title="Manager or Owner Role Required"
        subtitle="Only restaurant Owners and Managers can review and apply change sets."
      />
    );
  }

  const list = changeSetsQuery.data ?? [];
  const activeCs = list.find((c) => c.id === selectedCsId) ?? list.find((c) => !c.applied) ?? list[0] ?? null;

  const refreshAll = async () => {
    await refreshWorkspaces();
    await queryClient.invalidateQueries({ queryKey: ['change-sets', restId, menuId] });
    await queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
    await queryClient.invalidateQueries({ queryKey: ['menu-revisions', restId, menuId] });
  };

  const handleAction = async (path: string, body?: unknown, successMsg?: string) => {
    try {
      await apiFetch(path, {
        method: 'POST',
        body: body ? JSON.stringify(body) : undefined,
      });
      await refreshAll();
      if (successMsg) notify('success', successMsg);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        notify('warning', 'Stale change set', 'The menu was updated elsewhere. Please refresh and review again.');
        await refreshAll();
      } else {
        notify('error', 'Action failed', err instanceof ApiError ? err.message : undefined);
      }
    }
  };

  const handlePreview = async () => {
    if (!restId || !menuId || !activeCs) return;
    try {
      const res = await apiFetch<ChangeApplicationResult>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/preview`
      );
      setPreviewResult(res);
    } catch (err) {
      notify('error', 'Preview failed', err instanceof ApiError ? err.message : undefined);
    }
  };

  const changes = activeCs?.change_set.changes ?? [];
  const approvedCount = changes.filter((c) => c.approval_status === 'approved').length;
  const pendingCount = changes.filter((c) => c.approval_status === 'pending').length;
  const rejectedCount = changes.filter((c) => c.approval_status === 'rejected').length;
  const unresolvedConflicts = changes.filter(
    (c) => (c.change_type === 'conflict' || c.change_type === 'ambiguous_match') && !c.resolution_action
  );
  const approvedRemovals = changes.filter(
    (c) => c.change_type === 'removal_candidate' && c.approval_status === 'approved'
  );

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">Intelligent Change Review</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            Inspect proposed menu updates side-by-side before applying them to your draft.
          </p>
        </div>
        {list.length > 0 && (
          <Select
            id="changeset-selector"
            labelText="Change Set"
            size="sm"
            value={activeCs?.id ?? ''}
            onChange={(e) => {
              setSelectedCsId(e.target.value);
              setPreviewResult(null);
            }}
          >
            {list.map((cs) => (
              <SelectItem
                key={cs.id}
                value={cs.id}
                text={`Rev ${cs.base_revision_number} · ${cs.mode} (${cs.applied ? 'Applied' : 'Pending'})`}
              />
            ))}
          </Select>
        )}
      </div>

      {changeSetsQuery.isLoading ? (
        <SkeletonText paragraph lineCount={5} />
      ) : !activeCs ? (
        <Tile style={{ padding: '2rem' }}>
          <p className="cds--type-body-01">No change sets found for this menu. Upload an update to generate one.</p>
        </Tile>
      ) : (
        <Stack gap={5}>
          <Tile>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', alignItems: 'center', justifyContent: 'space-between' }}>
              <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                <Tag type={activeCs.applied ? 'green' : 'blue'}>
                  {activeCs.applied ? 'Applied' : 'Pending Review'}
                </Tag>
                <Tag type="cool-gray">Mode: {activeCs.mode}</Tag>
                <Tag type="cool-gray">Base Rev: {activeCs.base_revision_number}</Tag>
              </div>
              {!activeCs.applied && (
                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                  <Button
                    size="sm"
                    kind="secondary"
                    onClick={() =>
                      handleAction(
                        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/approve-all`,
                        undefined,
                        'Approved all valid non-conflicting changes'
                      )
                    }
                  >
                    Approve All Valid
                  </Button>
                  <Button size="sm" kind="tertiary" onClick={handlePreview}>
                    Preview Result
                  </Button>
                  <Button
                    size="sm"
                    disabled={unresolvedConflicts.length > 0 || approvedCount === 0}
                    onClick={() => setConfirmApplyOpen(true)}
                  >
                    Apply Approved Changes ({approvedCount})
                  </Button>
                </div>
              )}
            </div>
            {!activeCs.applied && approvedCount === 0 && pendingCount > 0 && (
              <div style={{ marginTop: '1rem' }}>
                <InlineNotification
                  kind="info"
                  lowContrast
                  hideCloseButton
                  title="No changes approved yet"
                  subtitle="Click 'Approve All Valid' or approve individual items below before applying."
                />
              </div>
            )}
            {unresolvedConflicts.length > 0 && (
              <div style={{ marginTop: '1rem' }}>
                <InlineNotification
                  kind="warning"
                  lowContrast
                  hideCloseButton
                  title={`${unresolvedConflicts.length} conflict(s) or ambiguous match(es) require explicit resolution`}
                  subtitle="Resolve or reject each conflict below before applying."
                />
              </div>
            )}
            {previewResult && (
              <div style={{ marginTop: '1rem' }}>
                <InlineNotification
                  kind={previewResult.success ? 'info' : 'error'}
                  lowContrast
                  title={previewResult.success ? 'Preview Ready' : 'Preview Error'}
                  subtitle={
                    previewResult.success
                      ? `Will apply ${previewResult.applied_count} change(s), skip ${previewResult.skipped_count}, reject ${previewResult.rejected_count}.`
                      : previewResult.error ?? undefined
                  }
                  onClose={() => setPreviewResult(null)}
                />
              </div>
            )}
          </Tile>

          <Tile>
            <StructuredListWrapper>
              <StructuredListHead>
                <StructuredListRow head>
                  <StructuredListCell head>Type</StructuredListCell>
                  <StructuredListCell head>Item</StructuredListCell>
                  <StructuredListCell head>Previous → Proposed</StructuredListCell>
                  <StructuredListCell head>Status</StructuredListCell>
                  <StructuredListCell head>Actions</StructuredListCell>
                </StructuredListRow>
              </StructuredListHead>
              <StructuredListBody>
                {changes.map((chg: MenuChangeItem) => (
                  <StructuredListRow key={chg.change_id}>
                    <StructuredListCell>
                      <Tag
                        size="sm"
                        type={
                          chg.change_type === 'conflict' || chg.change_type === 'removal_candidate'
                            ? 'red'
                            : chg.change_type === 'ambiguous_match'
                            ? 'magenta'
                            : chg.change_type === 'new_item'
                            ? 'green'
                            : chg.change_type === 'modified_item'
                            ? 'blue'
                            : 'cool-gray'
                        }
                      >
                        {chg.change_type}
                      </Tag>
                    </StructuredListCell>
                    <StructuredListCell>
                      <strong>{chg.proposed_item?.original_name ?? chg.existing_item_id ?? chg.item_id}</strong>
                      <div className="cds--type-caption-01" style={{ color: 'var(--cds-text-secondary)' }}>
                        {chg.reason}
                      </div>
                    </StructuredListCell>
                    <StructuredListCell>
                      {(chg.field_changes ?? []).length === 0 ? (
                        <span className="cds--type-caption-01">
                          {chg.proposed_item?.base_price != null ? `Price: ${chg.proposed_item.base_price}` : '—'}
                        </span>
                      ) : (
                        <Stack gap={1}>
                          {(chg.field_changes ?? []).map((fc, i) => (
                            <div key={i} className="cds--type-caption-01">
                              <strong>{fc.field_path}:</strong>{' '}
                              <span>{JSON.stringify(fc.previous_value)}</span> →{' '}
                              <span>{JSON.stringify(fc.proposed_value)}</span>
                            </div>
                          ))}
                        </Stack>
                      )}
                    </StructuredListCell>
                    <StructuredListCell>
                      <Tag
                        size="sm"
                        type={
                          activeCs.applied
                            ? chg.approval_status === 'approved'
                              ? 'green'
                              : chg.approval_status === 'rejected'
                              ? 'red'
                              : 'warm-gray'
                            : chg.approval_status === 'approved'
                            ? 'green'
                            : chg.approval_status === 'rejected'
                            ? 'red'
                            : 'cool-gray'
                        }
                      >
                        {activeCs.applied
                          ? chg.approval_status === 'approved'
                            ? 'Applied'
                            : chg.approval_status === 'rejected'
                            ? 'Rejected'
                            : 'Skipped'
                          : chg.approval_status}
                      </Tag>
                    </StructuredListCell>
                    <StructuredListCell>
                      {!activeCs.applied && chg.change_type !== 'unchanged_item' && (
                        <div style={{ display: 'flex', gap: '0.25rem', flexWrap: 'wrap' }}>
                          {(chg.change_type === 'conflict' || chg.change_type === 'ambiguous_match') ? (
                            <>
                              {(chg.candidate_item_ids ?? []).map((cid) => (
                                <Button
                                  key={cid}
                                  size="sm"
                                  kind="tertiary"
                                  onClick={() =>
                                    handleAction(
                                      `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/changes/${chg.change_id}/resolve`,
                                      { action: 'select_existing', selected_existing_item_id: cid },
                                      `Matched to ${cid}`
                                    )
                                  }
                                >
                                  Select {cid}
                                </Button>
                              ))}
                              <Button
                                size="sm"
                                kind="secondary"
                                onClick={() =>
                                  handleAction(
                                    `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/changes/${chg.change_id}/resolve`,
                                    { action: 'create_distinct' },
                                    'Marked as distinct new item'
                                  )
                                }
                              >
                                Create Distinct
                              </Button>
                              <Button
                                size="sm"
                                kind="danger--ghost"
                                onClick={() =>
                                  handleAction(
                                    `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/changes/${chg.change_id}/resolve`,
                                    { action: 'reject' },
                                    'Rejected change'
                                  )
                                }
                              >
                                Reject
                              </Button>
                            </>
                          ) : (
                            <>
                              <Button
                                size="sm"
                                kind="ghost"
                                hasIconOnly
                                iconDescription="Approve"
                                renderIcon={Checkmark}
                                onClick={() =>
                                  handleAction(
                                    `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/changes/${chg.change_id}/approve`
                                  )
                                }
                              />
                              <Button
                                size="sm"
                                kind="danger--ghost"
                                hasIconOnly
                                iconDescription="Reject"
                                renderIcon={Close}
                                onClick={() =>
                                  handleAction(
                                    `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/changes/${chg.change_id}/reject`
                                  )
                                }
                              />
                            </>
                          )}
                        </div>
                      )}
                    </StructuredListCell>
                  </StructuredListRow>
                ))}
              </StructuredListBody>
            </StructuredListWrapper>
          </Tile>
        </Stack>
      )}

      <Modal
        open={confirmApplyOpen}
        modalHeading="Apply Approved Changes"
        primaryButtonText="Apply Changes"
        secondaryButtonText="Cancel"
        danger={approvedRemovals.length > 0}
        onRequestClose={() => setConfirmApplyOpen(false)}
        onRequestSubmit={async () => {
          setConfirmApplyOpen(false);
          if (activeCs) {
            await handleAction(
              `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets/${activeCs.id}/apply`,
              undefined,
              'Changes applied to new draft revision'
            );
          }
        }}
      >
        <p>
          {approvedRemovals.length > 0
            ? `Warning: ${approvedRemovals.length} item(s) will be removed from the draft menu. `
            : ''}
          Apply {approvedCount} approved change(s) to draft? ({pendingCount} pending will be skipped, {rejectedCount} rejected).
          Applying creates a new draft revision without altering your live published menu until you publish.
        </p>
      </Modal>
    </div>
  );
}
