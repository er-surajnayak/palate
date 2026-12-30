'use client';

import React, { useState } from 'react';
import { ImagePlus, Plus, Trash2, X } from 'lucide-react';
import type { MenuCategory, MenuItem } from '@/lib/api-client';

const DIETARY_OPTIONS = [
  { value: 'veg', label: 'Veg' },
  { value: 'non_veg', label: 'Non-veg' },
  { value: 'egg', label: 'Egg' },
  { value: 'vegan', label: 'Vegan' },
  { value: 'unknown', label: 'Unknown' },
];

const SPICE_OPTIONS = [
  { value: 'none', label: 'None' },
  { value: 'mild', label: 'Mild' },
  { value: 'medium', label: 'Medium' },
  { value: 'hot', label: 'Hot' },
];

const ALLERGEN_OPTIONS = ['Dairy', 'Nuts', 'Gluten', 'Soy', 'Egg', 'Shellfish'];

export interface DishDraftValues {
  name: string;
  description: string;
  price: string;
  categoryId: string;
  dietary: string;
  spice: string;
  allergens: string[];
  availability: 'available' | 'unavailable' | 'unknown';
  variants: Array<{ name: string; price: string }>;
}

export function DishEditorDrawer({
  open,
  categories,
  initialCategoryId,
  editingItem,
  saving,
  onClose,
  onSave,
}: {
  open: boolean;
  categories: MenuCategory[];
  initialCategoryId?: string | null;
  editingItem?: MenuItem | null;
  saving?: boolean;
  onClose: () => void;
  onSave: (values: DishDraftValues) => void;
}) {
  const [name, setName] = useState(editingItem?.original_name ?? '');
  const [description, setDescription] = useState(editingItem?.description ?? '');
  const [price, setPrice] = useState(
    editingItem?.base_price != null ? String(editingItem.base_price) : ''
  );
  const [categoryId, setCategoryId] = useState(
    initialCategoryId ?? categories[0]?.category_id ?? ''
  );
  const [dietary, setDietary] = useState<string>(editingItem?.dietary_type ?? (editingItem ? 'unknown' : 'veg'));
  const [spice] = useState(
    editingItem ? String((editingItem as Record<string, unknown>).spice_level ?? 'none') : 'none'
  );
  const [allergens, setAllergens] = useState<string[]>(() => {
    const declared = editingItem?.allergen_info?.declared_allergens ?? [];
    return declared.map((a) => {
      const match = ALLERGEN_OPTIONS.find((o) => o.toLowerCase() === a.toLowerCase());
      return match ?? a;
    });
  });
  const [availability, setAvailability] = useState<'available' | 'unavailable' | 'unknown'>(
    editingItem?.availability === 'unavailable'
      ? 'unavailable'
      : editingItem?.availability === 'available'
        ? 'available'
        : editingItem
          ? 'unknown'
          : 'available'
  );
  const [variants, setVariants] = useState<Array<{ name: string; price: string }>>(
    (editingItem?.price_variants ?? []).map((v) => ({
      name: v.label ?? '',
      price: v.price != null ? String(v.price) : '',
    }))
  );
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const toggleAllergen = (a: string) => {
    setAllergens((prev) =>
      prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]
    );
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Enter a dish name.');
      return;
    }
    setError(null);
    onSave({
      name: name.trim(),
      description: description.trim(),
      price: price.trim(),
      categoryId,
      dietary,
      spice,
      allergens,
      availability,
      variants: variants.filter((v) => v.name.trim()),
    });
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={editingItem ? `Edit ${editingItem.original_name}` : 'Add dish'}
      className="fixed inset-0 z-50 flex justify-end bg-espresso/45 backdrop-blur-xs"
    >
      <div className="flex h-full w-full max-w-lg flex-col bg-porcelain shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-border bg-surface px-6 py-4">
          <div>
            <h2 className="font-display text-2xl font-medium text-espresso">
              {editingItem ? 'Edit dish' : 'Add dish'}
            </h2>
            <p className="text-xs text-text-muted">Saves to draft — never publishes directly.</p>
          </div>
          <button
            type="button"
            aria-label="Close dish editor"
            onClick={onClose}
            className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted hover:bg-oat hover:text-espresso"
          >
            <X className="h-5 w-5" aria-hidden />
          </button>
        </div>

        {/* Form body */}
        <form onSubmit={handleSubmit} className="flex flex-1 flex-col overflow-hidden">
          <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
            {error && (
              <p role="alert" className="rounded-xl bg-paprika/10 px-3.5 py-2.5 text-xs font-medium text-paprika">
                {error}
              </p>
            )}

            {/* Photo slot */}
            <div className="flex items-center gap-4 rounded-2xl border border-dashed border-border bg-surface p-4">
              <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-xl bg-oat/70 text-text-muted">
                <ImagePlus className="h-6 w-6" aria-hidden />
              </div>
              <div>
                <p className="text-sm font-semibold text-espresso">Dish photo</p>
                <p className="text-xs text-text-muted">Optional — guests see photos on your live QR menu.</p>
              </div>
            </div>

            <div>
              <label htmlFor="dish-name" className="mb-1.5 block text-xs font-semibold text-espresso">
                Dish name
              </label>
              <input
                id="dish-name"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Paneer Tikka"
                className="min-h-11 w-full rounded-xl border border-border bg-surface px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
              />
            </div>

            <div>
              <label htmlFor="dish-desc" className="mb-1.5 block text-xs font-semibold text-espresso">
                Description
              </label>
              <textarea
                id="dish-desc"
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Char-grilled cottage cheese with mint chutney…"
                className="w-full resize-none rounded-xl border border-border bg-surface p-3 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="dish-price" className="mb-1.5 block text-xs font-semibold text-espresso">
                  Price (₹)
                </label>
                <input
                  id="dish-price"
                  type="number"
                  step="0.01"
                  min="0"
                  value={price}
                  onChange={(e) => setPrice(e.target.value)}
                  placeholder="280"
                  className="min-h-11 w-full rounded-xl border border-border bg-surface px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                />
              </div>
              <div>
                <label htmlFor="dish-category" className="mb-1.5 block text-xs font-semibold text-espresso">
                  Category
                </label>
                <select
                  id="dish-category"
                  value={categoryId}
                  onChange={(e) => setCategoryId(e.target.value)}
                  className="min-h-11 w-full rounded-xl border border-border bg-surface px-3 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
                >
                  {categories.map((cat) => (
                    <option key={cat.category_id} value={cat.category_id}>
                      {cat.original_name}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {/* Dietary chips */}
            <div>
              <p className="mb-2 text-xs font-semibold text-espresso">Dietary</p>
              <div className="flex flex-wrap gap-2">
                {DIETARY_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setDietary(opt.value)}
                    className={`min-h-9 rounded-full px-3.5 text-xs font-semibold transition ${
                      dietary === opt.value
                        ? opt.value === 'veg' || opt.value === 'vegan'
                          ? 'bg-herb text-white'
                          : 'bg-espresso text-porcelain'
                        : 'border border-border bg-surface text-text-muted hover:bg-oat hover:text-espresso'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Spice chips (hidden until backend menu schema supports spice level) */}
            <div className="hidden" aria-hidden="true">
              <div className="mb-2 flex items-center justify-between gap-2">
                <p className="text-xs font-semibold text-espresso">Spice level</p>
                <span className="rounded-full bg-oat px-2 py-0.5 text-[10px] font-semibold text-text-muted">
                  Coming soon in schema
                </span>
              </div>
              <div className="flex flex-wrap gap-2 opacity-65">
                {SPICE_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    disabled
                    className="min-h-9 cursor-not-allowed rounded-full border border-border bg-surface px-3.5 text-xs font-semibold text-text-muted"
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              <p className="mt-1.5 text-[11px] text-text-muted">
                Spice level is not stored on the backend menu schema yet (flagged for backend follow-up).
              </p>
            </div>

            {/* Allergens */}
            <div>
              <p className="mb-2 text-xs font-semibold text-espresso">Allergens</p>
              <div className="flex flex-wrap gap-2">
                {ALLERGEN_OPTIONS.map((a) => {
                  const active = allergens.includes(a);
                  return (
                    <button
                      key={a}
                      type="button"
                      onClick={() => toggleAllergen(a)}
                      className={`min-h-9 rounded-full px-3.5 text-xs font-semibold transition ${
                        active
                          ? 'bg-oat text-espresso ring-1 ring-espresso/30'
                          : 'border border-border bg-surface text-text-muted hover:text-espresso'
                      }`}
                    >
                      {a}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Variants */}
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold text-espresso">Variants (optional)</p>
                <button
                  type="button"
                  onClick={() => setVariants((prev) => [...prev, { name: '', price: '' }])}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-paprika hover:text-paprika-dark"
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden />
                  Add variant
                </button>
              </div>
              {variants.map((v, idx) => (
                <div key={idx} className="flex items-center gap-2">
                  <input
                    type="text"
                    placeholder="e.g. Half / Full"
                    value={v.name}
                    onChange={(e) =>
                      setVariants((prev) =>
                        prev.map((row, i) => (i === idx ? { ...row, name: e.target.value } : row))
                      )
                    }
                    className="min-h-10 flex-1 rounded-xl border border-border bg-surface px-3 text-sm text-espresso"
                  />
                  <input
                    type="number"
                    placeholder="₹"
                    value={v.price}
                    onChange={(e) =>
                      setVariants((prev) =>
                        prev.map((row, i) => (i === idx ? { ...row, price: e.target.value } : row))
                      )
                    }
                    className="min-h-10 w-24 rounded-xl border border-border bg-surface px-3 text-sm text-espresso"
                  />
                  <button
                    type="button"
                    aria-label="Remove variant"
                    onClick={() => setVariants((prev) => prev.filter((_, i) => i !== idx))}
                    className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-text-muted hover:bg-paprika/10 hover:text-paprika"
                  >
                    <Trash2 className="h-4 w-4" aria-hidden />
                  </button>
                </div>
              ))}
            </div>

            {/* Availability card */}
            <div className="rounded-2xl border border-border bg-surface p-4">
              <p className="text-xs font-semibold text-espresso">Availability</p>
              <div className="mt-2.5 grid grid-cols-3 gap-2">
                {(
                  [
                    { value: 'available', label: 'Available' },
                    { value: 'unavailable', label: 'Sold out' },
                    { value: 'unknown', label: 'Unset' },
                  ] as const
                ).map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setAvailability(opt.value)}
                    className={`min-h-9 rounded-xl text-xs font-semibold transition ${
                      availability === opt.value
                        ? opt.value === 'available'
                          ? 'bg-herb text-white'
                          : opt.value === 'unavailable'
                            ? 'bg-paprika text-white'
                            : 'bg-espresso text-porcelain'
                        : 'border border-border bg-porcelain text-text-muted hover:text-espresso'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Footer */}
          <div className="flex items-center justify-end gap-2.5 border-t border-border bg-surface px-6 py-4">
            <button
              type="button"
              onClick={onClose}
              className="inline-flex min-h-11 items-center rounded-full px-5 text-sm font-semibold text-text-muted hover:bg-oat hover:text-espresso"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex min-h-11 items-center rounded-full bg-paprika px-6 text-sm font-semibold text-white transition hover:bg-paprika-dark disabled:opacity-50"
            >
              {saving ? 'Saving…' : 'Save to draft'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
