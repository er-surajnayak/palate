'use client';

import React, { useState } from 'react';
import { Loader2, ReceiptText, X } from 'lucide-react';
import { ApiError, apiFetch, type BillDetailResponse, type OwnerOrderResponse } from '@/lib/api-client';
import { parseCurrencyToMinor } from './billing-utils';

export function GenerateBillModal({
  order,
  restaurantId,
  onClose,
  onGenerated,
}: {
  order: OwnerOrderResponse | null;
  restaurantId: string;
  onClose: () => void;
  onGenerated: (bill: BillDetailResponse) => void;
}) {
  if (!order) return null;
  return (
    <GenerateBillModalInner
      key={order.id}
      order={order}
      restaurantId={restaurantId}
      onClose={onClose}
      onGenerated={onGenerated}
    />
  );
}

function GenerateBillModalInner({
  order,
  restaurantId,
  onClose,
  onGenerated,
}: {
  order: OwnerOrderResponse;
  restaurantId: string;
  onClose: () => void;
  onGenerated: (bill: BillDetailResponse) => void;
}) {
  const [discountType, setDiscountType] = useState<'flat' | 'percent'>('flat');
  const [discountValue, setDiscountValue] = useState('');
  const [discountReason, setDiscountReason] = useState('');
  const [customerName, setCustomerName] = useState('');
  const [asDraft, setAsDraft] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    let discountMinor = 0;
    let discountBps = 0;
    if (discountValue.trim()) {
      if (discountType === 'flat') {
        const parsed = parseCurrencyToMinor(discountValue, order.currency);
        if (parsed === null || parsed < 0) {
          setError('Enter a valid flat discount amount.');
          return;
        }
        discountMinor = parsed;
      } else {
        const num = Number(discountValue.trim());
        if (!Number.isFinite(num) || num < 0 || num > 100) {
          setError('Enter a percentage discount between 0 and 100.');
          return;
        }
        discountBps = Math.round(num * 100);
      }
    }

    setSubmitting(true);
    try {
      const bill = await apiFetch<BillDetailResponse>(
        `/api/v1/restaurants/${restaurantId}/orders/${order.id}/bill`,
        {
          method: 'POST',
          body: JSON.stringify({
            discount_type: discountType,
            discount_minor: discountMinor,
            discount_bps: discountBps,
            discount_reason: discountReason.trim() || undefined,
            customer_name: customerName.trim() || undefined,
            as_draft: asDraft,
          }),
        }
      );
      onGenerated(bill);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not generate bill.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="gen-bill-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/45 p-4 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-md space-y-4 rounded-3xl border border-border bg-surface p-6 shadow-xl"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="gen-bill-title" className="font-display text-2xl font-medium text-espresso">
              Generate Bill
            </h2>
            <p className="text-xs text-text-muted">
              {order.order_number} · {order.table_number}
            </p>
          </div>
          <button
            type="button"
            aria-label="Close generate bill dialog"
            onClick={onClose}
            className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted hover:bg-oat"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        <label className="block space-y-1 text-sm">
          <span className="font-semibold text-espresso">Guest name (optional)</span>
          <input
            type="text"
            value={customerName}
            onChange={(e) => setCustomerName(e.target.value)}
            placeholder="e.g. Aarav"
            className="w-full rounded-xl border border-border bg-porcelain px-3 py-2 text-sm text-espresso focus:border-paprika focus:outline-none"
          />
        </label>

        <div className="space-y-2 text-sm">
          <span className="font-semibold text-espresso">Discount (optional)</span>
          <div className="grid grid-cols-2 gap-2">
            {(['flat', 'percent'] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setDiscountType(t)}
                className={`min-h-9 rounded-xl border text-xs font-semibold transition ${
                  discountType === t
                    ? 'border-paprika bg-paprika/10 text-paprika-dark'
                    : 'border-border bg-porcelain text-espresso hover:bg-oat'
                }`}
              >
                {t === 'flat' ? 'Flat amount' : 'Percentage (%)'}
              </button>
            ))}
          </div>
          <input
            type="text"
            inputMode="decimal"
            value={discountValue}
            onChange={(e) => setDiscountValue(e.target.value)}
            placeholder={discountType === 'flat' ? '0.00' : 'e.g. 10'}
            className="w-full rounded-xl border border-border bg-porcelain px-3 py-2 text-sm text-espresso focus:border-paprika focus:outline-none"
          />
          <input
            type="text"
            value={discountReason}
            onChange={(e) => setDiscountReason(e.target.value)}
            placeholder="Reason (e.g. Loyalty offer, Manager comp)"
            className="w-full rounded-xl border border-border bg-porcelain px-3 py-2 text-sm text-espresso focus:border-paprika focus:outline-none"
          />
        </div>

        <label className="flex items-center gap-2 rounded-xl border border-border bg-porcelain px-3 py-2.5 text-xs text-espresso">
          <input
            type="checkbox"
            checked={asDraft}
            onChange={(e) => setAsDraft(e.target.checked)}
            className="h-4 w-4 accent-paprika"
          />
          Save as editable Draft Bill (finalize later to lock receipt snapshot)
        </label>

        {error && (
          <p role="alert" className="rounded-xl border border-paprika/30 bg-paprika/10 px-3 py-2 text-xs text-paprika-dark">
            {error}
          </p>
        )}

        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="min-h-10 rounded-full border border-border px-4 text-xs font-semibold text-espresso hover:bg-oat"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-full bg-paprika px-5 text-xs font-semibold text-white transition hover:bg-paprika-dark disabled:opacity-60"
          >
            {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : <ReceiptText className="h-3.5 w-3.5" aria-hidden />}
            {asDraft ? 'Create Draft' : 'Generate Final Bill'}
          </button>
        </div>
      </form>
    </div>
  );
}
