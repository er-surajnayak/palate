import type { ApiSchemas } from '@/lib/api-client';

export type PublicMenuResponse = ApiSchemas['PublicMenuResponse'];
export type PublicMenuItem = ApiSchemas['PublicMenuItemResponse'];
export type PriceVariant = NonNullable<PublicMenuItem['price_variants']>[number];
export type AddOnGroup = NonNullable<PublicMenuItem['addon_groups']>[number];
export type AddOnOption = NonNullable<AddOnGroup['options']>[number];
export type ComboGroup = NonNullable<PublicMenuItem['combo_components']>[number];

export interface ShortlistEntry {
  key: string;
  itemId: string;
  itemName: string;
  variantId?: string;
  variantLabel?: string;
  addonIds: string[];
  addonLabels: string[];
  comboSelections: Record<string, string[]>;
  comboLabels: string[];
  quantity: number;
  unitMinor: number;
  hasUnknownAddonPrice: boolean;
  availability: string;
  priceChangedFromMinor?: number;
}

/** Convert a decimal string or number (e.g. "120.50") into integer minor units (12050). */
export function toMinorUnits(value: string | number | null | undefined): number {
  if (value === null || value === undefined || value === '') return 0;
  const str = String(value).trim();
  const neg = str.startsWith('-');
  const clean = neg ? str.slice(1) : str;
  const [wholePart = '0', fracPart = ''] = clean.split('.');
  const whole = parseInt(wholePart.replace(/\D/g, '') || '0', 10);
  const fracPadded = (fracPart.replace(/\D/g, '') + '00').slice(0, 2);
  const frac = parseInt(fracPadded, 10);
  const total = whole * 100 + frac;
  return neg ? -total : total;
}

export function formatMinorUnits(minor: number, currency: string): string {
  const abs = Math.abs(minor);
  const whole = Math.floor(abs / 100);
  const frac = abs % 100;
  const formatted = frac === 0 ? String(whole) : `${whole}.${String(frac).padStart(2, '0')}`;
  const prefix = currency.toUpperCase() === 'INR' ? '₹' : `${currency} `;
  return minor < 0 ? `-${prefix}${formatted}` : `${prefix}${formatted}`;
}

export function getItemDisplayMinPriceMinor(item: PublicMenuItem): number | null {
  if (item.base_price !== null && item.base_price !== undefined) {
    return toMinorUnits(item.base_price);
  }
  const variants = item.price_variants ?? [];
  if (variants.length === 0) return null;
  return Math.min(...variants.map((v) => toMinorUnits(v.price)));
}

export function calculateUnitPriceMinor(
  item: PublicMenuItem,
  variantId?: string,
  addonIds: string[] = [],
  comboSelections: Record<string, string[]> = {},
): { unitMinor: number; hasUnknownAddonPrice: boolean } {
  let baseMinor = 0;
  if (variantId && item.price_variants?.length) {
    const v = item.price_variants.find((x) => x.variant_id === variantId);
    baseMinor = v ? toMinorUnits(v.price) : getItemDisplayMinPriceMinor(item) ?? 0;
  } else {
    baseMinor = getItemDisplayMinPriceMinor(item) ?? 0;
  }

  let addonMinor = 0;
  let hasUnknownAddonPrice = false;
  for (const grp of item.addon_groups ?? []) {
    for (const opt of grp.options ?? []) {
      if (addonIds.includes(opt.addon_id)) {
        if (opt.price_delta !== null && opt.price_delta !== undefined) {
          addonMinor += toMinorUnits(opt.price_delta);
        } else {
          hasUnknownAddonPrice = true;
        }
      }
    }
  }

  let comboMinor = 0;
  for (const grp of item.combo_components ?? []) {
    const chosen = comboSelections[grp.group_id] ?? [];
    for (const opt of grp.options ?? []) {
      if (chosen.includes(opt.option_id) && opt.price_delta !== null && opt.price_delta !== undefined) {
        comboMinor += toMinorUnits(opt.price_delta);
      }
    }
  }

  return {
    unitMinor: baseMinor + addonMinor + comboMinor,
    hasUnknownAddonPrice,
  };
}

export function buildShortlistKey(
  itemId: string,
  variantId?: string,
  addonIds: string[] = [],
  comboSelections: Record<string, string[]> = {},
): string {
  const addons = [...addonIds].sort().join(',');
  const combos = Object.keys(comboSelections)
    .sort()
    .map((k) => `${k}:${[...comboSelections[k]].sort().join('+')}`)
    .join('|');
  return `${itemId}::${variantId ?? ''}::${addons}::${combos}`;
}

export function reconcileShortlistWithMenu(
  entries: ShortlistEntry[],
  menu: PublicMenuResponse,
): { reconciled: ShortlistEntry[]; notices: string[] } {
  const itemMap = new Map<string, PublicMenuItem>();
  for (const cat of menu.categories ?? []) {
    for (const it of cat.items ?? []) itemMap.set(it.item_id, it);
    for (const sub of cat.subcategories ?? []) {
      for (const it of sub.items ?? []) itemMap.set(it.item_id, it);
    }
  }

  const notices: string[] = [];
  const reconciled: ShortlistEntry[] = [];

  for (const entry of entries) {
    const latest = itemMap.get(entry.itemId);
    if (!latest) {
      notices.push(`"${entry.itemName}" is no longer on the published menu and was removed.`);
      continue;
    }

    const { unitMinor, hasUnknownAddonPrice } = calculateUnitPriceMinor(
      latest,
      entry.variantId,
      entry.addonIds,
      entry.comboSelections,
    );

    let priceChangedFromMinor = entry.priceChangedFromMinor;
    if (unitMinor !== entry.unitMinor) {
      priceChangedFromMinor = entry.unitMinor;
      notices.push(
        `Price updated for "${latest.name}": ${formatMinorUnits(entry.unitMinor, menu.currency)} → ${formatMinorUnits(unitMinor, menu.currency)}.`,
      );
    }
    if (latest.availability === 'unavailable' && entry.availability !== 'unavailable') {
      notices.push(`"${latest.name}" is currently marked unavailable.`);
    }

    reconciled.push({
      ...entry,
      itemName: latest.name,
      unitMinor,
      hasUnknownAddonPrice,
      availability: latest.availability,
      priceChangedFromMinor,
    });
  }

  return { reconciled, notices };
}
