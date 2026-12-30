'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  AlertCircle,
  CheckCircle2,
  ChefHat,
  Flame,
  Inbox,
  LogOut,
  RefreshCw,
  Store,
  Volume2,
  VolumeX,
  WifiOff,
  X,
  XCircle,
} from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import {
  ApiError,
  apiFetch,
  streamAuthenticatedEvents,
  type ChefOrderItemResponse,
  type ChefOrderResponse,
} from '@/lib/api-client';
import {
  isOrderSoundEnabled,
  isOrderSoundUnlocked,
  playNewOrderSound,
  setOrderSoundEnabled,
  unlockOrderSound,
} from '@/lib/order-sound';
import { KitchenOrderCard } from './KitchenOrderCard';
import { RejectOrderModal } from './RejectOrderModal';
import { KotPrintModal } from '@/components/kitchen/KotPrintModal';
import { ChefSoldOutPanel } from '@/components/chef/ChefSoldOutPanel';
import './kitchen.css';

type KitchenTab = 'active' | 'completed' | 'rejected';

interface KitchenToast {
  id: string;
  kind: 'info' | 'success' | 'warning' | 'error';
  title: string;
  subtitle?: string;
}

const TAB_ORDER: KitchenTab[] = ['active', 'completed', 'rejected'];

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

export default function ChefDashboardPage() {
  const router = useRouter();
  const { ready, user, isChef, chefRestaurants, logout } = useAuth();

  const [selectedRestId, setSelectedRestId] = useState<string>('');
  const [activeTab, setActiveTab] = useState<KitchenTab>('active');
  const [orders, setOrders] = useState<ChefOrderResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);
  const [busyItemId, setBusyItemId] = useState<string | null>(null);
  const [rejectTarget, setRejectTarget] = useState<ChefOrderResponse | null>(null);
  const [rejectItemTarget, setRejectItemTarget] = useState<ChefOrderItemResponse | null>(null);
  const [rejectReason, setRejectReason] = useState('');
  const [kotOrder, setKotOrder] = useState<ChefOrderResponse | null>(null);
  const [toasts, setToasts] = useState<KitchenToast[]>([]);
  const [nowMs, setNowMs] = useState<number>(0);
  // K12 new-order sound: preference (persisted) + browser audio unlock state.
  const [soundEnabled, setSoundEnabled] = useState(true);
  const [soundUnlocked, setSoundUnlocked] = useState(false);
  const knownOrderIdsRef = useRef<Set<string>>(new Set());
  const soundSeededRef = useRef(false);
  const toastTimersRef = useRef<number[]>([]);
  const tabRefs = useRef<Partial<Record<KitchenTab, HTMLButtonElement | null>>>({});

  const pushToast = useCallback((kind: KitchenToast['kind'], title: string, subtitle?: string) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev, { id, kind, title, subtitle }]);
    const timer = window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 5000);
    toastTimersRef.current.push(timer);
  }, []);

  useEffect(() => {
    const timers = toastTimersRef.current;
    return () => {
      timers.forEach((timer) => window.clearTimeout(timer));
    };
  }, []);

  // Load persisted sound preference after mount (localStorage is client-only).
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSoundEnabled(isOrderSoundEnabled());
      setSoundUnlocked(isOrderSoundUnlocked());
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  // Browsers require a user gesture before audio can play: unlock on the
  // first tap/click/keypress anywhere on the KDS while sound is enabled.
  useEffect(() => {
    if (!soundEnabled || soundUnlocked) return;
    const unlock = (event: Event) => {
      // The toggle handles its own gesture (enable + confirmation chime);
      // unlocking here first would make its click read as a mute.
      if (
        event.target instanceof Element &&
        event.target.closest('[data-testid="kitchen-sound-toggle"]')
      ) {
        return;
      }
      void unlockOrderSound().then((unlocked) => {
        if (unlocked) setSoundUnlocked(true);
      });
    };
    window.addEventListener('pointerdown', unlock);
    window.addEventListener('keydown', unlock);
    return () => {
      window.removeEventListener('pointerdown', unlock);
      window.removeEventListener('keydown', unlock);
    };
  }, [soundEnabled, soundUnlocked]);

  const handleSoundToggle = async () => {
    if (soundEnabled && soundUnlocked) {
      // Sound is live -> mute.
      setOrderSoundEnabled(false);
      setSoundEnabled(false);
      return;
    }
    // Muted, or enabled but not yet unlocked -> enable + unlock in this
    // gesture, then play a confirmation chime.
    setOrderSoundEnabled(true);
    setSoundEnabled(true);
    const unlocked = await unlockOrderSound();
    setSoundUnlocked(unlocked);
    if (unlocked) {
      playNewOrderSound();
    }
  };

  useEffect(() => {
    const initial = window.setTimeout(() => {
      setNowMs(Date.now());
    }, 0);
    const interval = window.setInterval(() => {
      setNowMs(Date.now());
    }, 30_000);
    return () => {
      window.clearTimeout(initial);
      window.clearInterval(interval);
    };
  }, []);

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
    // K12: seed known order ids from snapshots so existing orders never chime;
    // only genuinely new order_created events do.
    data.forEach((order) => knownOrderIdsRef.current.add(order.id));
    soundSeededRef.current = true;
    setOrders(data);
    setLoadError(null);
    setLoading(false);
  }, []);

  const handleRestaurantChange = (nextRestId: string) => {
    if (nextRestId === activeRestId) return;
    setSelectedRestId(nextRestId);
    knownOrderIdsRef.current = new Set();
    soundSeededRef.current = false;
    setOrders([]);
    setLoading(true);
    setLoadError(null);
    setConnected(false);
  };

  useEffect(() => {
    if (!ready || !isChef || !activeRestId) {
      return;
    }

    let cancelled = false;
    let hasSnapshot = false;
    let reconnectTimer: number | null = null;
    let attempt = 0;
    const controller = new AbortController();

    const connect = async () => {
      try {
        await fetchSnapshot(activeRestId);
        hasSnapshot = true;
      } catch (err) {
        if (!cancelled && !hasSnapshot) {
          setLoadError(
            err instanceof ApiError
              ? err.message
              : 'Unable to load kitchen orders. Retrying connection…'
          );
          setLoading(false);
        }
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
              hasSnapshot = true;
              // K12: snapshot orders (incl. reconnect catch-up) never chime.
              snap.forEach((order) => knownOrderIdsRef.current.add(order.id));
              soundSeededRef.current = true;
              setOrders(snap);
              setLoadError(null);
              setLoading(false);
            } else if (
              (eventName === 'order_created' || eventName === 'order_updated') &&
              payload &&
              typeof payload === 'object'
            ) {
              const ord = (payload as { order?: ChefOrderResponse }).order;
              if (ord) {
                hasSnapshot = true;
                // K12: chime once per genuinely new order. order_updated and
                // duplicate/replayed order_created events stay silent.
                const isNewOrder = !knownOrderIdsRef.current.has(ord.id);
                knownOrderIdsRef.current.add(ord.id);
                if (eventName === 'order_created' && isNewOrder && soundSeededRef.current) {
                  playNewOrderSound();
                }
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
        pushToast('info', `${order.order_number} marked Preparing`);
      } else if (action === 'complete') {
        pushToast('success', `${order.order_number} kitchen preparation completed`);
      } else {
        pushToast('warning', `${order.order_number} rejected`);
      }
    } catch (err) {
      pushToast(
        'error',
        'Could not update order',
        err instanceof ApiError ? err.message : 'Please try again.'
      );
      void fetchSnapshot(activeRestId).catch(() => {});
    } finally {
      setBusyOrderId(null);
      setRejectTarget(null);
      setRejectItemTarget(null);
      setRejectReason('');
    }
  };

  const handleItemAction = async (
    order: ChefOrderResponse,
    item: ChefOrderItemResponse,
    action: 'preparing' | 'complete' | 'reject',
    rejectionReason?: string
  ) => {
    if (!activeRestId) return;
    setBusyItemId(item.id);
    try {
      const updated = await apiFetch<ChefOrderResponse>(
        `/api/v1/chef/restaurants/${activeRestId}/orders/${order.id}/items/${item.id}/status`,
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
        pushToast('info', `${item.item_name} marked Preparing`);
      } else if (action === 'complete') {
        pushToast('success', `${item.item_name} marked Completed`);
      } else {
        pushToast('warning', `${item.item_name} rejected`);
      }
    } catch (err) {
      pushToast(
        'error',
        'Could not update item',
        err instanceof ApiError ? err.message : 'Please try again.'
      );
      void fetchSnapshot(activeRestId).catch(() => {});
    } finally {
      setBusyItemId(null);
      setRejectTarget(null);
      setRejectItemTarget(null);
      setRejectReason('');
    }
  };

  const handleRetry = () => {
    if (!activeRestId) return;
    setLoading(true);
    setLoadError(null);
    void fetchSnapshot(activeRestId).catch((err) => {
      setLoadError(
        err instanceof ApiError
          ? err.message
          : 'Unable to load kitchen orders. Please try again.'
      );
      setLoading(false);
    });
  };

  const handleTabKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>, tab: KitchenTab) => {
    const currentIndex = TAB_ORDER.indexOf(tab);
    let nextIndex = -1;
    if (event.key === 'ArrowRight') {
      nextIndex = (currentIndex + 1) % TAB_ORDER.length;
    } else if (event.key === 'ArrowLeft') {
      nextIndex = (currentIndex - 1 + TAB_ORDER.length) % TAB_ORDER.length;
    } else if (event.key === 'Home') {
      nextIndex = 0;
    } else if (event.key === 'End') {
      nextIndex = TAB_ORDER.length - 1;
    }
    if (nextIndex !== -1) {
      event.preventDefault();
      const nextTab = TAB_ORDER[nextIndex];
      setActiveTab(nextTab);
      tabRefs.current[nextTab]?.focus();
    }
  };

  const activeOrders = useMemo(
    () => orders.filter((o) => o.status === 'placed' || o.status === 'preparing'),
    [orders]
  );
  const completedOrders = useMemo(
    () => orders.filter((o) => o.status === 'kitchen_completed' || o.status === 'closed'),
    [orders]
  );
  const rejectedOrders = useMemo(
    () => orders.filter((o) => o.status === 'rejected'),
    [orders]
  );

  if (!ready || !user || !isChef) {
    return (
      <div className="palate-kds">
        <main className="palate-kds-main" aria-busy="true" aria-label="Loading Kitchen Display">
          <div className="palate-kds-grid">
            {[0, 1, 2].map((idx) => (
              <div key={idx} className="palate-kds-skeleton-card">
                <div className="palate-kds-skeleton-bar palate-kds-skeleton-bar--lg" />
                <div className="palate-kds-skeleton-bar palate-kds-skeleton-bar--sm" />
                <div className="palate-kds-skeleton-block" />
                <div className="palate-kds-skeleton-block" />
              </div>
            ))}
          </div>
        </main>
      </div>
    );
  }

  const visibleOrders =
    activeTab === 'active'
      ? activeOrders
      : activeTab === 'completed'
        ? completedOrders
        : rejectedOrders;

  const renderEmptyState = () => {
    if (activeTab === 'active') {
      return (
        <div className="palate-kds-empty">
          <div className="palate-kds-empty-icon">
            <Inbox size={24} strokeWidth={1.8} aria-hidden />
          </div>
          <h2 className="palate-kds-empty-title">No active orders</h2>
          <p className="palate-kds-empty-text">
            Waiting for incoming customer orders. New orders will appear here automatically.
          </p>
        </div>
      );
    }
    if (activeTab === 'completed') {
      return (
        <div className="palate-kds-empty">
          <div className="palate-kds-empty-icon">
            <CheckCircle2 size={24} strokeWidth={1.8} aria-hidden />
          </div>
          <h2 className="palate-kds-empty-title">No completed orders</h2>
          <p className="palate-kds-empty-text">No completed kitchen orders yet.</p>
        </div>
      );
    }
    return (
      <div className="palate-kds-empty">
        <div className="palate-kds-empty-icon">
          <XCircle size={24} strokeWidth={1.8} aria-hidden />
        </div>
        <h2 className="palate-kds-empty-title">No rejected orders</h2>
        <p className="palate-kds-empty-text">No rejected orders.</p>
      </div>
    );
  };

  return (
    <div className="palate-kds">
      <header className="palate-kds-header" aria-label="Palate Kitchen Display System">
        <div className="palate-kds-header-inner">
          <div className="palate-kds-brand">
            <span className="palate-kds-wordmark">palate.</span>
            <span className="palate-kds-divider" aria-hidden="true" />
            <span className="palate-kds-subtitle">Kitchen Display</span>
            <span className="palate-kds-role-pill">
              <ChefHat size={13} strokeWidth={2.2} aria-hidden />
              KITCHEN MANAGER
            </span>
          </div>

          <div className="palate-kds-header-controls">
            <span
              className={`palate-kds-conn-pill ${
                connected ? 'palate-kds-conn-pill--live' : 'palate-kds-conn-pill--reconnecting'
              }`}
              role="status"
              aria-live="polite"
            >
              {connected ? (
                <span className="palate-kds-conn-dot" aria-hidden="true" />
              ) : (
                <WifiOff size={14} strokeWidth={2.2} aria-hidden />
              )}
              {connected ? 'Live' : 'Reconnecting…'}
            </span>

            {chefRestaurants.length === 1 && (
              <span
                className="inline-flex items-center gap-1.5 rounded-full border border-border bg-oat/55 px-3 py-1 text-xs font-semibold text-espresso"
                title="Assigned restaurant"
              >
                <Store size={14} strokeWidth={2} className="text-text-muted" aria-hidden />
                {chefRestaurants[0].name}
              </span>
            )}

            {chefRestaurants.length > 1 && (
              <div className="palate-kds-select-wrap">
                <Store size={15} strokeWidth={2} className="palate-kds-select-icon" aria-hidden />
                <select
                  id="chef-restaurant-select"
                  className="palate-kds-select"
                  aria-label="Restaurant"
                  value={activeRestId}
                  onChange={(event) => handleRestaurantChange(event.target.value)}
                >
                  {chefRestaurants.map((restaurant) => (
                    <option key={restaurant.id} value={restaurant.id}>
                      {restaurant.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <button
              type="button"
              data-testid="kitchen-sound-toggle"
              className={`palate-kds-sound-toggle${
                soundEnabled && !soundUnlocked ? ' palate-kds-sound-toggle--attention' : ''
              }`}
              aria-pressed={soundEnabled && soundUnlocked}
              aria-label={
                !soundEnabled
                  ? 'New order sound off. Tap to turn on'
                  : soundUnlocked
                    ? 'New order sound on. Tap to mute'
                    : 'Tap to enable new order sound'
              }
              title={
                !soundEnabled
                  ? 'New order sound is off'
                  : soundUnlocked
                    ? 'New order sound is on'
                    : 'Browser needs a tap before sound can play'
              }
              onClick={() => void handleSoundToggle()}
            >
              {soundEnabled && soundUnlocked ? (
                <Volume2 size={16} strokeWidth={2} aria-hidden />
              ) : (
                <VolumeX size={16} strokeWidth={2} aria-hidden />
              )}
              <span>
                {!soundEnabled
                  ? 'Sound off'
                  : soundUnlocked
                    ? 'Sound on'
                    : 'Tap to enable sound'}
              </span>
            </button>

            <button
              type="button"
              className="palate-kds-signout"
              aria-label="Sign out"
              onClick={() => {
                logout();
                router.push('/chef/login');
              }}
            >
              <LogOut size={16} strokeWidth={2} aria-hidden />
              <span>Sign out</span>
            </button>
          </div>
        </div>
      </header>

      <main className="palate-kds-main">
        <div className="palate-kds-titlebar">
          <div>
            <h1 className="palate-kds-title">Kitchen Orders</h1>
            <p className="palate-kds-summary">
              {activeOrders.length} active · {completedOrders.length} completed ·{' '}
              {rejectedOrders.length} rejected
            </p>
          </div>
        </div>

        {chefRestaurants.length > 0 && !connected && !loading && !loadError && (
          <div className="palate-kds-banner" role="status" aria-live="polite">
            <div className="palate-kds-banner-body">
              <WifiOff size={18} strokeWidth={2.2} aria-hidden />
              <span>Connection interrupted. Reconnecting to live kitchen orders…</span>
            </div>
            <button type="button" className="palate-kds-banner-btn" onClick={handleRetry}>
              <RefreshCw size={15} strokeWidth={2.2} aria-hidden />
              Refresh
            </button>
          </div>
        )}

        {chefRestaurants.length === 0 ? (
          <div className="palate-kds-empty" role="status">
            <div className="palate-kds-empty-icon">
              <Store size={24} strokeWidth={1.8} aria-hidden />
            </div>
            <h2 className="palate-kds-empty-title">No restaurant assigned</h2>
            <p className="palate-kds-empty-text">
              Ask your restaurant manager to add your Kitchen Manager account in Staff.
            </p>
          </div>
        ) : loading ? (
          <div className="palate-kds-grid" aria-busy="true" aria-label="Loading orders">
            {[0, 1, 2].map((idx) => (
              <div key={idx} className="palate-kds-skeleton-card">
                <div className="palate-kds-skeleton-bar palate-kds-skeleton-bar--lg" />
                <div className="palate-kds-skeleton-bar palate-kds-skeleton-bar--sm" />
                <div className="palate-kds-skeleton-block" />
                <div className="palate-kds-skeleton-block" />
              </div>
            ))}
          </div>
        ) : loadError && orders.length === 0 ? (
          <div className="palate-kds-banner palate-kds-banner--error" role="alert">
            <div className="palate-kds-banner-body">
              <AlertCircle size={18} strokeWidth={2.2} aria-hidden />
              <span>{loadError}</span>
            </div>
            <button type="button" className="palate-kds-banner-btn" onClick={handleRetry}>
              <RefreshCw size={15} strokeWidth={2.2} aria-hidden />
              Retry
            </button>
          </div>
        ) : (
          <>
            <div className="palate-kds-tablist" role="tablist" aria-label="Kitchen order views">
              <button
                ref={(el) => {
                  tabRefs.current.active = el;
                }}
                id="kds-tab-active"
                type="button"
                role="tab"
                className="palate-kds-tab"
                aria-selected={activeTab === 'active'}
                aria-controls="kds-panel-active"
                tabIndex={activeTab === 'active' ? 0 : -1}
                onClick={() => setActiveTab('active')}
                onKeyDown={(event) => handleTabKeyDown(event, 'active')}
              >
                <span>Active Orders</span>
                <span className="palate-kds-tab-count palate-kds-tab-count--active">
                  {activeOrders.length}
                </span>
              </button>

              <button
                ref={(el) => {
                  tabRefs.current.completed = el;
                }}
                id="kds-tab-completed"
                type="button"
                role="tab"
                className="palate-kds-tab"
                aria-selected={activeTab === 'completed'}
                aria-controls="kds-panel-completed"
                tabIndex={activeTab === 'completed' ? 0 : -1}
                onClick={() => setActiveTab('completed')}
                onKeyDown={(event) => handleTabKeyDown(event, 'completed')}
              >
                <span>Completed</span>
                <span className="palate-kds-tab-count palate-kds-tab-count--completed">
                  {completedOrders.length}
                </span>
              </button>

              <button
                ref={(el) => {
                  tabRefs.current.rejected = el;
                }}
                id="kds-tab-rejected"
                type="button"
                role="tab"
                className="palate-kds-tab"
                aria-selected={activeTab === 'rejected'}
                aria-controls="kds-panel-rejected"
                tabIndex={activeTab === 'rejected' ? 0 : -1}
                onClick={() => setActiveTab('rejected')}
                onKeyDown={(event) => handleTabKeyDown(event, 'rejected')}
              >
                <span>Rejected</span>
                <span className="palate-kds-tab-count">{rejectedOrders.length}</span>
              </button>
            </div>

            <div
              id={`kds-panel-${activeTab}`}
              role="tabpanel"
              aria-labelledby={`kds-tab-${activeTab}`}
            >
              {visibleOrders.length === 0 ? (
                renderEmptyState()
              ) : (
                <div className="palate-kds-grid">
                  {visibleOrders.map((order) => (
                    <KitchenOrderCard
                      key={order.id}
                      order={order}
                      showActions={activeTab === 'active'}
                      isBusy={busyOrderId === order.id}
                      busyItemId={busyItemId}
                      nowMs={nowMs}
                      onPreparing={(target) => void handleAction(target, 'preparing')}
                      onComplete={(target) => void handleAction(target, 'complete')}
                      onRequestReject={(target) => {
                        setRejectTarget(target);
                        setRejectItemTarget(null);
                        setRejectReason('');
                      }}
                      onItemPreparing={(target, item) =>
                        void handleItemAction(target, item, 'preparing')
                      }
                      onItemComplete={(target, item) =>
                        void handleItemAction(target, item, 'complete')
                      }
                      onRequestItemReject={(target, item) => {
                        setRejectTarget(target);
                        setRejectItemTarget(item);
                        setRejectReason('');
                      }}
                      onPrintKot={(target) => setKotOrder(target)}
                    />
                  ))}
                </div>
              )}
            </div>
          </>
        )}
        {chefRestaurants.length > 0 && activeRestId && (
          <ChefSoldOutPanel
            key={activeRestId}
            restaurantId={activeRestId}
            onNotify={(kind, title, subtitle) => pushToast(kind, title, subtitle)}
          />
        )}
      </main>

      <RejectOrderModal
        order={rejectTarget}
        item={rejectItemTarget}
        reason={rejectReason}
        isBusy={
          rejectTarget !== null &&
          (busyOrderId === rejectTarget.id ||
            (rejectItemTarget !== null && busyItemId === rejectItemTarget.id))
        }
        onReasonChange={setRejectReason}
        onClose={() => {
          setRejectTarget(null);
          setRejectItemTarget(null);
          setRejectReason('');
        }}
        onConfirm={() => {
          if (rejectTarget && rejectItemTarget) {
            void handleItemAction(rejectTarget, rejectItemTarget, 'reject', rejectReason);
          } else if (rejectTarget) {
            void handleAction(rejectTarget, 'reject', rejectReason);
          }
        }}
      />

      <KotPrintModal
        order={kotOrder}
        restaurantName={chefRestaurants.find((r) => r.id === activeRestId)?.name}
        pdfPath={kotOrder ? `/api/v1/chef/restaurants/${activeRestId}/orders/${kotOrder.id}/kot.pdf` : ''}
        onClose={() => setKotOrder(null)}
      />

      {toasts.length > 0 && (
        <div className="palate-kds-toasts" aria-live="polite" aria-relevant="additions">
          {toasts.map((toast) => (
            <div key={toast.id} className={`palate-kds-toast palate-kds-toast--${toast.kind}`}>
              {toast.kind === 'success' ? (
                <CheckCircle2 size={18} strokeWidth={2.2} aria-hidden />
              ) : toast.kind === 'info' ? (
                <Flame size={18} strokeWidth={2.2} aria-hidden />
              ) : (
                <AlertCircle size={18} strokeWidth={2.2} aria-hidden />
              )}
              <div className="palate-kds-toast-content">
                <div className="palate-kds-toast-title">{toast.title}</div>
                {toast.subtitle && (
                  <div className="palate-kds-toast-subtitle">{toast.subtitle}</div>
                )}
              </div>
              <button
                type="button"
                className="palate-kds-toast-close"
                aria-label="Dismiss notification"
                onClick={() => setToasts((prev) => prev.filter((item) => item.id !== toast.id))}
              >
                <X size={16} strokeWidth={2} aria-hidden />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
