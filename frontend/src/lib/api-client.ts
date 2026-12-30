import type { components } from './api-types';

export type ApiSchemas = components['schemas'];
export type RestaurantResponse = ApiSchemas['RestaurantResponse'];
export type MenuResponse = ApiSchemas['MenuResponse'];
export type RevisionSummaryResponse = ApiSchemas['RevisionSummaryResponse'];
export type RevisionDetailResponse = ApiSchemas['RevisionDetailResponse'];
export type RestaurantMenu = ApiSchemas['RestaurantMenu'];
export type MenuCategory = ApiSchemas['MenuCategory'];
export type MenuItem = ApiSchemas['MenuItem-Output'];
export type IngestionJobResponse = ApiSchemas['IngestionJobResponse'];
export type ChangeSetRecordResponse = ApiSchemas['ChangeSetRecordResponse'];
export type MenuChangeSet = ApiSchemas['MenuChangeSet'];
export type MenuChangeItem = ApiSchemas['MenuChangeItem'];
export type ChangeApplicationResult = ApiSchemas['ChangeApplicationResult'];
export type AuditLogResponse = ApiSchemas['AuditLogResponse'];
export type MembershipResponse = ApiSchemas['MembershipResponse'];
export type KitchenManagerResponse = ApiSchemas['KitchenManagerResponse'];
export type PublicMenuResponse = ApiSchemas['PublicMenuResponse'];
export type UserProfileResponse = ApiSchemas['UserProfileResponse'] & {
  account_role?: string;
};

export interface ChefRestaurantSummary {
  id: string;
  name: string;
  slug: string;
}

export interface ChefOrderItemResponse {
  id: string;
  item_id: string;
  item_name: string;
  quantity: number;
  variant_label?: string | null;
  addon_labels: string[];
  combo_labels: string[];
  specifications?: string | null;
  status: 'pending' | 'preparing' | 'completed' | 'rejected' | string;
  created_at: string;
  updated_at: string;
  preparing_at?: string | null;
  completed_at?: string | null;
  rejected_at?: string | null;
  rejection_reason?: string | null;
}

export interface ChefOrderResponse {
  id: string;
  restaurant_id: string;
  order_number: string;
  table_number: string;
  status: 'placed' | 'preparing' | 'kitchen_completed' | 'rejected' | 'closed' | string;
  is_active: boolean;
  customer_notes?: string | null;
  rejection_reason?: string | null;
  version: number;
  created_at: string;
  updated_at: string;
  preparing_at?: string | null;
  completed_at?: string | null;
  rejected_at?: string | null;
  closed_at?: string | null;
  closed_by?: string | null;
  items: ChefOrderItemResponse[];
}

export interface OwnerOrderItemResponse extends ChefOrderItemResponse {
  unit_price_minor: number;
  line_total_minor: number;
}

export interface OwnerOrderResponse extends ChefOrderResponse {
  currency: string;
  total_minor: number;
  items: OwnerOrderItemResponse[];
  bill_id?: string | null;
  bill_number?: string | null;
  bill_status?: string | null;
  bill_grand_total_minor?: number | null;
  bill_paid_minor?: number;
}

export type PaymentMethod = 'cash' | 'upi_offline' | 'card_pos' | 'other';
export type PaymentStatus = 'recorded' | 'refunded' | 'voided';
export type BillStatus = 'draft' | 'finalized' | 'partially_paid' | 'paid' | 'void' | 'refunded';

export interface TaxComponent {
  name: string;
  bps: number;
}

export interface TaxBreakdownItem {
  name: string;
  bps: number;
  amount_minor: number;
}

export interface BillingConfigResponse {
  restaurant_id: string;
  legal_name?: string | null;
  gstin?: string | null;
  state?: string | null;
  pin_code?: string | null;
  tagline?: string | null;
  show_gstin?: boolean;
  tax_inclusive: boolean;
  tax_components: TaxComponent[];
  service_charge_bps: number;
  rounding_mode?: 'none' | 'nearest_rupee' | 'floor_rupee' | 'ceil_rupee' | string;
  invoice_prefix: string;
  receipt_header?: string | null;
  receipt_footer?: string | null;
  receipt_terms?: string | null;
  receipt_return_message?: string | null;
  kot_header?: string | null;
  show_receipt_qr?: boolean;
  paper_width_mm?: 58 | 80 | 210 | number;
  upi_id?: string | null;
  upi_payee_name?: string | null;
  accept_upi_payments?: boolean;
  updated_at?: string | null;
}

export interface BillSplitShare {
  label: string;
  amount_minor: number;
  item_names: string[];
}

export interface BillSplitConfig {
  mode: 'equal' | 'by_item' | string;
  num_ways: number;
  total_minor: number;
  shares: BillSplitShare[];
}

export interface PaymentRecordResponse {
  id: string;
  restaurant_id: string;
  bill_id: string;
  method: PaymentMethod | string;
  status: PaymentStatus | string;
  amount_minor: number;
  refunded_amount_minor: number;
  refundable_minor: number;
  reference_code?: string | null;
  notes?: string | null;
  recorded_by?: string | null;
  recorded_by_email?: string | null;
  recorded_at: string;
  updated_at: string;
}

export interface RefundRecordResponse {
  id: string;
  restaurant_id: string;
  bill_id: string;
  payment_record_id: string;
  method: PaymentMethod | string;
  amount_minor: number;
  reason: string;
  actor_email: string;
  created_at: string;
}

export interface ReceiptSnapshot {
  bill_number?: string;
  order_id?: string;
  order_number?: string;
  table_number?: string;
  customer_name?: string | null;
  cashier_email?: string | null;
  timezone?: string;
  currency?: string;
  restaurant?: {
    name?: string;
    legal_name?: string;
    slug?: string | null;
    address?: string | null;
    city?: string | null;
    state?: string | null;
    pin_code?: string | null;
    country?: string | null;
    phone?: string | null;
    website?: string | null;
    tagline?: string | null;
    gstin?: string | null;
    has_logo?: boolean;
    receipt_header?: string | null;
    receipt_footer?: string | null;
    receipt_terms?: string | null;
    receipt_return_message?: string | null;
    kot_header?: string | null;
    show_receipt_qr?: boolean;
  };
  items?: Array<{
    item_name: string;
    quantity: number;
    variant_label?: string | null;
    addon_labels?: string[];
    combo_labels?: string[];
    specifications?: string | null;
    unit_price_minor: number;
    line_total_minor: number;
  }>;
  subtotal_minor?: number;
  discount_type?: string;
  discount_bps?: number;
  discount_minor?: number;
  discount_reason?: string | null;
  service_charge_minor?: number;
  round_off_minor?: number;
  tax_inclusive?: boolean;
  tax_breakdown?: TaxBreakdownItem[];
  tax_total_minor?: number;
  grand_total_minor?: number;
  finalized_at?: string;
}

export interface BillDetailResponse {
  id: string;
  restaurant_id: string;
  order_id: string;
  order_number: string;
  table_number: string;
  bill_number: string;
  status: BillStatus | string;
  currency: string;
  subtotal_minor: number;
  discount_type?: string;
  discount_bps?: number;
  discount_minor: number;
  discount_reason?: string | null;
  service_charge_minor: number;
  round_off_minor?: number;
  tax_breakdown: TaxBreakdownItem[];
  tax_total_minor: number;
  grand_total_minor: number;
  paid_minor: number;
  refunded_minor: number;
  outstanding_minor: number;
  customer_name?: string | null;
  split_config?: BillSplitConfig | null;
  receipt_snapshot: ReceiptSnapshot;
  version: number;
  created_by?: string | null;
  finalized_at?: string | null;
  finalized_by?: string | null;
  voided_at?: string | null;
  voided_by?: string | null;
  void_reason?: string | null;
  created_at: string;
  updated_at: string;
  payments: PaymentRecordResponse[];
  refunds: RefundRecordResponse[];
}

export interface ReceiptDocumentResponse {
  bill_id: string;
  bill_number: string;
  order_id: string;
  order_number: string;
  bill_status: string;
  bill_status_label: string;
  table_number: string;
  customer_name?: string | null;
  cashier_email?: string | null;
  branch_label?: string | null;
  currency: string;
  timezone: string;
  display_date: string;
  display_time: string;
  finalized_at?: string | null;
  is_draft: boolean;
  tax_inclusive: boolean;
  restaurant: {
    name: string;
    legal_name: string;
    slug?: string | null;
    address?: string | null;
    city?: string | null;
    state?: string | null;
    pin_code?: string | null;
    country?: string | null;
    phone?: string | null;
    website?: string | null;
    gstin?: string | null;
    tagline?: string | null;
    receipt_header?: string | null;
    receipt_footer?: string | null;
    receipt_terms?: string | null;
    receipt_return_message?: string | null;
    has_logo: boolean;
    logo_url?: string | null;
  };
  items: Array<{
    item_name: string;
    quantity: number;
    unit_price_minor: number;
    line_total_minor: number;
    variant_label?: string | null;
    addon_labels: string[];
    combo_labels: string[];
    specifications?: string | null;
  }>;
  subtotal_minor: number;
  discount_type: string;
  discount_bps: number;
  discount_minor: number;
  discount_reason?: string | null;
  service_charge_minor: number;
  tax_breakdown: TaxBreakdownItem[];
  tax_total_minor: number;
  round_off_minor: number;
  grand_total_minor: number;
  has_payment_records: boolean;
  paid_minor: number;
  refunded_minor: number;
  outstanding_minor: number;
  payments: Array<{
    method: string;
    method_label: string;
    amount_minor: number;
    reference_code?: string | null;
    status: string;
    recorded_at: string;
  }>;
  split_mode?: string | null;
  split_shares: BillSplitShare[];
  receipt_qr_url?: string | null;
  upi_payment?: {
    upi_id: string;
    payee_name?: string | null;
    amount_minor: number;
    currency: string;
  } | null;
}

export interface RevenueAnalyticsResponse {
  restaurant_id: string;
  currency: string;
  timezone: string;
  date_from: string;
  date_to: string;
  window_days: number;
  total_orders: number;
  completed_orders: number;
  closed_orders: number;
  cancelled_orders: number;
  rejected_orders: number;
  billed_orders: number;
  order_value_minor: number;
  gross_billed_minor: number;
  net_billed_minor: number;
  recorded_collections_minor: number;
  has_payment_records: boolean;
  payment_tracking_note: string;
  average_order_value_minor: number;
  average_bill_value_minor: number;
  previous_gross_billed_minor: number;
  revenue_growth_bps: number | null;
  daily_series: Array<{ date: string; orders_count: number; order_value_minor: number; billed_revenue_minor: number; billed_count: number }>;
  weekly_series: Array<{ week: string; orders_count: number; order_value_minor: number; billed_revenue_minor: number }>;
  monthly_series: Array<{ month: string; orders_count: number; order_value_minor: number; billed_revenue_minor: number }>;
  peak_hours: Array<{ hour: number; orders_count: number; order_value_minor: number }>;
}

export interface DishAnalyticsItem {
  item_id: string;
  item_name: string;
  category: string;
  quantity_sold: number;
  rejected_quantity: number;
  revenue_minor: number;
  revenue_share_bps: number;
  previous_revenue_minor: number;
  trend_delta_bps: number | null;
}

export interface DishAnalyticsResponse {
  restaurant_id: string;
  currency: string;
  timezone: string;
  date_from: string;
  date_to: string;
  total_quantity_sold: number;
  total_rejected_quantity: number;
  total_revenue_minor: number;
  total_items: number;
  offset: number;
  limit: number;
  best_selling: DishAnalyticsItem[];
  least_selling: DishAnalyticsItem[];
  category_performance: Array<{ category: string; quantity_sold: number; revenue_minor: number; item_count: number; revenue_share_bps: number }>;
  items: DishAnalyticsItem[];
}

export interface TableAnalyticsResponse {
  restaurant_id: string;
  currency: string;
  timezone: string;
  date_from: string;
  date_to: string;
  window_days: number;
  tables: Array<{
    table_id?: string | null;
    table_name: string;
    section?: string | null;
    is_archived: boolean;
    orders_count: number;
    billed_count: number;
    order_value_minor: number;
    billed_revenue_minor: number;
    average_bill_minor: number;
    avg_dining_duration_minutes: number | null;
    turnover_per_day_x100: number;
    qr_visits: number;
    menu_views: number;
    visit_to_order_bps: number | null;
  }>;
}

export interface PortfolioAnalyticsResponse {
  window_days: number;
  restaurant_count: number;
  total_orders: number;
  total_order_value_minor: number;
  total_billed_revenue_minor: number;
  total_qr_visits: number;
  restaurants: Array<{
    restaurant_id: string;
    name: string;
    slug: string;
    role: string;
    currency: string;
    city?: string | null;
    orders_count: number;
    completed_orders: number;
    order_value_minor: number;
    billed_revenue_minor: number;
    average_order_value_minor: number;
    qr_visits: number;
  }>;
  daily_series: Array<{ date: string; orders_count: number; billed_revenue_minor: number }>;
}

export interface AskPalateAnalyticsResponse {
  restaurant_id: string;
  timezone: string;
  date_from: string;
  date_to: string;
  conversation_turns: number;
  unique_sessions: number;
  recommendations_served_turns: number;
  total_recommendations_shown: number;
  recommendation_clicks: number;
  shortlist_adds: number;
  order_conversions: number;
  unfulfilled_requests_count: number;
  acceptance_rate_bps: number | null;
  conversion_rate_bps: number | null;
  prompt_tokens: number;
  completion_tokens: number;
  embedding_calls: number;
  estimated_cost_micros: number;
  avg_latency_ms: number;
  top_recommended_dishes: Array<{ item_id: string; item_name: string; count: number }>;
  dietary_trends: Array<{ label: string; count: number }>;
  taste_trends: Array<{ label: string; count: number }>;
  faq_clusters: Array<{ query: string; count: number }>;
  unfulfilled_requests: Array<{ reason: string; count: number }>;
  model_usage: Array<{ model_name: string; calls: number; prompt_tokens: number; completion_tokens: number; estimated_cost_micros: number }>;
}

export interface MenuEngineeringResponse {
  restaurant_id: string;
  currency: string;
  date_from: string;
  date_to: string;
  total_sold_items: number;
  costed_items_count: number;
  uncosted_items_count: number;
  avg_unit_margin_minor: number | null;
  popularity_threshold_qty: number | null;
  total_profit_minor: number | null;
  quadrant_counts: { star: number; plowhorse: number; puzzle: number; dog: number; unclassified: number };
  empty_cost_notice: string | null;
  items: Array<{
    item_id: string;
    item_name: string;
    category: string;
    quantity_sold: number;
    revenue_minor: number;
    avg_unit_price_minor: number;
    ingredient_cost_minor: number | null;
    unit_margin_minor: number | null;
    total_profit_minor: number | null;
    margin_bps: number | null;
    menu_mix_bps: number;
    quadrant: 'star' | 'plowhorse' | 'puzzle' | 'dog' | 'unclassified' | string;
  }>;
}

export interface DemandForecastResponse {
  restaurant_id: string;
  currency: string;
  timezone: string;
  eligible: boolean;
  is_estimate: boolean;
  history_days: number;
  min_required_days: number;
  confidence: string;
  trend_adjustment_bps: number;
  forecast_days: Array<{
    date: string;
    weekday: string;
    expected_orders: number;
    low_orders: number;
    high_orders: number;
    expected_order_value_minor: number;
  }>;
  expected_popular_dishes: Array<{
    item_id: string;
    item_name: string;
    recent_28d_quantity: number;
    expected_next_7d_quantity: number;
  }>;
  limitations: string[];
}

export interface AiBusinessInsightsResponse {
  source: 'ai_grounded' | 'deterministic_fallback' | string;
  model_name?: string | null;
  cached: boolean;
  summary: string;
  observations: Array<{ metric_key: string; statement: string; metric_value: string }>;
  recommendations: Array<{ title: string; rationale: string; priority: string; category: string }>;
  disclaimer: string;
}

export interface ScheduledReportConfigResponse {
  id: string;
  restaurant_id: string;
  name: string;
  report_category: 'revenue' | 'items' | 'tables' | 'bills' | string;
  export_format: 'csv' | 'xlsx' | 'pdf' | string;
  cadence: 'daily' | 'weekly' | 'monthly' | string;
  window_days: number;
  timezone: string;
  delivery_mode: string;
  recipient_label?: string | null;
  is_active: boolean;
  last_run_at?: string | null;
  next_run_at?: string | null;
  created_by?: string | null;
  created_at: string;
  recent_runs: Array<{
    id: string;
    status: string;
    report_category: string;
    export_format: string;
    row_count: number;
    summary_payload: Record<string, unknown>;
    error_message?: string | null;
    started_at?: string | null;
    completed_at?: string | null;
  }>;
}

export interface BillingSummaryResponse {
  total_bills: number;
  paid_bills: number;
  partially_paid_bills: number;
  unpaid_bills: number;
  refunded_bills: number;
  total_collections_minor: number;
  collections_by_method: Record<string, number>;
}

export interface BillingDashboardResponse {
  summary: BillingSummaryResponse;
  bills: BillDetailResponse[];
}

export interface PublicOrderItemPayload {
  item_id: string;
  quantity: number;
  variant_id?: string | null;
  addon_ids?: string[];
  combo_selections?: Record<string, string[]>;
  specifications?: string | null;
}

export interface PublicOrderCreatePayload {
  table_number: string;
  menu_id?: string | null;
  table_code?: string | null;
  customer_notes?: string | null;
  client_request_id?: string | null;
  items: PublicOrderItemPayload[];
}
export type TableResponse = ApiSchemas['TableResponse'];
export type PublicTableResolutionResponse = ApiSchemas['PublicTableResolutionResponse'];
export type RestaurantAnalyticsSummaryResponse = ApiSchemas['RestaurantAnalyticsSummaryResponse'];
export type TableAnalyticsSummary = ApiSchemas['TableAnalyticsSummary'];
export type DailyAnalyticsPoint = ApiSchemas['DailyAnalyticsPoint'];
export type StudioSessionResponse = ApiSchemas['StudioSessionResponse'];
export type StudioProposal = ApiSchemas['StudioProposal'];
export type StudioApplyResponse = ApiSchemas['StudioApplyResponse'];
export type StudioIngestResponse = ApiSchemas['StudioIngestResponse'];
export type TranscriptionResponse = ApiSchemas['TranscriptionResponse'];

export const API_BASE_URL = process.env.NEXT_PUBLIC_PALATE_STAGING === "true" ? "" :
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  (typeof window !== 'undefined'
    ? `${window.location.protocol}//${window.location.hostname}:8000`
    : 'http://127.0.0.1:8000');

export class ApiError extends Error {
  status: number;
  detail: unknown;
  requestId?: string | null;

  constructor(status: number, message: string, detail?: unknown, requestId?: string | null) {
    super(message);
    this.status = status;
    this.detail = detail;
    this.requestId = requestId;
  }
}

type TokenGetter = () => string | null;
type UnauthorizedHandler = () => Promise<string | null>;

let _getToken: TokenGetter = () => null;
let _onUnauthorized: UnauthorizedHandler = async () => null;

export function configureApiAuth(
  getToken: TokenGetter,
  onUnauthorized: UnauthorizedHandler
): void {
  _getToken = getToken;
  _onUnauthorized = onUnauthorized;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & {
    skipAuth?: boolean;
    isFormData?: boolean;
    onResponse?: (resp: Response) => void;
  } = {}
): Promise<T> {
  const {
    skipAuth = false,
    isFormData = false,
    onResponse,
    headers: customHeaders,
    ...rest
  } = options;

  const buildHeaders = (token: string | null): HeadersInit => {
    const h: Record<string, string> = {};
    if (!isFormData) {
      h['Content-Type'] = 'application/json';
    }
    if (!skipAuth && token) {
      h['Authorization'] = `Bearer ${token}`;
    }
    return { ...h, ...(customHeaders as Record<string, string> | undefined) };
  };

  const url = `${API_BASE_URL}${path}`;
  let resp = await fetch(url, { ...rest, headers: buildHeaders(_getToken()) });

  if (resp.status === 401 && !skipAuth) {
    const refreshedToken = await _onUnauthorized();
    if (refreshedToken) {
      resp = await fetch(url, { ...rest, headers: buildHeaders(refreshedToken) });
    }
  }

  if (onResponse) {
    onResponse(resp);
  }

  const text = await resp.text();
  let data: Record<string, unknown> | null = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!resp.ok) {
    const detail = data?.detail ?? data?.error ?? (text || resp.statusText);
    const msg = typeof detail === 'string' ? detail : JSON.stringify(detail);
    throw new ApiError(resp.status, msg, detail, (data?.request_id as string | null | undefined) ?? undefined);
  }

  return data as T;
}

export async function apiFetchBlob(
  path: string,
  options: RequestInit & { skipAuth?: boolean } = {}
): Promise<Blob> {
  const { skipAuth = false, headers: customHeaders, ...rest } = options;

  const buildHeaders = (token: string | null): HeadersInit => {
    const h: Record<string, string> = {};
    if (rest.body && typeof rest.body === 'string') {
      h['Content-Type'] = 'application/json';
    }
    if (!skipAuth && token) {
      h['Authorization'] = `Bearer ${token}`;
    }
    return { ...h, ...(customHeaders as Record<string, string> | undefined) };
  };

  const url = `${API_BASE_URL}${path}`;
  let resp = await fetch(url, { ...rest, headers: buildHeaders(_getToken()) });

  if (resp.status === 401 && !skipAuth) {
    const refreshedToken = await _onUnauthorized();
    if (refreshedToken) {
      resp = await fetch(url, { ...rest, headers: buildHeaders(refreshedToken) });
    }
  }

  if (!resp.ok) {
    const text = await resp.text();
    let detail: unknown = resp.statusText;
    try {
      const parsed = text ? JSON.parse(text) : null;
      detail = parsed?.detail ?? parsed?.error ?? resp.statusText;
    } catch {
      detail = text || resp.statusText;
    }
    const msg = typeof detail === 'string' ? detail : JSON.stringify(detail);
    throw new ApiError(resp.status, msg, detail);
  }

  return await resp.blob();
}

async function _consumeSseStream(
  resp: Response,
  onEvent: (eventName: string, data: unknown) => void
): Promise<void> {
  if (!resp.ok || !resp.body) {
    throw new ApiError(resp.status, `Stream connection failed (${resp.status})`);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split('\n\n');
    buffer = chunks.pop() ?? '';

    for (const chunk of chunks) {
      const lines = chunk.split('\n');
      let eventName = 'message';
      const dataLines: string[] = [];
      for (const line of lines) {
        if (line.startsWith(':')) continue;
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length > 0) {
        try {
          onEvent(eventName, JSON.parse(dataLines.join('\n')));
        } catch {
          // Ignore malformed event frame
        }
      }
    }
  }
}

export async function streamAuthenticatedEvents(
  path: string,
  onEvent: (eventName: string, data: unknown) => void,
  signal: AbortSignal
): Promise<void> {
  const token = _getToken();
  const headers: Record<string, string> = { Accept: 'text/event-stream' };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  const resp = await fetch(`${API_BASE_URL}${path}`, { headers, signal });
  await _consumeSseStream(resp, onEvent);
}

export async function streamPublicOrderEvents(
  slug: string,
  orderId: string,
  orderSessionToken: string,
  onEvent: (eventName: string, data: unknown) => void,
  signal: AbortSignal
): Promise<void> {
  const path = `/api/v1/public/restaurants/${encodeURIComponent(slug)}/orders/${encodeURIComponent(orderId)}/stream`;
  const resp = await fetch(`${API_BASE_URL}${path}`, {
    headers: {
      Accept: 'text/event-stream',
      'X-Palate-Order-Session': orderSessionToken,
    },
    signal,
  });
  await _consumeSseStream(resp, onEvent);
}
