'use client';

import React, { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  Checkbox,
  DataTable,
  InlineNotification,
  Modal,
  Search,
  Select,
  SelectItem,
  SkeletonText,
  Stack,
  Tab,
  TabList,
  TabPanel,
  TabPanels,
  Tabs,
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
import { Add, Archive, Edit, Renew, TrashCan } from '@carbon/icons-react';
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

interface VariantDraft {
  variant_id: string;
  label: string;
  price: string;
  portion_size: string;
  preparation: string;
  dietary_type: string;
}

interface AddOnOptionDraft {
  addon_id: string;
  original_name: string;
  price_delta: string; // empty = unknown (null), "0" = free
}

interface AddOnGroupDraft {
  group_id: string;
  name: string;
  options: AddOnOptionDraft[];
}

interface ComboOptionDraft {
  option_id: string;
  original_name: string;
  price_delta: string;
}

interface ComboGroupDraft {
  group_id: string;
  name: string;
  min_selections: number;
  max_selections: number;
  options: ComboOptionDraft[];
}

export default function MenuEditorPage() {
  const { activeRestaurant, activeMenu, canManageMenus, canUpdateAvailability } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();

  const [searchQuery, setSearchQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [dietaryFilter, setDietaryFilter] = useState('all');
  const [showArchived, setShowArchived] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);

  // Edit modal state (kept open & preserved on error)
  const [editingItem, setEditingItem] = useState<FlatMenuRow | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [editName, setEditName] = useState('');
  const [editDesc, setEditDesc] = useState('');
  const [editPrice, setEditPrice] = useState('');
  const [editPortion, setEditPortion] = useState('');
  const [editCategory, setEditCategory] = useState('');
  const [editSubcategory, setEditSubcategory] = useState('');
  const [editDietary, setEditDietary] = useState('unknown');
  const [editAvailability, setEditAvailability] = useState('unknown');
  const [editIngredients, setEditIngredients] = useState('');
  const [editAllergenStatus, setEditAllergenStatus] = useState('unknown');
  const [editAllergens, setEditAllergens] = useState('');
  const [editVariants, setEditVariants] = useState<VariantDraft[]>([]);
  const [editAddonGroups, setEditAddonGroups] = useState<AddOnGroupDraft[]>([]);
  const [editIsCombo, setEditIsCombo] = useState(false);
  const [editComboGroups, setEditComboGroups] = useState<ComboGroupDraft[]>([]);

  // Add item modal state (defaults dietary to 'unknown')
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const [newItemName, setNewItemName] = useState('');
  const [newItemCategory, setNewItemCategory] = useState('Specials');
  const [newItemSubcategory, setNewItemSubcategory] = useState('');
  const [newItemPrice, setNewItemPrice] = useState('');
  const [newItemDietary, setNewItemDietary] = useState('unknown');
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

  const runOperations = async (operations: unknown[], reason: string): Promise<{ ok: boolean; error?: string }> => {
    if (!restId || !menuId) return { ok: false, error: 'No active menu selected.' };
    setIsSaving(true);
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
      notify('success', 'Saved to draft', reason);
      return { ok: true };
    } catch (err) {
      const msg =
        err instanceof ApiError && err.status === 409
          ? 'Menu was updated elsewhere (409 Conflict). Click Refresh Draft and retry — your unsaved edits are preserved.'
          : err instanceof ApiError
          ? err.message
          : 'Failed to save changes.';
      notify('error', 'Draft update failed', msg);
      return { ok: false, error: msg };
    } finally {
      setIsSaving(false);
    }
  };

  const handleAvailabilityUpdate = async (
    updates: Array<{ item_id: string; availability: string }>,
    label: string
  ) => {
    if (!restId || !menuId || updates.length === 0) return;
    if (activeMenu?.current_published_revision_id) {
      try {
        await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/availability/publish`, {
          method: 'POST',
          body: JSON.stringify({ updates }),
        });
        await queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
        await queryClient.invalidateQueries({ queryKey: ['menu-revisions', restId, menuId] });
        setSelectedIds([]);
        notify('success', `${label} (Live Menu Updated)`, 'Unrelated pending draft changes were not published.');
        return;
      } catch (err) {
        // Only fall back to draft-only if backend explicitly confirms item/published menu is not found (404)
        if (!(err instanceof ApiError && err.status === 404)) {
          notify('error', 'Live availability update failed', err instanceof ApiError ? err.message : undefined);
          return;
        }
      }
    }
    const res = await runOperations(
      updates.map((u) => ({ op_type: 'change_availability', item_id: u.item_id, availability: u.availability })),
      `${label} (Draft only — item not yet published)`
    );
    if (res.ok) setSelectedIds([]);
  };

  const openEditModal = (row: FlatMenuRow) => {
    setSaveError(null);
    setEditingItem(row);
    setEditName(row.item.original_name);
    setEditDesc(row.item.description ?? '');
    setEditPrice(row.item.base_price != null ? String(row.item.base_price) : '');
    setEditPortion(row.item.portion_size ?? '');
    setEditCategory(row.categoryName);
    setEditSubcategory(row.subcategoryName ?? '');
    setEditDietary(row.item.dietary_type ?? 'unknown');
    setEditAvailability(row.item.availability ?? 'unknown');
    setEditIngredients((row.item.ingredients ?? []).join(', '));
    setEditAllergenStatus(row.item.allergen_info?.status ?? 'unknown');
    setEditAllergens((row.item.allergen_info?.declared_allergens ?? []).join(', '));
    setEditVariants(
      (row.item.price_variants ?? []).map((v) => ({
        variant_id: v.variant_id,
        label: v.label,
        price: String(v.price),
        portion_size: v.portion_size ?? '',
        preparation: v.preparation ?? '',
        dietary_type: v.dietary_type ?? '',
      }))
    );
    setEditAddonGroups(
      (row.item.addon_groups ?? []).map((g) => ({
        group_id: g.group_id,
        name: g.name,
        options: (g.options ?? []).map((o) => ({
          addon_id: o.addon_id,
          original_name: o.original_name,
          price_delta: o.price_delta != null ? String(o.price_delta) : '',
        })),
      }))
    );
    setEditIsCombo(Boolean(row.item.is_combo));
    setEditComboGroups(
      (row.item.combo_components ?? []).map((g) => ({
        group_id: g.group_id,
        name: g.name,
        min_selections: g.min_selections ?? 1,
        max_selections: g.max_selections ?? 1,
        options: (g.options ?? []).map((o) => ({
          option_id: o.option_id,
          original_name: o.original_name,
          price_delta: o.price_delta != null ? String(o.price_delta) : '0',
        })),
      }))
    );
  };

  const handleSaveEdit = async () => {
    if (!editingItem || isSaving) return;
    setSaveError(null);
    const ops: unknown[] = [];

    if (!editName.trim()) {
      setSaveError('Dish name cannot be empty.');
      return;
    }
    if (editName.trim() !== editingItem.item.original_name) {
      ops.push({ op_type: 'rename_item', item_id: editingItem.id, new_original_name: editName.trim() });
    }
    if (editPrice.trim() && editPrice.trim() !== String(editingItem.item.base_price ?? '')) {
      ops.push({ op_type: 'update_price', item_id: editingItem.id, new_price: editPrice.trim() });
    }
    if (editCategory.trim() !== editingItem.categoryName || (editSubcategory.trim() || null) !== editingItem.subcategoryName) {
      ops.push({
        op_type: 'move_category',
        item_id: editingItem.id,
        target_category_name: editCategory.trim() || 'Uncategorised',
        target_subcategory_name: editSubcategory.trim() || null,
      });
    }
    if (editAvailability !== editingItem.item.availability) {
      ops.push({ op_type: 'change_availability', item_id: editingItem.id, availability: editAvailability });
    }

    const parsedIngredients = editIngredients
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    const parsedAllergens = editAllergens
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    const clearedFields: string[] = [];
    if (!editDesc.trim() && editingItem.item.description) clearedFields.push('description');
    if (!editPortion.trim() && editingItem.item.portion_size) clearedFields.push('portion_size');

    ops.push({
      op_type: 'update_item_details',
      item_id: editingItem.id,
      description: editDesc.trim() || null,
      portion_size: editPortion.trim() || null,
      dietary_type: editDietary,
      ingredients: parsedIngredients,
      allergen_info: {
        status: parsedAllergens.length > 0 ? 'stated' : editAllergenStatus,
        declared_allergens: parsedAllergens,
      },
      explicitly_cleared_fields: clearedFields,
    });

    ops.push({
      op_type: 'edit_variants',
      item_id: editingItem.id,
      price_variants: editVariants.map((v) => ({
        variant_id: v.variant_id,
        label: v.label,
        price: v.price,
        portion_size: v.portion_size || null,
        preparation: v.preparation || null,
        dietary_type: v.dietary_type || null,
      })),
    });

    ops.push({
      op_type: 'edit_addons',
      item_id: editingItem.id,
      addon_groups: editAddonGroups.map((g) => ({
        group_id: g.group_id,
        name: g.name,
        options: g.options.map((o) => ({
          addon_id: o.addon_id,
          original_name: o.original_name,
          normalised_name: o.original_name,
          price_delta: o.price_delta.trim() === '' ? null : o.price_delta.trim(),
        })),
      })),
    });

    ops.push({
      op_type: 'edit_combos',
      item_id: editingItem.id,
      is_combo: editIsCombo || editComboGroups.length > 0,
      combo_components: editComboGroups.map((g) => ({
        group_id: g.group_id,
        name: g.name,
        min_selections: g.min_selections,
        max_selections: g.max_selections,
        options: g.options.map((o) => ({
          option_id: o.option_id,
          original_name: o.original_name,
          normalised_name: o.original_name,
          price_delta: o.price_delta.trim() === '' ? '0' : o.price_delta.trim(),
        })),
      })),
    });

    const res = await runOperations(ops, `Edited ${editName.trim()}`);
    if (res.ok) {
      setEditingItem(null);
    } else {
      setSaveError(res.error ?? 'Save failed');
    }
  };

  const handleCreateItem = async () => {
    if (isSaving) return;
    setAddError(null);
    if (!newItemName.trim() || !newItemCategory.trim()) {
      setAddError('Dish name and category are required.');
      return;
    }
    const id = `manual_${Date.now().toString(36)}`;
    const newItem = {
      item_id: id,
      original_name: newItemName.trim(),
      normalised_name: newItemName.trim(),
      description: newItemDesc.trim() || null,
      base_price: newItemPrice.trim() ? newItemPrice.trim() : null,
      dietary_type: newItemDietary,
      availability: 'unknown',
      source: { image_filename: 'manual_dashboard', page_number: 1 },
    };
    const res = await runOperations(
      [
        {
          op_type: 'create_item',
          category_name: newItemCategory.trim(),
          subcategory_name: newItemSubcategory.trim() || null,
          item: newItem,
        },
      ],
      `Created ${newItemName.trim()}`
    );
    if (res.ok) {
      setAddModalOpen(false);
      setNewItemName('');
      setNewItemPrice('');
      setNewItemDesc('');
      setNewItemSubcategory('');
      setNewItemDietary('unknown');
    } else {
      setAddError(res.error ?? 'Failed to create item');
    }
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
            {activeMenu?.name} · Revision {currentRevNum} ({snapshot?.review_status ?? 'draft'}) · Currency: {snapshot?.currency ?? activeRestaurant?.currency}
          </p>
        </div>
        {canManageMenus && (
          <Button renderIcon={Add} size="sm" onClick={() => { setAddError(null); setAddModalOpen(true); }}>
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
          <Select id="cat-filter" labelText="Category" size="md" value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}>
            <SelectItem value="all" text="All Categories" />
            {(snapshot?.categories ?? []).map((c) => (
              <SelectItem key={c.category_id} value={c.original_name} text={c.original_name} />
            ))}
          </Select>
          <Select id="diet-filter" labelText="Dietary" size="md" value={dietaryFilter} onChange={(e) => setDietaryFilter(e.target.value)}>
            <SelectItem value="all" text="All" />
            <SelectItem value="veg" text="Veg" />
            <SelectItem value="non_veg" text="Non-Veg" />
            <SelectItem value="egg" text="Egg" />
            <SelectItem value="vegan" text="Vegan" />
            <SelectItem value="unknown" text="Unknown" />
          </Select>
          <Toggle id="show-archived" labelText="Show Archived" toggled={showArchived} onToggle={(checked) => setShowArchived(checked)} />
        </div>
      </Tile>

      {selectedIds.length > 0 && canUpdateAvailability && (
        <Tile style={{ marginBottom: '1rem', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
          <span><strong>{selectedIds.length}</strong> item(s) selected</span>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <Button
              size="sm"
              kind="secondary"
              onClick={() =>
                handleAvailabilityUpdate(
                  selectedIds.map((id) => ({ item_id: id, availability: 'available' })),
                  `Bulk marked ${selectedIds.length} available`
                )
              }
            >
              Mark Selected Available
            </Button>
            <Button
              size="sm"
              kind="danger--tertiary"
              onClick={() =>
                handleAvailabilityUpdate(
                  selectedIds.map((id) => ({ item_id: id, availability: 'unavailable' })),
                  `Bulk marked ${selectedIds.length} unavailable`
                )
              }
            >
              Mark Selected Unavailable
            </Button>
          </div>
        </Tile>
      )}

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
                select: r.id,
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
                    : r.item.allergen_info?.status === 'none_declared'
                    ? 'None declared'
                    : 'Unknown (Not stated)',
                availability: r.item.availability ?? 'unknown',
              }))}
              headers={[
                { key: 'select', header: '' },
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
                        Refresh Draft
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
                      {rows.map((row) => {
                        const raw = filteredRows.find((r) => r.id === row.id);
                        if (!raw) return null;
                        return (
                          <TableRow {...getRowProps({ row })} key={row.id}>
                            {row.cells.map((cell) => {
                              if (cell.info.header === 'select') {
                                return (
                                  <TableCell key={cell.id}>
                                    <Checkbox
                                      id={`sel-${raw.id}`}
                                      labelText=""
                                      hideLabel
                                      checked={selectedIds.includes(raw.id)}
                                      onChange={(_e, { checked }) =>
                                        setSelectedIds((prev) =>
                                          checked ? [...prev, raw.id] : prev.filter((x) => x !== raw.id)
                                        )
                                      }
                                    />
                                  </TableCell>
                                );
                              }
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
                                          onClick={() =>
                                            handleAvailabilityUpdate(
                                              [
                                                {
                                                  item_id: raw.item.item_id,
                                                  availability:
                                                    raw.item.availability === 'unavailable' ? 'available' : 'unavailable',
                                                },
                                              ],
                                              `Marked ${raw.item.original_name}`
                                            )
                                          }
                                        >
                                          {raw.item.availability === 'unavailable' ? 'Mark Available' : 'Mark Unavailable'}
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
                    {r.categoryName} · {r.item.base_price != null ? `${snapshot?.currency} ${r.item.base_price}` : `${r.item.price_variants?.length ?? 0} variants`}
                  </div>
                  <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.5rem' }}>
                    {canUpdateAvailability && (
                      <Button
                        size="sm"
                        kind="secondary"
                        onClick={() =>
                          handleAvailabilityUpdate(
                            [
                              {
                                item_id: r.item.item_id,
                                availability: r.item.availability === 'unavailable' ? 'available' : 'unavailable',
                              },
                            ],
                            `Marked ${r.item.original_name}`
                          )
                        }
                      >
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
        primaryButtonText={isSaving ? 'Saving...' : 'Save Changes'}
        primaryButtonDisabled={isSaving}
        secondaryButtonText="Cancel"
        size="lg"
        onRequestClose={() => !isSaving && setEditingItem(null)}
        onRequestSubmit={handleSaveEdit}
      >
        <Stack gap={4}>
          {saveError && (
            <InlineNotification kind="error" lowContrast title="Could not save" subtitle={saveError} onClose={() => setSaveError(null)} />
          )}
          <Tabs>
            <TabList aria-label="Edit item sections">
              <Tab>Basic</Tab>
              <Tab>Ingredients &amp; Allergens</Tab>
              <Tab>Variants ({editVariants.length})</Tab>
              <Tab>Add-ons ({editAddonGroups.length})</Tab>
              <Tab>Combos ({editComboGroups.length})</Tab>
            </TabList>
            <TabPanels>
              <TabPanel>
                <Stack gap={3}>
                  <TextInput id="edit-name" labelText="Dish Name" value={editName} onChange={(e) => setEditName(e.target.value)} />
                  <TextArea id="edit-desc" labelText="Description" value={editDesc} onChange={(e) => setEditDesc(e.target.value)} />
                  <TextInput id="edit-price" labelText={`Base Price (${snapshot?.currency ?? 'INR'})`} value={editPrice} onChange={(e) => setEditPrice(e.target.value)} />
                  <TextInput id="edit-portion" labelText="Portion Size (optional)" value={editPortion} onChange={(e) => setEditPortion(e.target.value)} />
                  <TextInput id="edit-cat" labelText="Category" value={editCategory} onChange={(e) => setEditCategory(e.target.value)} />
                  <TextInput id="edit-subcat" labelText="Subcategory (optional)" value={editSubcategory} onChange={(e) => setEditSubcategory(e.target.value)} />
                  <Select id="edit-diet" labelText="Dietary Classification" value={editDietary} onChange={(e) => setEditDietary(e.target.value)}>
                    <SelectItem value="unknown" text="Unknown" />
                    <SelectItem value="veg" text="Veg" />
                    <SelectItem value="non_veg" text="Non-Veg" />
                    <SelectItem value="egg" text="Egg" />
                    <SelectItem value="vegan" text="Vegan" />
                    <SelectItem value="jain" text="Jain" />
                  </Select>
                  <Select id="edit-avail" labelText="Availability" value={editAvailability} onChange={(e) => setEditAvailability(e.target.value)}>
                    <SelectItem value="available" text="Available" />
                    <SelectItem value="unavailable" text="Unavailable" />
                    <SelectItem value="seasonal" text="Seasonal" />
                    <SelectItem value="unknown" text="Unknown" />
                  </Select>
                </Stack>
              </TabPanel>

              <TabPanel>
                <Stack gap={3}>
                  <TextInput
                    id="edit-ingredients"
                    labelText="Ingredients (comma-separated)"
                    value={editIngredients}
                    onChange={(e) => setEditIngredients(e.target.value)}
                  />
                  <Select
                    id="edit-allergen-status"
                    labelText="Allergen Disclosure Status"
                    value={editAllergenStatus}
                    onChange={(e) => setEditAllergenStatus(e.target.value)}
                  >
                    <SelectItem value="unknown" text="Unknown (Not stated on menu)" />
                    <SelectItem value="stated" text="Stated (Declared below)" />
                    <SelectItem value="none_declared" text="None Declared by Restaurant" />
                  </Select>
                  <TextInput
                    id="edit-allergens"
                    labelText="Declared Allergens (comma-separated)"
                    value={editAllergens}
                    onChange={(e) => setEditAllergens(e.target.value)}
                  />
                </Stack>
              </TabPanel>

              <TabPanel>
                <Stack gap={3}>
                  {editVariants.map((v, idx) => (
                    <Tile key={v.variant_id}>
                      <Stack gap={2}>
                        <div style={{ display: 'flex', gap: '0.5rem' }}>
                          <TextInput
                            id={`var-lbl-${idx}`}
                            labelText="Label"
                            size="sm"
                            value={v.label}
                            onChange={(e) => setEditVariants((prev) => prev.map((x, i) => (i === idx ? { ...x, label: e.target.value } : x)))}
                          />
                          <TextInput
                            id={`var-price-${idx}`}
                            labelText="Price"
                            size="sm"
                            value={v.price}
                            onChange={(e) => setEditVariants((prev) => prev.map((x, i) => (i === idx ? { ...x, price: e.target.value } : x)))}
                          />
                          <Button
                            kind="danger--ghost"
                            size="sm"
                            hasIconOnly
                            iconDescription="Remove variant"
                            renderIcon={TrashCan}
                            onClick={() => setEditVariants((prev) => prev.filter((_, i) => i !== idx))}
                          />
                        </div>
                      </Stack>
                    </Tile>
                  ))}
                  <Button
                    size="sm"
                    kind="secondary"
                    renderIcon={Add}
                    onClick={() =>
                      setEditVariants((prev) => [
                        ...prev,
                        { variant_id: `v_${Date.now().toString(36)}`, label: 'New Variant', price: '0', portion_size: '', preparation: '', dietary_type: '' },
                      ])
                    }
                  >
                    Add Variant
                  </Button>
                </Stack>
              </TabPanel>

              <TabPanel>
                <Stack gap={3}>
                  {editAddonGroups.map((g, gIdx) => (
                    <Tile key={g.group_id}>
                      <Stack gap={2}>
                        <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'flex-end' }}>
                          <TextInput
                            id={`ag-name-${gIdx}`}
                            labelText="Add-on Group"
                            size="sm"
                            value={g.name}
                            onChange={(e) => setEditAddonGroups((prev) => prev.map((x, i) => (i === gIdx ? { ...x, name: e.target.value } : x)))}
                          />
                          <Button
                            kind="danger--ghost"
                            size="sm"
                            hasIconOnly
                            iconDescription="Remove group"
                            renderIcon={TrashCan}
                            onClick={() => setEditAddonGroups((prev) => prev.filter((_, i) => i !== gIdx))}
                          />
                        </div>
                        {g.options.map((o, oIdx) => (
                          <div key={o.addon_id} style={{ display: 'flex', gap: '0.5rem' }}>
                            <TextInput
                              id={`ao-name-${gIdx}-${oIdx}`}
                              labelText="Option"
                              size="sm"
                              value={o.original_name}
                              onChange={(e) =>
                                setEditAddonGroups((prev) =>
                                  prev.map((grp, gi) =>
                                    gi === gIdx
                                      ? { ...grp, options: grp.options.map((opt, oi) => (oi === oIdx ? { ...opt, original_name: e.target.value } : opt)) }
                                      : grp
                                  )
                                )
                              }
                            />
                            <TextInput
                              id={`ao-price-${gIdx}-${oIdx}`}
                              labelText="Charge (blank=unknown, 0=free)"
                              size="sm"
                              value={o.price_delta}
                              onChange={(e) =>
                                setEditAddonGroups((prev) =>
                                  prev.map((grp, gi) =>
                                    gi === gIdx
                                      ? { ...grp, options: grp.options.map((opt, oi) => (oi === oIdx ? { ...opt, price_delta: e.target.value } : opt)) }
                                      : grp
                                  )
                                )
                              }
                            />
                          </div>
                        ))}
                        <Button
                          size="sm"
                          kind="ghost"
                          onClick={() =>
                            setEditAddonGroups((prev) =>
                              prev.map((grp, gi) =>
                                gi === gIdx
                                  ? { ...grp, options: [...grp.options, { addon_id: `a_${Date.now().toString(36)}`, original_name: 'New Add-on', price_delta: '' }] }
                                  : grp
                              )
                            )
                          }
                        >
                          + Add Option
                        </Button>
                      </Stack>
                    </Tile>
                  ))}
                  <Button
                    size="sm"
                    kind="secondary"
                    renderIcon={Add}
                    onClick={() =>
                      setEditAddonGroups((prev) => [
                        ...prev,
                        { group_id: `ag_${Date.now().toString(36)}`, name: 'Extras', options: [] },
                      ])
                    }
                  >
                    Add Add-on Group
                  </Button>
                </Stack>
              </TabPanel>

              <TabPanel>
                <Stack gap={3}>
                  <Toggle id="edit-is-combo" labelText="Combo Meal" toggled={editIsCombo} onToggle={(v) => setEditIsCombo(v)} />
                  {editComboGroups.map((g, gIdx) => (
                    <Tile key={g.group_id}>
                      <Stack gap={2}>
                        <TextInput
                          id={`cg-name-${gIdx}`}
                          labelText="Combo Slot"
                          size="sm"
                          value={g.name}
                          onChange={(e) => setEditComboGroups((prev) => prev.map((x, i) => (i === gIdx ? { ...x, name: e.target.value } : x)))}
                        />
                        {g.options.map((o, oIdx) => (
                          <div key={o.option_id} style={{ display: 'flex', gap: '0.5rem' }}>
                            <TextInput
                              id={`co-name-${gIdx}-${oIdx}`}
                              labelText="Choice"
                              size="sm"
                              value={o.original_name}
                              onChange={(e) =>
                                setEditComboGroups((prev) =>
                                  prev.map((grp, gi) =>
                                    gi === gIdx
                                      ? { ...grp, options: grp.options.map((opt, oi) => (oi === oIdx ? { ...opt, original_name: e.target.value } : opt)) }
                                      : grp
                                  )
                                )
                              }
                            />
                            <TextInput
                              id={`co-price-${gIdx}-${oIdx}`}
                              labelText="Extra Charge"
                              size="sm"
                              value={o.price_delta}
                              onChange={(e) =>
                                setEditComboGroups((prev) =>
                                  prev.map((grp, gi) =>
                                    gi === gIdx
                                      ? { ...grp, options: grp.options.map((opt, oi) => (oi === oIdx ? { ...opt, price_delta: e.target.value } : opt)) }
                                      : grp
                                  )
                                )
                              }
                            />
                          </div>
                        ))}
                        <Button
                          size="sm"
                          kind="ghost"
                          onClick={() =>
                            setEditComboGroups((prev) =>
                              prev.map((grp, gi) =>
                                gi === gIdx
                                  ? { ...grp, options: [...grp.options, { option_id: `co_${Date.now().toString(36)}`, original_name: 'Option', price_delta: '0' }] }
                                  : grp
                              )
                            )
                          }
                        >
                          + Add Choice
                        </Button>
                      </Stack>
                    </Tile>
                  ))}
                  <Button
                    size="sm"
                    kind="secondary"
                    renderIcon={Add}
                    onClick={() =>
                      setEditComboGroups((prev) => [
                        ...prev,
                        { group_id: `cg_${Date.now().toString(36)}`, name: 'Choice', min_selections: 1, max_selections: 1, options: [{ option_id: `co_${Date.now().toString(36)}`, original_name: 'Default', price_delta: '0' }] },
                      ])
                    }
                  >
                    Add Combo Component
                  </Button>
                </Stack>
              </TabPanel>
            </TabPanels>
          </Tabs>
        </Stack>
      </Modal>

      <Modal
        open={addModalOpen}
        modalHeading="Add New Menu Item"
        primaryButtonText={isSaving ? 'Adding...' : 'Add Item'}
        primaryButtonDisabled={isSaving}
        secondaryButtonText="Cancel"
        onRequestClose={() => !isSaving && setAddModalOpen(false)}
        onRequestSubmit={handleCreateItem}
      >
        <Stack gap={4}>
          {addError && (
            <InlineNotification kind="error" lowContrast title="Validation Error" subtitle={addError} onClose={() => setAddError(null)} />
          )}
          <TextInput id="new-item-name" labelText="Dish Name" value={newItemName} onChange={(e) => setNewItemName(e.target.value)} />
          <TextInput id="new-item-cat" labelText="Category" value={newItemCategory} onChange={(e) => setNewItemCategory(e.target.value)} />
          <TextInput id="new-item-subcat" labelText="Subcategory (optional)" value={newItemSubcategory} onChange={(e) => setNewItemSubcategory(e.target.value)} />
          <TextInput id="new-item-price" labelText="Base Price" value={newItemPrice} onChange={(e) => setNewItemPrice(e.target.value)} />
          <Select id="new-item-diet" labelText="Dietary Classification" value={newItemDietary} onChange={(e) => setNewItemDietary(e.target.value)}>
            <SelectItem value="unknown" text="Unknown (Default)" />
            <SelectItem value="veg" text="Veg" />
            <SelectItem value="non_veg" text="Non-Veg" />
            <SelectItem value="egg" text="Egg" />
            <SelectItem value="vegan" text="Vegan" />
            <SelectItem value="jain" text="Jain" />
          </Select>
          <TextArea id="new-item-desc" labelText="Description (optional)" value={newItemDesc} onChange={(e) => setNewItemDesc(e.target.value)} />
        </Stack>
      </Modal>
    </div>
  );
}
