'use client';

import React, { useState } from 'react';
import { AlertCircle, Minus, Plus, Sparkles, Trash2 } from 'lucide-react';
import { formatMinorUnits, type ShortlistEntry } from '@/lib/customer/pricing';
import { Badge, BottomSheet, Button } from './ui';

export function ShortlistSheet({
  open,
  onClose,
  entries,
  notices,
  currency,
  tableNumber,
  onUpdateQuantity,
  onRemove,
  onClear,
  onAskAboutShortlist,
}: {
  open: boolean;
  onClose: () => void;
  entries: ShortlistEntry[];
  notices: string[];
  currency: string;
  tableNumber?: string | null;
  onUpdateQuantity: (key: string, delta: number) => void;
  onRemove: (key: string) => void;
  onClear: () => void;
  onAskAboutShortlist?: () => void;
}) {
  const totalMinor = entries.reduce((sum, e) => sum + e.unitMinor * e.quantity, 0);
  const hasUnknown = entries.some((e) => e.hasUnknownAddonPrice);
  const [showToServer, setShowToServer] = useState(false);

  return (
    <BottomSheet
      open={open}
      onClose={onClose}
      title={tableNumber ? `Meal Shortlist · ${tableNumber}` : 'Your Meal Shortlist'}
    >
      <div className="space-y-4">
        {notices.length > 0 && (
          <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs space-y-1">
            {notices.map((n, idx) => (
              <div key={idx} className="flex items-start gap-2 text-[var(--palate-ink)]">
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--palate-egg)]" />
                <span>{n}</span>
              </div>
            ))}
          </div>
        )}

        {entries.length === 0 ? (
          <div className="py-8 text-center text-sm text-[var(--palate-ink-muted)]">
            Your shortlist is empty. Tap any dish to add it here while deciding.
          </div>
        ) : (
          <div className="space-y-3">
            {showToServer && <div role="status" className="rounded-2xl border border-[var(--palate-veg)] bg-[var(--palate-veg)]/10 p-4 text-center text-sm text-[var(--palate-ink)]"><strong>Show this shortlist to your server.</strong><p>They can confirm availability, allergens and the final price. Ordering is coming soon.</p></div>}
            {entries.map((entry) => (
              <div
                key={entry.key}
                className="flex items-start justify-between gap-3 rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/35 p-3.5"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-sm text-[var(--palate-ink)] truncate">
                      {entry.itemName}
                    </span>
                    {entry.availability === 'unavailable' && (
                      <Badge className="bg-red-500/15 text-[var(--palate-nonveg)]">Unavailable</Badge>
                    )}
                  </div>
                  {(entry.variantLabel || entry.addonLabels.length > 0 || entry.comboLabels.length > 0) && (
                    <p className="text-xs text-[var(--palate-ink-muted)]">
                      {[entry.variantLabel, ...entry.addonLabels, ...entry.comboLabels].filter(Boolean).join(' · ')}
                    </p>
                  )}
                  <p className="text-xs font-semibold text-[var(--palate-ink)]">
                    {formatMinorUnits(entry.unitMinor * entry.quantity, currency)}
                    {entry.hasUnknownAddonPrice ? '+' : ''}
                  </p>
                </div>

                <div className="flex items-center gap-1.5">
                  <div className="flex items-center rounded-lg border border-[var(--palate-border)] bg-[var(--palate-surface)]">
                    <button
                      type="button"
                      aria-label={`Decrease ${entry.itemName}`}
                      onClick={() => onUpdateQuantity(entry.key, -1)}
                      className="flex h-8 w-8 items-center justify-center"
                    >
                      <Minus className="h-3.5 w-3.5" />
                    </button>
                    <span className="w-6 text-center text-xs font-semibold">{entry.quantity}</span>
                    <button
                      type="button"
                      aria-label={`Increase ${entry.itemName}`}
                      onClick={() => onUpdateQuantity(entry.key, 1)}
                      className="flex h-8 w-8 items-center justify-center"
                    >
                      <Plus className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <button
                    type="button"
                    aria-label={`Remove ${entry.itemName}`}
                    onClick={() => onRemove(entry.key)}
                    className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--palate-ink-muted)] hover:bg-red-500/10 hover:text-[var(--palate-nonveg)]"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}

            <div className="rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/50 p-4 space-y-1">
              <div className="flex items-center justify-between text-base font-semibold">
                <span>Estimated total</span>
                <span>
                  {formatMinorUnits(totalMinor, currency)}
                  {hasUnknown ? '+' : ''}
                </span>
              </div>
              <p className="text-xs text-[var(--palate-ink-muted)]">
                Estimate only — taxes and final price at billing. Decision shortlist only — share your selections with your server to place an order.
              </p>
              <p className="text-xs font-semibold text-[#9A6700]">Show to server to order · online ordering coming soon</p>
            </div>
            <button type="button" onClick={() => setShowToServer(true)} className="w-full rounded-xl bg-[var(--palate-veg)] px-4 py-3 text-sm font-bold text-white">Show to server</button>

            {onAskAboutShortlist && (
              <Button
                type="button"
                variant="outline"
                onClick={onAskAboutShortlist}
                className="w-full"
              >
                <Sparkles className="h-4 w-4 text-[var(--palate-accent)]" /> Ask Palate about Shortlist
              </Button>
            )}

            <div className="flex gap-2">
              <Button type="button" variant="outline" onClick={onClear} className="flex-1">
                Clear Shortlist
              </Button>
              <Button type="button" onClick={onClose} className="flex-1">
                Continue Browsing
              </Button>
            </div>
          </div>
        )}
      </div>
    </BottomSheet>
  );
}
