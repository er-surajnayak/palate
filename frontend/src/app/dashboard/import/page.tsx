'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  FileUploaderDropContainer,
  FileUploaderItem,
  InlineNotification,
  ProgressBar,
  RadioButton,
  RadioButtonGroup,
  Select,
  SelectItem,
  Stack,
  StructuredListBody,
  StructuredListCell,
  StructuredListHead,
  StructuredListRow,
  StructuredListWrapper,
  Tag,
  Tile,
} from '@carbon/react';
import { Upload } from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { apiFetch, ApiError, type IngestionJobResponse } from '@/lib/api-client';

const ACCEPTED_EXTS = ['.jpg', '.jpeg', '.png', '.webp', '.pdf', '.csv', '.xlsx', '.json'];

export default function ImportMenuPage() {
  const { activeRestaurant, activeMenu, canManageMenus } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [files, setFiles] = useState<File[]>([]);
  const [mode, setMode] = useState<'create_new' | 'merge_update' | 'full_replacement'>(
    activeMenu?.current_draft_revision_id ? 'merge_update' : 'create_new'
  );
  const [uploading, setUploading] = useState(false);
  const [mappingSelections, setMappingSelections] = useState<Record<string, Record<string, string>>>({});

  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;

  const jobsQuery = useQuery<IngestionJobResponse[]>({
    queryKey: ['ingestion-jobs', restId, menuId],
    enabled: Boolean(restId && menuId),
    refetchInterval: (query) => {
      const list = query.state.data ?? [];
      return list.some((j) => j.status === 'queued' || j.status === 'processing') ? 2500 : false;
    },
    queryFn: ({ signal }) =>
      apiFetch<IngestionJobResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/ingestion-jobs`,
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
        subtitle="Only restaurant Owners and Managers can upload and import menus."
      />
    );
  }

  const handleUpload = async () => {
    if (!restId || !menuId || files.length === 0) return;
    setUploading(true);
    try {
      const formData = new FormData();
      files.forEach((f) => formData.append('files', f));
      formData.append('mode', mode);

      await apiFetch<IngestionJobResponse>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/ingestion-jobs`,
        {
          method: 'POST',
          isFormData: true,
          body: formData,
        }
      );
      setFiles([]);
      await queryClient.invalidateQueries({ queryKey: ['ingestion-jobs', restId, menuId] });
      notify('success', 'Menu upload queued', 'Background extraction is running.');
    } catch (err) {
      notify('error', 'Upload failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setUploading(false);
    }
  };

  const handleResumeMappings = async (jobId: string) => {
    if (!restId || !menuId) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/ingestion-jobs/${jobId}/resume`, {
        method: 'POST',
        body: JSON.stringify({ column_mappings: mappingSelections }),
      });
      await queryClient.invalidateQueries({ queryKey: ['ingestion-jobs', restId, menuId] });
      notify('success', 'Column mappings submitted', 'Job re-queued for processing.');
    } catch (err) {
      notify('error', 'Failed to resume job', err instanceof ApiError ? err.message : undefined);
    }
  };

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">Universal Menu Import</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            Upload menu photos, PDFs, Excel, CSV, or JSON files. You can navigate away while processing continues.
          </p>
        </div>
      </div>

      {!restId || !menuId ? (
        <InlineNotification
          kind="info"
          lowContrast
          hideCloseButton
          title="Select or Create a Menu"
          subtitle="Create a restaurant and menu from the Overview page first."
        />
      ) : (
        <div className="palate-two-col">
          <Tile style={{ padding: '1.5rem' }}>
            <Stack gap={5}>
              <h2 className="cds--type-productive-heading-02">1. Choose Import Mode</h2>
              <RadioButtonGroup
                name="import-mode"
                orientation="vertical"
                valueSelected={mode}
                onChange={(val) => setMode(val as typeof mode)}
              >
                <RadioButton
                  id="mode-merge"
                  value="merge_update"
                  labelText="Update existing menu (Recommended) — Safely adds new dishes and updates changed prices without deleting unlisted items."
                />
                <RadioButton
                  id="mode-create"
                  value="create_new"
                  labelText="Create new draft — Builds a fresh draft revision from your uploaded files."
                />
                <RadioButton
                  id="mode-replace"
                  value="full_replacement"
                  labelText="Replace complete menu — Flags any missing dishes for your explicit removal approval."
                />
              </RadioButtonGroup>

              <h2 className="cds--type-productive-heading-02">2. Upload Menu Files</h2>
              <FileUploaderDropContainer
                accept={ACCEPTED_EXTS}
                multiple
                labelText="Drag and drop images, PDFs, CSV, XLSX, or JSON here, or click to browse"
                onAddFiles={(_e, { addedFiles }) => {
                  const valid = addedFiles.filter((f) =>
                    ACCEPTED_EXTS.some((ext) => f.name.toLowerCase().endsWith(ext))
                  );
                  if (valid.length < addedFiles.length) {
                    notify('warning', 'Some files skipped', 'Only JPG, PNG, WEBP, PDF, CSV, XLSX, JSON are supported.');
                  }
                  setFiles((prev) => [...prev, ...valid]);
                }}
              />

              {files.map((f, idx) => (
                <FileUploaderItem
                  key={`${f.name}-${idx}`}
                  name={`${f.name} (${(f.size / 1024).toFixed(1)} KB)`}
                  status="edit"
                  onDelete={() => setFiles((prev) => prev.filter((_, i) => i !== idx))}
                />
              ))}

              {uploading && <ProgressBar label="Uploading files..." />}

              <Button
                renderIcon={Upload}
                disabled={files.length === 0 || uploading}
                onClick={handleUpload}
              >
                Start Menu Import
              </Button>
            </Stack>
          </Tile>

          <Tile style={{ padding: '1.5rem' }}>
            <Stack gap={4}>
              <h2 className="cds--type-productive-heading-02">Ingestion Jobs</h2>
              {(jobsQuery.data ?? []).length === 0 ? (
                <p className="cds--type-body-01" style={{ color: 'var(--cds-text-secondary)' }}>
                  No uploads yet for this menu.
                </p>
              ) : (
                <StructuredListWrapper isCondensed>
                  <StructuredListHead>
                    <StructuredListRow head>
                      <StructuredListCell head>Files</StructuredListCell>
                      <StructuredListCell head>Mode</StructuredListCell>
                      <StructuredListCell head>Status</StructuredListCell>
                      <StructuredListCell head>Next Step</StructuredListCell>
                    </StructuredListRow>
                  </StructuredListHead>
                  <StructuredListBody>
                    {(jobsQuery.data ?? []).map((job) => (
                      <StructuredListRow key={job.id}>
                        <StructuredListCell>{job.source_filenames.join(', ')}</StructuredListCell>
                        <StructuredListCell>{job.mode}</StructuredListCell>
                        <StructuredListCell>
                          <Tag
                            size="sm"
                            type={
                              job.status === 'completed'
                                ? 'green'
                                : job.status === 'failed'
                                ? 'red'
                                : job.status === 'needs_review'
                                ? 'magenta'
                                : 'blue'
                            }
                          >
                            {job.status}
                          </Tag>
                        </StructuredListCell>
                        <StructuredListCell>
                          {job.status === 'completed' && job.resulting_change_set_id && (
                            <Button as={Link} href="/dashboard/review" kind="ghost" size="sm">
                              Review Changes
                            </Button>
                          )}
                          {job.status === 'completed' && job.resulting_revision_id && !job.resulting_change_set_id && (
                            <Button as={Link} href="/dashboard/menu" kind="ghost" size="sm">
                              Open Draft
                            </Button>
                          )}
                          {job.status === 'failed' && (
                            <span className="cds--type-caption-01" style={{ color: 'var(--cds-support-error)' }}>
                              {job.error_message}
                            </span>
                          )}
                        </StructuredListCell>
                      </StructuredListRow>
                    ))}
                  </StructuredListBody>
                </StructuredListWrapper>
              )}

              {(jobsQuery.data ?? [])
                .filter((j) => j.status === 'needs_review')
                .map((job) => {
                  const previews = (job.validation_results?.mapping_previews ?? []) as Array<{
                    filename: string;
                    headers: string[];
                    ambiguous_fields: Record<string, string[]>;
                  }>;
                  return (
                    <Tile key={`map-${job.id}`} style={{ border: '1px solid var(--cds-support-warning)' }}>
                      <Stack gap={3}>
                        <h3 className="cds--type-productive-heading-01">
                          Confirm Spreadsheet Columns
                        </h3>
                        {previews.map((p) => (
                          <div key={p.filename}>
                            <p className="cds--type-label-01">{p.filename}</p>
                            {['item_name', 'price', 'category'].map((field) => (
                              <Select
                                key={`${p.filename}-${field}`}
                                id={`map-${job.id}-${p.filename}-${field}`}
                                labelText={`Column for ${field}`}
                                size="sm"
                                value={mappingSelections[p.filename]?.[field] ?? ''}
                                onChange={(e) =>
                                  setMappingSelections((prev) => ({
                                    ...prev,
                                    [p.filename]: {
                                      ...(prev[p.filename] ?? {}),
                                      [field]: e.target.value,
                                    },
                                  }))
                                }
                              >
                                <SelectItem value="" text="Select column..." />
                                {p.headers.map((h) => (
                                  <SelectItem key={h} value={h} text={h} />
                                ))}
                              </Select>
                            ))}
                          </div>
                        ))}
                        <Button size="sm" onClick={() => handleResumeMappings(job.id)}>
                          Save Mappings &amp; Resume
                        </Button>
                      </Stack>
                    </Tile>
                  );
                })}
            </Stack>
          </Tile>
        </div>
      )}
    </div>
  );
}
