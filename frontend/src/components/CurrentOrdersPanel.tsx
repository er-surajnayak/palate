'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Clock, Flame, Lock, WifiOff, XCircle } from 'lucide-react';
import {
  ApiError,
  apiFetch,
  streamAuthenticatedEvents,
  type OwnerOrderResponse,
} from '@/lib/api-client';
import { useToast } from '@/context/ToastContext';
import { formatMinorUnits } from '@/lib/customer/pricing';

function mergeOwnerOrder(
  prev: OwnerOrderResponse[],
  incoming: OwnerOrderResponse
): OwnerOrderResponse[] {
  const idx = prev.findIndex((o) => o.id === incoming.id);
  if (idx === -1) {
    return [incoming, ...prev].sort(
      (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
    );
  }
  if (incoming.version < prev[idx].version) {
    return prev;
  }
  const next = [...prev];
  next[idx] = incoming;
  return next;
}

function ownerStatusBadge(status: string): {
  label: string;
  className: string;
  Icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
} {
  switch (status) {
    case 'placed':
      return {
        label: 'Placed',
        className: 'bg-paprika/12 text-paprika-dark border-paprika/25',
        Icon: Clock,
      };
    case 'preparing':
      return {
        label: 'Preparing',
        className: 'bg-espresso text-porcelain border-espresso',
        Icon: Flame,
      };
    case 'kitchen_completed':
      return {
        label: 'Kitchen Completed',
        className: 'bg-herb/15 text-herb border-herb/30',
        Icon: CheckCircle2,
      };
    case 'closed':
      return {
        label: 'Closed',
        className: 'bg-oat text-espresso border-border',
        Icon: Lock,
      };
    case 'rejected':
      return {
        label: 'Rejected',
        className: 'bg-paprika/10 text-paprika-dark border-paprika/30',
        Icon: XCircle,
      };
    default:
      return {
        label: status,
        className: 'bg-oat text-espresso border-border',
        Icon: Clock,
      };
  }
}

function itemStatusLabel(status: string): string {
  switch (status) {
    case 'preparing':
      return 'Preparing';
    case 'completed':
      return 'Completed';
    case 'rejected':
      return 'Rejected';
    case 'pending':
    default:
      return 'Pending';
  }
}

export function CurrentOrdersPanel({ restaurantId }: { restaurantId?: string }) {
  const { notify } = useToast();
  const [orders, setOrders] = useState<OwnerOrderResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [connected, setConnected] = useState(false);
  const [closingOrderId, setClosingOrderId] = useState<string | null>(null);

  const fetchSnapshot = useCallback(async (restId: string) => {
    const data = await apiFetch<OwnerOrderResponse[]>(`/api/v1/restaurants/${restId}/orders`);
    setOrders(Array.isArray(data) ? data : []);
    setLoading(false);
  }, []);

  useEffect(() => {
    if (!restaurantId) return;

    let cancelled = false;
    let reconnectTimer: number | null = null;
    let attempt = 0;
    const controller = new AbortController();

    const connect = async () => {
      try {
        await fetchSnapshot(restaurantId);
      } catch {
        // Retry will recover
      }
      if (cancelled) return;

      try {
        setConnected(true);
        attempt = 0;
        await streamAuthenticatedEvents(
          `/api/v1/restaurants/${restaurantId}/orders/stream`,
          (eventName, payload) => {
            if (cancelled) return;
            if (eventName === 'snapshot' && payload && typeof payload === 'object') {
              const snap = (payload as { orders?: OwnerOrderResponse[] }).orders;
              setOrders(Array.isArray(snap) ? snap : []);
              setLoading(false);
            } else if (
              (eventName === 'order_created' || eventName === 'order_updated') &&
              payload &&
              typeof payload === 'object'
            ) {
              const ord = (payload as { order?: OwnerOrderResponse }).order;
              if (ord) {
                setOrders((prev) => mergeOwnerOrder(prev, ord));
              }
            }
          },
          controller.signal
        );
      } catch {
        // Network interruption — reconnect below
      } finally {
        if (!cancelled) {
          setConnected(false);
          attempt += 1;
          const delayMs = Math.min(10_000, 1_000 * 2 ** Math.min(attempt - 1, 3));
          reconnectTimer = window.setTimeout(() => {
            void connect();
          }, delayMs);
        }
      }
    };

    void connect();

    return () => {
      cancelled = true;
      controller.abort();
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }
    };
  }, [restaurantId, fetchSnapshot]);

  const handleCloseOrder = async (order: OwnerOrderResponse) => {
    if (!restaurantId) return;
    setClosingOrderId(order.id);
    try {
      const updated = await apiFetch<OwnerOrderResponse>(
        `/api/v1/restaurants/${restaurantId}/orders/${order.id}/close`,
        { method: 'POST' }
      );
      setOrders((prev) => mergeOwnerOrder(prev, updated));
      notify('success', `${order.order_number} closed`);
    } catch (err) {
      notify(
        'error',
        'Could not close order',
        err instanceof ApiError ? err.message : 'Please try again.'
      );
    } finally {
      setClosingOrderId(null);
    }
  };

  if (!restaurantId) return null;

  return (
    <section
      aria-labelledby="current-orders-heading"
      data-testid="owner-current-orders"
      className="rounded-3xl border border-border bg-surface p-6"
    >
      <div className="mb-4 flex items-center justify-between gap-3">
        <div>
          <h2
            id="current-orders-heading"
            className="font-display text-xl font-medium tracking-tight text-espresso"
          >
            Current Orders
          </h2>
          <p className="mt-0.5 text-xs text-text-muted">
            Live table orders synced with the Kitchen Display
          </p>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
            connected
              ? 'border-herb/30 bg-herb/10 text-herb'
              : 'border-border bg-oat text-espresso'
          }`}
        >
          {connected ? (
            <span className="h-2 w-2 rounded-full bg-herb" aria-hidden />
          ) : (
            <WifiOff className="h-3.5 w-3.5" aria-hidden />
          )}
          {connected ? 'Live' : 'Reconnecting…'}
        </span>
      </div>

      {loading ? (
        <div className="space-y-2.5" aria-busy="true">
          <div className="h-12 animate-pulse rounded-xl bg-oat/60" />
          <div className="h-12 animate-pulse rounded-xl bg-oat/50" />
        </div>
      ) : orders.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-border bg-porcelain/60 px-4 py-6 text-center text-sm text-text-muted">
          No customer orders placed yet. New orders and kitchen status updates appear here automatically.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs font-semibold uppercase tracking-wide text-text-muted">
                <th className="py-2.5 pr-4">Order</th>
                <th className="py-2.5 pr-4">Table</th>
                <th className="py-2.5 pr-4">Items</th>
                <th className="py-2.5 pr-4">Total</th>
                <th className="py-2.5 pr-4">Kitchen Status</th>
                <th className="py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/70">
              {orders.slice(0, 20).map((order) => {
                const badge = ownerStatusBadge(order.status);
                const StatusIcon = badge.Icon;
                const isOpen =
                  order.is_active &&
                  !order.closed_at &&
                  order.status !== 'closed' &&
                  order.status !== 'rejected';
                return (
                  <tr key={order.id} data-testid={`owner-order-${order.order_number}`} className="align-top">
                    <td className="py-3 pr-4 whitespace-nowrap">
                      <div className="font-bold text-espresso">{order.order_number}</div>
                      <div className="text-xs text-text-muted">
                        {new Date(order.created_at).toLocaleTimeString([], {
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                      </div>
                    </td>
                    <td className="py-3 pr-4 font-semibold text-espresso whitespace-nowrap">
                      {order.table_number}
                    </td>
                    <td className="py-3 pr-4">
                      <div className="space-y-1">
                        {order.items.map((it) => (
                          <div key={it.id} className="text-xs leading-5 text-espresso">
                            <span className="font-semibold">
                              {it.quantity}× {it.item_name}
                            </span>
                            {it.specifications ? ` (${it.specifications})` : ''}{' '}
                            <span className="text-text-muted">
                              ·{' '}
                              {new Date(it.created_at).toLocaleTimeString([], {
                                hour: '2-digit',
                                minute: '2-digit',
                              })}{' '}
                              · {itemStatusLabel(it.status)}
                            </span>
                          </div>
                        ))}
                        {order.customer_notes && (
                          <div className="text-xs font-medium text-text-muted">
                            Notes: {order.customer_notes}
                          </div>
                        )}
                      </div>
                    </td>
                    <td className="py-3 pr-4 font-semibold text-espresso whitespace-nowrap tabular-nums">
                      {formatMinorUnits(order.total_minor, order.currency)}
                    </td>
                    <td className="py-3 pr-4 whitespace-nowrap">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${badge.className}`}
                      >
                        <StatusIcon className="h-3 w-3" aria-hidden />
                        {badge.label}
                      </span>
                      {order.status === 'kitchen_completed' && (
                        <div className="mt-1 text-xs text-text-muted">Ready for handoff</div>
                      )}
                      {order.status === 'closed' && order.closed_by && (
                        <div className="mt-1 text-xs text-text-muted">
                          Closed by {order.closed_by}
                        </div>
                      )}
                      {order.status === 'rejected' && order.rejection_reason && (
                        <div className="mt-1 text-xs font-medium text-paprika-dark">
                          {order.rejection_reason}
                        </div>
                      )}
                    </td>
                    <td className="py-3 text-right whitespace-nowrap">
                      {isOpen && (
                        <button
                          type="button"
                          disabled={closingOrderId === order.id}
                          onClick={() => void handleCloseOrder(order)}
                          className="inline-flex min-h-9 items-center rounded-full border border-border bg-porcelain px-3.5 text-xs font-semibold text-espresso transition hover:border-espresso hover:bg-oat disabled:opacity-60"
                        >
                          {closingOrderId === order.id ? 'Closing…' : 'Close Order'}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
