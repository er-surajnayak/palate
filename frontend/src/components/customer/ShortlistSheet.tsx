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
  Icon: React.ComponentType<{ className?: string }>;
} {
  switch (status) {
    case 'preparing':
      return {
        label: 'Preparing',
        className: 'bg-amber-500/15 text-amber-800 dark:text-amber-200',
        Icon: Flame,
      };
    case 'completed':
      return {
        label: 'Completed',
        className: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300',
        Icon: CheckCircle2,
      };
    case 'rejected':
      return {
        label: 'Rejected',
        className: 'bg-red-500/15 text-[var(--palate-nonveg)]',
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
  activeOrder = null,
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
  activeOrder?: OwnerOrderResponse | null;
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

  const effectiveTableInput = tableInput || activeOrder?.table_number || tableNumber || '';

  const totalMinor = entries.reduce((sum, e) => sum + e.unitMinor * e.quantity, 0);
  const hasUnknown = entries.some((e) => e.hasUnknownAddonPrice);

  const handlePlaceOrder = async () => {
    if (!onPlaceOrder) return;
    const cleanTable = effectiveTableInput.trim();
    if (!cleanTable) {
      setOrderError('Please enter your table number before placing the order.');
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

  return (
    <BottomSheet
      open={open}
      onClose={() => {
        setConfirmation(null);
        setClosedOrderNumber(null);
        setOrderError(null);
        setCloseError(null);
        onClose();
      }}
      title={tableNumber ? `Meal Shortlist · ${tableNumber}` : 'Your Meal Shortlist'}
    >
      <div className="space-y-4">
        {confirmation && (
          <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-4 space-y-1.5">
            <div className="flex items-center gap-2 font-semibold text-sm text-[var(--palate-ink)]">
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              Order Sent to Kitchen · {confirmation.orderNumber}
            </div>
            <p className="text-xs text-[var(--palate-ink-muted)]">
              {confirmation.tableNumber} · Total{' '}
              {formatMinorUnits(confirmation.totalMinor, confirmation.currency)}
            </p>
          </div>
        )}

        {closedOrderNumber && (
          <div className="rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/60 p-4 space-y-1">
            <div className="flex items-center gap-2 font-semibold text-sm text-[var(--palate-ink)]">
              <Lock className="h-4 w-4 text-[var(--palate-ink-muted)]" />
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
                <div className="text-xs font-semibold uppercase tracking-wide text-[var(--palate-accent)]">
                  Active Order · {activeOrder.order_number}
                </div>
                <p className="text-xs text-[var(--palate-ink-muted)]">
                  {activeOrder.table_number} ·{' '}
                  {formatMinorUnits(activeOrder.total_minor, activeOrder.currency)}
                </p>
              </div>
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

            {closeError && (
              <p className="text-xs text-[var(--palate-nonveg)]">{closeError}</p>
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
                        {item.specifications ? ` · ${item.specifications}` : ''}
                      </div>
                      {item.status === 'rejected' && item.rejection_reason && (
                        <div className="text-[11px] text-[var(--palate-nonveg)]">
                          Reason: {item.rejection_reason}
                        </div>
                      )}
                    </div>
                    <Badge className={`shrink-0 ${st.className}`}>
                      <StatusIcon className="h-3 w-3" />
                      {st.label}
                    </Badge>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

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
          <div className="py-6 text-center text-sm text-[var(--palate-ink-muted)]">
            {confirmation
              ? 'Your order has been sent to the kitchen. Feel free to browse and add more items.'
              : activeOrder && activeOrder.is_active
                ? 'Add more items anytime to append them to your active table order.'
                : 'Your shortlist is empty. Tap any dish to add it here while deciding.'}
          </div>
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

                {onPlaceOrder && (
                  <input
                    type="text"
                    placeholder="Special instructions for this item (optional)"
                    value={itemSpecs[entry.key] ?? ''}
                    onChange={(e) =>
                      setItemSpecs((prev) => ({ ...prev, [entry.key]: e.target.value }))
                    }
                    className="w-full rounded-lg border border-[var(--palate-border)] bg-[var(--palate-surface)] px-2.5 py-1.5 text-xs text-[var(--palate-ink)] placeholder:text-[var(--palate-ink-muted)]"
                  />
                )}
              </div>
            ))}

            {onPlaceOrder && (
              <div className="space-y-2 rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-3.5">
                <label className="block text-xs font-medium text-[var(--palate-ink)]">
                  Table Number
                  <input
                    type="text"
                    aria-label="Table Number"
                    placeholder="e.g., Table 4"
                    value={effectiveTableInput}
                    onChange={(e) => setTableInput(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/30 px-2.5 py-2 text-xs text-[var(--palate-ink)]"
                  />
                </label>
                <label className="block text-xs font-medium text-[var(--palate-ink)]">
                  Kitchen Notes (optional)
                  <input
                    type="text"
                    aria-label="Kitchen Notes"
                    placeholder="Spice level, allergies, or preparation notes"
                    value={customerNotes}
                    onChange={(e) => setCustomerNotes(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/30 px-2.5 py-2 text-xs text-[var(--palate-ink)]"
                  />
                </label>
                {orderError && (
                  <p className="text-xs text-[var(--palate-nonveg)]">{orderError}</p>
                )}
              </div>
            )}

            <div className="rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface-muted)]/50 p-4 space-y-1">
              <div className="flex items-center justify-between text-base font-semibold">
                <span>Estimated Meal Total</span>
                <span>
                  {formatMinorUnits(totalMinor, currency)}
                  {hasUnknown ? '+' : ''}
                </span>
              </div>
              <p className="text-xs text-[var(--palate-ink-muted)]">
                {onPlaceOrder
                  ? activeOrder && activeOrder.is_active
                    ? `These items will be added to your active order (${activeOrder.order_number}).`
                    : 'Sending your order notifies the kitchen directly.'
                  : 'Decision shortlist only — share your selections with your server to place an order.'}
              </p>
            </div>

            {onPlaceOrder && (
              <Button
                type="button"
                disabled={placing}
                onClick={() => void handlePlaceOrder()}
                className="w-full"
              >
                {placing ? 'Sending Order…' : 'Place Order'}
              </Button>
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
