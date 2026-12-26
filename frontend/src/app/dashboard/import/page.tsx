'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  Check,
  FileUp,
  Sparkles,
  Upload,
} from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
import { MenuSubNav } from '@/components/menu/MenuSubNav';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { apiFetch, ApiError, type IngestionJobResponse } from '@/lib/api-client';

function ImportContent() {
  const queryClient = useQueryClient();
  const { activeRestaurant, activeMenu } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;

  const [files, setFiles] = useState<File[]>([]);
  const [mode, setMode] = useState<'create_new' | 'merge_update' | 'full_replacement'>('create_new');
  const [uploading, setUploading] = useState(false);

  const jobsQuery = useQuery({
    queryKey: ['ingestion-jobs', restId, menuId],
    enabled: Boolean(restId && menuId),
    refetchInterval: 4000,
    queryFn: ({ signal }) =>
      apiFetch<IngestionJobResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/ingestion-jobs`,
        { signal }
      ),
  });

  const jobs = useMemo(() => jobsQuery.data ?? [], [jobsQuery.data]);

  const handleUpload = async () => {
    if (!restId || !menuId || files.length === 0) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append('mode', mode);
      files.forEach((f) => fd.append('files', f));
      await apiFetch<IngestionJobResponse>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/ingestion-jobs`,
        {
          method: 'POST',
          isFormData: true,
          body: fd,
        }
      );
      setFiles([]);
      queryClient.invalidateQueries({ queryKey: ['ingestion-jobs', restId, menuId] });
      notify('success', 'Import started', 'Palate is extracting dishes in the background.');
    } catch (err) {
      notify('error', 'Import failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setUploading(false);
    }
  };

  const handleResume = async (jobId: string) => {
    if (!restId || !menuId) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/ingestion-jobs/${jobId}/resume`, {
        method: 'POST',
      });
      queryClient.invalidateQueries({ queryKey: ['ingestion-jobs', restId, menuId] });
      notify('success', 'Job resumed');
    } catch (err) {
      notify('error', 'Could not resume job', err instanceof ApiError ? err.message : undefined);
    }
  };

  if (!activeRestaurant) return null;

  return (
    <div className="space-y-6">
      <header className="space-y-5">
        <div>
          <h1 className="font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
            Universal Menu Import
          </h1>
          <p className="mt-1.5 text-sm text-text-muted">
            Upload photos, PDFs, CSV, Excel, or JSON — AI extracts dishes straight into draft for
            your review.
          </p>
        </div>
        <MenuSubNav active="import" />
      </header>

      {/* Marigold AI Dropzone */}
      <section className="rounded-3xl border-2 border-dashed border-marigold/70 bg-marigold/10 p-6 sm:p-8">
        <div className="flex flex-col items-center text-center">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-marigold text-espresso shadow-xs">
            <Sparkles className="h-7 w-7" aria-hidden />
          </div>
          <h2 className="mt-4 font-display text-2xl font-medium text-espresso">
            Import with AI
          </h2>
          <p className="mt-1.5 max-w-md text-sm text-text-muted">
            Drop menu photos (JPG/PNG), PDFs, CSV, Excel (.xlsx), or JSON files. Nothing publishes
            without your confirmation.
          </p>

          <label className="mt-6 inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full bg-espresso px-6 text-sm font-semibold text-porcelain transition hover:bg-espresso/90">
            <FileUp className="h-4 w-4" aria-hidden />
            Choose files
            <input
              type="file"
              multiple
              accept=".jpg,.jpeg,.png,.webp,.pdf,.csv,.xlsx,.xls,.json"
              className="sr-only"
              onChange={(e) => {
                const picked = Array.from(e.target.files ?? []);
                setFiles(picked);
              }}
            />
          </label>

          {files.length > 0 && (
            <div className="mt-5 w-full max-w-lg space-y-3 rounded-2xl border border-border bg-surface p-4 text-left">
              <p className="text-xs font-semibold text-espresso">
                {files.length} {files.length === 1 ? 'file' : 'files'} selected
              </p>
              <ul className="space-y-1 text-xs text-text-muted">
                {files.map((f) => (
                  <li key={f.name} className="truncate">
                    {f.name}
                  </li>
                ))}
              </ul>

              <div className="flex flex-wrap items-center gap-2 pt-2">
                <select
                  aria-label="Import mode"
                  value={mode}
                  onChange={(e) => setMode(e.target.value as 'create_new' | 'merge_update' | 'full_replacement')}
                  className="min-h-10 rounded-xl border border-border bg-porcelain px-3 text-xs font-semibold text-espresso"
                >
                  <option value="create_new">New menu draft</option>
                  <option value="merge_update">Add to existing menu</option>
                  <option value="full_replacement">Full replacement</option>
                </select>
                <button
                  type="button"
                  disabled={uploading || !menuId}
                  onClick={handleUpload}
                  className="inline-flex min-h-10 flex-1 items-center justify-center gap-2 rounded-full bg-marigold px-5 text-xs font-semibold text-espresso transition hover:brightness-95 disabled:opacity-50"
                >
                  <Upload className="h-3.5 w-3.5" aria-hidden />
                  {uploading ? 'Uploading…' : 'Start Menu Import'}
                </button>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Extraction Jobs */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-display text-2xl font-medium text-espresso">Recent imports</h2>
          <Link
            href="/dashboard/review"
            className="text-xs font-semibold text-paprika hover:text-paprika-dark"
          >
            Open change review
          </Link>
        </div>

        {jobs.length === 0 ? (
          <div className="rounded-2xl border border-border bg-surface px-6 py-10 text-center">
            <p className="text-sm font-semibold text-espresso">No imports yet</p>
            <p className="mt-1 text-xs text-text-muted">
              Uploaded menus and extraction confidence checks will appear here.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {jobs.map((job) => {
              const isCompleted = job.status === 'completed';
              const needsReview = job.status === 'needs_review';
              const isFailed = job.status === 'failed';
              return (
                <article
                  key={job.id}
                  className="flex flex-col gap-3 rounded-2xl border border-border bg-surface p-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-semibold text-espresso">
                        {(job.source_filenames ?? []).join(', ') || 'Menu import'}
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                          isCompleted
                            ? 'bg-herb/15 text-herb'
                            : needsReview
                              ? 'bg-marigold/25 text-espresso'
                              : isFailed
                                ? 'bg-paprika/15 text-paprika'
                                : 'bg-oat text-espresso'
                        }`}
                      >
                        {isCompleted && <Check className="h-3 w-3" aria-hidden />}
                        {needsReview && <AlertTriangle className="h-3 w-3" aria-hidden />}
                        {job.status}
                      </span>
                    </div>
                    <p className="text-xs text-text-muted">
                      Mode: {job.mode} · {new Date(job.created_at).toLocaleString()}
                    </p>
                    {job.error_message && (
                      <p className="text-xs font-medium text-paprika">{job.error_message}</p>
                    )}
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    {needsReview && (
                      <button
                        type="button"
                        onClick={() => handleResume(job.id)}
                        className="inline-flex min-h-9 items-center rounded-full bg-marigold px-4 text-xs font-semibold text-espresso"
                      >
                        Resume &amp; confirm
                      </button>
                    )}
                    {isCompleted && (
                      <Link
                        href="/dashboard/review"
                        className="inline-flex min-h-9 items-center rounded-full bg-herb px-4 text-xs font-semibold text-white"
                      >
                        Review extracted items
                      </Link>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}

export default function ImportPage() {
  return (
    <ManagerShell>
      <ImportContent />
    </ManagerShell>
  );
}
