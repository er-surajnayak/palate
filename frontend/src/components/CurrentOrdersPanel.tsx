'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  SkeletonText,
  StructuredListBody,
  StructuredListCell,
  StructuredListHead,
  StructuredListRow,
  StructuredListWrapper,
  Tag,
  Tile,
} from '@carbon/react';
import {
  apiFetch,
  streamAuthenticatedEvents,
  type OwnerOrderResponse,
} from '@/lib/api-client';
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

function ownerStatusTag(status: string): {
  label: string;
  type: 'blue' | 'magenta' | 'green' | 'red' | 'gray';
} {
  switch (status) {
    case 'placed':
      return { label: 'Placed', type: 'blue' };
    case 'preparing':
      return { label: 'Preparing', type: 'magenta' };
    case 'kitchen_completed':
      return { label: 'Kitchen Completed', type: 'green' };
    case 'rejected':
      return { label: 'Rejected', type: 'red' };
    default:
      return { label: status, type: 'gray' };
  }
}

export function CurrentOrdersPanel({ restaurantId }: { restaurantId?: string }) {
  const [orders, setOrders] = useState<OwnerOrderResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [connected, setConnected] = useState(false);

  const fetchSnapshot = useCallback(async (restId: string) => {
    const data = await apiFetch<OwnerOrderResponse[]>(`/api/v1/restaurants/${restId}/orders`);
    setOrders(data);
    setLoading(false);
  }, []);

  useEffect(() => {
    if (!restaurantId) {
      return;
    }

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
              const snap = (payload as { orders?: OwnerOrderResponse[] }).orders ?? [];
              setOrders(snap);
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

  if (!restaurantId) return null;

  return (
    <Tile style={{ marginBottom: '1.5rem' }} data-testid="owner-current-orders">
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: '1rem',
        }}
      >
        <h2 className="cds--type-productive-heading-02">Current Orders</h2>
        <Tag size="sm" type={connected ? 'green' : 'warm-gray'}>
          {connected ? 'Live' : 'Reconnecting…'}
        </Tag>
      </div>

      {loading ? (
        <SkeletonText paragraph lineCount={3} />
      ) : orders.length === 0 ? (
        <p className="cds--type-body-01" style={{ color: 'var(--cds-text-secondary)' }}>
          No customer orders placed yet. New orders and kitchen status updates appear here automatically.
        </p>
      ) : (
        <StructuredListWrapper isCondensed>
          <StructuredListHead>
            <StructuredListRow head>
              <StructuredListCell head>Order</StructuredListCell>
              <StructuredListCell head>Table</StructuredListCell>
              <StructuredListCell head>Items</StructuredListCell>
              <StructuredListCell head>Total</StructuredListCell>
              <StructuredListCell head>Kitchen Status</StructuredListCell>
            </StructuredListRow>
          </StructuredListHead>
          <StructuredListBody>
            {orders.slice(0, 20).map((order) => {
              const badge = ownerStatusTag(order.status);
              return (
                <StructuredListRow key={order.id} data-testid={`owner-order-${order.order_number}`}>
                  <StructuredListCell>
                    <strong>{order.order_number}</strong>
                    <div className="cds--type-helper-text-01">
                      {new Date(order.created_at).toLocaleTimeString([], {
                        hour: '2-digit',
                        minute: '2-digit',
                      })}
                    </div>
                  </StructuredListCell>
                  <StructuredListCell>{order.table_number}</StructuredListCell>
                  <StructuredListCell>
                    {order.items.map((it) => (
                      <div key={it.id} className="cds--type-body-compact-01">
                        {it.quantity}× {it.item_name}
                        {it.specifications ? ` (${it.specifications})` : ''}
                      </div>
                    ))}
                    {order.customer_notes && (
                      <div className="cds--type-helper-text-01">
                        Notes: {order.customer_notes}
                      </div>
                    )}
                  </StructuredListCell>
                  <StructuredListCell>
                    {formatMinorUnits(order.total_minor, order.currency)}
                  </StructuredListCell>
                  <StructuredListCell>
                    <Tag size="sm" type={badge.type}>
                      {badge.label}
                    </Tag>
                    {order.status === 'kitchen_completed' && (
                      <div className="cds--type-helper-text-01">
                        Ready for owner handoff
                      </div>
                    )}
                    {order.status === 'rejected' && order.rejection_reason && (
                      <div className="cds--type-helper-text-01" style={{ color: 'var(--cds-support-error)' }}>
                        {order.rejection_reason}
                      </div>
                    )}
                  </StructuredListCell>
                </StructuredListRow>
              );
            })}
          </StructuredListBody>
        </StructuredListWrapper>
      )}
    </Tile>
  );
}
