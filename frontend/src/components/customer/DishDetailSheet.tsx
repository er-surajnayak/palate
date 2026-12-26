'use client';

import React, { useMemo, useState } from 'react';
import { AlertTriangle, Check, Minus, Plus, Sparkles, Utensils } from 'lucide-react';
import {
  buildShortlistKey,
  calculateUnitPriceMinor,
  formatMinorUnits,
  toMinorUnits,
  type PublicMenuItem,
  type ShortlistEntry,
} from '@/lib/customer/pricing';
import { Badge, BottomSheet, Button } from './ui';

export function DietaryPill({ dietaryType }: { dietaryType: string }) {
  const map: Record<string, { label: string; cls: string }> = {
    veg: { label: 'Veg', cls: 'bg-emerald-500/10 text-[var(--palate-veg)] border border-emerald-500/30' },
    vegan: { label: 'Vegan', cls: 'bg-emerald-500/15 text-[var(--palate-veg)] border border-emerald-500/30' },
    jain: { label: 'Jain', cls: 'bg-emerald-500/10 text-[var(--palate-veg)] border border-emerald-500/30' },
    non_veg: { label: 'Non-Veg', cls: 'bg-red-500/10 text-[var(--palate-nonveg)] border border-red-500/30' },
    egg: { label: 'Egg', cls: 'bg-amber-500/10 text-[var(--palate-egg)] border border-amber-500/30' },
    unknown: { label: 'Dietary Unspecified', cls: 'bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)] border border-[var(--palate-border)]' },
  };
  const cfg = map[dietaryType] ?? map.unknown;
  return <Badge className={cfg.cls}>{cfg.label}</Badge>;
}

export function DishDetailSheet({
  item,
  currency,
  onClose,
  onAddToShortlist,
}: {
  item: PublicMenuItem | null;
  currency: string;
  onClose: () => void;
  onAddToShortlist: (entry: ShortlistEntry) => void;
}) {
  const [selectedVariantId, setSelectedVariantId] = useState<string | undefined>(undefined);
  const [selectedAddonIds, setSelectedAddonIds] = useState<string[]>([]);
  const [comboSelections, setComboSelections] = useState<Record<string, string[]>>({});
  const [quantity, setQuantity] = useState(1);

  const effectiveVariantId = useMemo(() => {
    if (!item?.price_variants?.length) return undefined;
    if (selectedVariantId && item.price_variants.some((v) => v.variant_id === selectedVariantId)) {
      return selectedVariantId;
    }
    return item.price_variants[0].variant_id;
  }, [item, selectedVariantId]);

  const effectiveComboSelections = useMemo(() => {
    if (!item?.combo_components?.length) return {};
    const next: Record<string, string[]> = {};
    for (const grp of item.combo_components) {
      const current = comboSelections[grp.group_id];
      const isFixed =
        grp.options?.length > 0 &&
        grp.min_selections === grp.options.length &&
        (grp.max_selections === null || grp.max_selections === grp.options.length);
      if (current && current.length > 0) {
        next[grp.group_id] = current;
      } else if (isFixed) {
        next[grp.group_id] = grp.options.map((o) => o.option_id);
      } else if (grp.min_selections > 0 && grp.options?.length) {
        next[grp.group_id] = grp.options.slice(0, grp.min_selections).map((o) => o.option_id);
      } else {
        next[grp.group_id] = [];
      }
    }
    return next;
  }, [item, comboSelections]);

  if (!item) return null;

  const { unitMinor, hasUnknownAddonPrice } = calculateUnitPriceMinor(
    item,
    effectiveVariantId,
    selectedAddonIds,
    effectiveComboSelections,
    currency,
  );
  const totalMinor = unitMinor * quantity;

  const toggleAddon = (addonId: string, maxSelect: number | null | undefined, groupOptionIds: string[]) => {
    setSelectedAddonIds((prev) => {
      if (prev.includes(addonId)) {
        return prev.filter((id) => id !== addonId);
      }
      if (maxSelect === 1) {
        return [...prev.filter((id) => !groupOptionIds.includes(id)), addonId];
      }
      const inGroupCount = prev.filter((id) => groupOptionIds.includes(id)).length;
      if (maxSelect && inGroupCount >= maxSelect) {
        return prev;
      }
      return [...prev, addonId];
    });
  };

  const toggleComboOption = (groupId: string, optionId: string, maxSelect: number) => {
    setComboSelections((prev) => {
      const curr = prev[groupId] ?? effectiveComboSelections[groupId] ?? [];
      if (curr.includes(optionId)) {
        return { ...prev, [groupId]: curr.filter((id) => id !== optionId) };
      }
      if (maxSelect <= 1) {
        return { ...prev, [groupId]: [optionId] };
      }
      if (curr.length >= maxSelect) return prev;
      return { ...prev, [groupId]: [...curr, optionId] };
    });
  };

  const handleAdd = () => {
    const variant = item.price_variants?.find((v) => v.variant_id === effectiveVariantId);
    const addonLabels: string[] = [];
    for (const grp of item.addon_groups ?? []) {
      for (const opt of grp.options ?? []) {
        if (selectedAddonIds.includes(opt.addon_id)) addonLabels.push(opt.original_name);
      }
    }
    const comboLabels: string[] = [];
    for (const grp of item.combo_components ?? []) {
      const chosen = effectiveComboSelections[grp.group_id] ?? [];
      for (const opt of grp.options ?? []) {
        if (chosen.includes(opt.option_id)) comboLabels.push(opt.original_name);
      }
    }

    onAddToShortlist({
      key: buildShortlistKey(item.item_id, effectiveVariantId, selectedAddonIds, effectiveComboSelections),
      itemId: item.item_id,
      itemName: item.name,
      variantId: effectiveVariantId,
      variantLabel: variant?.label,
      addonIds: [...selectedAddonIds],
      addonLabels,
      comboSelections: effectiveComboSelections,
      comboLabels,
      quantity,
      unitMinor,
      hasUnknownAddonPrice,
      availability: item.availability,
    });
    setQuantity(1);
    setSelectedAddonIds([]);
    setComboSelections({});
    onClose();
  };

  const isUnavailable = item.availability === 'unavailable';

  return (
    <BottomSheet open={Boolean(item)} onClose={onClose} title={item.name}>
      <div className="space-y-5">
        <div aria-hidden="true" className="flex h-40 items-center justify-center rounded-2xl bg-[var(--palate-surface-muted)] text-[var(--palate-veg)]"><Utensils className="h-12 w-12 opacity-60" /></div>
        <div className="flex flex-wrap items-center gap-2">
          <DietaryPill dietaryType={item.dietary_type} />
          {item.is_combo && (
            <Badge className="bg-[var(--palate-accent)]/10 text-[var(--palate-accent)]">
              <Sparkles className="h-3 w-3" /> Combo Meal
            </Badge>
          )}
          {isUnavailable && (
            <Badge className="bg-red-500/15 text-[var(--palate-nonveg)]">Currently Unavailable</Badge>
          )}
          {item.availability === 'unknown' && (
            <Badge className="bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)] border border-[var(--palate-border)]">
              Availability Unknown · Ask staff
            </Badge>
          )}
          {item.availability === 'seasonal' && (
            <Badge className="bg-amber-500/10 text-[var(--palate-egg)]">Seasonal · Ask staff</Badge>
          )}
          {item.portion_size && (
            <Badge className="bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)]">
              {item.portion_size}
            </Badge>
          )}
        </div>

        {item.description && (
          <p className="text-sm leading-relaxed text-[var(--palate-ink-muted)]">{item.description}</p>
        )}

        {/* Allergen & Ingredient disclosure */}
        <div className="rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/60 p-3.5 text-xs space-y-1.5">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--palate-egg)]" />
            <div>
              <span className="font-semibold text-[var(--palate-ink)]">Allergens: </span>
              {item.allergen_info.status === 'stated' ? (
                <span className="text-[var(--palate-ink)]">
                  Contains {(item.allergen_info.declared_allergens ?? []).join(', ')}
                </span>
              ) : item.allergen_info.status === 'none_declared' ? (
                <span className="text-[var(--palate-veg)]">No allergens declared by restaurant</span>
              ) : (
                <span className="text-[var(--palate-ink-muted)]">
                  Unknown — please check with restaurant staff before ordering
                </span>
              )}
            </div>
          </div>
          {item.ingredients && item.ingredients.length > 0 && (
            <p className="pl-6 text-[var(--palate-ink-muted)]">
              <span className="font-medium text-[var(--palate-ink)]">Ingredients:</span>{' '}
              {item.ingredients.join(', ')}
            </p>
          )}
        </div>

        {/* Variants */}
        {item.price_variants && item.price_variants.length > 0 && (
          <div className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--palate-ink-muted)]">
              Select Option
            </h3>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {item.price_variants.map((v) => {
                const active = effectiveVariantId === v.variant_id;
                return (
                  <button
                    key={v.variant_id}
                    type="button"
                    onClick={() => setSelectedVariantId(v.variant_id)}
                    className={`flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-left text-sm transition ${
                      active
                        ? 'border-[var(--palate-accent)] bg-[var(--palate-accent)]/10 font-medium'
                        : 'border-[var(--palate-border)] bg-[var(--palate-surface)] hover:bg-[var(--palate-surface-muted)]'
                    }`}
                  >
                    <span>{v.label}</span>
                    <span className="font-semibold">
                      {formatMinorUnits(toMinorUnits(v.price, currency), currency)}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Combo Components */}
        {item.combo_components && item.combo_components.length > 0 && (
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--palate-ink-muted)]">
              Combo Components
            </h3>
            {item.combo_components.map((grp) => {
              const chosen = effectiveComboSelections[grp.group_id] ?? [];
              const isFixed =
                grp.options?.length > 0 &&
                grp.min_selections === grp.options.length &&
                (grp.max_selections === null || grp.max_selections === grp.options.length);
              const maxSel = grp.max_selections ?? grp.options.length;
              return (
                <div key={grp.group_id} className="rounded-xl border border-[var(--palate-border)] p-3 space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[var(--palate-ink)]">{grp.name}</span>
                    <span className="text-[var(--palate-ink-muted)]">
                      {isFixed ? 'Included' : `Choose ${grp.min_selections}–${maxSel}`}
                    </span>
                  </div>
                  <div className="space-y-1.5">
                    {(grp.options ?? []).map((opt) => {
                      const isChecked = chosen.includes(opt.option_id);
                      const deltaMinor = opt.price_delta !== null && opt.price_delta !== undefined ? toMinorUnits(opt.price_delta, currency) : null;
                      return (
                        <button
                          key={opt.option_id}
                          type="button"
                          disabled={isFixed}
                          onClick={() => toggleComboOption(grp.group_id, opt.option_id, maxSel)}
                          className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-xs transition ${
                            isChecked
                              ? 'bg-[var(--palate-accent)]/10 text-[var(--palate-ink)] font-medium'
                              : 'hover:bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)]'
                          }`}
                        >
                          <span className="flex items-center gap-2">
                            <span
                              className={`flex h-4 w-4 items-center justify-center rounded border ${
                                isChecked
                                  ? 'border-[var(--palate-accent)] bg-[var(--palate-accent)] text-[var(--palate-accent-ink)]'
                                  : 'border-[var(--palate-border)]'
                              }`}
                            >
                              {isChecked && <Check className="h-3 w-3" />}
                            </span>
                            {opt.original_name}
                          </span>
                          {deltaMinor === null ? (
                            <span className="text-[var(--palate-ink-muted)]">Surcharge varies</span>
                          ) : deltaMinor > 0 ? (
                            <span>+{formatMinorUnits(deltaMinor, currency)}</span>
                          ) : null}
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Add-on Groups */}
        {item.addon_groups && item.addon_groups.length > 0 && (
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--palate-ink-muted)]">
              Add-ons &amp; Customizations
            </h3>
            {item.addon_groups.map((grp) => {
              const optionIds = (grp.options ?? []).map((o) => o.addon_id);
              return (
                <div key={grp.group_id} className="rounded-xl border border-[var(--palate-border)] p-3 space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[var(--palate-ink)]">{grp.name}</span>
                    {grp.max_selections && (
                      <span className="text-[var(--palate-ink-muted)]">Up to {grp.max_selections}</span>
                    )}
                  </div>
                  <div className="space-y-1.5">
                    {(grp.options ?? []).map((opt) => {
                      const active = selectedAddonIds.includes(opt.addon_id);
                      const deltaMinor =
                        opt.price_delta !== null && opt.price_delta !== undefined
                          ? toMinorUnits(opt.price_delta, currency)
                          : null;
                      const priceLabel =
                        deltaMinor === null
                          ? 'Price varies'
                          : deltaMinor === 0
                          ? 'Free'
                          : `+${formatMinorUnits(deltaMinor, currency)}`;
                      return (
                        <button
                          key={opt.addon_id}
                          type="button"
                          onClick={() => toggleAddon(opt.addon_id, grp.max_selections, optionIds)}
                          className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-xs transition ${
                            active
                              ? 'bg-[var(--palate-accent)]/10 text-[var(--palate-ink)] font-medium'
                              : 'hover:bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)]'
                          }`}
                        >
                          <span className="flex items-center gap-2">
                            <span
                              className={`flex h-4 w-4 items-center justify-center rounded border ${
                                active
                                  ? 'border-[var(--palate-accent)] bg-[var(--palate-accent)] text-[var(--palate-accent-ink)]'
                                  : 'border-[var(--palate-border)]'
                              }`}
                            >
                              {active && <Check className="h-3 w-3" />}
                            </span>
                            {opt.original_name}
                          </span>
                          <span>{priceLabel}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Quantity & Add to Shortlist */}
        <div className="flex items-center gap-3 pt-2 border-t border-[var(--palate-border)]">
          <div className="flex items-center rounded-xl border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/50">
            <button
              type="button"
              aria-label="Decrease quantity"
              onClick={() => setQuantity((q) => Math.max(1, q - 1))}
              className="flex h-11 w-10 items-center justify-center text-[var(--palate-ink)]"
            >
              <Minus className="h-4 w-4" />
            </button>
            <span className="w-7 text-center text-sm font-semibold">{quantity}</span>
            <button
              type="button"
              aria-label="Increase quantity"
              onClick={() => setQuantity((q) => q + 1)}
              className="flex h-11 w-10 items-center justify-center text-[var(--palate-ink)]"
            >
              <Plus className="h-4 w-4" />
            </button>
          </div>
          <Button
            type="button"
            disabled={isUnavailable}
            onClick={handleAdd}
            className="flex-1"
            size="lg"
          >
            {isUnavailable
              ? 'Unavailable'
              : `Add to Shortlist · ${formatMinorUnits(totalMinor, currency)}${hasUnknownAddonPrice ? '+' : ''}`}
          </Button>
        </div>
      </div>
    </BottomSheet>
  );
}
