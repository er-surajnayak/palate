'use client';

import React, { useState } from 'react';
import { Loader2, Split, X } from 'lucide-react';
import { ApiError, apiFetch, type BillDetailResponse } from '@/lib/api-client';
import { formatReceiptMinor } from './billing-utils';

export function SplitBillModal({
  bill,
  restaurantId,
  onClose,
  onUpdated,
}: {
  bill: BillDetailResponse | null;
  restaurantId: string;
  onClose: () => void;
  onUpdated: (bill: BillDetailResponse) => void;
}) {
  if (!bill) return null;
  return (
    <SplitBillModalInner
      key={bill.id}
      bill={bill}
      restaurantId={restaurantId}
      onClose={onClose}
      onUpdated={onUpdated}
    />
  );
}

function SplitBillModalInner({
  bill,
  restaurantId,
  onClose,
  onUpdated,
}: {
  bill: BillDetailResponse;
  restaurantId: string;
  onClose: () => void;
  onUpdated: (bill: BillDetailResponse) => void;
}) {
  const items = bill.receipt_snapshot?.items ?? [];
  const [mode, setMode] = useState<'equal' | 'by_item'>('equal');
  const [numWays, setNumWays] = useState(2);
  const [assignments, setAssignments] = useState<number[]>(() => items.map((_, i) => (i % 2 === 0 ? 1 : 2)));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSave = async () => {
    setError(null);
    setSaving(true);
    try {
      let body: Record<string, unknown>;
      if (mode === 'equal') {
        body = { mode: 'equal', num_ways: numWays };
      } else {
        const g1 = assignments.map((g, idx) => (g === 1 ? idx : -1)).filter((i) => i >= 0);
        const g2 = assignments.map((g, idx) => (g === 2 ? idx : -1)).filter((i) => i >= 0);
        if (g1.length === 0 || g2.length === 0) {
          setError('Assign at least one item to each guest.');
          setSaving(false);
          return;
        }
        body = {
          mode: 'by_item',
          groups: [
            { label: 'Guest 1', item_indices: g1 },
            { label: 'Guest 2', item_indices: g2 },
          ],
        };
      }
      const updated = await apiFetch<BillDetailResponse>(
        `/api/v1/restaurants/${restaurantId}/bills/${bill.id}/split`,
        { method: 'POST', body: JSON.stringify(body) }
      );
      onUpdated(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save split summary.');
    } finally {
      setSaving(false);
    }
  };

  const perWayPreview = Math.floor(bill.grand_total_minor / Math.max(2, numWays));

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="split-bill-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/45 p-4 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-md space-y-4 rounded-3xl border border-border bg-surface p-6 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="split-bill-title" className="font-display text-2xl font-medium text-espresso">
              Split Bill Summary
            </h2>
            <p className="text-xs text-text-muted">
              {bill.bill_number} · Total {formatReceiptMinor(bill.grand_total_minor, bill.currency)}
            </p>
          </div>
          <button type="button" aria-label="Close split bill dialog" onClick={onClose} className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted hover:bg-oat">
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        <p className="rounded-xl border border-herb/25 bg-herb/5 px-3 py-2 text-xs text-espresso">
          Informational split summary printed on the receipt. Does not record payments.
        </p>

        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => setMode('equal')}
            className={`min-h-10 rounded-xl border text-xs font-semibold ${mode === 'equal' ? 'border-paprika bg-paprika/10 text-paprika-dark' : 'border-border bg-porcelain text-espresso'}`}
          >
            Equal Split
          </button>
          <button
            type="button"
            onClick={() => setMode('by_item')}
            disabled={items.length < 2}
            className={`min-h-10 rounded-xl border text-xs font-semibold disabled:opacity-50 ${mode === 'by_item' ? 'border-paprika bg-paprika/10 text-paprika-dark' : 'border-border bg-porcelain text-espresso'}`}
          >
            By Item
          </button>
        </div>

        {mode === 'equal' ? (
          <div className="space-y-2 rounded-2xl border border-border bg-porcelain p-4 text-sm">
            <label className="flex items-center justify-between">
              <span className="font-semibold text-espresso">Number of guests</span>
              <input
                type="number"
                min={2}
                max={20}
                value={numWays}
                onChange={(e) => setNumWays(Math.max(2, Math.min(20, Number(e.target.value) || 2)))}
                className="w-20 rounded-lg border border-border bg-white px-2.5 py-1.5 text-center font-semibold text-espresso"
              />
            </label>
            <p className="text-xs text-text-muted">
              Approx. <strong className="text-espresso">{formatReceiptMinor(perWayPreview, bill.currency)}</strong> each (exact paise remainder assigned to first shares).
            </p>
          </div>
        ) : (
          <ul className="max-h-56 space-y-2 overflow-y-auto rounded-2xl border border-border bg-porcelain p-3 text-xs">
            {items.map((it, idx) => (
              <li key={idx} className="flex items-center justify-between gap-2 rounded-lg bg-white px-3 py-2">
                <span className="min-w-0 truncate font-medium text-espresso">
                  {it.quantity}× {it.item_name}
                </span>
                <div className="flex shrink-0 gap-1">
                  {[1, 2].map((g) => (
                    <button
                      key={g}
                      type="button"
                      onClick={() => setAssignments((prev) => prev.map((v, i) => (i === idx ? g : v)))}
                      className={`rounded-md px-2 py-1 text-[11px] font-semibold ${assignments[idx] === g ? 'bg-espresso text-white' : 'bg-oat text-espresso'}`}
                    >
                      G{g}
                    </button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        )}

        {error && (
          <p role="alert" className="rounded-xl border border-paprika/30 bg-paprika/10 px-3 py-2 text-xs text-paprika-dark">
            {error}
          </p>
        )}

        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="min-h-10 rounded-full border border-border px-4 text-xs font-semibold text-espresso hover:bg-oat">
            Cancel
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-full bg-paprika px-5 text-xs font-semibold text-white hover:bg-paprika-dark disabled:opacity-60"
          >
            {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : <Split className="h-3.5 w-3.5" aria-hidden />}
            Save Split
          </button>
        </div>
      </div>
    </div>
  );
}
