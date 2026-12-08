'use client';

import React, { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  DataTable,
  InlineNotification,
  Modal,
  Search,
  Select,
  SelectItem,
  SkeletonText,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
  TableToolbar,
  TableToolbarContent,
  Tag,
  TextArea,
  TextInput,
  Tile,
  Toggle,
} from '@carbon/react';
import { Add, Archive, Edit, Renew } from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type MenuItem,
  type RevisionDetailResponse,
} from '@/lib/api-client';

interface FlatMenuRow {
  id: string;
  item: MenuItem;
  categoryName: string;
  subcategoryName: string | null;
}

export default function MenuEditorPage() {
  const { activeRestaurant, activeMenu, canManageMenus, canUpdateAvailability } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [searchQuery, setSearchQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [dietaryFilter, setDietaryFilter] = useState('all');
  const [showArchived, setShowArchived] = useState(false);

  const [editingItem, setEditingItem] = useState<FlatMenuRow | null>(null);
  const [editName, setEditName] = useState('');
  const [editPrice, setEditPrice] = useState('');
  const [editCategory, setEditCategory] = useState('');
  const [editAvailability, setEditAvailability] = useState('unknown');

  const [addModalOpen, setAddModalOpen] = useState(false);
  const [newItemName, setNewItemName] = useState('');
  const [newItemCategory, setNewItemCategory] = useState('Specials');
  const [newItemPrice, setNewItemPrice] = useState('');
  const [newItemDietary, setNewItemDietary] = useState('veg');
  const [newItemDesc, setNewItemDesc] = useState('');

  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;

  const draftQuery = useQuery({
    queryKey: ['menu-draft', restId, menuId],
    enabled: Boolean(restId && menuId && activeMenu?.current_draft_revision_id),
    queryFn: ({ signal }) =>
      apiFetch<RevisionDetailResponse>(`/api/v1/restaurants/${restId}/menus/${menuId}/draft`, {
        signal,
      }),
  });

  const snapshot = draftQuery.data?.snapshot;
  const currentRevNum = draftQuery.data?.revision_number ?? 1;

  const flatRows: FlatMenuRow[] = useMemo(() => {
    if (!snapshot) return [];
    const list: FlatMenuRow[] = [];
    for (const cat of snapshot.categories ?? []) {
      for (const item of cat.items ?? []) {
        list.push({ id: item.item_id, item, categoryName: cat.original_name, subcategoryName: null });
      }
      for (const sub of cat.subcategories ?? []) {
        for (const item of sub.items ?? []) {
          list.push({
            id: item.item_id,
            item,
            categoryName: cat.original_name,
            subcategoryName: sub.original_name,
          });
        }
      }
    }
    return list;
  }, [snapshot]);

  const filteredRows = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return flatRows.filter((r) => {
      if (!showArchived && r.item.is_archived) return false;
      if (categoryFilter !== 'all' && r.categoryName !== categoryFilter) return false;
      if (dietaryFilter !== 'all' && r.item.dietary_type !== dietaryFilter) return false;
      if (q && !r.item.original_name.toLowerCase().includes(q) && !r.categoryName.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [flatRows, searchQuery, categoryFilter, dietaryFilter, showArchived]);

  const runOperations = async (operations: unknown[], reason: string) => {
    if (!restId || !menuId) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/operations`, {
        method: 'POST',
        body: JSON.stringify({
          expected_revision_number: currentRevNum,
          operations,
          change_reason: reason,
        }),
      });
      await queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
      await queryClient.invalidateQueries({ queryKey: ['menu-revisions', restId, menuId] });
      notify('success', 'Draft updated', reason);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        notify('warning', 'Menu changed elsewhere', 'Refreshing draft revision. Please retry.');
        await queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
      } else {
        notify('error', 'Update failed', err instanceof ApiError ? err.message : undefined);
      }
    }
  };

  const handleToggleAvailabilityAndPublish = async (row: FlatMenuRow) => {
    if (!restId || !menuId) return;
    const nextAvail = row.item.availability === 'unavailable' ? 'available' : 'unavailable';
    if (activeMenu?.current_published_revision_id) {
      try {
        await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/availability/publish`, {
          method: 'POST',
          body: JSON.stringify({ updates: [{ item_id: row.item.item_id, availability: nextAvail }] }),
        });
        await queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
        await queryClient.invalidateQueries({ queryKey: ['menu-revisions', restId, menuId] });
        notify('success', `Marked ${row.item.original_name} as ${nextAvail}`, 'Live menu updated without publishing pending draft edits.');
        return;
      } catch {
        // Fallback to draft availability update if item is only in draft
      }
    }
    await runOperations(
      [{ op_type: 'change_availability', item_id: row.item.item_id, availability: nextAvail }],
      `Availability -> ${nextAvail}`
    );
  };

  const openEditModal = (row: FlatMenuRow) => {
    setEditingItem(row);
    setEditName(row.item.original_name);
    setEditPrice(row.item.base_price != null ? String(row.item.base_price) : '');
    setEditCategory(row.categoryName);
    setEditAvailability(row.item.availability);
  };

  const handleSaveEdit = async () => {
    if (!editingItem) return;
    const ops: unknown[] = [];
    if (editName.trim() && editName.trim() !== editingItem.item.original_name) {
      ops.push({ op_type: 'rename_item', item_id: editingItem.id, new_original_name: editName.trim() });
    }
    if (editPrice.trim() && editPrice.trim() !== String(editingItem.item.base_price ?? '')) {
      ops.push({ op_type: 'update_price', item_id: editingItem.id, new_price: editPrice.trim() });
    }
    if (editCategory.trim() && editCategory.trim() !== editingItem.categoryName) {
      ops.push({ op_type: 'move_category', item_id: editingItem.id, target_category_name: editCategory.trim() });
    }
    if (editAvailability !== editingItem.item.availability) {
      ops.push({ op_type: 'change_availability', item_id: editingItem.id, availability: editAvailability });
    }
    if (ops.length === 0) {
      setEditingItem(null);
      return;
    }
    await runOperations(ops, `Edited ${editingItem.item.original_name}`);
    setEditingItem(null);
  };

  const handleCreateItem = async () => {
    if (!newItemName.trim() || !newItemCategory.trim()) return;
    const id = `manual_${Date.now().toString(36)}`;
    const newItem = {
      item_id: id,
      original_name: newItemName.trim(),
      normalised_name: newItemName.trim(),
      description: newItemDesc.trim() || null,
      base_price: newItemPrice.trim() ? newItemPrice.trim() : null,
      dietary_type: newItemDietary,
      availability: 'available',
      source: { image_filename: 'manual_dashboard', page_number: 1 },
    };
    await runOperations(
      [{ op_type: 'create_item', category_name: newItemCategory.trim(), item: newItem }],
      `Created ${newItemName.trim()}`
    );
    setAddModalOpen(false);
    setNewItemName('');
    setNewItemPrice('');
    setNewItemDesc('');
  };

  if (!restId || !menuId) {
    return (
      <InlineNotification
        kind="info"
        lowContrast
        hideCloseButton
        title="No Active Menu"
        subtitle="Select or create a restaurant and menu on the Overview page."
      />
    );
  }

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">Menu Editor</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            {activeMenu?.name} · Revision {currentRevNum} ({snapshot?.review_status ?? 'draft'})
          </p>
        </div>
        {canManageMenus && (
          <Button renderIcon={Add} size="sm" onClick={() => setAddModalOpen(true)}>
            Add Item
          </Button>
        )}
      </div>

      <Tile style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', alignItems: 'flex-end' }}>
          <div style={{ flex: '1 1 16rem' }}>
            <Search
              id="menu-search"
              labelText="Search dishes"
              placeholder="Search by dish or category name..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>
          <Select
            id="cat-filter"
            labelText="Category"
            size="md"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
          >
            <SelectItem value="all" text="All Categories" />
            {(snapshot?.categories ?? []).map((c) => (
              <SelectItem key={c.category_id} value={c.original_name} text={c.original_name} />
            ))}
          </Select>
          <Select
            id="diet-filter"
            labelText="Dietary"
            size="md"
            value={dietaryFilter}
            onChange={(e) => setDietaryFilter(e.target.value)}
          >
            <SelectItem value="all" text="All" />
            <SelectItem value="veg" text="Veg" />
            <SelectItem value="non_veg" text="Non-Veg" />
            <SelectItem value="egg" text="Egg" />
            <SelectItem value="vegan" text="Vegan" />
            <SelectItem value="unknown" text="Unknown" />
          </Select>
          <Toggle
            id="show-archived"
            labelText="Show Archived"
            toggled={showArchived}
            onToggle={(checked) => setShowArchived(checked)}
          />
        </div>
      </Tile>

      {draftQuery.isLoading ? (
        <SkeletonText paragraph lineCount={6} />
      ) : filteredRows.length === 0 ? (
        <Tile style={{ padding: '2rem' }}>
          <p className="cds--type-body-01">No menu items match the current filters.</p>
        </Tile>
      ) : (
        <>
          <div className="palate-desktop-table">
            <DataTable
              rows={filteredRows.map((r) => ({
                id: r.id,
                name: r.item.original_name,
                category: r.subcategoryName ? `${r.categoryName} › ${r.subcategoryName}` : r.categoryName,
                price:
                  r.item.base_price != null
                    ? `${snapshot?.currency ?? 'INR'} ${r.item.base_price}`
                    : `${r.item.price_variants?.length ?? 0} variants`,
                dietary: r.item.dietary_type ?? 'unknown',
                allergens:
                  r.item.allergen_info?.status === 'stated'
                    ? (r.item.allergen_info.declared_allergens ?? []).join(', ')
                    : 'Unknown (Not stated)',
                availability: r.item.availability ?? 'unknown',
              }))}
              headers={[
                { key: 'name', header: 'Dish Name' },
                { key: 'category', header: 'Category' },
                { key: 'price', header: 'Price' },
                { key: 'dietary', header: 'Dietary' },
                { key: 'allergens', header: 'Allergens' },
                { key: 'availability', header: 'Availability' },
                { key: 'actions', header: 'Actions' },
              ]}
            >
              {({ rows, headers, getTableProps, getHeaderProps, getRowProps }) => (
                <TableContainer title={`Menu Items (${filteredRows.length})`}>
                  <TableToolbar>
                    <TableToolbarContent>
                      <Button
                        kind="ghost"
                        size="sm"
                        renderIcon={Renew}
                        onClick={() => queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] })}
                      >
                        Refresh
                      </Button>
                    </TableToolbarContent>
                  </TableToolbar>
                  <Table {...getTableProps()} size="md">
                    <TableHead>
                      <TableRow>
                        {headers.map((header) => (
                          <TableHeader {...getHeaderProps({ header })} key={header.key}>
                            {header.header}
                          </TableHeader>
                        ))}
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {rows.map((row, idx) => {
                        const raw = filteredRows[idx];
                        return (
                          <TableRow {...getRowProps({ row })} key={row.id}>
                            {row.cells.map((cell) => {
                              if (cell.info.header === 'availability') {
                                return (
                                  <TableCell key={cell.id}>
                                    <Tag
                                      size="sm"
                                      type={
                                        cell.value === 'available'
                                          ? 'green'
                                          : cell.value === 'unavailable'
                                          ? 'red'
                                          : 'cool-gray'
                                      }
                                    >
                                      {cell.value}
                                    </Tag>
                                  </TableCell>
                                );
                              }
                              if (cell.info.header === 'actions') {
                                return (
                                  <TableCell key={cell.id}>
                                    <div style={{ display: 'flex', gap: '0.25rem' }}>
                                      {canUpdateAvailability && (
                                        <Button
                                          kind="ghost"
                                          size="sm"
                                          onClick={() => handleToggleAvailabilityAndPublish(raw)}
                                        >
                                          {raw.item.availability === 'unavailable'
                                            ? 'Mark Available'
                                            : 'Mark Unavailable'}
                                        </Button>
                                      )}
                                      {canManageMenus && (
                                        <>
                                          <Button
                                            kind="ghost"
                                            size="sm"
                                            hasIconOnly
                                            iconDescription="Edit item"
                                            renderIcon={Edit}
                                            onClick={() => openEditModal(raw)}
                                          />
                                          <Button
                                            kind="ghost"
                                            size="sm"
                                            hasIconOnly
                                            iconDescription={raw.item.is_archived ? 'Restore' : 'Archive'}
                                            renderIcon={Archive}
                                            onClick={() =>
                                              runOperations(
                                                [
                                                  {
                                                    op_type: raw.item.is_archived ? 'restore_item' : 'archive_item',
                                                    item_id: raw.id,
                                                  },
                                                ],
                                                raw.item.is_archived ? 'Restored item' : 'Archived item'
                                              )
                                            }
                                          />
                                        </>
                                      )}
                                    </div>
                                  </TableCell>
                                );
                              }
                              return <TableCell key={cell.id}>{cell.value}</TableCell>;
                            })}
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </TableContainer>
              )}
            </DataTable>
          </div>

          <div className="palate-mobile-cards">
            {filteredRows.map((r) => (
              <Tile key={r.id}>
                <Stack gap={2}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong>{r.item.original_name}</strong>
                    <Tag size="sm" type={r.item.availability === 'unavailable' ? 'red' : 'cool-gray'}>
                      {r.item.availability}
                    </Tag>
                  </div>
                  <div className="cds--type-caption-01" style={{ color: 'var(--cds-text-secondary)' }}>
                    {r.categoryName} · {r.item.base_price != null ? `${snapshot?.currency} ${r.item.base_price}` : 'Variants'}
                  </div>
                  <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.5rem' }}>
                    {canUpdateAvailability && (
                      <Button size="sm" kind="secondary" onClick={() => handleToggleAvailabilityAndPublish(r)}>
                        {r.item.availability === 'unavailable' ? 'Mark Available' : 'Mark Unavailable'}
                      </Button>
                    )}
                    {canManageMenus && (
                      <Button size="sm" kind="ghost" onClick={() => openEditModal(r)}>
                        Edit
                      </Button>
                    )}
                  </div>
                </Stack>
              </Tile>
            ))}
          </div>
        </>
      )}

      <Modal
        open={Boolean(editingItem)}
        modalHeading={`Edit ${editingItem?.item.original_name ?? 'Item'}`}
        primaryButtonText="Save Changes"
        secondaryButtonText="Cancel"
        onRequestClose={() => setEditingItem(null)}
        onRequestSubmit={handleSaveEdit}
      >
        <Stack gap={4}>
          <TextInput id="edit-name" labelText="Dish Name" value={editName} onChange={(e) => setEditName(e.target.value)} />
          <TextInput id="edit-price" labelText="Base Price" value={editPrice} onChange={(e) => setEditPrice(e.target.value)} />
          <TextInput id="edit-cat" labelText="Category" value={editCategory} onChange={(e) => setEditCategory(e.target.value)} />
          <Select id="edit-avail" labelText="Availability" value={editAvailability} onChange={(e) => setEditAvailability(e.target.value)}>
            <SelectItem value="available" text="Available" />
            <SelectItem value="unavailable" text="Unavailable" />
            <SelectItem value="seasonal" text="Seasonal" />
            <SelectItem value="unknown" text="Unknown" />
          </Select>
        </Stack>
      </Modal>

      <Modal
        open={addModalOpen}
        modalHeading="Add New Menu Item"
        primaryButtonText="Add Item"
        secondaryButtonText="Cancel"
        onRequestClose={() => setAddModalOpen(false)}
        onRequestSubmit={handleCreateItem}
      >
        <Stack gap={4}>
          <TextInput id="new-item-name" labelText="Dish Name" value={newItemName} onChange={(e) => setNewItemName(e.target.value)} />
          <TextInput id="new-item-cat" labelText="Category" value={newItemCategory} onChange={(e) => setNewItemCategory(e.target.value)} />
          <TextInput id="new-item-price" labelText="Base Price" value={newItemPrice} onChange={(e) => setNewItemPrice(e.target.value)} />
          <Select id="new-item-diet" labelText="Dietary Classification" value={newItemDietary} onChange={(e) => setNewItemDietary(e.target.value)}>
            <SelectItem value="veg" text="Veg" />
            <SelectItem value="non_veg" text="Non-Veg" />
            <SelectItem value="egg" text="Egg" />
            <SelectItem value="vegan" text="Vegan" />
            <SelectItem value="unknown" text="Unknown" />
          </Select>
          <TextArea id="new-item-desc" labelText="Description (optional)" value={newItemDesc} onChange={(e) => setNewItemDesc(e.target.value)} />
        </Stack>
      </Modal>
    </div>
  );
}
