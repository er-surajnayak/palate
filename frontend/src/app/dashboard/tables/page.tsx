'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  Checkbox,
  ComboBox,
  DataTable,
  InlineNotification,
  Modal,
  NumberInput,
  Search,
  Select,
  SelectItem,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
  TableSelectAll,
  TableSelectRow,
  TableToolbar,
  TableToolbarContent,
  Tag,
  TextInput,
  Tile,
} from '@carbon/react';
import { Add, Archive, Edit, Grid, QrCode, Restart } from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { ApiError, apiFetch, type TableResponse } from '@/lib/api-client';

const SECTION_PRESETS = ['Indoor', 'Outdoor', 'Rooftop', 'VIP', 'Patio', 'Bar'];

export default function TablesPage() {
  const queryClient = useQueryClient();
  const { activeRestaurant, canManageMenus } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;

  const [search, setSearch] = useState('');
  const [sectionFilter, setSectionFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [includeArchived, setIncludeArchived] = useState(false);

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

  // Archive Confirmation Modal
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

  const handleSaveSingle = async () => {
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

  const handleBulkCreate = async () => {
    if (!restId) return;
    setSavingBulk(true);
    try {
      const created = await apiFetch<TableResponse[]>(`/api/v1/restaurants/${restId}/tables/bulk`, {
        method: 'POST',
        body: JSON.stringify({
          count: bulkCount,
          prefix: bulkPrefix.trim() || 'Table',
          starting_number: bulkStart,
          section: bulkSection.trim() || null,
          capacity: bulkCapacity || null,
        }),
      });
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
      invalidateTables();
      notify('success', 'Bulk table update applied');
    } catch (err) {
      notify('error', 'Bulk action failed', err instanceof ApiError ? err.message : undefined);
    }
  };

  if (!activeRestaurant) {
    return (
      <InlineNotification
        kind="info"
        lowContrast
        hideCloseButton
        title="No Restaurant Selected"
        subtitle="Select or create a restaurant first."
      />
    );
  }

  const headers = [
    { key: 'name', header: 'Table' },
    { key: 'section', header: 'Section' },
    { key: 'capacity', header: 'Seats' },
    { key: 'public_code', header: 'QR Code ID' },
    { key: 'status', header: 'Status' },
    { key: 'actions', header: 'Actions' },
  ];

  const rows = filteredTables.map((t) => ({
    id: t.id,
    name: t.name,
    section: t.section ?? '—',
    capacity: t.capacity ? `${t.capacity}` : '—',
    public_code: t.public_code,
    status: t.is_archived ? 'archived' : t.status,
    actions: t.id,
  }));

  const tableMap = new Map(filteredTables.map((t) => [t.id, t]));

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">Table Management</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            Manage dining tables and sections for {activeRestaurant.name}. Every table has an immutable QR identifier.
          </p>
        </div>
        {canManageMenus && (
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            <Button kind="secondary" renderIcon={Grid} onClick={() => setBulkModalOpen(true)}>
              Bulk Create Tables
            </Button>
            <Button renderIcon={Add} onClick={openCreateModal}>
              Add Table
            </Button>
          </div>
        )}
      </div>

      <Tile style={{ padding: '1rem', marginBottom: '1rem' }}>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
            gap: '0.75rem',
            alignItems: 'end',
          }}
        >
          <Search
            id="table-search"
            labelText="Search tables"
            placeholder="Search name, section, or QR ID…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Select
            id="table-section-filter"
            labelText="Section"
            value={sectionFilter}
            onChange={(e) => setSectionFilter(e.target.value)}
          >
            <SelectItem value="all" text="All Sections" />
            {sections.map((s) => (
              <SelectItem key={s} value={s} text={s} />
            ))}
          </Select>
          <Select
            id="table-status-filter"
            labelText="Status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <SelectItem value="all" text="All Statuses" />
            <SelectItem value="active" text="Active" />
            <SelectItem value="inactive" text="Inactive" />
            {includeArchived && <SelectItem value="archived" text="Archived" />}
          </Select>
          <Checkbox
            id="table-include-archived"
            labelText="Show archived tables"
            checked={includeArchived}
            onChange={(_, { checked }) => setIncludeArchived(checked)}
          />
        </div>
      </Tile>

      <DataTable rows={rows} headers={headers}>
        {({
          rows: dtRows,
          headers: dtHeaders,
          getHeaderProps,
          getRowProps,
          getSelectionProps,
          getTableProps,
          selectedRows,
        }) => {
          const selectedIds = selectedRows.map((r) => r.id);
          return (
            <TableContainer
              title={`Tables (${filteredTables.length})`}
              description="Renaming a table updates its display label while keeping its printed QR code valid."
            >
              {canManageMenus && selectedIds.length > 0 && (
                <TableToolbar>
                  <TableToolbarContent>
                    <span className="cds--type-label-01" style={{ alignSelf: 'center', marginRight: '0.75rem' }}>
                      {selectedIds.length} selected
                    </span>
                    <Button
                      size="sm"
                      kind="ghost"
                      onClick={() => setBulkActionTarget({ ids: selectedIds, action: 'activate' })}
                    >
                      Activate
                    </Button>
                    <Button
                      size="sm"
                      kind="ghost"
                      onClick={() => setBulkActionTarget({ ids: selectedIds, action: 'deactivate' })}
                    >
                      Deactivate
                    </Button>
                    <Button
                      size="sm"
                      kind="danger--ghost"
                      onClick={() => setBulkActionTarget({ ids: selectedIds, action: 'archive' })}
                    >
                      Archive Selected
                    </Button>
                  </TableToolbarContent>
                </TableToolbar>
              )}
              <Table {...getTableProps()} size="md">
                <TableHead>
                  <TableRow>
                    {canManageMenus && <TableSelectAll {...getSelectionProps()} />}
                    {dtHeaders.map((header) => {
                      const { key, ...rest } = getHeaderProps({ header });
                      return (
                        <TableHeader key={key} {...rest}>
                          {header.header}
                        </TableHeader>
                      );
                    })}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {dtRows.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={dtHeaders.length + (canManageMenus ? 1 : 0)}>
                        No tables match the current filter. Create tables individually or in bulk to generate permanent QR codes.
                      </TableCell>
                    </TableRow>
                  ) : (
                    dtRows.map((row) => {
                      const tbl = tableMap.get(row.id);
                      const { key: rowKey, ...rowProps } = getRowProps({ row });
                      return (
                        <TableRow key={rowKey} {...rowProps}>
                          {canManageMenus && <TableSelectRow {...getSelectionProps({ row })} />}
                          <TableCell>
                            <strong>{tbl?.name}</strong>
                          </TableCell>
                          <TableCell>{tbl?.section ?? '—'}</TableCell>
                          <TableCell>{tbl?.capacity ?? '—'}</TableCell>
                          <TableCell>
                            <code className="cds--type-code-01">{tbl?.public_code}</code>
                          </TableCell>
                          <TableCell>
                            {tbl?.is_archived ? (
                              <Tag size="sm" type="gray">
                                Archived
                              </Tag>
                            ) : tbl?.status === 'active' ? (
                              <Tag size="sm" type="green">
                                Active
                              </Tag>
                            ) : (
                              <Tag size="sm" type="warm-gray">
                                Inactive
                              </Tag>
                            )}
                          </TableCell>
                          <TableCell>
                            <div style={{ display: 'flex', gap: '0.25rem', flexWrap: 'wrap' }}>
                              <Button
                                as={Link}
                                href={`/dashboard/qr?table=${tbl?.id ?? ''}`}
                                size="sm"
                                kind="ghost"
                                renderIcon={QrCode}
                                hasIconOnly
                                iconDescription="View QR Code"
                              />
                              {canManageMenus && tbl && !tbl.is_archived && (
                                <>
                                  <Button
                                    size="sm"
                                    kind="ghost"
                                    renderIcon={Edit}
                                    hasIconOnly
                                    iconDescription="Edit Table"
                                    onClick={() => openEditModal(tbl)}
                                  />
                                  <Button
                                    size="sm"
                                    kind="ghost"
                                    renderIcon={Archive}
                                    hasIconOnly
                                    iconDescription="Archive Table"
                                    onClick={() => setArchiveTarget(tbl)}
                                  />
                                </>
                              )}
                              {canManageMenus && tbl && tbl.is_archived && (
                                <Button
                                  size="sm"
                                  kind="ghost"
                                  renderIcon={Restart}
                                  onClick={() => handleRestore(tbl)}
                                >
                                  Restore
                                </Button>
                              )}
                            </div>
                          </TableCell>
                        </TableRow>
                      );
                    })
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          );
        }}
      </DataTable>

      {/* Individual Create / Edit Modal */}
      <Modal
        open={editModalOpen}
        modalHeading={editingTable ? `Edit ${editingTable.name}` : 'Add Table'}
        primaryButtonText={savingSingle ? 'Saving…' : editingTable ? 'Save Changes' : 'Create Table'}
        secondaryButtonText="Cancel"
        primaryButtonDisabled={savingSingle || !tblName.trim()}
        onRequestClose={() => setEditModalOpen(false)}
        onRequestSubmit={handleSaveSingle}
      >
        <Stack gap={4}>
          <TextInput
            id="single-tbl-name"
            labelText="Table Name"
            placeholder="e.g. Table 01 or VIP Booth A"
            value={tblName}
            onChange={(e) => setTblName(e.target.value)}
          />
          <ComboBox
            id="single-tbl-section"
            titleText="Dining Section (optional)"
            placeholder="Select or type section (e.g. Indoor, Rooftop)"
            items={SECTION_PRESETS}
            selectedItem={tblSection || null}
            allowCustomValue
            onChange={({ selectedItem, inputValue }) =>
              setTblSection((selectedItem ?? inputValue ?? '').toString())
            }
            onInputChange={(val) => setTblSection(val)}
          />
          <NumberInput
            id="single-tbl-capacity"
            label="Seating Capacity"
            min={1}
            max={100}
            value={tblCapacity}
            onChange={(_, { value }) => setTblCapacity(Number(value) || 1)}
          />
          <Select
            id="single-tbl-status"
            labelText="Status"
            value={tblStatus}
            onChange={(e) => setTblStatus(e.target.value === 'inactive' ? 'inactive' : 'active')}
          >
            <SelectItem value="active" text="Active" />
            <SelectItem value="inactive" text="Inactive" />
          </Select>
        </Stack>
      </Modal>

      {/* Bulk Create Modal */}
      <Modal
        open={bulkModalOpen}
        modalHeading="Bulk Create Tables"
        primaryButtonText={savingBulk ? 'Creating…' : 'Create Tables'}
        secondaryButtonText="Cancel"
        primaryButtonDisabled={savingBulk}
        onRequestClose={() => setBulkModalOpen(false)}
        onRequestSubmit={handleBulkCreate}
      >
        <Stack gap={4}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
            <NumberInput
              id="bulk-tbl-count"
              label="Number of Tables"
              min={1}
              max={200}
              value={bulkCount}
              onChange={(_, { value }) => setBulkCount(Number(value) || 1)}
            />
            <NumberInput
              id="bulk-tbl-start"
              label="Starting Number"
              min={1}
              max={9999}
              value={bulkStart}
              onChange={(_, { value }) => setBulkStart(Number(value) || 1)}
            />
          </div>
          <TextInput
            id="bulk-tbl-prefix"
            labelText="Naming Prefix"
            value={bulkPrefix}
            onChange={(e) => setBulkPrefix(e.target.value)}
          />
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
            <ComboBox
              id="bulk-tbl-section"
              titleText="Dining Section (optional)"
              placeholder="e.g. Indoor, Outdoor"
              items={SECTION_PRESETS}
              selectedItem={bulkSection || null}
              allowCustomValue
              onChange={({ selectedItem, inputValue }) =>
                setBulkSection((selectedItem ?? inputValue ?? '').toString())
              }
              onInputChange={(val) => setBulkSection(val)}
            />
            <NumberInput
              id="bulk-tbl-capacity"
              label="Default Capacity"
              min={1}
              max={100}
              value={bulkCapacity}
              onChange={(_, { value }) => setBulkCapacity(Number(value) || 4)}
            />
          </div>
          <InlineNotification
            kind="info"
            lowContrast
            hideCloseButton
            title="Preview"
            subtitle={`Will create: ${bulkPreview}`}
          />
        </Stack>
      </Modal>

      {/* Archive Confirmation Modal */}
      <Modal
        open={Boolean(archiveTarget)}
        danger
        modalHeading="Archive Table?"
        primaryButtonText="Archive Table"
        secondaryButtonText="Cancel"
        onRequestClose={() => setArchiveTarget(null)}
        onRequestSubmit={handleArchiveConfirm}
      >
        <p>
          Archive <strong>{archiveTarget?.name}</strong>? Its QR code will be marked inactive for new scans, while all historical visit analytics remain preserved.
        </p>
      </Modal>

      {/* Bulk Action Confirmation Modal */}
      <Modal
        open={Boolean(bulkActionTarget)}
        danger={bulkActionTarget?.action === 'archive'}
        modalHeading="Confirm Bulk Table Action"
        primaryButtonText="Confirm"
        secondaryButtonText="Cancel"
        onRequestClose={() => setBulkActionTarget(null)}
        onRequestSubmit={handleBulkAction}
      >
        <p>
          Apply <strong>{bulkActionTarget?.action}</strong> to{' '}
          <strong>{bulkActionTarget?.ids.length}</strong> selected table(s)?
        </p>
      </Modal>
    </div>
  );
}
