'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Archive,
  CheckSquare,
  Copy,
  Grid,
  Pencil,
  Plus,
  QrCode,
  RotateCcw,
  Search,
  Square,
  X,
} from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
import { TablesSubscriptionBanner } from '@/components/subscription/SubscriptionBits';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { ApiError, apiFetch, type TableResponse } from '@/lib/api-client';

const SECTION_PRESETS = ['Indoor', 'Outdoor', 'Rooftop', 'VIP', 'Patio', 'Bar'];

function TablesQrHeader({
  activeTab,
  subtitle,
  actions,
}: {
  activeTab: 'tables' | 'qr';
  subtitle: string;
  actions?: React.ReactNode;
}) {
  return (
    <header className="space-y-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <h1 className="font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
            Tables &amp; QR
          </h1>
          <p className="mt-1.5 text-sm text-text-muted sm:text-base">{subtitle}</p>
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
      </div>

      {/* Segmented tabs: full-width on mobile */}
      <div
        role="tablist"
        aria-label="Tables and QR sections"
        className="grid w-full grid-cols-2 rounded-2xl border border-border bg-oat/55 p-1 sm:inline-flex sm:w-auto"
      >
        <Link
          role="tab"
          aria-selected={activeTab === 'tables'}
          href="/dashboard/tables"
          className={`inline-flex min-h-10 items-center justify-center rounded-xl px-5 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso ${
            activeTab === 'tables'
              ? 'bg-surface text-espresso shadow-xs'
              : 'text-text-muted hover:text-espresso'
          }`}
        >
          Tables
        </Link>
        <Link
          role="tab"
          aria-selected={activeTab === 'qr'}
          href="/dashboard/qr"
          className={`inline-flex min-h-10 items-center justify-center rounded-xl px-5 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso ${
            activeTab === 'qr'
              ? 'bg-surface text-espresso shadow-xs'
              : 'text-text-muted hover:text-espresso'
          }`}
        >
          QR codes
        </Link>
      </div>
    </header>
  );
}

function TablesContent() {
  const queryClient = useQueryClient();
  const { activeRestaurant, canManageMenus } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;

  const [search, setSearch] = useState('');
  const [sectionFilter, setSectionFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [includeArchived, setIncludeArchived] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);

  // Individual Create / Edit Modal
  const [editModalOpen, setEditModalOpen] = useState(false);
  const [editingTable, setEditingTable] = useState<TableResponse | null>(null);
  const [tblName, setTblName] = useState('');
  const [tblSection, setTblSection] = useState('');
  const [tblCapacity, setTblCapacity] = useState<number>(4);
  const [tblStatus, setTblStatus] = useState<'active' | 'inactive'>('active');
  const [savingSingle, setSavingSingle] = useState(false);

  // Bulk Create Modal
  const [bulkModalOpen, setBulkModalOpen] = useState(false);
  const [bulkCount, setBulkCount] = useState<number>(10);
  const [bulkPrefix, setBulkPrefix] = useState('Table');
  const [bulkStart, setBulkStart] = useState<number>(1);
  const [bulkSection, setBulkSection] = useState('');
  const [bulkCapacity, setBulkCapacity] = useState<number>(4);
  const [savingBulk, setSavingBulk] = useState(false);

  // Confirmation Modals
  const [archiveTarget, setArchiveTarget] = useState<TableResponse | null>(null);
  const [bulkActionTarget, setBulkActionTarget] = useState<{
    ids: string[];
    action: 'activate' | 'deactivate' | 'archive';
  } | null>(null);

  const tablesQuery = useQuery({
    queryKey: ['restaurant-tables', restId, includeArchived],
    enabled: Boolean(restId),
    queryFn: ({ signal }) =>
      apiFetch<TableResponse[]>(
        `/api/v1/restaurants/${restId}/tables?include_archived=${includeArchived}`,
        { signal }
      ),
  });

  const allTables = useMemo(() => tablesQuery.data ?? [], [tablesQuery.data]);

  const sections = useMemo(() => {
    const s = new Set<string>();
    for (const t of allTables) {
      if (t.section) s.add(t.section);
    }
    return Array.from(s).sort();
  }, [allTables]);

  const filteredTables = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allTables.filter((t) => {
      if (sectionFilter !== 'all' && (t.section ?? '') !== sectionFilter) return false;
      if (statusFilter === 'archived' && !t.is_archived) return false;
      if (statusFilter === 'active' && (t.is_archived || t.status !== 'active')) return false;
      if (statusFilter === 'inactive' && (t.is_archived || t.status !== 'inactive')) return false;
      if (q) {
        const hay = `${t.name} ${t.section ?? ''} ${t.public_code}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [allTables, search, sectionFilter, statusFilter]);

  const bulkPreview = useMemo(() => {
    const count = Math.max(1, Math.min(200, bulkCount || 1));
    const start = Math.max(1, bulkStart || 1);
    const end = start + count - 1;
    const pad = Math.max(2, String(end).length);
    const prefix = bulkPrefix.trim() || 'Table';
    const first = `${prefix} ${String(start).padStart(pad, '0')}`;
    const last = `${prefix} ${String(end).padStart(pad, '0')}`;
    return count === 1 ? first : `${first} … ${last} (${count} tables)`;
  }, [bulkCount, bulkPrefix, bulkStart]);

  const invalidateTables = () => {
    queryClient.invalidateQueries({ queryKey: ['restaurant-tables', restId] });
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const visibleIds = filteredTables.map((t) => t.id);
  const allVisibleSelected =
    visibleIds.length > 0 && visibleIds.every((id) => selectedIds.includes(id));

  const toggleSelectAll = () => {
    if (allVisibleSelected) {
      setSelectedIds((prev) => prev.filter((id) => !visibleIds.includes(id)));
    } else {
      setSelectedIds((prev) => Array.from(new Set([...prev, ...visibleIds])));
    }
  };

  const openCreateModal = () => {
    setEditingTable(null);
    setTblName('');
    setTblSection('');
    setTblCapacity(4);
    setTblStatus('active');
    setEditModalOpen(true);
  };

  const openEditModal = (tbl: TableResponse) => {
    setEditingTable(tbl);
    setTblName(tbl.name);
    setTblSection(tbl.section ?? '');
    setTblCapacity(tbl.capacity ?? 4);
    setTblStatus(tbl.status === 'inactive' ? 'inactive' : 'active');
    setEditModalOpen(true);
  };

  const handleSaveSingle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!restId || !tblName.trim()) return;
    setSavingSingle(true);
    try {
      if (editingTable) {
        await apiFetch(`/api/v1/restaurants/${restId}/tables/${editingTable.id}`, {
          method: 'PATCH',
          body: JSON.stringify({
            name: tblName.trim(),
            section: tblSection.trim() || null,
            capacity: tblCapacity || null,
            status: tblStatus,
          }),
        });
        notify('success', 'Table updated (QR code remains unchanged)');
      } else {
        await apiFetch(`/api/v1/restaurants/${restId}/tables`, {
          method: 'POST',
          body: JSON.stringify({
            name: tblName.trim(),
            section: tblSection.trim() || null,
            capacity: tblCapacity || null,
            status: tblStatus,
          }),
        });
        notify('success', 'Table created');
      }
      setEditModalOpen(false);
      invalidateTables();
    } catch (err) {
      notify('error', 'Failed to save table', err instanceof ApiError ? err.message : undefined);
    } finally {
      setSavingSingle(false);
    }
  };

  const handleBulkCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!restId) return;
    setSavingBulk(true);
    try {
      const created = await apiFetch<TableResponse[]>(
        `/api/v1/restaurants/${restId}/tables/bulk`,
        {
          method: 'POST',
          body: JSON.stringify({
            count: bulkCount,
            prefix: bulkPrefix.trim() || 'Table',
            starting_number: bulkStart,
            section: bulkSection.trim() || null,
            capacity: bulkCapacity || null,
          }),
        }
      );
      setBulkModalOpen(false);
      invalidateTables();
      notify('success', `Created ${created.length} tables with permanent QR codes`);
    } catch (err) {
      notify('error', 'Bulk creation failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setSavingBulk(false);
    }
  };

  const handleArchiveConfirm = async () => {
    if (!restId || !archiveTarget) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/tables/${archiveTarget.id}/archive`, {
        method: 'POST',
      });
      setArchiveTarget(null);
      setSelectedIds((prev) => prev.filter((id) => id !== archiveTarget.id));
      invalidateTables();
      notify('success', 'Table archived (historical analytics preserved)');
    } catch (err) {
      notify('error', 'Archive failed', err instanceof ApiError ? err.message : undefined);
    }
  };

  const handleRestore = async (tbl: TableResponse) => {
    if (!restId) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/tables/${tbl.id}/restore`, {
        method: 'POST',
      });
      invalidateTables();
      notify('success', `Table "${tbl.name}" restored`);
    } catch (err) {
      notify('error', 'Restore failed', err instanceof ApiError ? err.message : undefined);
    }
  };

  const handleBulkAction = async () => {
    if (!restId || !bulkActionTarget) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/tables/bulk-action`, {
        method: 'POST',
        body: JSON.stringify({
          table_ids: bulkActionTarget.ids,
          action: bulkActionTarget.action,
        }),
      });
      setBulkActionTarget(null);
      setSelectedIds([]);
      invalidateTables();
      notify('success', 'Bulk table update applied');
    } catch (err) {
      notify('error', 'Bulk action failed', err instanceof ApiError ? err.message : undefined);
    }
  };

  if (!activeRestaurant) return null;

  const hasFilters =
    Boolean(search.trim()) || sectionFilter !== 'all' || statusFilter !== 'all';

  return (
    <div className="space-y-6">
      <TablesQrHeader
        activeTab="tables"
        subtitle={`Manage dining tables and sections for ${activeRestaurant.name}. Every table has a permanent QR link.`}
        actions={
          canManageMenus ? (
            <>
              <button
                type="button"
                onClick={() => setBulkModalOpen(true)}
                className="inline-flex min-h-11 shrink-0 whitespace-nowrap items-center justify-center gap-2 rounded-full border border-espresso/25 bg-surface px-5 py-2.5 text-sm font-semibold text-espresso transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
              >
                <Grid className="h-4 w-4 text-text-muted" aria-hidden />
                Add in bulk
              </button>
              <button
                type="button"
                onClick={openCreateModal}
                className="inline-flex min-h-11 shrink-0 whitespace-nowrap items-center justify-center gap-2 rounded-full bg-paprika px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
              >
                <Plus className="h-4 w-4" aria-hidden />
                Add table
              </button>
            </>
          ) : undefined
        }
      />

      <TablesSubscriptionBanner />

      {/* Search & filters */}
      <section
        aria-label="Filter tables"
        className="grid grid-cols-1 gap-3 rounded-2xl border border-border bg-surface p-4 sm:grid-cols-3"
      >
        <div className="relative">
          <Search
            className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-text-muted"
            aria-hidden
          />
          <input
            id="table-search"
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search name, area, or QR ID…"
            aria-label="Search tables"
            className="min-h-11 w-full rounded-xl border border-border bg-porcelain py-2 pr-3 pl-10 text-sm text-espresso placeholder:text-text-muted/70 focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
          />
        </div>

        <select
          id="table-section-filter"
          aria-label="Filter by area"
          value={sectionFilter}
          onChange={(e) => setSectionFilter(e.target.value)}
          className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
        >
          <option value="all">All areas</option>
          {sections.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>

        <select
          id="table-status-filter"
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
        >
          <option value="all">All statuses</option>
          <option value="active">QR ready</option>
          <option value="inactive">QR not ready</option>
          {includeArchived && <option value="archived">Archived</option>}
        </select>
      </section>

      {/* Error banner */}
      {tablesQuery.isError && (
        <div
          role="alert"
          className="flex flex-col gap-3 rounded-2xl border border-paprika/40 bg-paprika/5 px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
        >
          <p className="text-sm font-medium text-paprika">
            Could not load tables. Please check your connection and try again.
          </p>
          <button
            type="button"
            onClick={() => void tablesQuery.refetch()}
            className="inline-flex min-h-9 shrink-0 items-center justify-center rounded-full bg-paprika px-4 text-xs font-semibold text-white hover:bg-paprika-dark"
          >
            Retry
          </button>
        </div>
      )}

      {/* Bulk action bar */}
      {canManageMenus && selectedIds.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-paprika/30 bg-oat/70 px-4 py-3">
          <p className="text-sm font-semibold text-espresso">
            {selectedIds.length} {selectedIds.length === 1 ? 'table' : 'tables'} selected
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setBulkActionTarget({ ids: selectedIds, action: 'activate' })}
              className="inline-flex min-h-9 items-center rounded-full border border-border bg-surface px-3.5 text-xs font-semibold text-espresso hover:bg-oat"
            >
              Activate
            </button>
            <button
              type="button"
              onClick={() => setBulkActionTarget({ ids: selectedIds, action: 'deactivate' })}
              className="inline-flex min-h-9 items-center rounded-full border border-border bg-surface px-3.5 text-xs font-semibold text-espresso hover:bg-oat"
            >
              Deactivate
            </button>
            <button
              type="button"
              onClick={() => setBulkActionTarget({ ids: selectedIds, action: 'archive' })}
              className="inline-flex min-h-9 items-center rounded-full border border-paprika/40 bg-paprika/10 px-3.5 text-xs font-semibold text-paprika hover:bg-paprika/20"
            >
              Archive selected
            </button>
            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="inline-flex min-h-9 items-center rounded-full px-3 text-xs font-semibold text-text-muted hover:text-espresso"
            >
              Clear
            </button>
          </div>
        </div>
      )}

      {/* Table list / empty state */}
      {tablesQuery.isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="h-20 animate-pulse rounded-2xl border border-border bg-surface"
            />
          ))}
        </div>
      ) : allTables.length === 0 && !hasFilters ? (
        <section className="flex flex-col items-center justify-center rounded-3xl border border-dashed border-border bg-surface px-6 py-14 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-oat text-espresso">
            <QrCode className="h-6 w-6" aria-hidden />
          </div>
          <h2 className="mt-4 font-display text-2xl font-medium text-espresso">No tables yet</h2>
          <p className="mt-2 max-w-sm text-sm text-text-muted">
            Add your dining tables individually or in bulk to generate permanent guest QR codes.
          </p>
          {canManageMenus && (
            <div className="mt-6 flex flex-wrap items-center justify-center gap-2.5">
              <button
                type="button"
                onClick={openCreateModal}
                className="inline-flex min-h-11 items-center gap-2 rounded-full bg-paprika px-5 text-sm font-semibold text-white transition hover:bg-paprika-dark"
              >
                <Plus className="h-4 w-4" aria-hidden />
                Add first table
              </button>
              <button
                type="button"
                onClick={() => setBulkModalOpen(true)}
                className="inline-flex min-h-11 items-center gap-2 rounded-full border border-espresso/25 bg-surface px-5 text-sm font-semibold text-espresso transition hover:bg-oat"
              >
                <Grid className="h-4 w-4 text-text-muted" aria-hidden />
                Add in bulk
              </button>
            </div>
          )}
          <Link
            href={`/dashboard/onboarding?step=tables&restaurantId=${activeRestaurant.id}`}
            className="mt-4 text-xs font-semibold text-paprika transition hover:text-paprika-dark"
          >
            Or continue guided table setup
          </Link>
        </section>
      ) : filteredTables.length === 0 ? (
        <div className="rounded-2xl border border-border bg-surface px-6 py-12 text-center">
          <p className="text-sm font-semibold text-espresso">No matching tables</p>
          <p className="mt-1 text-xs text-text-muted">
            Try clearing your search or changing the area/status filter.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {canManageMenus && (
            <div className="flex items-center justify-between px-1">
              <button
                type="button"
                onClick={toggleSelectAll}
                className="inline-flex items-center gap-2 text-xs font-semibold text-text-muted transition hover:text-espresso"
              >
                {allVisibleSelected ? (
                  <CheckSquare className="h-4 w-4 text-paprika" aria-hidden />
                ) : (
                  <Square className="h-4 w-4" aria-hidden />
                )}
                Select all ({filteredTables.length})
              </button>
            </div>
          )}

          {filteredTables.map((tbl) => {
            const guestPath = `/m/${activeRestaurant.slug}?t=${tbl.public_code}`;
            const isSelected = selectedIds.includes(tbl.id);

            return (
              <article
                key={tbl.id}
                className={`flex flex-col gap-4 rounded-2xl border p-5 transition sm:flex-row sm:items-center sm:justify-between ${
                  tbl.is_archived
                    ? 'border-border/70 bg-oat/30 opacity-75'
                    : isSelected
                      ? 'border-paprika/50 bg-surface'
                      : 'border-border bg-surface'
                }`}
              >
                <div className="flex min-w-0 items-start gap-3">
                  {canManageMenus && (
                    <button
                      type="button"
                      aria-label={`Select ${tbl.name}`}
                      onClick={() => toggleSelect(tbl.id)}
                      className="mt-0.5 shrink-0 text-text-muted hover:text-espresso"
                    >
                      {isSelected ? (
                        <CheckSquare className="h-5 w-5 text-paprika" aria-hidden />
                      ) : (
                        <Square className="h-5 w-5" aria-hidden />
                      )}
                    </button>
                  )}

                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="truncate text-base font-semibold text-espresso">
                        {tbl.name}
                      </h2>
                      {tbl.is_archived ? (
                        <span className="inline-flex items-center rounded-full bg-oat px-2.5 py-0.5 text-[11px] font-semibold text-text-muted">
                          Archived
                        </span>
                      ) : tbl.status === 'active' ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-herb/15 px-2.5 py-0.5 text-[11px] font-semibold text-herb">
                          <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-herb" />
                          QR ready
                        </span>
                      ) : (
                        <span className="inline-flex items-center rounded-full bg-oat px-2.5 py-0.5 text-[11px] font-semibold text-text-muted">
                          QR not ready
                        </span>
                      )}
                    </div>

                    <p className="text-xs text-text-muted">
                      {[
                        tbl.section || 'No area',
                        tbl.capacity ? `${tbl.capacity} ${tbl.capacity === 1 ? 'seat' : 'seats'}` : 'Seats not set',
                      ].join(' · ')}
                    </p>

                    <div className="flex items-center gap-1.5 pt-0.5">
                      <code className="truncate rounded-md bg-porcelain px-2 py-0.5 font-mono text-[11px] text-text-muted">
                        {guestPath}
                      </code>
                      <button
                        type="button"
                        aria-label={`Copy guest link for ${tbl.name}`}
                        onClick={() => {
                          const origin =
                            typeof window !== 'undefined' ? window.location.origin : '';
                          navigator.clipboard?.writeText(`${origin}${guestPath}`);
                          notify('success', `Copied link for ${tbl.name}`);
                        }}
                        className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-text-muted hover:bg-oat hover:text-espresso"
                      >
                        <Copy className="h-3.5 w-3.5" aria-hidden />
                      </button>
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2 sm:justify-end">
                  <Link
                    href={`/dashboard/qr?table=${tbl.id}`}
                    className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-espresso transition hover:bg-oat"
                  >
                    <QrCode className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                    QR
                  </Link>
                  {canManageMenus && !tbl.is_archived && (
                    <>
                      <button
                        type="button"
                        onClick={() => openEditModal(tbl)}
                        className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-espresso transition hover:bg-oat"
                      >
                        <Pencil className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => setArchiveTarget(tbl)}
                        className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-text-muted transition hover:border-paprika/40 hover:bg-paprika/5 hover:text-paprika"
                      >
                        <Archive className="h-3.5 w-3.5" aria-hidden />
                        Archive
                      </button>
                    </>
                  )}
                  {canManageMenus && tbl.is_archived && (
                    <button
                      type="button"
                      onClick={() => handleRestore(tbl)}
                      className="inline-flex min-h-9 items-center gap-1.5 rounded-full bg-paprika px-3.5 text-xs font-semibold text-white transition hover:bg-paprika-dark"
                    >
                      <RotateCcw className="h-3.5 w-3.5" aria-hidden />
                      Restore
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Footer: Show archived toggle */}
      <footer className="flex flex-col gap-3 border-t border-border pt-5 sm:flex-row sm:items-center sm:justify-between">
        <label
          htmlFor="table-include-archived"
          className="inline-flex cursor-pointer items-center gap-2.5 text-sm font-medium text-espresso"
        >
          <input
            id="table-include-archived"
            type="checkbox"
            checked={includeArchived}
            onChange={(e) => {
              setIncludeArchived(e.target.checked);
              if (!e.target.checked && statusFilter === 'archived') {
                setStatusFilter('all');
              }
            }}
            className="h-4 w-4 rounded border-border accent-paprika"
          />
          Show archived
        </label>
        <p className="text-xs text-text-muted">
          Renaming a table keeps its printed QR code working permanently.
        </p>
      </footer>

      {/* Individual Create / Edit Modal */}
      {editModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={editingTable ? `Edit ${editingTable.name}` : 'Add Table'}
          className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/40 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md rounded-3xl border border-border bg-surface p-6 shadow-xl">
            <div className="flex items-center justify-between gap-4">
              <h2 className="font-display text-2xl font-medium text-espresso">
                {editingTable ? `Edit ${editingTable.name}` : 'Add table'}
              </h2>
              <button
                type="button"
                aria-label="Close modal"
                onClick={() => setEditModalOpen(false)}
                className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted hover:bg-oat hover:text-espresso"
              >
                <X className="h-4 w-4" aria-hidden />
              </button>
            </div>
            <form onSubmit={handleSaveSingle} className="mt-5 space-y-4">
              <div>
                <label
                  htmlFor="single-tbl-name"
                  className="mb-1.5 block text-sm font-semibold text-espresso"
                >
                  Table name
                </label>
                <input
                  id="single-tbl-name"
                  type="text"
                  required
                  autoFocus
                  value={tblName}
                  onChange={(e) => setTblName(e.target.value)}
                  placeholder="e.g. Table 01 or VIP Booth A"
                  className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                />
              </div>
              <div>
                <label
                  htmlFor="single-tbl-section"
                  className="mb-1.5 block text-sm font-semibold text-espresso"
                >
                  Area <span className="font-normal text-text-muted">(optional)</span>
                </label>
                <input
                  id="single-tbl-section"
                  type="text"
                  list="section-presets"
                  value={tblSection}
                  onChange={(e) => setTblSection(e.target.value)}
                  placeholder="e.g. Indoor, Outdoor, Rooftop"
                  className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                />
                <datalist id="section-presets">
                  {SECTION_PRESETS.map((s) => (
                    <option key={s} value={s} />
                  ))}
                </datalist>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="single-tbl-capacity"
                    className="mb-1.5 block text-sm font-semibold text-espresso"
                  >
                    Seats
                  </label>
                  <input
                    id="single-tbl-capacity"
                    type="number"
                    min={1}
                    max={100}
                    value={tblCapacity}
                    onChange={(e) => setTblCapacity(Number(e.target.value) || 1)}
                    className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                  />
                </div>
                <div>
                  <label
                    htmlFor="single-tbl-status"
                    className="mb-1.5 block text-sm font-semibold text-espresso"
                  >
                    Status
                  </label>
                  <select
                    id="single-tbl-status"
                    value={tblStatus}
                    onChange={(e) =>
                      setTblStatus(e.target.value === 'inactive' ? 'inactive' : 'active')
                    }
                    className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                  >
                    <option value="active">QR ready</option>
                    <option value="inactive">QR not ready</option>
                  </select>
                </div>
              </div>
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditModalOpen(false)}
                  className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat hover:text-espresso"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingSingle || !tblName.trim()}
                  className="inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-sm font-semibold text-white hover:bg-paprika-dark disabled:opacity-50"
                >
                  {savingSingle ? 'Saving…' : editingTable ? 'Save changes' : 'Create table'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Bulk Create Modal */}
      {bulkModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Bulk Create Tables"
          className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/40 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md rounded-3xl border border-border bg-surface p-6 shadow-xl">
            <div className="flex items-center justify-between gap-4">
              <h2 className="font-display text-2xl font-medium text-espresso">Add in bulk</h2>
              <button
                type="button"
                aria-label="Close modal"
                onClick={() => setBulkModalOpen(false)}
                className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted hover:bg-oat hover:text-espresso"
              >
                <X className="h-4 w-4" aria-hidden />
              </button>
            </div>
            <form onSubmit={handleBulkCreate} className="mt-5 space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="bulk-tbl-count"
                    className="mb-1.5 block text-sm font-semibold text-espresso"
                  >
                    Number of tables
                  </label>
                  <input
                    id="bulk-tbl-count"
                    type="number"
                    min={1}
                    max={200}
                    value={bulkCount}
                    onChange={(e) => setBulkCount(Number(e.target.value) || 1)}
                    className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                  />
                </div>
                <div>
                  <label
                    htmlFor="bulk-tbl-start"
                    className="mb-1.5 block text-sm font-semibold text-espresso"
                  >
                    Starting number
                  </label>
                  <input
                    id="bulk-tbl-start"
                    type="number"
                    min={1}
                    max={9999}
                    value={bulkStart}
                    onChange={(e) => setBulkStart(Number(e.target.value) || 1)}
                    className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                  />
                </div>
              </div>
              <div>
                <label
                  htmlFor="bulk-tbl-prefix"
                  className="mb-1.5 block text-sm font-semibold text-espresso"
                >
                  Naming prefix
                </label>
                <input
                  id="bulk-tbl-prefix"
                  type="text"
                  value={bulkPrefix}
                  onChange={(e) => setBulkPrefix(e.target.value)}
                  className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="bulk-tbl-section"
                    className="mb-1.5 block text-sm font-semibold text-espresso"
                  >
                    Area <span className="font-normal text-text-muted">(optional)</span>
                  </label>
                  <input
                    id="bulk-tbl-section"
                    type="text"
                    list="section-presets"
                    value={bulkSection}
                    onChange={(e) => setBulkSection(e.target.value)}
                    placeholder="e.g. Indoor"
                    className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                  />
                </div>
                <div>
                  <label
                    htmlFor="bulk-tbl-capacity"
                    className="mb-1.5 block text-sm font-semibold text-espresso"
                  >
                    Default seats
                  </label>
                  <input
                    id="bulk-tbl-capacity"
                    type="number"
                    min={1}
                    max={100}
                    value={bulkCapacity}
                    onChange={(e) => setBulkCapacity(Number(e.target.value) || 4)}
                    className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                  />
                </div>
              </div>
              <div className="rounded-xl bg-oat/70 px-4 py-3 text-xs font-medium text-espresso">
                Will create: <strong>{bulkPreview}</strong>
              </div>
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setBulkModalOpen(false)}
                  className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat hover:text-espresso"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingBulk}
                  className="inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-sm font-semibold text-white hover:bg-paprika-dark disabled:opacity-50"
                >
                  {savingBulk ? 'Creating…' : 'Create Tables'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Archive Confirmation Modal */}
      {archiveTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Archive Table"
          className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/40 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-sm rounded-3xl border border-border bg-surface p-6 shadow-xl">
            <h2 className="font-display text-2xl font-medium text-espresso">Archive table?</h2>
            <p className="mt-2 text-sm text-text-muted">
              Archive <strong className="text-espresso">{archiveTarget.name}</strong>? Its QR code
              will stop working for new scans while historical analytics stay preserved.
            </p>
            <div className="mt-6 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setArchiveTarget(null)}
                className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat hover:text-espresso"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleArchiveConfirm}
                className="inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-sm font-semibold text-white hover:bg-paprika-dark"
              >
                Archive table
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Bulk Action Confirmation Modal */}
      {bulkActionTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Confirm Bulk Table Action"
          className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/40 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-sm rounded-3xl border border-border bg-surface p-6 shadow-xl">
            <h2 className="font-display text-2xl font-medium text-espresso">
              Confirm bulk update
            </h2>
            <p className="mt-2 text-sm text-text-muted">
              Apply <strong className="text-espresso">{bulkActionTarget.action}</strong> to{' '}
              <strong className="text-espresso">{bulkActionTarget.ids.length}</strong> selected{' '}
              {bulkActionTarget.ids.length === 1 ? 'table' : 'tables'}?
            </p>
            <div className="mt-6 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setBulkActionTarget(null)}
                className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat hover:text-espresso"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleBulkAction}
                className="inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-sm font-semibold text-white hover:bg-paprika-dark"
              >
                Confirm
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function TablesPage() {
  return (
    <ManagerShell>
      <TablesContent />
    </ManagerShell>
  );
}
