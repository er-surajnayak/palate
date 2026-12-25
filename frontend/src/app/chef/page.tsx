'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  Button,
  Header,
  HeaderGlobalAction,
  HeaderGlobalBar,
  HeaderName,
  InlineNotification,
  Modal,
  Select,
  SelectItem,
  SkeletonText,
  Stack,
  Tab,
  TabList,
  TabPanel,
  TabPanels,
  Tabs,
  Tag,
  TextArea,
  Tile,
} from '@carbon/react';
import { Asleep, Checkmark, Close, Light, Logout, Time } from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { usePalateTheme } from '@/context/ThemeContext';
import { useToast } from '@/context/ToastContext';
import {
  ApiError,
  apiFetch,
  streamAuthenticatedEvents,
  type ChefOrderResponse,
} from '@/lib/api-client';

function mergeOrder(prev: ChefOrderResponse[], incoming: ChefOrderResponse): ChefOrderResponse[] {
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

function statusTag(status: string): { label: string; type: 'blue' | 'magenta' | 'green' | 'red' | 'gray' } {
  switch (status) {
    case 'placed':
      return { label: 'NEW ORDER', type: 'blue' };
    case 'preparing':
      return { label: 'PREPARING', type: 'magenta' };
    case 'kitchen_completed':
      return { label: 'COMPLETED', type: 'green' };
    case 'rejected':
      return { label: 'REJECTED', type: 'red' };
    default:
      return { label: status.toUpperCase(), type: 'gray' };
  }
}

export default function ChefDashboardPage() {
  const router = useRouter();
  const { ready, user, isChef, chefRestaurants, logout } = useAuth();
  const { theme, toggleTheme } = usePalateTheme();
  const { notify } = useToast();

  const [selectedRestId, setSelectedRestId] = useState<string>('');
  const [orders, setOrders] = useState<ChefOrderResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [connected, setConnected] = useState(false);
  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);
  const [rejectTarget, setRejectTarget] = useState<ChefOrderResponse | null>(null);
  const [rejectReason, setRejectReason] = useState('');

  useEffect(() => {
    if (!ready) return;
    if (!user) {
      router.replace('/chef/login');
    } else if (!isChef) {
      router.replace('/dashboard');
    }
  }, [ready, user, isChef, router]);

  const activeRestId = selectedRestId || chefRestaurants[0]?.id || '';

  const fetchSnapshot = useCallback(async (restId: string) => {
    const data = await apiFetch<ChefOrderResponse[]>(`/api/v1/chef/restaurants/${restId}/orders`);
    setOrders(data);
    setLoading(false);
  }, []);

  useEffect(() => {
    if (!ready || !isChef || !activeRestId) {
      return;
    }

    let cancelled = false;
    let reconnectTimer: number | null = null;
    let attempt = 0;
    const controller = new AbortController();

    const connect = async () => {
      try {
        await fetchSnapshot(activeRestId);
      } catch {
        // Stream retry will recover
      }
      if (cancelled) return;

      try {
        setConnected(true);
        attempt = 0;
        await streamAuthenticatedEvents(
          `/api/v1/chef/restaurants/${activeRestId}/orders/stream`,
          (eventName, payload) => {
            if (cancelled) return;
            if (eventName === 'snapshot' && payload && typeof payload === 'object') {
              const snap = (payload as { orders?: ChefOrderResponse[] }).orders ?? [];
              setOrders(snap);
              setLoading(false);
            } else if (
              (eventName === 'order_created' || eventName === 'order_updated') &&
              payload &&
              typeof payload === 'object'
            ) {
              const ord = (payload as { order?: ChefOrderResponse }).order;
              if (ord) {
                setOrders((prev) => mergeOrder(prev, ord));
              }
            }
          },
          controller.signal
        );
      } catch {
        // Disconnect or network interruption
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
  }, [ready, isChef, activeRestId, fetchSnapshot]);

  const handleAction = async (
    order: ChefOrderResponse,
    action: 'preparing' | 'complete' | 'reject',
    rejectionReason?: string
  ) => {
    if (!activeRestId) return;
    setBusyOrderId(order.id);
    try {
      const updated = await apiFetch<ChefOrderResponse>(
        `/api/v1/chef/restaurants/${activeRestId}/orders/${order.id}/status`,
        {
          method: 'POST',
          body: JSON.stringify({
            action,
            rejection_reason: rejectionReason?.trim() || undefined,
          }),
        }
      );
      setOrders((prev) => mergeOrder(prev, updated));
      if (action === 'preparing') {
        notify('info', `${order.order_number} marked Preparing`);
      } else if (action === 'complete') {
        notify('success', `${order.order_number} kitchen preparation completed`);
      } else {
        notify('warning', `${order.order_number} rejected`);
      }
    } catch (err) {
      notify(
        'error',
        'Could not update order',
        err instanceof ApiError ? err.message : 'Please try again.'
      );
      void fetchSnapshot(activeRestId).catch(() => {});
    } finally {
      setBusyOrderId(null);
      setRejectTarget(null);
      setRejectReason('');
    }
  };

  const activeOrders = useMemo(
    () => orders.filter((o) => o.status === 'placed' || o.status === 'preparing'),
    [orders]
  );
  const completedOrders = useMemo(
    () => orders.filter((o) => o.status === 'kitchen_completed'),
    [orders]
  );
  const rejectedOrders = useMemo(
    () => orders.filter((o) => o.status === 'rejected'),
    [orders]
  );

  if (!ready || !user || !isChef) {
    return (
      <div style={{ padding: '4rem 2rem' }}>
        <SkeletonText paragraph lineCount={4} />
      </div>
    );
  }

  const renderOrderCard = (order: ChefOrderResponse, showActions: boolean) => {
    const badge = statusTag(order.status);
    const isBusy = busyOrderId === order.id;

    return (
      <Tile
        key={order.id}
        data-testid={`chef-order-${order.order_number}`}
        style={{
          border:
            order.status === 'placed'
              ? '2px solid var(--cds-support-info)'
              : order.status === 'preparing'
                ? '2px solid var(--cds-support-warning)'
                : '1px solid var(--cds-border-subtle)',
          display: 'flex',
          flexDirection: 'column',
          gap: '1rem',
        }}
      >
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'flex-start',
            gap: '0.75rem',
            borderBottom: '1px solid var(--cds-border-subtle)',
            paddingBottom: '0.75rem',
          }}
        >
          <div>
            <div
              style={{
                fontSize: '1.5rem',
                fontWeight: 700,
                lineHeight: 1.2,
                color: 'var(--cds-text-primary)',
              }}
            >
              {order.table_number}
            </div>
            <div
              className="cds--type-code-01"
              style={{ color: 'var(--cds-text-secondary)', marginTop: '0.25rem' }}
            >
              {order.order_number} · {new Date(order.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
            </div>
          </div>
          <Tag type={badge.type} size="md">
            {badge.label}
          </Tag>
        </div>

        <Stack gap={3}>
          {order.items.map((item) => (
            <div
              key={item.id}
              style={{
                padding: '0.625rem 0.75rem',
                borderRadius: '4px',
                background: 'var(--cds-layer-02)',
                borderLeft: '3px solid var(--cds-border-strong)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'baseline', gap: '0.5rem' }}>
                <span style={{ fontWeight: 700, fontSize: '1.125rem' }}>
                  {item.quantity}×
                </span>
                <span style={{ fontWeight: 600, fontSize: '1.05rem' }}>
                  {item.item_name}
                </span>
              </div>
              {(item.variant_label || item.addon_labels.length > 0 || item.combo_labels.length > 0) && (
                <p
                  className="cds--type-body-compact-01"
                  style={{ color: 'var(--cds-text-secondary)', marginTop: '0.25rem', paddingLeft: '1.75rem' }}
                >
                  {[item.variant_label, ...item.addon_labels, ...item.combo_labels]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
              )}
              {item.specifications && (
                <p
                  style={{
                    marginTop: '0.375rem',
                    paddingLeft: '1.75rem',
                    fontSize: '0.9rem',
                    fontWeight: 500,
                    color: 'var(--cds-text-primary)',
                  }}
                >
                  Note: {item.specifications}
                </p>
              )}
            </div>
          ))}
        </Stack>

        {order.customer_notes && (
          <div
            style={{
              padding: '0.625rem 0.75rem',
              borderRadius: '4px',
              background: 'var(--cds-notification-background-warning, var(--cds-layer-02))',
              border: '1px solid var(--cds-support-warning)',
            }}
          >
            <strong className="cds--type-label-01">Customer Instructions</strong>
            <p className="cds--type-body-compact-01" style={{ marginTop: '0.25rem' }}>
              {order.customer_notes}
            </p>
          </div>
        )}

        {order.status === 'rejected' && order.rejection_reason && (
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-support-error)' }}>
            Reason: {order.rejection_reason}
          </p>
        )}

        {showActions && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
              gap: '0.5rem',
              marginTop: 'auto',
              paddingTop: '0.5rem',
            }}
          >
            <Button
              size="md"
              kind={order.status === 'preparing' ? 'tertiary' : 'secondary'}
              renderIcon={Time}
              disabled={isBusy || order.status === 'preparing'}
              onClick={() => handleAction(order, 'preparing')}
            >
              PREPARING
            </Button>
            <Button
              size="md"
              kind="primary"
              renderIcon={Checkmark}
              disabled={isBusy}
              onClick={() => handleAction(order, 'complete')}
            >
              COMPLETE
            </Button>
            <Button
              size="md"
              kind="danger--tertiary"
              renderIcon={Close}
              disabled={isBusy}
              onClick={() => {
                setRejectTarget(order);
                setRejectReason('');
              }}
            >
              REJECT
            </Button>
          </div>
        )}
      </Tile>
    );
  };

  return (
    <>
      <Header aria-label="Palate Kitchen Display System">
        <HeaderName prefix="Palate">Kitchen Display</HeaderName>
        <HeaderGlobalBar>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', paddingRight: '0.75rem' }}>
            <Tag type={connected ? 'green' : 'warm-gray'} size="sm">
              {connected ? 'Live' : 'Reconnecting…'}
            </Tag>
            <Tag type="teal" size="sm">
              CHEF
            </Tag>
          </div>
          <HeaderGlobalAction
            aria-label="Toggle light or dark theme"
            tooltipAlignment="end"
            onClick={toggleTheme}
          >
            {theme === 'g10' ? <Asleep size={20} /> : <Light size={20} />}
          </HeaderGlobalAction>
          <HeaderGlobalAction
            aria-label="Sign out"
            tooltipAlignment="end"
            onClick={() => {
              logout();
              router.push('/chef/login');
            }}
          >
            <Logout size={20} />
          </HeaderGlobalAction>
        </HeaderGlobalBar>
      </Header>

      <main
        style={{
          padding: '4.5rem 1.5rem 2rem',
          maxWidth: '1400px',
          margin: '0 auto',
          minHeight: '100vh',
          background: 'var(--cds-background)',
        }}
      >
        <Stack gap={5}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '1rem',
            }}
          >
            <div>
              <h1 className="cds--type-heading-04">Kitchen Orders</h1>
              <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
                {activeOrders.length} active · {completedOrders.length} completed · {rejectedOrders.length} rejected
              </p>
            </div>
            {chefRestaurants.length > 1 && (
              <div style={{ width: '16rem' }}>
                <Select
                  id="chef-restaurant-select"
                  labelText="Restaurant"
                  size="sm"
                  value={activeRestId}
                  onChange={(e) => setSelectedRestId(e.target.value)}
                >
                  {chefRestaurants.map((r) => (
                    <SelectItem key={r.id} value={r.id} text={r.name} />
                  ))}
                </Select>
              </div>
            )}
          </div>

          {chefRestaurants.length === 0 ? (
            <InlineNotification
              kind="info"
              lowContrast
              hideCloseButton
              title="No restaurant assigned"
              subtitle="Ask a restaurant administrator to assign your chef account to a kitchen."
            />
          ) : loading ? (
            <SkeletonText paragraph lineCount={5} />
          ) : (
            <Tabs>
              <TabList aria-label="Kitchen order views">
                <Tab>Active Orders ({activeOrders.length})</Tab>
                <Tab>Completed ({completedOrders.length})</Tab>
                <Tab>Rejected ({rejectedOrders.length})</Tab>
              </TabList>
              <TabPanels>
                <TabPanel>
                  {activeOrders.length === 0 ? (
                    <Tile style={{ padding: '2rem', textAlign: 'center' }}>
                      <p style={{ color: 'var(--cds-text-secondary)' }}>
                        Waiting for incoming customer orders. New orders will appear here automatically.
                      </p>
                    </Tile>
                  ) : (
                    <div
                      style={{
                        display: 'grid',
                        gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))',
                        gap: '1rem',
                        paddingTop: '0.5rem',
                      }}
                    >
                      {activeOrders.map((o) => renderOrderCard(o, true))}
                    </div>
                  )}
                </TabPanel>
                <TabPanel>
                  {completedOrders.length === 0 ? (
                    <Tile style={{ padding: '2rem', textAlign: 'center' }}>
                      <p style={{ color: 'var(--cds-text-secondary)' }}>No completed kitchen orders yet.</p>
                    </Tile>
                  ) : (
                    <div
                      style={{
                        display: 'grid',
                        gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))',
                        gap: '1rem',
                        paddingTop: '0.5rem',
                      }}
                    >
                      {completedOrders.map((o) => renderOrderCard(o, false))}
                    </div>
                  )}
                </TabPanel>
                <TabPanel>
                  {rejectedOrders.length === 0 ? (
                    <Tile style={{ padding: '2rem', textAlign: 'center' }}>
                      <p style={{ color: 'var(--cds-text-secondary)' }}>No rejected orders.</p>
                    </Tile>
                  ) : (
                    <div
                      style={{
                        display: 'grid',
                        gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))',
                        gap: '1rem',
                        paddingTop: '0.5rem',
                      }}
                    >
                      {rejectedOrders.map((o) => renderOrderCard(o, false))}
                    </div>
                  )}
                </TabPanel>
              </TabPanels>
            </Tabs>
          )}
        </Stack>
      </main>

      <Modal
        open={rejectTarget !== null}
        danger
        modalHeading={
          rejectTarget
            ? `Reject ${rejectTarget.order_number} (${rejectTarget.table_number})?`
            : 'Reject order?'
        }
        primaryButtonText="Confirm Reject"
        secondaryButtonText="Cancel"
        onRequestClose={() => {
          setRejectTarget(null);
          setRejectReason('');
        }}
        onRequestSubmit={() => {
          if (rejectTarget) {
            void handleAction(rejectTarget, 'reject', rejectReason);
          }
        }}
      >
        <Stack gap={4}>
          <p className="cds--type-body-01">
            The order will be marked as REJECTED and immediately visible on the Owner Dashboard. It will not be deleted.
          </p>
          <TextArea
            id="chef-reject-reason"
            labelText="Reason (optional)"
            placeholder="e.g., Out of paneer, kitchen closing shortly…"
            rows={2}
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
          />
        </Stack>
      </Modal>
    </>
  );
}
