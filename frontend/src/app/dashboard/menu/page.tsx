'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Mic,
  Pencil,
  Plus,
  Search,
  Sparkles,
  Upload,
} from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
import { MenuSubNav } from '@/components/menu/MenuSubNav';
import { DishEditorDrawer, type DishDraftValues } from '@/components/menu/DishEditorDrawer';
import { VoiceDictationSheet } from '@/components/menu/VoiceDictationSheet';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type ChangeSetRecordResponse,
  type MenuCategory,
  type MenuItem,
  type RevisionDetailResponse,
} from '@/lib/api-client';

function VegMark({ dietary }: { dietary: string | null | undefined }) {
  const isNonVeg = dietary === 'non_veg';
  const isEgg = dietary === 'egg';
  const isVeg = dietary === 'veg' || dietary === 'vegan';
  if (!isVeg && !isNonVeg && !isEgg) return null;

  const borderColor = isNonVeg
    ? 'border-paprika'
    : isEgg
      ? 'border-marigold'
      : 'border-herb';
  const dotColor = isNonVeg ? 'bg-paprika' : isEgg ? 'bg-marigold' : 'bg-herb';
  const label = isNonVeg ? 'Non-vegetarian' : isEgg ? 'Contains egg' : 'Vegetarian';

  return (
    <span
      title={label}
      aria-label={label}
      className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-[4px] border ${borderColor}`}
    >
      <span className={`h-2 w-2 rounded-full ${dotColor}`} />
    </span>
  );
}

function MenuContent() {
  const queryClient = useQueryClient();
  const { activeRestaurant, activeMenu, canManageMenus, canUpdateAvailability } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;

  const [selectedCategoryId, setSelectedCategoryId] = useState<string>('all');
  const [search, setSearch] = useState('');
  const [dietFilter, setDietFilter] = useState<'all' | 'veg' | 'non_veg'>('all');
  const [availFilter, setAvailFilter] = useState<'all' | 'available' | 'unavailable'>('all');

  const [voiceOpen, setVoiceOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<MenuItem | null>(null);
  const [editingCatId, setEditingCatId] = useState<string | null>(null);
  const [savingDish, setSavingDish] = useState(false);

  const [addingCategory, setAddingCategory] = useState(false);
  const [newCategoryName, setNewCategoryName] = useState('');

  const draftQuery = useQuery({
    queryKey: ['menu-draft', restId, menuId],
    enabled: Boolean(restId && menuId && activeMenu?.current_draft_revision_id),
    queryFn: ({ signal }) =>
      apiFetch<RevisionDetailResponse>(`/api/v1/restaurants/${restId}/menus/${menuId}/draft`, {
        signal,
      }),
  });

  const changeSetsQuery = useQuery({
    queryKey: ['change-sets', restId, menuId],
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<ChangeSetRecordResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets`,
        { signal }
      ),
  });

  const categories = useMemo<MenuCategory[]>(
    () => draftQuery.data?.snapshot?.categories ?? [],
    [draftQuery.data]
  );

  const allItemsWithCategory = useMemo(() => {
    const list: Array<{ item: MenuItem; categoryId: string; categoryName: string }> = [];
    for (const cat of categories) {
      for (const item of cat.items ?? []) {
        if (!item.is_archived) {
          list.push({ item, categoryId: cat.category_id, categoryName: cat.original_name });
        }
      }
      for (const sub of cat.subcategories ?? []) {
        for (const item of sub.items ?? []) {
          if (!item.is_archived) {
            list.push({ item, categoryId: cat.category_id, categoryName: cat.original_name });
          }
        }
      }
    }
    return list;
  }, [categories]);

  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allItemsWithCategory.filter(({ item, categoryId, categoryName }) => {
      if (selectedCategoryId !== 'all' && categoryId !== selectedCategoryId) return false;
      if (dietFilter === 'veg' && item.dietary_type !== 'veg' && item.dietary_type !== 'vegan') {
        return false;
      }
      if (dietFilter === 'non_veg' && item.dietary_type !== 'non_veg') return false;
      if (availFilter === 'available' && item.availability !== 'available') return false;
      if (availFilter === 'unavailable' && item.availability !== 'unavailable') return false;
      if (q) {
        const hay = `${item.original_name} ${item.description ?? ''} ${categoryName}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [allItemsWithCategory, selectedCategoryId, dietFilter, availFilter, search]);

  const pendingChangesCount = useMemo(
    () =>
      (changeSetsQuery.data ?? [])
        .filter((cs) => !cs.applied)
        .reduce(
          (sum, cs) =>
            sum + (cs.change_set.changes ?? []).filter((c) => c.change_type !== 'unchanged_item').length,
          0
        ),
    [changeSetsQuery.data]
  );

  const isPublished = Boolean(activeMenu?.current_published_revision_id);
  const hasUnpublishedDraft =
    Boolean(activeMenu?.current_draft_revision_id) &&
    activeMenu?.current_draft_revision_id !== activeMenu?.current_published_revision_id;
  const unpublishedBadgeCount = pendingChangesCount > 0 ? pendingChangesCount : hasUnpublishedDraft ? 1 : 0;

  const invalidateMenu = () => {
    queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
    queryClient.invalidateQueries({ queryKey: ['menu-revisions', restId, menuId] });
    queryClient.invalidateQueries({ queryKey: ['change-sets', restId, menuId] });
  };

  const handleToggleAvailability = async (item: MenuItem) => {
    if (!restId || !menuId || !canUpdateAvailability) return;
    const next = item.availability === 'unavailable' ? 'available' : 'unavailable';
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/availability/publish`, {
        method: 'POST',
        body: JSON.stringify({
          item_id: item.item_id,
          availability: next,
        }),
      });
      invalidateMenu();
      notify('success', `${item.original_name} marked ${next === 'unavailable' ? 'Sold out' : 'Available'}`);
    } catch {
      try {
        await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/operations`, {
          method: 'POST',
          body: JSON.stringify({
            change_reason: `Mark ${item.original_name} ${next}`,
            operations: [
              {
                op_type: 'change_availability',
                item_id: item.item_id,
                availability: next,
              },
            ],
          }),
        });
        invalidateMenu();
        notify('success', `${item.original_name} updated in draft`);
      } catch (err2) {
        notify('error', 'Could not update availability', err2 instanceof ApiError ? err2.message : undefined);
      }
    }
  };

  const handleSaveDish = async (values: DishDraftValues) => {
    if (!restId || !menuId) return;
    setSavingDish(true);
    try {
      const priceNum = values.price ? Number(values.price) : null;
      const targetCat =
        categories.find((c) => c.category_id === values.categoryId) ?? categories[0];
      const targetCatName = targetCat?.original_name ?? 'General';
      const normalizedVariants = values.variants
        .filter((v) => v.name.trim())
        .map((v, i) => ({
          variant_id: `var_${i + 1}_${v.name.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_')}`,
          label: v.name.trim(),
          price: v.price ? Number(v.price) : 0,
        }));
      const allergenInfo =
        values.allergens.length > 0
          ? { contains: values.allergens.map((a) => a.toLowerCase()), source_explicit: true }
          : undefined;

      const ops: Array<Record<string, unknown>> = [];
      if (editingItem) {
        const itemId = editingItem.item_id;
        if (values.name !== editingItem.original_name) {
          ops.push({ op_type: 'rename_item', item_id: itemId, new_original_name: values.name });
        }
        if (
          priceNum !== null &&
          String(priceNum) !== String(editingItem.base_price ?? '')
        ) {
          ops.push({ op_type: 'update_price', item_id: itemId, new_price: priceNum });
        }
        if (editingCatId && values.categoryId && values.categoryId !== editingCatId) {
          ops.push({
            op_type: 'move_category',
            item_id: itemId,
            target_category_name: targetCatName,
          });
        }
        if (values.availability !== editingItem.availability) {
          ops.push({
            op_type: 'change_availability',
            item_id: itemId,
            availability: values.availability,
          });
        }
        ops.push({
          op_type: 'update_item_details',
          item_id: itemId,
          description: values.description || null,
          dietary_type: values.dietary,
          ...(allergenInfo ? { allergen_info: allergenInfo } : {}),
        });
        ops.push({
          op_type: 'edit_variants',
          item_id: itemId,
          price_variants: normalizedVariants,
        });
      } else {
        const slug =
          values.name
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, '_')
            .replace(/^_+|_+$/g, '') || `item_${Date.now()}`;
        ops.push({
          op_type: 'create_item',
          category_name: targetCatName,
          item: {
            item_id: `${slug}_${Date.now().toString(36)}`,
            id_origin: 'persistent',
            original_name: values.name,
            normalised_name: values.name.toLowerCase(),
            description: values.description || null,
            base_price: priceNum,
            price_variants: normalizedVariants,
            dietary_type: values.dietary,
            availability: values.availability,
            ...(allergenInfo ? { allergen_info: allergenInfo } : {}),
          },
        });
      }

      await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/operations`, {
        method: 'POST',
        body: JSON.stringify({
          change_reason: editingItem ? `Update ${values.name}` : `Add ${values.name}`,
          operations: ops,
        }),
      });
      setDrawerOpen(false);
      invalidateMenu();
      notify('success', editingItem ? 'Saved dish changes to draft' : 'Added dish to draft');
    } catch (err) {
      notify('error', 'Failed to save dish', err instanceof ApiError ? err.message : undefined);
    } finally {
      setSavingDish(false);
    }
  };

  const handleCreateCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!restId || !menuId || !newCategoryName.trim()) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/menus/${menuId}/operations`, {
        method: 'POST',
        body: JSON.stringify({
          change_reason: `Add category ${newCategoryName.trim()}`,
          operations: [{ op_type: 'create_category', name: newCategoryName.trim() }],
        }),
      });
      setNewCategoryName('');
      setAddingCategory(false);
      invalidateMenu();
      notify('success', 'Category added to draft');
    } catch (err) {
      notify('error', 'Could not add category', err instanceof ApiError ? err.message : undefined);
    }
  };

  if (!activeRestaurant) return null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="space-y-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
                {activeMenu ? activeMenu.name : 'Menu management'}
              </h1>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
                  isPublished ? 'bg-herb/15 text-herb' : 'bg-oat text-espresso'
                }`}
              >
                <span
                  aria-hidden
                  className={`h-1.5 w-1.5 rounded-full ${isPublished ? 'bg-herb' : 'bg-text-muted'}`}
                />
                {isPublished ? 'Published' : 'Draft'}
              </span>
              {hasUnpublishedDraft && isPublished && (
                <span className="inline-flex rounded-full bg-oat px-2.5 py-0.5 text-[11px] font-semibold text-espresso">
                  Draft changes pending
                </span>
              )}
            </div>
            <p className="mt-1.5 text-sm text-text-muted">
              Just say it — Palate writes the menu. All edits stay in draft until you publish.
            </p>
          </div>

          {canManageMenus && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setVoiceOpen(true)}
                className="inline-flex min-h-11 shrink-0 whitespace-nowrap items-center gap-2 rounded-full bg-marigold px-5 text-sm font-semibold text-espresso shadow-xs transition hover:brightness-95"
              >
                <Mic className="h-4 w-4" aria-hidden />
                Add by voice
              </button>
              <Link
                href="/dashboard/import"
                className="inline-flex min-h-11 shrink-0 whitespace-nowrap items-center gap-2 rounded-full border border-espresso/25 bg-surface px-4 text-sm font-semibold text-espresso transition hover:bg-oat"
              >
                <Upload className="h-4 w-4 text-text-muted" aria-hidden />
                Import with AI
              </Link>
              <button
                type="button"
                onClick={() => {
                  setEditingItem(null);
                  setEditingCatId(
                    selectedCategoryId !== 'all' ? selectedCategoryId : (categories[0]?.category_id ?? null)
                  );
                  setDrawerOpen(true);
                }}
                className="inline-flex min-h-11 shrink-0 whitespace-nowrap items-center gap-2 rounded-full bg-paprika px-4 text-sm font-semibold text-white transition hover:bg-paprika-dark"
              >
                <Plus className="h-4 w-4" aria-hidden />
                Add dish
              </button>
            </div>
          )}
        </div>

        <MenuSubNav active="menu" pendingCount={pendingChangesCount} />
      </header>

      {/* Espresso Publish Bar (when unpublished changes exist) */}
      {unpublishedBadgeCount > 0 && canManageMenus && (
        <div className="flex flex-col gap-3 rounded-2xl bg-espresso px-5 py-4 text-porcelain sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-sm font-semibold">
              {pendingChangesCount > 0
                ? `${pendingChangesCount} unpublished ${pendingChangesCount === 1 ? 'change' : 'changes'}`
                : 'Unpublished draft ready'}
            </p>
            <p className="text-xs text-porcelain/75">
              Guests still see your last published menu until you publish.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {pendingChangesCount > 0 && (
              <Link
                href="/dashboard/review"
                className="inline-flex min-h-9 items-center rounded-full border border-porcelain/25 px-4 text-xs font-semibold text-porcelain transition hover:bg-porcelain/10"
              >
                Review changes
              </Link>
            )}
            <Link
              href="/dashboard/revisions"
              className="inline-flex min-h-9 items-center rounded-full bg-herb px-4 text-xs font-semibold text-white transition hover:brightness-110"
            >
              Publish
            </Link>
          </div>
        </div>
      )}

      {/* Voice banner */}
      {canManageMenus && (
        <button
          type="button"
          onClick={() => setVoiceOpen(true)}
          className="flex w-full items-center justify-between gap-4 rounded-2xl border border-marigold/50 bg-marigold/15 px-5 py-3.5 text-left transition hover:bg-marigold/20"
        >
          <div className="flex items-center gap-3">
            <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-marigold text-espresso">
              <Sparkles className="h-4 w-4" aria-hidden />
            </span>
            <div>
              <p className="text-sm font-semibold text-espresso">
                Just say it — Palate writes the menu
              </p>
              <p className="text-xs text-text-muted">
                Dictate dishes, prices, or sold-out updates in English, हिन्दी, or Hinglish.
              </p>
            </div>
          </div>
          <span className="hidden shrink-0 rounded-full bg-espresso px-3.5 py-1.5 text-xs font-semibold text-porcelain sm:inline-flex">
            Open mic
          </span>
        </button>
      )}

      {/* Search & filters */}
      <section
        aria-label="Filter menu dishes"
        className="flex flex-col gap-3 rounded-2xl border border-border bg-surface p-4 sm:flex-row sm:items-center"
      >
        <div className="relative flex-1">
          <Search
            className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-text-muted"
            aria-hidden
          />
          <input
            id="menu-search"
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search dishes or categories…"
            className="min-h-10 w-full rounded-xl border border-border bg-porcelain py-2 pr-3 pl-10 text-sm text-espresso placeholder:text-text-muted/70 focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {(['all', 'veg', 'non_veg'] as const).map((opt) => (
            <button
              key={opt}
              type="button"
              onClick={() => setDietFilter(opt)}
              className={`min-h-9 rounded-full px-3.5 text-xs font-semibold transition ${
                dietFilter === opt
                  ? 'bg-espresso text-porcelain'
                  : 'border border-border bg-porcelain text-text-muted hover:text-espresso'
              }`}
            >
              {opt === 'all' ? 'All diets' : opt === 'veg' ? 'Veg' : 'Non-veg'}
            </button>
          ))}
          <select
            aria-label="Filter by availability"
            value={availFilter}
            onChange={(e) => setAvailFilter(e.target.value as 'all' | 'available' | 'unavailable')}
            className="min-h-9 rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-espresso"
          >
            <option value="all">All availability</option>
            <option value="available">Available</option>
            <option value="unavailable">Sold out</option>
          </select>
        </div>
      </section>

      {/* Main layout: category rail (desktop) / chips (mobile) + dish rows */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[210px_1fr]">
        {/* Mobile category chips */}
        <div className="flex gap-2 overflow-x-auto pb-1 lg:hidden">
          <button
            type="button"
            onClick={() => setSelectedCategoryId('all')}
            className={`min-h-9 shrink-0 rounded-full px-4 text-xs font-semibold transition ${
              selectedCategoryId === 'all'
                ? 'bg-paprika text-white'
                : 'border border-border bg-surface text-text-muted'
            }`}
          >
            All ({allItemsWithCategory.length})
          </button>
          {categories.map((cat) => {
            const count = allItemsWithCategory.filter((x) => x.categoryId === cat.category_id).length;
            return (
              <button
                key={cat.category_id}
                type="button"
                onClick={() => setSelectedCategoryId(cat.category_id)}
                className={`min-h-9 shrink-0 rounded-full px-4 text-xs font-semibold transition ${
                  selectedCategoryId === cat.category_id
                    ? 'bg-paprika text-white'
                    : 'border border-border bg-surface text-text-muted'
                }`}
              >
                {cat.original_name} ({count})
              </button>
            );
          })}
        </div>

        {/* Desktop category rail */}
        <aside className="hidden lg:block">
          <div className="rounded-2xl border border-border bg-surface p-3">
            <div className="mb-2 flex items-center justify-between px-2">
              <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-text-muted">
                Categories
              </p>
              {canManageMenus && (
                <button
                  type="button"
                  aria-label="Add category"
                  onClick={() => setAddingCategory((p) => !p)}
                  className="text-paprika hover:text-paprika-dark"
                >
                  <Plus className="h-4 w-4" aria-hidden />
                </button>
              )}
            </div>

            {addingCategory && (
              <form onSubmit={handleCreateCategory} className="mb-2 space-y-1.5 px-1">
                <input
                  type="text"
                  autoFocus
                  value={newCategoryName}
                  onChange={(e) => setNewCategoryName(e.target.value)}
                  placeholder="New category…"
                  className="min-h-9 w-full rounded-lg border border-border bg-porcelain px-2.5 text-xs text-espresso"
                />
                <div className="flex justify-end gap-1">
                  <button
                    type="button"
                    onClick={() => setAddingCategory(false)}
                    className="px-2 py-1 text-[11px] font-semibold text-text-muted"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="rounded-full bg-paprika px-3 py-1 text-[11px] font-semibold text-white"
                  >
                    Add
                  </button>
                </div>
              </form>
            )}

            <ul className="space-y-0.5">
              <li>
                <button
                  type="button"
                  onClick={() => setSelectedCategoryId('all')}
                  className={`flex w-full items-center justify-between rounded-xl px-3 py-2 text-xs font-semibold transition ${
                    selectedCategoryId === 'all'
                      ? 'bg-oat text-paprika'
                      : 'text-espresso/85 hover:bg-oat/50'
                  }`}
                >
                  <span>All dishes</span>
                  <span className="text-text-muted">{allItemsWithCategory.length}</span>
                </button>
              </li>
              {categories.map((cat) => {
                const count = allItemsWithCategory.filter((x) => x.categoryId === cat.category_id).length;
                return (
                  <li key={cat.category_id}>
                    <button
                      type="button"
                      onClick={() => setSelectedCategoryId(cat.category_id)}
                      className={`flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-xs font-semibold transition ${
                        selectedCategoryId === cat.category_id
                          ? 'bg-oat text-paprika'
                          : 'text-espresso/85 hover:bg-oat/50'
                      }`}
                    >
                      <span className="truncate">{cat.original_name}</span>
                      <span className="shrink-0 text-text-muted">{count}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        </aside>

        {/* Dish rows */}
        <section className="space-y-3">
          {!activeMenu ? (
            <div className="rounded-3xl border border-dashed border-border bg-surface px-6 py-14 text-center">
              <p className="font-display text-2xl text-espresso">No menu yet</p>
              <p className="mt-1.5 text-sm text-text-muted">
                Create a menu on the Overview page, or import one with AI.
              </p>
              <Link
                href="/dashboard"
                className="mt-5 inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-xs font-semibold text-white"
              >
                Go to overview
              </Link>
            </div>
          ) : filteredItems.length === 0 ? (
            <div className="rounded-3xl border border-dashed border-border bg-surface px-6 py-14 text-center">
              <p className="font-display text-2xl text-espresso">
                {allItemsWithCategory.length === 0 ? 'Your menu is empty' : 'No matching dishes'}
              </p>
              <p className="mt-1.5 text-sm text-text-muted">
                {allItemsWithCategory.length === 0
                  ? 'Use Add by voice, Import with AI, or add your first dish manually.'
                  : 'Try clearing search or changing the diet/availability filter.'}
              </p>
            </div>
          ) : (
            filteredItems.map(({ item, categoryId, categoryName }) => {
              const isSoldOut = item.availability === 'unavailable';
              const rawItem = item as Record<string, unknown>;
              const isBestseller = Boolean(rawItem.is_bestseller);
              const spice = rawItem.spice_level ? String(rawItem.spice_level) : null;

              return (
                <article
                  key={item.item_id}
                  className={`flex flex-col gap-3 rounded-2xl border p-4 transition sm:flex-row sm:items-center sm:justify-between ${
                    isSoldOut
                      ? 'border-border/80 bg-oat/25'
                      : 'border-border bg-surface'
                  }`}
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <VegMark dietary={item.dietary_type} />
                      <h2 className={`text-sm font-semibold ${isSoldOut ? 'text-text-muted line-through' : 'text-espresso'}`}>
                        {item.original_name}
                      </h2>
                      {isBestseller && (
                        <span className="rounded-full bg-oat px-2 py-0.5 text-[10px] font-bold text-espresso">
                          Bestseller
                        </span>
                      )}
                      {spice && spice !== 'none' && (
                        <span className="rounded-full bg-paprika/10 px-2 py-0.5 text-[10px] font-bold capitalize text-paprika">
                          {spice}
                        </span>
                      )}
                      {isSoldOut && (
                        <span className="rounded-full bg-paprika/15 px-2 py-0.5 text-[10px] font-bold text-paprika">
                          Sold out
                        </span>
                      )}
                    </div>
                    {item.description && (
                      <p className="line-clamp-1 text-xs text-text-muted">{item.description}</p>
                    )}
                    <p className="text-[11px] font-medium text-text-muted">{categoryName}</p>
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-2.5 sm:justify-end">
                    <span className="font-display text-lg font-medium text-espresso">
                      {item.base_price != null ? `₹${item.base_price}` : '—'}
                    </span>

                    <button
                      type="button"
                      onClick={() => handleToggleAvailability(item)}
                      disabled={!canUpdateAvailability}
                      className={`inline-flex min-h-8 items-center rounded-full px-3 text-[11px] font-semibold transition ${
                        isSoldOut
                          ? 'bg-herb/15 text-herb hover:bg-herb/25'
                          : 'border border-border bg-porcelain text-text-muted hover:border-paprika/40 hover:text-paprika'
                      }`}
                    >
                      {isSoldOut ? 'Mark Available' : 'Mark Unavailable'}
                    </button>

                    {canManageMenus && (
                      <button
                        type="button"
                        aria-label={`Edit ${item.original_name}`}
                        onClick={() => {
                          setEditingItem(item);
                          setEditingCatId(categoryId);
                          setDrawerOpen(true);
                        }}
                        className="inline-flex min-h-8 items-center gap-1 rounded-full border border-border bg-porcelain px-3 text-xs font-semibold text-espresso hover:bg-oat"
                      >
                        <Pencil className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                        Edit
                      </button>
                    )}
                  </div>
                </article>
              );
            })
          )}
        </section>
      </div>

      {/* Voice Mode Sheet */}
      {voiceOpen && restId && (
        <VoiceDictationSheet
          open={voiceOpen}
          restaurantId={restId}
          menuId={menuId}
          onClose={() => setVoiceOpen(false)}
          onApplied={invalidateMenu}
        />
      )}

      {/* Dish Editor Drawer */}
      {drawerOpen && (
        <DishEditorDrawer
          key={editingItem?.item_id ?? `new-${editingCatId ?? 'default'}`}
          open={drawerOpen}
          categories={categories}
          initialCategoryId={editingCatId}
          editingItem={editingItem}
          saving={savingDish}
          onClose={() => setDrawerOpen(false)}
          onSave={handleSaveDish}
        />
      )}
    </div>
  );
}

export default function MenuPage() {
  return (
    <ManagerShell>
      <MenuContent />
    </ManagerShell>
  );
}
