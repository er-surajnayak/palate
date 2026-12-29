'use client';

import React, { useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Flame,
  Lock,
  Minus,
  Plus,
  Sparkles,
  Trash2,
  XCircle,
} from 'lucide-react';
import type { OwnerOrderResponse } from '@/lib/api-client';
import { formatMinorUnits, type ShortlistEntry } from '@/lib/customer/pricing';
import { Badge, BottomSheet, Button } from './ui';

export interface PlacedOrderConfirmation {
  orderNumber: string;
  tableNumber: string;
  totalMinor: number;
  currency: string;
}

function itemStatusDisplay(status: string): {
  label: string;
  className: string;
  Icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
} {
  switch (status) {
    case 'preparing':
      return {
        label: 'Preparing',
        className: 'bg-[#241C18] text-[#FAF7F2]',
        Icon: Flame,
      };
    case 'completed':
      return {
        label: 'Completed',
        className: 'bg-[#536B50]/15 text-[#536B50]',
        Icon: CheckCircle2,
      };
    case 'rejected':
      return {
        label: 'Rejected',
        className: 'bg-[#A83F28]/12 text-[#8C3421]',
        Icon: XCircle,
      };
    case 'pending':
    default:
      return {
        label: 'Pending',
        className: 'bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)]',
        Icon: Clock,
      };
  }
}

export function ShortlistSheet({
  open,
  onClose,
  entries,
  notices,
  currency,
  tableNumber,
  tableLocked = false,
  activeOrder = null,
  onDownloadReceipt,
  onUpdateQuantity,
  onRemove,
  onClear,
  onAskAboutShortlist,
  onPlaceOrder,
  onCloseOrder,
}: {
  open: boolean;
  onClose: () => void;
  entries: ShortlistEntry[];
  notices: string[];
  currency: string;
  tableNumber?: string | null;
  tableLocked?: boolean;
  activeOrder?: OwnerOrderResponse | null;
  onDownloadReceipt?: (order: OwnerOrderResponse) => Promise<void>;
  onUpdateQuantity: (key: string, delta: number) => void;
  onRemove: (key: string) => void;
  onClear: () => void;
  onAskAboutShortlist?: () => void;
  onPlaceOrder?: (payload: {
    tableNumber: string;
    customerNotes: string;
    itemSpecs: Record<string, string>;
  }) => Promise<PlacedOrderConfirmation>;
  onCloseOrder?: (order: OwnerOrderResponse) => Promise<void>;
}) {
  const [tableInput, setTableInput] = useState('');
  const [customerNotes, setCustomerNotes] = useState('');
  const [itemSpecs, setItemSpecs] = useState<Record<string, string>>({});
  const [placing, setPlacing] = useState(false);
  const [closing, setClosing] = useState(false);
  const [orderError, setOrderError] = useState<string | null>(null);
  const [closeError, setCloseError] = useState<string | null>(null);
  const [closedOrderNumber, setClosedOrderNumber] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<PlacedOrderConfirmation | null>(null);

  const lockedTable = activeOrder?.is_active
    ? activeOrder.table_number
    : tableLocked && tableNumber
      ? tableNumber
      : null;
  const effectiveTableInput = lockedTable ?? (tableInput || tableNumber || '');

  const totalMinor = entries.reduce((sum, e) => sum + e.unitMinor * e.quantity, 0);
  const hasUnknown = entries.some((e) => e.hasUnknownAddonPrice);
  const hasUnavailable = entries.some((e) => e.availability === 'unavailable');

  const handlePlaceOrder = async () => {
    if (!onPlaceOrder) return;
    const cleanTable = effectiveTableInput.trim();
    if (!cleanTable) {
      setOrderError('Please enter your table number before placing the order.');
      return;
    }
    if (hasUnavailable) {
      setOrderError('Remove unavailable dishes from your shortlist before placing the order.');
      return;
    }
    setOrderError(null);
    setClosedOrderNumber(null);
    setPlacing(true);
    try {
      const result = await onPlaceOrder({
        tableNumber: cleanTable,
        customerNotes: customerNotes.trim(),
        itemSpecs,
      });
      setConfirmation(result);
      setCustomerNotes('');
      setItemSpecs({});
    } catch (err) {
      setOrderError(err instanceof Error ? err.message : 'Could not place order. Please try again.');
    } finally {
      setPlacing(false);
    }
  };

  const handleCloseOrder = async () => {
    if (!activeOrder || !onCloseOrder) return;
    setCloseError(null);
    setClosing(true);
    try {
      const closingNumber = activeOrder.order_number;
      await onCloseOrder(activeOrder);
      setClosedOrderNumber(closingNumber);
      setConfirmation(null);
    } catch (err) {
      setCloseError(err instanceof Error ? err.message : 'Could not close order. Please try again.');
    } finally {
      setClosing(false);
    }
  };

  const handleCloseSheet = () => {
    setConfirmation(null);
    setClosedOrderNumber(null);
    setOrderError(null);
    setCloseError(null);
    onClose();
  };

  return (
    <BottomSheet
      open={open}
      onClose={handleCloseSheet}
      title={
        lockedTable
          ? `Your Order · ${lockedTable}`
          : tableNumber
            ? `Your Order · ${tableNumber}`
            : 'Your Order'
      }
    >
      <div className="space-y-4">
        {confirmation && (
          <div
            role="status"
            className="rounded-2xl border border-[#536B50]/35 bg-[#536B50]/10 p-4 space-y-1"
          >
            <div className="flex items-center gap-2 font-semibold text-sm text-[var(--palate-ink)]">
              <CheckCircle2 className="h-4 w-4 text-[#536B50]" aria-hidden />
              Order Sent to Kitchen · {confirmation.orderNumber}
            </div>
            <p className="text-xs text-[var(--palate-ink-muted)]">
              {confirmation.tableNumber} · Confirmed total{' '}
              <span className="font-semibold text-[var(--palate-ink)]">
                {formatMinorUnits(confirmation.totalMinor, confirmation.currency)}
              </span>
            </p>
            <p className="text-[11px] text-[var(--palate-ink-muted)]">
              Pay at your table or counter — no online payment is taken here.
            </p>
          </div>
        )}

        {closedOrderNumber && (
          <div
            role="status"
            className="rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/60 p-4 space-y-1"
          >
            <div className="flex items-center gap-2 font-semibold text-sm text-[var(--palate-ink)]">
              <Lock className="h-4 w-4 text-[var(--palate-ink-muted)]" aria-hidden />
              Order Closed · {closedOrderNumber}
            </div>
            <p className="text-xs text-[var(--palate-ink-muted)]">
              Starting a new order will generate a new order ID.
            </p>
          </div>
        )}

        {activeOrder && activeOrder.is_active && (
          <div
            className="rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-4 space-y-3"
            data-testid={`customer-active-order-${activeOrder.order_number}`}
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-xs font-bold uppercase tracking-wide text-[var(--palate-accent)]">
                  Active Order · {activeOrder.order_number}
                </div>
                <p className="text-xs text-[var(--palate-ink-muted)]">
                  {activeOrder.table_number} ·{' '}
                  <span className="font-semibold text-[var(--palate-ink)]">
                    {formatMinorUnits(activeOrder.total_minor, activeOrder.currency)}
                  </span>
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {activeOrder.bill_id && onDownloadReceipt && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void onDownloadReceipt(activeOrder)}
                  >
                    Receipt PDF
                  </Button>
                )}
                {onCloseOrder && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={closing}
                    onClick={() => void handleCloseOrder()}
                  >
                    {closing ? 'Closing…' : 'Close Order'}
                  </Button>
                )}
              </div>
            </div>

            {closeError && (
              <p role="alert" className="text-xs font-medium text-[var(--palate-nonveg)]">
                {closeError}
              </p>
            )}

            <ul className="space-y-2 border-t border-[var(--palate-border)] pt-2.5">
              {activeOrder.items.map((item) => {
                const st = itemStatusDisplay(item.status);
                const StatusIcon = st.Icon;
                const timeStr = new Date(item.created_at).toLocaleTimeString([], {
                  hour: '2-digit',
                  minute: '2-digit',
                });
                return (
                  <li key={item.id} className="flex items-start justify-between gap-2 text-xs">
                    <div className="min-w-0 flex-1">
                      <div className="font-medium text-[var(--palate-ink)]">
                        {item.quantity}× {item.item_name}
                      </div>
                      <div className="text-[11px] text-[var(--palate-ink-muted)]">
                        {timeStr}
                        {item.variant_label ? ` · ${item.variant_label}` : ''}
                        {item.specifications ? ` · ${item.specifications}` : ''}
                      </div>
                      {item.status === 'rejected' && item.rejection_reason && (
                        <div className="text-[11px] font-medium text-[var(--palate-nonveg)]">
                          Reason: {item.rejection_reason}
                        </div>
                      )}
                    </div>
                    <Badge className={`shrink-0 ${st.className}`}>
                      <StatusIcon className="h-3 w-3" aria-hidden />
                      {st.label}
                    </Badge>
                  </li>
                );
              })}
            </ul>
            <p className="border-t border-[var(--palate-border)] pt-2 text-[11px] text-[var(--palate-ink-muted)]">
              Pay at your table or counter when ready. Close your order here once done.
            </p>
          </div>
        )}

        {notices.length > 0 && (
          <div className="rounded-xl border border-[#A83F28]/30 bg-[#A83F28]/10 p-3 text-xs space-y-1">
            {notices.map((n, idx) => (
              <div key={idx} className="flex items-start gap-2 text-[var(--palate-ink)]">
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#A83F28]" aria-hidden />
                <span>{n}</span>
              </div>
            ))}
          </div>
        )}

        {entries.length === 0 ? (
          !activeOrder?.is_active && (
            <div className="py-8 text-center text-sm text-[var(--palate-ink-muted)]">
              Your shortlist is empty. Tap any dish to add it here and send your order to the
              kitchen.
            </div>
          )
        ) : (
          <div className="space-y-3">
            {entries.map((entry) => (
              <div
                key={entry.key}
                className="space-y-2 rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/35 p-3.5"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-sm font-medium text-[var(--palate-ink)]">
                        {entry.itemName}
                      </span>
                      {entry.availability === 'unavailable' && (
                        <Badge className="bg-[#A83F28]/15 text-[var(--palate-nonveg)]">
                          Unavailable
                        </Badge>
                      )}
                    </div>
                    {(entry.variantLabel ||
                      entry.addonLabels.length > 0 ||
                      entry.comboLabels.length > 0) && (
                      <p className="text-xs text-[var(--palate-ink-muted)]">
                        {[entry.variantLabel, ...entry.addonLabels, ...entry.comboLabels]
                          .filter(Boolean)
                          .join(' · ')}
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
                      className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--palate-ink-muted)] hover:bg-[#A83F28]/10 hover:text-[var(--palate-nonveg)]"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>

                {onPlaceOrder && (
                  <input
                    type="text"
                    value={itemSpecs[entry.key] ?? ''}
                    onChange={(e) =>
                      setItemSpecs((prev) => ({ ...prev, [entry.key]: e.target.value }))
                    }
                    placeholder="Special instructions for this item (optional)"
                    maxLength={500}
                    className="h-9 w-full rounded-xl border border-[var(--palate-border)] bg-[var(--palate-surface)] px-3 text-xs text-[var(--palate-ink)] placeholder:text-[var(--palate-ink-muted)] focus:border-[var(--palate-accent)] focus:outline-none"
                  />
                )}
              </div>
            ))}

            {onPlaceOrder && (
              <div className="space-y-3 rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-4">
                <div>
                  <label
                    htmlFor="guest-table-number"
                    className="mb-1 block text-xs font-semibold text-[var(--palate-ink)]"
                  >
                    Table number
                  </label>
                  <input
                    id="guest-table-number"
                    type="text"
                    value={effectiveTableInput}
                    readOnly={Boolean(lockedTable)}
                    onChange={(e) => {
                      if (!lockedTable) setTableInput(e.target.value);
                    }}
                    placeholder="e.g. Table 7"
                    maxLength={64}
                    className={`h-10 w-full rounded-xl border border-[var(--palate-border)] px-3 text-sm text-[var(--palate-ink)] placeholder:text-[var(--palate-ink-muted)] focus:border-[var(--palate-accent)] focus:outline-none ${
                      lockedTable
                        ? 'bg-[var(--palate-surface-muted)]/60 text-[var(--palate-ink-muted)]'
                        : 'bg-[var(--palate-bg)]'
                    }`}
                  />
                </div>

                <div>
                  <label
                    htmlFor="guest-order-notes"
                    className="mb-1 block text-xs font-semibold text-[var(--palate-ink)]"
                  >
                    Notes for the kitchen (optional)
                  </label>
                  <textarea
                    id="guest-order-notes"
                    rows={2}
                    value={customerNotes}
                    onChange={(e) => setCustomerNotes(e.target.value)}
                    placeholder="Allergies, pacing requests, or serving notes…"
                    maxLength={500}
                    className="w-full rounded-xl border border-[var(--palate-border)] bg-[var(--palate-bg)] px-3 py-2 text-xs text-[var(--palate-ink)] placeholder:text-[var(--palate-ink-muted)] focus:border-[var(--palate-accent)] focus:outline-none"
                  />
                </div>
              </div>
            )}

            <div className="rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/50 p-4 space-y-1">
              <div className="flex items-center justify-between text-base font-semibold">
                <span>Estimated subtotal</span>
                <span>
                  {formatMinorUnits(totalMinor, currency)}
                  {hasUnknown ? '+' : ''}
                </span>
              </div>
              <p className="text-xs leading-relaxed text-[var(--palate-ink-muted)]">
                Final prices are confirmed from the published menu when your order is sent to the
                kitchen. Pay at your table or counter — no online payment is taken here.
              </p>
            </div>

            {orderError && (
              <div
                role="alert"
                className="rounded-xl border border-[#A83F28]/40 bg-[#A83F28]/10 px-3.5 py-2.5 text-xs font-medium text-[#8C3421]"
              >
                {orderError}
              </div>
            )}

            {onPlaceOrder && (
              <button
                type="button"
                disabled={placing || hasUnavailable}
                onClick={() => void handlePlaceOrder()}
                className="w-full rounded-full bg-[var(--palate-accent)] px-4 py-3.5 text-sm font-bold text-white transition hover:bg-[#8C3421] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {placing
                  ? 'Sending to kitchen…'
                  : activeOrder?.is_active
                    ? 'Add to Active Order'
                    : 'Place Order'}
              </button>
            )}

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
              <Button type="button" onClick={handleCloseSheet} className="flex-1">
                Continue Browsing
              </Button>
            </div>
          </div>
        )}
      </div>
    </BottomSheet>
  );
}
