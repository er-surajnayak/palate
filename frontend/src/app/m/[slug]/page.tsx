'use client';

import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import dynamic from 'next/dynamic';
import { useParams, useSearchParams } from 'next/navigation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  Mic,
  ReceiptText,
  RefreshCw,
  Search,
  ShoppingBag,
  SlidersHorizontal,
  Sparkles,
  Utensils,
  WifiOff,
  X,
} from 'lucide-react';
import {
  ApiError,
  apiFetch,
  streamPublicOrderEvents,
  type OwnerOrderResponse,
  type PublicOrderCreatePayload,
  type PublicTableResolutionResponse,
  type ReceiptDocumentResponse,
} from '@/lib/api-client';
import {
  calculateUnitPriceMinor,
  formatMinorUnits,
  getItemDisplayMinPriceMinor,
  reconcileShortlistWithMenu,
  type PublicMenuItem,
  type PublicMenuResponse,
  type ShortlistEntry,
} from '@/lib/customer/pricing';
import { readStoredSessionToken, type RecommendationCardData } from '@/lib/customer/ask-palate-api';
import { Badge, Button } from '@/components/customer/ui';
import { DietaryPill } from '@/components/customer/DishDetailSheet';
import { GuestServiceRequests } from '@/components/service-requests/GuestServiceRequests';

const DishDetailSheet = dynamic(
  () => import('@/components/customer/DishDetailSheet').then((m) => m.DishDetailSheet),
  { ssr: false }
);
const ShortlistSheet = dynamic(
  () => import('@/components/customer/ShortlistSheet').then((m) => m.ShortlistSheet),
  { ssr: false }
);
const GuestReceiptModal = dynamic(
  () => import('@/components/customer/GuestReceiptModal').then((m) => m.GuestReceiptModal),
  { ssr: false }
);
const AskPalateView = dynamic(
  () => import('@/components/customer/AskPalateView').then((m) => m.AskPalateView),
  {
    ssr: false,
    loading: () => (
      <div className="mx-auto max-w-2xl space-y-3 px-4 py-6">
        <div className="h-20 animate-pulse rounded-3xl bg-[var(--palate-surface-muted)]" />
        <div className="h-12 animate-pulse rounded-2xl bg-[var(--palate-surface-muted)]" />
      </div>
    ),
  }
);

interface CachedMenuEnvelope {
  menu: PublicMenuResponse;
  cachedAt: string;
}

const MENU_CACHE_TTL_MS = 24 * 60 * 60 * 1000;

function getCurrencyBudgetCapsMinor(currency: string): number[] {
  const code = currency.toUpperCase();
  if (code === 'INR') return [15000, 30000, 50000];
  if (code === 'JPY') return [1000, 2000, 4000];
  return [1000, 2000, 3500];
}

function readValidCachedEnvelope(key: string): CachedMenuEnvelope | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as CachedMenuEnvelope;
    const cachedMs = Date.parse(parsed.cachedAt);
    if (!Number.isFinite(cachedMs) || Date.now() - cachedMs > MENU_CACHE_TTL_MS) {
      localStorage.removeItem(key);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

const DIETARY_FILTERS = [
  { value: 'all', label: 'All' },
  { value: 'veg', label: 'Veg' },
  { value: 'non_veg', label: 'Non-Veg' },
  { value: 'egg', label: 'Egg' },
  { value: 'vegan', label: 'Vegan' },
  { value: 'jain', label: 'Jain' },
  { value: 'unknown', label: 'Unspecified' },
];

function DishCard({
  item,
  currency,
  onSelect,
}: {
  item: PublicMenuItem;
  currency: string;
  onSelect: (item: PublicMenuItem) => void;
}) {
  const minMinor = getItemDisplayMinPriceMinor(item, currency);
  const hasVariants = (item.price_variants ?? []).length > 0;
  const isUnavailable = item.availability === 'unavailable';

  return (
    <button
      type="button"
      onClick={() => onSelect(item)}
      className={`flex w-full gap-4 rounded-3xl md:flex-col md:gap-3 border border-[var(--palate-border)] bg-[var(--palate-surface)] p-3 text-left transition hover:border-[var(--palate-accent)]/60 active:scale-[0.99] ${
        isUnavailable ? 'opacity-65' : ''
      }`}
    >
      <div aria-hidden="true" className="flex h-24 w-24 shrink-0 items-center justify-center rounded-2xl bg-[var(--palate-surface-muted)] text-[var(--palate-veg)] sm:h-28 sm:w-28 md:h-28 md:w-full"><Utensils className="h-7 w-7 opacity-60" /></div>
      <div className="flex min-w-0 flex-1 flex-col justify-between gap-2">
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <DietaryPill dietaryType={item.dietary_type} />
            {item.is_combo && (
              <Badge className="bg-[var(--palate-accent)]/10 text-[var(--palate-accent)]">Combo</Badge>
            )}
            {isUnavailable && (
              <Badge className="bg-red-500/15 text-[var(--palate-nonveg)]">Unavailable</Badge>
            )}
            {item.availability === 'unknown' && (
              <Badge className="bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)]">
                Availability Unknown
              </Badge>
            )}
          </div>
          <h3 className="guest-display text-lg font-semibold leading-snug text-[var(--palate-ink)]">
            {item.name}
          </h3>
          {item.description && (
            <p className="line-clamp-2 text-xs leading-relaxed text-[var(--palate-ink-muted)]">
              {item.description}
            </p>
          )}
          <p className="text-[11px] text-[var(--palate-ink-muted)]">
            Allergens:{' '}
            {item.allergen_info.status === 'stated'
              ? (item.allergen_info.declared_allergens ?? []).join(', ')
              : item.allergen_info.status === 'none_declared'
              ? 'None declared'
              : 'Unknown (Ask staff)'}
          </p>
        </div>

        <div className="flex shrink-0 flex-col items-end justify-between text-right">
          <div className="text-sm font-bold text-[var(--palate-ink)]">
            {minMinor !== null
              ? `${hasVariants ? 'From ' : ''}${formatMinorUnits(minMinor, currency)}`
              : 'Price varies'}
          </div>
          {hasVariants && (
            <div className="mt-0.5 text-[11px] text-[var(--palate-ink-muted)]">
              {item.price_variants!.length} options
            </div>
          )}
          <span className="rounded-full bg-[var(--palate-accent)] px-3 py-1.5 text-xs font-bold text-white">{isUnavailable ? 'Details' : 'Add +'}</span>
        </div>
      </div>
    </button>
  );
}

function PublicMenuContent({
  slug,
  requestedMenuId,
  tableNumber,
  tableCode,
}: {
  slug: string;
  requestedMenuId: string | null;
  tableNumber: string | null;
  tableCode: string | null;
}) {
  const queryClient = useQueryClient();
  const menuCacheKey = `palate:menu-cache:${slug}:${requestedMenuId ?? 'default'}`;

  const [viewMode, setViewMode] = useState<'menu' | 'ask'>('menu');
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [isTablet, setIsTablet] = useState(false);
  const [excludedAllergens, setExcludedAllergens] = useState<string[]>([]);
  const [isOnline, setIsOnline] = useState(() =>
    typeof navigator !== 'undefined' ? navigator.onLine : true,
  );
  const [cachedEnvelope, setCachedEnvelope] = useState<CachedMenuEnvelope | null>(null);
  useEffect(() => {
    const media = window.matchMedia('(min-width: 768px)');
    const update = () => setIsTablet(media.matches);
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);

  useEffect(() => {
    if (!slug) return;
    let active = true;
    Promise.resolve().then(() => {
      if (!active) return;
      const env = readValidCachedEnvelope(menuCacheKey);
      if (env) setCachedEnvelope(env);
    });
    return () => {
      active = false;
    };
  }, [slug, menuCacheKey]);

  const tableResolutionQuery = useQuery({
    queryKey: ['public-table-resolve', slug, tableCode],
    enabled: Boolean(slug && tableCode),
    staleTime: 60_000,
    queryFn: ({ signal }) =>
      apiFetch<PublicTableResolutionResponse>(
        `/api/v1/public/restaurants/${slug}/tables/${encodeURIComponent(tableCode!)}`,
        { skipAuth: true, signal }
      ),
  });

  const resolvedTable = tableResolutionQuery.data;
  const cleanTableParam = tableNumber?.trim() || null;
  const formattedTableParam = cleanTableParam
    ? /^table\b/i.test(cleanTableParam)
      ? cleanTableParam
      : `Table ${cleanTableParam}`
    : null;
  const effectiveTableLabel =
    resolvedTable?.status === 'active'
      ? resolvedTable.table_name ?? formattedTableParam
      : formattedTableParam;
  const tableNotice =
    tableCode && resolvedTable && resolvedTable.status !== 'active'
      ? resolvedTable.status === 'invalid'
        ? 'Unrecognized table QR code — showing the general restaurant menu.'
        : `This table QR (${resolvedTable.table_name ?? tableCode}) is currently ${resolvedTable.status} — showing the live restaurant menu.`
      : null;

  const [search, setSearch] = useState('');
  const [dietaryFilter, setDietaryFilter] = useState('all');
  const [maxBudgetMinor, setMaxBudgetMinor] = useState<number | null>(null);
  const [availableOnly, setAvailableOnly] = useState(false);
  const [activeCategoryId, setActiveCategoryId] = useState<string>('all');

  const [selectedItem, setSelectedItem] = useState<PublicMenuItem | null>(null);
  const [shortlistOpen, setShortlistOpen] = useState(false);
  const [pendingAskPrompt, setPendingAskPrompt] = useState<string | null>(null);
  const [chatNotice, setChatNotice] = useState<string | null>(null);
  const [rawShortlist, setRawShortlist] = useState<ShortlistEntry[] | null>(null);

  const orderTokenKey = `palate:order-session:${slug}`;
  const orderMetaKey = `palate:order-meta:${slug}`;
  const orderReceiptKey = `palate:order-receipt:${slug}`;

  interface StoredOrderMeta {
    orderId: string;
    orderNumber: string;
    tableNumber: string;
  }

  interface StoredReceiptAuth {
    orderId: string;
    orderNumber: string;
    billNumber: string;
    token: string;
    orderClosed: boolean;
  }

  const [orderSessionToken, setOrderSessionToken] = useState<string | null>(() => {
    if (typeof window === 'undefined') return null;
    try {
      return sessionStorage.getItem(orderTokenKey);
    } catch {
      return null;
    }
  });

  const [activeOrderMeta, setActiveOrderMeta] = useState<StoredOrderMeta | null>(() => {
    if (typeof window === 'undefined') return null;
    try {
      const raw = sessionStorage.getItem(orderMetaKey);
      return raw ? (JSON.parse(raw) as StoredOrderMeta) : null;
    } catch {
      return null;
    }
  });

  const [receiptAuth, setReceiptAuth] = useState<StoredReceiptAuth | null>(() => {
    if (typeof window === 'undefined') return null;
    try {
      const raw = sessionStorage.getItem(orderReceiptKey);
      return raw ? (JSON.parse(raw) as StoredReceiptAuth) : null;
    } catch {
      return null;
    }
  });

  const [guestReceipt, setGuestReceipt] = useState<ReceiptDocumentResponse | null>(null);
  const [receiptModalOpen, setReceiptModalOpen] = useState(false);

  const autoOpenedBillIdRef = useRef<string | null>(null);
  const autoOpenedClosedOrderIdRef = useRef<string | null>(null);
  const activeOrderMetaRef = useRef<StoredOrderMeta | null>(activeOrderMeta);
  const inFlightReceiptRef = useRef<Map<string, Promise<ReceiptDocumentResponse | null>>>(new Map());

  useEffect(() => {
    activeOrderMetaRef.current = activeOrderMeta;
  }, [activeOrderMeta]);

  const saveOrderSessionToken = useCallback(
    (token: string | null) => {
      setOrderSessionToken(token);
      if (typeof window === 'undefined') return;
      try {
        if (token) {
          sessionStorage.setItem(orderTokenKey, token);
        } else {
          sessionStorage.removeItem(orderTokenKey);
        }
      } catch {
        // ignore storage quota errors
      }
    },
    [orderTokenKey]
  );

  const saveActiveOrderMeta = useCallback(
    (meta: StoredOrderMeta | null) => {
      activeOrderMetaRef.current = meta;
      setActiveOrderMeta(meta);
      if (typeof window === 'undefined') return;
      try {
        if (meta) {
          sessionStorage.setItem(orderMetaKey, JSON.stringify(meta));
        } else {
          sessionStorage.removeItem(orderMetaKey);
        }
      } catch {
        // ignore storage quota errors
      }
    },
    [orderMetaKey]
  );

  const saveReceiptAuth = useCallback(
    (auth: StoredReceiptAuth | null) => {
      setReceiptAuth(auth);
      if (typeof window === 'undefined') return;
      try {
        if (auth) {
          sessionStorage.setItem(orderReceiptKey, JSON.stringify(auth));
        } else {
          sessionStorage.removeItem(orderReceiptKey);
        }
      } catch {
        // ignore storage quota errors
      }
    },
    [orderReceiptKey]
  );

  const clearActiveSession = useCallback(
    (tokenUsed: string | null) => {
      if (tokenUsed) {
        queryClient.setQueryData(['public-active-order', slug, tokenUsed], null);
      }
      saveOrderSessionToken(null);
      saveActiveOrderMeta(null);
    },
    [queryClient, saveActiveOrderMeta, saveOrderSessionToken, slug]
  );

  const fetchAndPresentGuestReceipt = useCallback(
    async ({
      orderId,
      token,
      orderClosed,
      trigger,
    }: {
      orderId: string;
      token: string;
      orderClosed: boolean;
      trigger: 'order_closed' | 'bill_generated' | 'manual';
    }): Promise<ReceiptDocumentResponse | null> => {
      if (!slug || !orderId || !token) return null;

      const dedupeKey = `${orderId}:${orderClosed ? 'c' : 'o'}`;
      const existingPromise = inFlightReceiptRef.current.get(dedupeKey);
      let docPromise = existingPromise;
      if (!docPromise) {
        docPromise = apiFetch<ReceiptDocumentResponse>(
          `/api/v1/public/restaurants/${encodeURIComponent(slug)}/orders/${encodeURIComponent(orderId)}/receipt`,
          {
            skipAuth: true,
            headers: { 'X-Palate-Order-Session': token },
          }
        )
          .catch((err) => {
            if (err instanceof ApiError && (err.status === 401 || err.status === 403 || err.status === 404)) {
              if (orderClosed && (err.status === 401 || err.status === 403)) {
                clearActiveSession(token);
              }
              return null;
            }
            return null;
          })
          .finally(() => {
            inFlightReceiptRef.current.delete(dedupeKey);
          });
        inFlightReceiptRef.current.set(dedupeKey, docPromise);
      }

      const doc = await docPromise;
      if (!doc) return null;

      setGuestReceipt(doc);
      saveReceiptAuth({
        orderId,
        orderNumber: doc.order_number,
        billNumber: doc.bill_number,
        token,
        orderClosed,
      });

      if (orderClosed) {
        clearActiveSession(token);
        setShortlistOpen(false);
        autoOpenedBillIdRef.current = doc.bill_id;
        if (autoOpenedClosedOrderIdRef.current !== orderId || trigger === 'manual') {
          autoOpenedClosedOrderIdRef.current = orderId;
          setReceiptModalOpen(true);
        }
      } else if (trigger === 'bill_generated') {
        if (autoOpenedBillIdRef.current !== doc.bill_id) {
          autoOpenedBillIdRef.current = doc.bill_id;
          setShortlistOpen(false);
          setReceiptModalOpen(true);
        }
      } else if (trigger === 'manual') {
        setShortlistOpen(false);
        setReceiptModalOpen(true);
      }

      return doc;
    },
    [clearActiveSession, saveReceiptAuth, slug]
  );

  const verifiedTableCode =
    tableCode && resolvedTable?.status === 'active' ? tableCode : undefined;

  const activeOrderQuery = useQuery<OwnerOrderResponse | null>({
    queryKey: ['public-active-order', slug, orderSessionToken ?? 'none'],
    enabled: Boolean(slug && orderSessionToken),
    refetchInterval: (q) => (q.state.data?.is_active ? 5000 : false),
    retry: false,
    queryFn: async ({ signal }) => {
      if (!orderSessionToken) return null;
      const params = new URLSearchParams();
      if (verifiedTableCode) {
        params.set('table_code', verifiedTableCode);
      } else if (effectiveTableLabel) {
        params.set('table_number', effectiveTableLabel);
      }
      const qs = params.toString();
      try {
        const ord = await apiFetch<OwnerOrderResponse | null>(
          `/api/v1/public/restaurants/${slug}/orders/active${qs ? `?${qs}` : ''}`,
          {
            skipAuth: true,
            signal,
            headers: { 'X-Palate-Order-Session': orderSessionToken },
          }
        );
        if (ord?.is_active) {
          saveActiveOrderMeta({
            orderId: ord.id,
            orderNumber: ord.order_number,
            tableNumber: ord.table_number,
          });
        }
        return ord;
      } catch (err) {
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          const lastOrderId = activeOrderMetaRef.current?.orderId;
          if (err.status === 401 && lastOrderId) {
            const doc = await fetchAndPresentGuestReceipt({
              orderId: lastOrderId,
              token: orderSessionToken,
              orderClosed: true,
              trigger: 'order_closed',
            });
            if (doc) return null;
          }
          clearActiveSession(orderSessionToken);
          return null;
        }
        throw err;
      }
    },
  });

  const activeOrder =
    activeOrderQuery.data?.is_active &&
    activeOrderQuery.data.status !== 'closed' &&
    !activeOrderQuery.data.closed_at
      ? activeOrderQuery.data
      : null;

  // Fallback polling auto-open when a finalized bill appears on the active order
  useEffect(() => {
    if (!activeOrder || !orderSessionToken) return;
    if (
      activeOrder.bill_id &&
      activeOrder.bill_status !== 'draft' &&
      activeOrder.bill_status !== 'void' &&
      autoOpenedBillIdRef.current !== activeOrder.bill_id
    ) {
      void fetchAndPresentGuestReceipt({
        orderId: activeOrder.id,
        token: orderSessionToken,
        orderClosed: false,
        trigger: 'bill_generated',
      });
    }
  }, [activeOrder, fetchAndPresentGuestReceipt, orderSessionToken]);

  // Real-time guest SSE stream (session-authenticated, scoped to the single orderId)
  const streamOrderId = activeOrder?.id ?? activeOrderMeta?.orderId ?? null;
  useEffect(() => {
    if (!slug || !orderSessionToken || !streamOrderId) return;

    let cancelled = false;
    let closedByServer = false;
    let authStopped = false;
    let reconnectTimer: number | null = null;
    let attempt = 0;
    const controller = new AbortController();

    const connect = async () => {
      if (cancelled || closedByServer || authStopped) return;
      try {
        await streamPublicOrderEvents(
          slug,
          streamOrderId,
          orderSessionToken,
          (eventName, payload) => {
            if (cancelled || !payload || typeof payload !== 'object') return;
            if (eventName !== 'snapshot' && eventName !== 'order_updated') return;
            const ord = (payload as { order?: OwnerOrderResponse }).order;
            if (!ord || ord.id !== streamOrderId) return;
            attempt = 0;

            if (ord.status === 'rejected') {
              closedByServer = true;
              clearActiveSession(orderSessionToken);
              controller.abort();
              return;
            }
            if (ord.status === 'closed' || Boolean(ord.closed_at) || !ord.is_active) {
              closedByServer = true;
              void fetchAndPresentGuestReceipt({
                orderId: ord.id,
                token: orderSessionToken,
                orderClosed: true,
                trigger: 'order_closed',
              });
              controller.abort();
              return;
            }

            queryClient.setQueryData(['public-active-order', slug, orderSessionToken], ord);
            saveActiveOrderMeta({
              orderId: ord.id,
              orderNumber: ord.order_number,
              tableNumber: ord.table_number,
            });
            if (ord.bill_id && ord.bill_status !== 'draft' && ord.bill_status !== 'void') {
              void fetchAndPresentGuestReceipt({
                orderId: ord.id,
                token: orderSessionToken,
                orderClosed: false,
                trigger: 'bill_generated',
              });
            }
          },
          controller.signal
        );
      } catch (err) {
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          authStopped = true;
          const doc = await fetchAndPresentGuestReceipt({
            orderId: streamOrderId,
            token: orderSessionToken,
            orderClosed: true,
            trigger: 'order_closed',
          });
          if (!doc) {
            clearActiveSession(orderSessionToken);
          }
          return;
        }
      } finally {
        if (!cancelled && !closedByServer && !authStopped) {
          attempt += 1;
          const delayMs = Math.min(10_000, 2_000 * 2 ** Math.min(attempt - 1, 2));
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
  }, [
    clearActiveSession,
    fetchAndPresentGuestReceipt,
    orderSessionToken,
    queryClient,
    saveActiveOrderMeta,
    slug,
    streamOrderId,
  ]);

  // Register Serwist service worker in production
  useEffect(() => {
    if (typeof window !== 'undefined' && process.env.NODE_ENV === 'production' && 'serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    }
  }, []);

  const queryPath = requestedMenuId
    ? `/api/v1/public/restaurants/${slug}/menu?menu_id=${encodeURIComponent(requestedMenuId)}`
    : `/api/v1/public/restaurants/${slug}/menu`;

  const menuQuery = useQuery({
    queryKey: ['public-menu', slug, requestedMenuId ?? 'default'],
    enabled: Boolean(slug),
    retry: 1,
    queryFn: async ({ signal }) => {
      const fresh = await apiFetch<PublicMenuResponse>(queryPath, { skipAuth: true, signal });
      if (typeof window !== 'undefined') {
        const envelope: CachedMenuEnvelope = { menu: fresh, cachedAt: new Date().toISOString() };
        try {
          localStorage.setItem(menuCacheKey, JSON.stringify(envelope));
          setCachedEnvelope(envelope);
        } catch {
          // ignore quota errors
        }
      }
      return fresh;
    },
  });

  // Online/offline listeners + auto-refresh on reconnect
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const onOnline = () => {
      setIsOnline(true);
      menuQuery.refetch();
    };
    const onOffline = () => setIsOnline(false);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, [menuQuery]);

  const activeMenu = menuQuery.data ?? cachedEnvelope?.menu ?? null;
  const usingCachedFallback = !menuQuery.data && Boolean(cachedEnvelope?.menu);

  // Privacy-conscious QR landing & menu view tracking (deduplicated per sessionStorage tab)
  useEffect(() => {
    if (!slug || typeof window === 'undefined' || !navigator.onLine) return;
    const sessionKey = `palate:anon-session:${slug}`;
    let anonId = sessionStorage.getItem(sessionKey);
    if (!anonId) {
      anonId =
        typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID()
          : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      sessionStorage.setItem(sessionKey, anonId);
    }

    const landingGuard = `palate:qr-landed:${slug}:${tableCode ?? 'general'}`;
    if (!sessionStorage.getItem(landingGuard)) {
      sessionStorage.setItem(landingGuard, '1');
      apiFetch(`/api/v1/public/restaurants/${slug}/events`, {
        method: 'POST',
        skipAuth: true,
        body: JSON.stringify({
          event_type: 'qr_landing',
          anonymous_session_id: anonId,
          table_public_code: tableCode ?? null,
          menu_id: activeMenu?.menu_id ?? null,
        }),
      }).catch(() => {});
    }

    if (activeMenu?.menu_id) {
      const viewGuard = `palate:menu-viewed:${slug}:${activeMenu.menu_id}:${tableCode ?? 'general'}`;
      if (!sessionStorage.getItem(viewGuard)) {
        sessionStorage.setItem(viewGuard, '1');
        apiFetch(`/api/v1/public/restaurants/${slug}/events`, {
          method: 'POST',
          skipAuth: true,
          body: JSON.stringify({
            event_type: 'menu_view',
            anonymous_session_id: anonId,
            table_public_code: tableCode ?? null,
            menu_id: activeMenu.menu_id,
          }),
        }).catch(() => {});
      }
    }
  }, [slug, tableCode, activeMenu?.menu_id]);

  // Scoped shortlist persistence (slug + menu_id)
  const shortlistKey = activeMenu ? `palate:shortlist:${slug}:${activeMenu.menu_id}` : null;

  const { shortlist, shortlistNotices } = useMemo(() => {
    if (!activeMenu) return { shortlist: [] as ShortlistEntry[], shortlistNotices: [] as string[] };
    let base: ShortlistEntry[] = rawShortlist ?? [];
    if (rawShortlist === null && shortlistKey && typeof window !== 'undefined') {
      try {
        const raw = localStorage.getItem(shortlistKey);
        base = raw ? (JSON.parse(raw) as ShortlistEntry[]) : [];
      } catch {
        base = [];
      }
    }
    const { reconciled, notices } = reconcileShortlistWithMenu(base, activeMenu);
    return { shortlist: reconciled, shortlistNotices: notices };
  }, [activeMenu, rawShortlist, shortlistKey]);

  const saveShortlist = (next: ShortlistEntry[]) => {
    setRawShortlist(next);
    if (shortlistKey && typeof window !== 'undefined') {
      try {
        localStorage.setItem(shortlistKey, JSON.stringify(next));
      } catch {
        // ignore
      }
    }
  };

  const handleAddToShortlist = (entry: ShortlistEntry) => {
    const existing = shortlist.find((x) => x.key === entry.key);
    if (existing) {
      saveShortlist(
        shortlist.map((x) =>
          x.key === entry.key ? { ...x, quantity: x.quantity + entry.quantity } : x,
        ),
      );
    } else {
      saveShortlist([...shortlist, entry]);
    }
  };

  const itemsById = useMemo(() => {
    const map = new Map<string, PublicMenuItem>();
    if (!activeMenu) return map;
    for (const cat of activeMenu.categories ?? []) {
      for (const it of cat.items ?? []) map.set(it.item_id, it);
      for (const sub of cat.subcategories ?? []) {
        for (const it of sub.items ?? []) map.set(it.item_id, it);
      }
    }
    return map;
  }, [activeMenu]);
  const knownAllergens = useMemo(() => [...new Set([...itemsById.values()]
    .filter((item) => item.allergen_info.status === 'stated')
    .flatMap((item) => item.allergen_info.declared_allergens ?? []))].sort(), [itemsById]);

  const addedItemKeys = useMemo(
    () => new Set(shortlist.map((e) => `${e.itemId}:${e.variantId ?? 'base'}`)),
    [shortlist]
  );

  const buildShortlistEntryFromCard = (card: RecommendationCardData): ShortlistEntry | null => {
    const menuItem = itemsById.get(card.item_id);
    if (!menuItem || menuItem.availability === 'unavailable') {
      return null;
    }
    const variantObj = card.variant_id
      ? (menuItem.price_variants ?? []).find((v) => v.variant_id === card.variant_id) ?? null
      : null;
    if (card.variant_id && !variantObj) return null;
    if (!card.variant_id && menuItem.base_price == null && (menuItem.price_variants?.length ?? 0) > 0) {
      return null;
    }
    const comboRecord: Record<string, string[]> = {};
    for (const cs of card.combo_selections ?? []) {
      comboRecord[cs.group_id] = cs.option_ids ?? [];
    }
    const calc = calculateUnitPriceMinor(
      menuItem,
      variantObj?.variant_id ?? undefined,
      card.addon_ids ?? [],
      comboRecord,
      activeMenu?.currency,
    );
    if (calc.hasUnknownAddonPrice && calc.unitMinor === 0 && menuItem.base_price == null && !variantObj) {
      return null;
    }

    const key = `${menuItem.item_id}:${variantObj?.variant_id ?? 'base'}:${[...(card.addon_ids ?? [])].sort().join(',')}:${Object.entries(comboRecord)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([g, ids]) => `${g}=${[...ids].sort().join('+')}`)
      .join(';')}`;

    return {
      key,
      itemId: menuItem.item_id,
      itemName: menuItem.name,
      variantId: variantObj?.variant_id ?? undefined,
      variantLabel: variantObj?.label ?? undefined,
      addonIds: card.addon_ids ?? [],
      addonLabels: card.addon_labels ?? [],
      comboSelections: comboRecord,
      comboLabels: card.combo_labels ?? [],
      unitMinor: calc.unitMinor,
      hasUnknownAddonPrice: calc.hasUnknownAddonPrice,
      availability: menuItem.availability ?? 'unknown',
      quantity: Math.max(1, card.quantity || 1),
    };
  };

  const handleOpenDishFromChat = (itemId: string) => {
    const item = itemsById.get(itemId);
    if (!item) {
      setChatNotice('This dish is no longer on the latest published menu.');
      return;
    }
    setSelectedItem(item);
  };

  const handleAddRecommendationToShortlist = (card: RecommendationCardData) => {
    const entry = buildShortlistEntryFromCard(card);
    if (!entry) {
      setChatNotice(`"${card.name}" could not be added because its price or availability changed. Please inspect it on the menu.`);
      return;
    }
    handleAddToShortlist(entry);
    setChatNotice(`Added ${entry.itemName} to your shortlist.`);
  };

  const handleAddMealToShortlist = (cards: RecommendationCardData[]) => {
    let addedCount = 0;
    let skippedCount = 0;
    let next = [...shortlist];
    for (const card of cards) {
      const entry = buildShortlistEntryFromCard(card);
      if (!entry) {
        skippedCount += 1;
        continue;
      }
      const existing = next.find((x) => x.key === entry.key);
      if (existing) {
        next = next.map((x) =>
          x.key === entry.key ? { ...x, quantity: x.quantity + entry.quantity } : x
        );
      } else {
        next.push(entry);
      }
      addedCount += 1;
    }
    saveShortlist(next);
    setChatNotice(
      skippedCount > 0
        ? `Added ${addedCount} dishes (${skippedCount} skipped due to menu updates).`
        : `Added ${addedCount} meal items to your shortlist.`
    );
  };

  const handleAskAboutShortlist = () => {
    if (shortlist.length === 0) return;
    const summary = shortlist.map((s) => `${s.quantity}x ${s.itemName}`).join(', ');
    setShortlistOpen(false);
    setPendingAskPrompt(`Tell me about my shortlisted items (${summary}) — any pairings or allergens to know?`);
    setViewMode('ask');
  };

  const handleUpdateQuantity = (key: string, delta: number) => {
    saveShortlist(
      shortlist
        .map((x) => (x.key === key ? { ...x, quantity: x.quantity + delta } : x))
        .filter((x) => x.quantity > 0),
    );
  };

  const filteredCategories = useMemo(() => {
    if (!activeMenu) return [];
    const q = search.trim().toLowerCase();

    const matchesItem = (it: PublicMenuItem) => {
      if (availableOnly && it.availability !== 'available') return false;
      if (dietaryFilter !== 'all' && it.dietary_type !== dietaryFilter) return false;
      if (excludedAllergens.length > 0 && (it.allergen_info.status === 'unknown' ||
        (it.allergen_info.declared_allergens ?? []).some((allergen) => excludedAllergens.includes(allergen)))) return false;
      if (maxBudgetMinor !== null) {
        const minPrice = getItemDisplayMinPriceMinor(it, activeMenu.currency);
        if (minPrice === null || minPrice > maxBudgetMinor) return false;
      }
      if (q) {
        const hay = `${it.name} ${it.description ?? ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    };

    return (activeMenu.categories ?? [])
      .filter((cat) => activeCategoryId === 'all' || cat.category_id === activeCategoryId)
      .map((cat) => {
        const catMatchesQuery = q && cat.name.toLowerCase().includes(q);
        const items = (cat.items ?? []).filter((it) => (catMatchesQuery ? matchesItem({ ...it, name: `${it.name} ${cat.name}` }) || matchesItem(it) : matchesItem(it)));
        const subcategories = (cat.subcategories ?? [])
          .map((sub) => ({
            ...sub,
            items: (sub.items ?? []).filter(matchesItem),
          }))
          .filter((sub) => sub.items.length > 0);
        return { ...cat, items, subcategories };
      })
      .filter((cat) => cat.items.length > 0 || cat.subcategories.length > 0);
  }, [activeMenu, search, dietaryFilter, maxBudgetMinor, availableOnly, activeCategoryId, excludedAllergens]);
  const visibleCount = filteredCategories.reduce((sum, cat) => sum + cat.items.length +
    cat.subcategories.reduce((subSum, sub) => subSum + sub.items.length, 0), 0);

  const shortlistCount = shortlist.reduce((s, x) => s + x.quantity, 0);
  const shortlistTotalMinor = shortlist.reduce((s, x) => s + x.unitMinor * x.quantity, 0);

  if (menuQuery.isLoading && !activeMenu) {
    return (
      <div className="mx-auto max-w-2xl space-y-4 px-4 py-8">
        <div className="h-24 animate-pulse rounded-3xl bg-[var(--palate-surface-muted)]" />
        <div className="h-11 animate-pulse rounded-xl bg-[var(--palate-surface-muted)]" />
        <div className="space-y-3">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-24 animate-pulse rounded-2xl bg-[var(--palate-surface-muted)]" />
          ))}
        </div>
      </div>
    );
  }

  if (!activeMenu) {
    return (
      <div className="mx-auto flex min-h-[70dvh] max-w-md flex-col items-center justify-center px-6 text-center">
        <div className="rounded-3xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-6 space-y-4">
          <AlertTriangle className="mx-auto h-8 w-8 text-[var(--palate-egg)]" />
          <h1 className="text-lg font-semibold">Menu Currently Unavailable</h1>
          <p className="text-sm text-[var(--palate-ink-muted)]">
            {(menuQuery.error as Error | undefined)?.message ||
              'We could not load a published menu for this QR code.'}
          </p>
          <Button type="button" onClick={() => menuQuery.refetch()} className="w-full">
            <RefreshCw className="h-4 w-4" /> Try Again
          </Button>
        </div>
      </div>
    );
  }

  const publishedDate = activeMenu.published_at
    ? new Date(activeMenu.published_at).toLocaleString([], {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    : null;

  return (
    <div className="min-h-dvh pb-36">
      {/* Top Restaurant Header */}
      <header className="safe-pt sticky top-0 z-30 border-b border-[var(--palate-border)] bg-[var(--palate-bg)]/95 backdrop-blur-md">
        <div className="mx-auto max-w-6xl px-4 py-3 space-y-2.5 sm:px-6">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="guest-display truncate text-2xl font-semibold tracking-tight text-[var(--palate-ink)]">
                  {activeMenu.restaurant.name}
                </h1>
                {effectiveTableLabel && (
                  <Badge className="shrink-0 whitespace-nowrap bg-[var(--palate-accent)]/12 text-[var(--palate-accent)]">
                    {effectiveTableLabel}
                    {resolvedTable?.section && resolvedTable.status === 'active'
                      ? ` · ${resolvedTable.section}`
                      : ''}
                  </Badge>
                )}
              </div>
              <p className="text-xs text-[var(--palate-ink-muted)]">
                {(activeMenu.restaurant.cuisine_types ?? []).length > 0 ? `${activeMenu.restaurant.cuisine_types!.join(' · ')} · ` : ''}
                {activeMenu.menu_name} · Published menu · Rev {activeMenu.revision_number ?? 1}
                {publishedDate ? ` · Updated ${publishedDate}` : ''}
              </p>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              {receiptAuth && !receiptModalOpen && (
                <button
                  type="button"
                  data-testid="guest-reopen-receipt-btn"
                  onClick={() => {
                    if (guestReceipt && guestReceipt.bill_number === receiptAuth.billNumber) {
                      setReceiptModalOpen(true);
                    } else {
                      void fetchAndPresentGuestReceipt({
                        orderId: receiptAuth.orderId,
                        token: receiptAuth.token,
                        orderClosed: receiptAuth.orderClosed,
                        trigger: 'manual',
                      });
                    }
                  }}
                  className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-[#A83F28]/35 bg-[#FFFFFF] px-3 py-1.5 text-xs font-semibold text-[#A83F28] transition hover:bg-[#A83F28]/10"
                >
                  <ReceiptText className="h-3.5 w-3.5" aria-hidden />
                  <span className="sm:hidden">Receipt</span>
                  <span className="hidden sm:inline">View Receipt</span>
                </button>
              )}
              {(shortlistCount > 0 || activeOrder) && (
                <button
                  type="button"
                  onClick={() => setShortlistOpen(true)}
                  className="hidden items-center gap-1.5 rounded-full bg-[var(--palate-ink)] px-3.5 py-1.5 text-xs font-semibold text-[var(--palate-bg)] transition hover:opacity-90 md:inline-flex"
                >
                  <ShoppingBag className="h-3.5 w-3.5 text-[#F2A93B]" aria-hidden />
                  {shortlistCount > 0
                    ? `Order · ${shortlistCount}`
                    : `Active · ${activeOrder!.order_number}`}
                </button>
              )}
              <span
                className={`shrink-0 rounded-full bg-[var(--palate-surface-muted)] px-3 py-1 text-[10px] font-bold uppercase tracking-widest text-[var(--palate-ink)] ${
                  receiptAuth && !receiptModalOpen ? 'hidden sm:inline-block' : ''
                }`}
              >
                palate.
              </span>
            </div>
          </div>

          {/* Inactive / Archived / Invalid Table QR Notice */}
          {tableNotice && (
            <div className="flex items-center gap-2 rounded-xl border border-amber-500/35 bg-amber-500/10 px-3 py-2 text-xs text-[var(--palate-ink)]">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[var(--palate-egg)]" />
              <span>{tableNotice}</span>
            </div>
          )}

          {/* Offline / Cached fallback banner */}
          {(!isOnline || usingCachedFallback) && (
            <div className="flex items-center justify-between gap-2 rounded-xl border border-amber-500/35 bg-amber-500/10 px-3 py-2 text-xs">
              <span className="flex items-center gap-1.5 text-[var(--palate-ink)]">
                <WifiOff className="h-3.5 w-3.5 shrink-0 text-[var(--palate-egg)]" />
                {!isOnline
                  ? 'Offline mode — showing last saved menu.'
                  : 'Showing cached menu snapshot; live refresh failed.'}
              </span>
              {isOnline && (
                <button
                  type="button"
                  onClick={() => menuQuery.refetch()}
                  className="font-semibold text-[var(--palate-accent)]"
                >
                  Retry
                </button>
              )}
            </div>
          )}

          {/* Mode Switcher: Menu vs Ask Palate */}
          {viewMode === 'ask' && <div className="grid grid-cols-2 gap-1.5 rounded-xl bg-[var(--palate-surface-muted)] p-1 md:hidden">
            <button
              type="button"
              onClick={() => setViewMode('menu')}
              className="rounded-lg py-1.5 text-xs font-semibold text-[var(--palate-ink-muted)] transition"
            >
              Browse Menu
            </button>
            <button
              type="button"
              onClick={() => setViewMode('ask')}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition ${
                viewMode === 'ask'
                  ? 'bg-[var(--palate-surface)] text-[var(--palate-ink)] shadow-sm'
                  : 'text-[var(--palate-ink-muted)]'
              }`}
            >
              <Sparkles className="h-3.5 w-3.5 text-[#F2A93B]" /> Ask Palate
            </button>
          </div>}
        </div>
      </header>

      {chatNotice && (
        <div className="mx-auto mt-2 max-w-2xl px-4">
          <div className="flex items-center justify-between gap-2 rounded-xl border border-[var(--palate-accent)]/35 bg-[var(--palate-surface)] px-3 py-2 text-xs text-[var(--palate-ink)]">
            <span>{chatNotice}</span>
            <button
              type="button"
              onClick={() => setChatNotice(null)}
              aria-label="Dismiss notice"
              className="text-[var(--palate-ink-muted)] hover:text-[var(--palate-ink)]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      <GuestServiceRequests restaurantId={slug} tableId={resolvedTable?.status === 'active' ? resolvedTable.table_id : null} tableLabel={effectiveTableLabel} />

      <div className="mx-auto max-w-6xl md:grid md:grid-cols-[minmax(0,1fr)_340px] md:gap-6 md:px-6">
      <div className={viewMode === 'ask' ? 'md:hidden' : ''}>
      {viewMode === 'ask' && !isTablet ? (
        <AskPalateView
          context={{
            restaurantSlug: slug,
            restaurantName: activeMenu.restaurant.name,
            menuId: activeMenu.menu_id,
            currency: activeMenu.currency,
            tableNumber: effectiveTableLabel,
          }}
          isOnline={isOnline}
          addedItemKeys={addedItemKeys}
          pendingPrompt={pendingAskPrompt}
          onConsumePendingPrompt={() => setPendingAskPrompt(null)}
          onBackToMenu={() => setViewMode('menu')}
          onOpenDish={handleOpenDishFromChat}
          onAddRecommendation={handleAddRecommendationToShortlist}
          onAddMeal={handleAddMealToShortlist}
          onMenuRevisionChanged={() => void menuQuery.refetch()}
          shortlistCount={shortlistCount}
          shortlistTotalDisplay={formatMinorUnits(shortlistTotalMinor, activeMenu.currency)}
          onOpenShortlist={() => setShortlistOpen(true)}
        />
      ) : (
        <main className="mx-auto max-w-3xl space-y-4 px-4 pt-4 md:px-0">
          {/* Search & Filters */}
          <div className="space-y-3">
            <div className="flex gap-2"><div className="relative min-w-0 flex-1">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--palate-ink-muted)]" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search dishes or categories..."
                aria-label="Search dishes"
                className="h-11 w-full rounded-xl border border-[var(--palate-border)] bg-[var(--palate-surface)] pl-10 pr-9 text-sm text-[var(--palate-ink)] placeholder:text-[var(--palate-ink-muted)] focus:border-[var(--palate-accent)] focus:outline-none"
              />
              {search && (
                <button
                  type="button"
                  aria-label="Clear search"
                  onClick={() => setSearch('')}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--palate-ink-muted)]"
                >
                  <X className="h-4 w-4" />
                </button>
              )}
            </div><button type="button" onClick={() => setFiltersOpen(true)} className="inline-flex h-11 shrink-0 items-center gap-2 rounded-xl border border-[var(--palate-border)] bg-white px-3 text-xs font-bold text-[var(--palate-ink)]"><SlidersHorizontal className="h-4 w-4" /> Filters</button></div>

            {/* Sticky-style Category Chips */}
            <div className="no-scrollbar flex gap-2 overflow-x-auto pb-1">
              <button
                type="button"
                onClick={() => setActiveCategoryId('all')}
                className={`shrink-0 rounded-full px-3.5 py-1.5 text-xs font-medium transition ${
                  activeCategoryId === 'all'
                    ? 'bg-[var(--palate-ink)] text-[var(--palate-bg)]'
                    : 'border border-[var(--palate-border)] bg-[var(--palate-surface)] text-[var(--palate-ink-muted)]'
                }`}
              >
                All Categories
              </button>
              {(activeMenu.categories ?? []).map((cat) => (
                <button
                  key={cat.category_id}
                  type="button"
                  onClick={() => setActiveCategoryId(cat.category_id)}
                  className={`shrink-0 rounded-full px-3.5 py-1.5 text-xs font-medium transition ${
                    activeCategoryId === cat.category_id
                      ? 'bg-[var(--palate-ink)] text-[var(--palate-bg)]'
                      : 'border border-[var(--palate-border)] bg-[var(--palate-surface)] text-[var(--palate-ink-muted)]'
                  }`}
                >
                  {cat.name}
                </button>
              ))}
            </div>

            {/* Dietary, Budget & Availability Filter Row */}
            {filtersOpen && <div role="dialog" aria-label="Filters" className="rounded-3xl border border-[var(--palate-border)] bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-center justify-between"><h2 className="guest-display text-xl">Filters</h2><button type="button" aria-label="Close filters" onClick={() => setFiltersOpen(false)}><X className="h-5 w-5" /></button></div>
              <p className="mb-2 text-xs font-semibold text-[var(--palate-ink-muted)]">Dietary</p>
              <div className="flex flex-wrap items-center gap-1.5">
              {DIETARY_FILTERS.map((df) => (
                <button
                  key={df.value}
                  type="button"
                  onClick={() => setDietaryFilter(df.value)}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                    dietaryFilter === df.value
                      ? 'bg-[var(--palate-accent)] text-[var(--palate-accent-ink)]'
                      : 'bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)]'
                  }`}
                >
                  {df.label}
                </button>
              ))}
              {getCurrencyBudgetCapsMinor(activeMenu.currency).map((capMinor) => (
                <button
                  key={capMinor}
                  type="button"
                  onClick={() => setMaxBudgetMinor((prev) => (prev === capMinor ? null : capMinor))}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                    maxBudgetMinor === capMinor
                      ? 'bg-[var(--palate-accent)] text-[var(--palate-accent-ink)]'
                      : 'bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)]'
                  }`}
                >
                  ≤ {formatMinorUnits(capMinor, activeMenu.currency)}
                </button>
              ))}
              <button
                type="button"
                onClick={() => setAvailableOnly((a) => !a)}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                  availableOnly
                    ? 'bg-[var(--palate-veg)] text-white'
                    : 'bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)]'
                }`}
              >
                Available Only
              </button>
              </div>
              <p className="mt-4 text-xs font-semibold text-[var(--palate-ink-muted)]">Exclude allergens · unknown allergen information is hidden · always tell your server about allergies</p>
              <div className="mt-2 flex flex-wrap gap-2">{knownAllergens.map((allergen) => <button key={allergen} type="button" aria-pressed={excludedAllergens.includes(allergen)} onClick={() => setExcludedAllergens((current) => current.includes(allergen) ? current.filter((value) => value !== allergen) : [...current, allergen])} className={`rounded-full border px-3 py-1.5 text-xs ${excludedAllergens.includes(allergen) ? 'border-[var(--palate-accent)] bg-[var(--palate-accent)] text-white' : 'border-[var(--palate-border)]'}`}>{allergen}</button>)}</div>
              <p className="mt-4 text-xs text-[var(--palate-ink-muted)]">Spice level filter will appear when restaurants can provide a verified spice level for each dish.</p>
              <button type="button" onClick={() => setFiltersOpen(false)} className="mt-4 w-full rounded-xl bg-[var(--palate-accent)] px-4 py-3 text-sm font-bold text-white">Apply · {visibleCount} dishes</button>
            </div>}
          </div>

          {/* Menu Sections */}
          {filteredCategories.length === 0 ? (
            <div className="rounded-3xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-8 text-center space-y-2">
              <p className="text-sm font-medium">No dishes match your current filters</p>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setSearch('');
                  setDietaryFilter('all');
                  setMaxBudgetMinor(null);
                  setAvailableOnly(false);
                  setExcludedAllergens([]);
                  setActiveCategoryId('all');
                }}
              >
                Reset Filters
              </Button>
            </div>
          ) : (
            <div className="space-y-6">
              {filteredCategories.map((cat) => (
                <section
                  key={cat.category_id}
                  className="space-y-3 [content-visibility:auto] [contain-intrinsic-size:1px_240px]"
                >
                  <div className="flex items-baseline justify-between">
                    <h2 className="guest-display text-2xl font-semibold tracking-tight text-[var(--palate-ink)]">
                      {cat.name}
                    </h2>
                    <span className="text-xs text-[var(--palate-ink-muted)]">
                      {cat.items.length + cat.subcategories.reduce((s, sc) => s + sc.items.length, 0)} items
                    </span>
                  </div>

                  {cat.items.length > 0 && (
                    <div className="grid gap-3 md:grid-cols-2">
                      {cat.items.map((item) => (
                        <DishCard
                          key={item.item_id}
                          item={item}
                          currency={activeMenu.currency}
                          onSelect={setSelectedItem}
                        />
                      ))}
                    </div>
                  )}

                  {cat.subcategories.map((sub) => (
                    <div key={sub.subcategory_id} className="space-y-2 pt-2">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--palate-ink-muted)]">
                        {sub.name}
                      </h3>
                      <div className="grid gap-3 md:grid-cols-2">
                        {sub.items.map((item) => (
                          <DishCard
                            key={item.item_id}
                            item={item}
                            currency={activeMenu.currency}
                            onSelect={setSelectedItem}
                          />
                        ))}
                      </div>
                    </div>
                  ))}
                </section>
              ))}
            </div>
          )}
        </main>
      )}
      </div>
      {isTablet && <aside className="hidden md:block md:pt-4"><div className="sticky top-28 overflow-hidden rounded-3xl border border-[var(--palate-border)] bg-white"><AskPalateView context={{ restaurantSlug: slug, restaurantName: activeMenu.restaurant.name, menuId: activeMenu.menu_id, currency: activeMenu.currency, tableNumber: effectiveTableLabel }} isOnline={isOnline} addedItemKeys={addedItemKeys} pendingPrompt={pendingAskPrompt} onConsumePendingPrompt={() => setPendingAskPrompt(null)} onBackToMenu={() => setViewMode('menu')} onOpenDish={handleOpenDishFromChat} onAddRecommendation={handleAddRecommendationToShortlist} onAddMeal={handleAddMealToShortlist} onMenuRevisionChanged={() => void menuQuery.refetch()} shortlistCount={shortlistCount} shortlistTotalDisplay={formatMinorUnits(shortlistTotalMinor, activeMenu.currency)} onOpenShortlist={() => setShortlistOpen(true)} /></div></aside>}
      </div>

      {viewMode === 'menu' && <div className={`fixed inset-x-4 z-40 md:hidden ${shortlistCount > 0 || activeOrder ? 'bottom-20' : 'bottom-5'}`}>
        <button type="button" onClick={() => setViewMode('ask')} className="flex w-full items-center justify-between rounded-2xl bg-[var(--palate-ink)] px-5 py-4 text-sm font-bold text-white shadow-xl">
          <span className="flex min-w-0 items-center gap-2 whitespace-nowrap"><Sparkles className="h-4 w-4 text-[#F2A93B]" /> Ask Palate <span className="truncate font-normal text-white/70">· Ask: something spicy and veg under ₹300</span></span><Mic className="h-4 w-4 text-[#F2A93B]" />
        </button>
      </div>}
      {/* Floating Shortlist / Active Order Bar (Menu view only; Ask Palate shows shortlist pill in top bar) */}
      {(shortlistCount > 0 || activeOrder) && viewMode === 'menu' && (
        <div className="safe-pb fixed inset-x-0 bottom-0 z-40 px-4 pointer-events-none md:hidden">
          <div className="mx-auto max-w-2xl">
            <button
              type="button"
              onClick={() => setShortlistOpen(true)}
              className="pointer-events-auto flex w-full items-center justify-between rounded-2xl bg-[var(--palate-ink)] px-5 py-3.5 text-[var(--palate-bg)] shadow-xl transition active:scale-[0.99]"
            >
              <span className="flex items-center gap-2 text-xs sm:text-sm font-semibold">
                <ShoppingBag className="h-4 w-4 text-[var(--palate-accent)]" />
                {shortlistCount > 0
                  ? `Shortlist · ${shortlistCount} ${shortlistCount === 1 ? 'item' : 'items'}`
                  : `Active Order · ${activeOrder!.order_number}`}
              </span>
              <span className="text-xs sm:text-sm font-bold">
                {shortlistCount > 0
                  ? `${formatMinorUnits(shortlistTotalMinor, activeMenu.currency)} →`
                  : `${formatMinorUnits(activeOrder!.total_minor, activeOrder!.currency)} →`}
              </span>
            </button>
          </div>
        </div>
      )}

      <DishDetailSheet
        item={selectedItem}
        currency={activeMenu.currency}
        onClose={() => setSelectedItem(null)}
        onAddToShortlist={handleAddToShortlist}
      />

      <ShortlistSheet
        open={shortlistOpen}
        onClose={() => setShortlistOpen(false)}
        entries={shortlist}
        notices={shortlistNotices}
        currency={activeMenu.currency}
        tableNumber={effectiveTableLabel}
        tableLocked={Boolean(verifiedTableCode)}
        activeOrder={activeOrder}
        onViewReceipt={(orderForReceipt) => {
          if (!orderSessionToken) return;
          void fetchAndPresentGuestReceipt({
            orderId: orderForReceipt.id,
            token: orderSessionToken,
            orderClosed: false,
            trigger: 'manual',
          });
        }}
        onUpdateQuantity={handleUpdateQuantity}
        onRemove={(key) => saveShortlist(shortlist.filter((x) => x.key !== key))}
        onClear={() => saveShortlist([])}
        onAskAboutShortlist={handleAskAboutShortlist}
        onPlaceOrder={async ({ tableNumber: chosenTable, customerNotes, itemSpecs }) => {
          const payload: PublicOrderCreatePayload = {
            table_number: chosenTable,
            menu_id: activeMenu.menu_id,
            table_code: verifiedTableCode,
            customer_notes: customerNotes || undefined,
            client_request_id:
              typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
                ? crypto.randomUUID()
                : `ord-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
            items: shortlist.map((entry) => ({
              item_id: entry.itemId,
              quantity: entry.quantity,
              variant_id: entry.variantId,
              addon_ids: entry.addonIds,
              combo_selections: entry.comboSelections,
              specifications: itemSpecs[entry.key]?.trim() || undefined,
            })),
          };
          const orderHeaders: Record<string, string> = {};
          if (orderSessionToken) {
            orderHeaders['X-Palate-Order-Session'] = orderSessionToken;
          }
          const askToken = readStoredSessionToken(slug, activeMenu.menu_id);
          if (askToken) {
            orderHeaders['X-Palate-Session-Token'] = askToken;
          }
          let issuedToken: string | null = null;
          const created = await apiFetch<OwnerOrderResponse>(
            `/api/v1/public/restaurants/${slug}/orders`,
            {
              method: 'POST',
              skipAuth: true,
              headers: orderHeaders,
              body: JSON.stringify(payload),
              onResponse: (resp) => {
                const tok = resp.headers.get('X-Palate-Order-Session');
                if (tok) issuedToken = tok;
              },
            }
          );
          const nextToken = issuedToken ?? orderSessionToken;
          if (receiptAuth && receiptAuth.orderId !== created.id) {
            saveReceiptAuth(null);
            setGuestReceipt(null);
            setReceiptModalOpen(false);
            autoOpenedBillIdRef.current = null;
            autoOpenedClosedOrderIdRef.current = null;
          }
          if (issuedToken) {
            saveOrderSessionToken(issuedToken);
          }
          saveActiveOrderMeta({
            orderId: created.id,
            orderNumber: created.order_number,
            tableNumber: created.table_number,
          });
          if (nextToken) {
            queryClient.setQueryData(['public-active-order', slug, nextToken], created);
          }
          saveShortlist([]);
          return {
            orderNumber: created.order_number,
            tableNumber: created.table_number,
            totalMinor: created.total_minor,
            currency: created.currency,
          };
        }}
        onCloseOrder={async (orderToClose) => {
          if (!orderSessionToken) {
            throw new Error('Missing order session token.');
          }
          try {
            const closed = await apiFetch<OwnerOrderResponse>(
              `/api/v1/public/restaurants/${slug}/orders/${orderToClose.id}/close`,
              {
                method: 'POST',
                skipAuth: true,
                headers: { 'X-Palate-Order-Session': orderSessionToken },
                body: JSON.stringify({
                  table_number: orderToClose.table_number,
                  table_code: verifiedTableCode,
                }),
              }
            );
            const doc = await fetchAndPresentGuestReceipt({
              orderId: closed.id,
              token: orderSessionToken,
              orderClosed: true,
              trigger: 'order_closed',
            });
            if (!doc) {
              clearActiveSession(orderSessionToken);
            }
          } catch (err) {
            if (err instanceof ApiError && err.status === 401) {
              const doc = await fetchAndPresentGuestReceipt({
                orderId: orderToClose.id,
                token: orderSessionToken,
                orderClosed: true,
                trigger: 'order_closed',
              });
              if (doc) return;
              clearActiveSession(orderSessionToken);
            } else if (err instanceof ApiError && err.status === 403) {
              clearActiveSession(orderSessionToken);
            }
            throw err;
          }
        }}
      />

      <GuestReceiptModal
        open={receiptModalOpen}
        receipt={guestReceipt}
        orderClosed={Boolean(receiptAuth?.orderClosed)}
        pdfEndpoint={
          receiptAuth
            ? `/api/v1/public/restaurants/${encodeURIComponent(slug)}/orders/${encodeURIComponent(receiptAuth.orderId)}/receipt.pdf`
            : null
        }
        orderSessionToken={receiptAuth?.token ?? null}
        onClose={() => setReceiptModalOpen(false)}
      />
    </div>
  );
}

function PublicMenuRouteWrapper() {
  const params = useParams<{ slug: string }>();
  const searchParams = useSearchParams();
  const slug = params?.slug ?? '';
  const requestedMenuId = searchParams.get('menu');
  const tableNumber = searchParams.get('table');
  const tableCode = searchParams.get('t');
  return (
    <PublicMenuContent
      key={`${slug}:${requestedMenuId ?? 'default'}`}
      slug={slug}
      requestedMenuId={requestedMenuId}
      tableNumber={tableNumber}
      tableCode={tableCode}
    />
  );
}

export default function PublicMenuPreviewPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-2xl space-y-4 px-4 py-8">
          <div className="h-24 animate-pulse rounded-3xl bg-[var(--palate-surface-muted)]" />
        </div>
      }
    >
      <PublicMenuRouteWrapper />
    </Suspense>
  );
}
