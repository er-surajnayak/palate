import { apiFetch } from './api-client';

/**
 * Slice D subscription lifecycle client.
 * Types mirror the parent-implemented API contract exactly; pricing/caps are
 * nullable by design (TBD / Custom) and must never be invented in the UI.
 */

export type PlanCode = 'starter' | 'professional' | 'enterprise';
export type SubscriptionState = 'trial' | 'active' | 'past_due' | 'cancelled';
export type AddOnActivationStatus =
  | 'requested'
  | 'active'
  | 'rejected'
  | 'cancelled'
  | 'expired';
export type InvoicePaymentMethod = 'cash' | 'upi_offline' | 'card_pos' | 'other';

export interface SubscriptionRecord {
  id: string;
  plan_code: PlanCode;
  state: SubscriptionState;
  trial_started_at: string | null;
  trial_ends_at: string | null;
  current_period_started_at: string | null;
  current_period_ends_at: string | null;
  cancelled_at: string | null;
  entitlement_snapshot: Record<string, unknown> | null;
}

export interface PlanConfig {
  plan_code: PlanCode;
  version: number | string;
  included_tables: number | null;
  included_outlets: number | null;
  features: string[];
  commission_bps: number | null;
  price_minor: number | null;
  currency: string | null;
  is_active: boolean;
}

export interface SubscriptionUsage {
  tables_used: number;
  tables_allowance: number | null;
  tables_excess: number;
  outlets_used: number;
  outlets_allowance: number | null;
  outlets_excess: number;
  plan_held_table_ids: string[];
}

export interface AddOnCatalogItem {
  code: string;
  name: string;
  description: string | null;
  extra_tables: number;
  extra_outlets: number;
  features: string[];
  price_minor: number | null;
  currency: string | null;
  is_active: boolean;
}

export interface AddOnActivation {
  id: string;
  catalog_code: string;
  quantity: number;
  status: AddOnActivationStatus;
  requested_at: string | null;
  activated_at: string | null;
  ends_at: string | null;
  note: string | null;
}

export interface AddOnsPayload {
  catalog: AddOnCatalogItem[];
  activations: AddOnActivation[];
}

export interface PendingPlanChange {
  id: string;
  from_plan: PlanCode;
  to_plan: PlanCode;
  status: string;
  effective_at: string | null;
  excess_snapshot: Record<string, unknown> | null;
  resolution: Record<string, unknown> | null;
}

export interface InvoicesSummary {
  open_count: number;
  overdue_count: number;
  outstanding_minor: number;
  currency: string | null;
}

export interface SubscriptionOverview {
  restaurant_id: string;
  subscription: SubscriptionRecord | null;
  plans: PlanConfig[];
  trial_duration_days: number;
  usage: SubscriptionUsage;
  add_ons: AddOnsPayload;
  pending_plan_change: PendingPlanChange | null;
  invoices_summary: InvoicesSummary;
}

export interface ResourcePreview {
  used: number;
  allowance: number | null;
  excess: number;
  excess_ids: string[];
}

export interface PlanPreview {
  current_plan: PlanCode | null;
  target_plan: PlanCode;
  state: string | null;
  is_downgrade: boolean;
  requires_excess_resolution: boolean;
  tables: ResourcePreview;
  outlets: ResourcePreview;
  gained_features: string[];
  lost_features: string[];
  pricing_status: 'tbd' | 'configured';
  target_price_minor: number | null;
  currency: string | null;
}

export interface PlanChange {
  id: string;
  from_plan: PlanCode;
  to_plan: PlanCode;
  status: string;
  effective_at: string | null;
  excess_snapshot?: Record<string, unknown> | null;
  resolution?: Record<string, unknown> | null;
}

export interface SubscriptionInvoiceLineItem {
  id: string;
  description: string;
  quantity: number;
  unit_amount_minor: number;
  tax_bps: number;
  tax_minor: number;
  total_minor: number;
}

export interface SubscriptionInvoicePayment {
  id: string;
  method: InvoicePaymentMethod | string;
  amount_minor: number;
  reference_code: string | null;
  notes: string | null;
  recorded_at: string | null;
  recorded_by_email: string | null;
}

export interface SubscriptionInvoice {
  id: string;
  invoice_number: string;
  status: string;
  currency: string;
  subtotal_minor: number;
  tax_total_minor: number;
  total_minor: number;
  paid_minor: number;
  outstanding_minor: number;
  period_started_at: string | null;
  period_ends_at: string | null;
  issued_at: string | null;
  due_at: string | null;
  paid_at: string | null;
  voided_at: string | null;
  notes: string | null;
  line_items: SubscriptionInvoiceLineItem[];
  payments: SubscriptionInvoicePayment[];
}

export interface ExcessResolution {
  keep_table_ids: string[];
  plan_hold_table_ids: string[];
}

const base = (restaurantId: string) =>
  `/api/v1/restaurants/${encodeURIComponent(restaurantId)}/subscription`;

export function fetchSubscriptionOverview(
  restaurantId: string,
  signal?: AbortSignal,
): Promise<SubscriptionOverview> {
  return apiFetch<SubscriptionOverview>(base(restaurantId), { signal });
}

export function startSubscriptionTrial(restaurantId: string): Promise<SubscriptionOverview> {
  return apiFetch<SubscriptionOverview>(`${base(restaurantId)}/trial`, { method: 'POST' });
}

export function previewPlanChange(
  restaurantId: string,
  targetPlan: PlanCode,
): Promise<PlanPreview> {
  return apiFetch<PlanPreview>(`${base(restaurantId)}/plan-preview`, {
    method: 'POST',
    body: JSON.stringify({ target_plan: targetPlan }),
  });
}

export function createPlanChange(
  restaurantId: string,
  payload: {
    target_plan: PlanCode;
    effective_at?: string | null;
    excess_resolution?: ExcessResolution;
    client_request_id?: string;
  },
): Promise<PlanChange> {
  return apiFetch<PlanChange>(`${base(restaurantId)}/plan-changes`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function applyPlanChange(restaurantId: string, id: string): Promise<PlanChange> {
  return apiFetch<PlanChange>(
    `${base(restaurantId)}/plan-changes/${encodeURIComponent(id)}/apply`,
    { method: 'POST' },
  );
}

export function cancelPlanChange(restaurantId: string, id: string): Promise<PlanChange> {
  return apiFetch<PlanChange>(
    `${base(restaurantId)}/plan-changes/${encodeURIComponent(id)}/cancel`,
    { method: 'POST' },
  );
}

export function fetchAddOns(restaurantId: string, signal?: AbortSignal): Promise<AddOnsPayload> {
  return apiFetch<AddOnsPayload>(`${base(restaurantId)}/add-ons`, { signal });
}

export function requestAddOn(
  restaurantId: string,
  payload: { catalog_code: string; quantity: number; note?: string; client_request_id?: string },
): Promise<AddOnActivation> {
  return apiFetch<AddOnActivation>(`${base(restaurantId)}/add-ons/requests`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function cancelAddOn(restaurantId: string, id: string): Promise<AddOnActivation> {
  return apiFetch<AddOnActivation>(
    `${base(restaurantId)}/add-ons/${encodeURIComponent(id)}/cancel`,
    { method: 'POST' },
  );
}

/** Platform-admin/manual only; UI must gate on account_role. */
export function activateAddOn(restaurantId: string, id: string): Promise<AddOnActivation> {
  return apiFetch<AddOnActivation>(
    `${base(restaurantId)}/add-ons/${encodeURIComponent(id)}/activate`,
    { method: 'POST' },
  );
}

export function rejectAddOn(restaurantId: string, id: string): Promise<AddOnActivation> {
  return apiFetch<AddOnActivation>(
    `${base(restaurantId)}/add-ons/${encodeURIComponent(id)}/reject`,
    { method: 'POST' },
  );
}

export function fetchInvoices(
  restaurantId: string,
  signal?: AbortSignal,
): Promise<{ invoices: SubscriptionInvoice[] }> {
  return apiFetch<{ invoices: SubscriptionInvoice[] }>(`${base(restaurantId)}/invoices`, {
    signal,
  });
}

export function createInvoice(
  restaurantId: string,
  payload: {
    period_started_at?: string | null;
    period_ends_at?: string | null;
    due_at?: string | null;
    currency?: string;
    line_items: Array<{
      description: string;
      quantity: number;
      unit_amount_minor: number;
      tax_bps?: number;
    }>;
    notes?: string;
    issue?: boolean;
    client_request_id?: string;
  },
): Promise<SubscriptionInvoice> {
  return apiFetch<SubscriptionInvoice>(`${base(restaurantId)}/invoices`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchInvoice(
  restaurantId: string,
  id: string,
  signal?: AbortSignal,
): Promise<SubscriptionInvoice> {
  return apiFetch<SubscriptionInvoice>(
    `${base(restaurantId)}/invoices/${encodeURIComponent(id)}`,
    { signal },
  );
}

export function recordInvoicePayment(
  restaurantId: string,
  id: string,
  payload: {
    method: InvoicePaymentMethod;
    amount_minor: number;
    reference_code?: string;
    notes?: string;
    client_request_id?: string;
  },
): Promise<SubscriptionInvoice> {
  return apiFetch<SubscriptionInvoice>(
    `${base(restaurantId)}/invoices/${encodeURIComponent(id)}/payments`,
    { method: 'POST', body: JSON.stringify(payload) },
  );
}

export function voidInvoice(
  restaurantId: string,
  id: string,
  reason?: string,
): Promise<SubscriptionInvoice> {
  return apiFetch<SubscriptionInvoice>(
    `${base(restaurantId)}/invoices/${encodeURIComponent(id)}/void`,
    { method: 'POST', body: JSON.stringify({ reason: reason || undefined }) },
  );
}

/* ---------- display helpers (no invented pricing/caps) ---------- */

export const PLAN_LABELS: Record<PlanCode, string> = {
  starter: 'Starter',
  professional: 'Professional',
  enterprise: 'Enterprise',
};

export function planLabel(code: string | null | undefined): string {
  if (!code) return 'No plan yet';
  return PLAN_LABELS[code as PlanCode] ?? code;
}

export function stateLabel(state: string | null | undefined): string {
  switch (state) {
    case 'trial':
      return 'Trial';
    case 'active':
      return 'Active';
    case 'past_due':
      return 'Past due';
    case 'cancelled':
      return 'Cancelled';
    default:
      return state ? state.replace(/_/g, ' ') : 'Not started';
  }
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
}

/** Null allowance = Custom / not capped in config; never invent a number. */
export function allowanceLabel(allowance: number | null | undefined): string {
  return allowance === null || allowance === undefined ? 'Custom' : String(allowance);
}

export function priceLabel(
  priceMinor: number | null | undefined,
  currency: string | null | undefined,
): string {
  if (priceMinor === null || priceMinor === undefined) return 'Pricing to be confirmed';
  const cur = currency || 'INR';
  const amount = (priceMinor / 100).toLocaleString('en-IN', {
    minimumFractionDigits: priceMinor % 100 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  });
  return cur === 'INR' ? `₹${amount}` : `${cur} ${amount}`;
}

export function moneyLabel(minor: number, currency: string | null | undefined): string {
  return priceLabel(minor, currency || 'INR');
}

export function featureLabel(feature: string): string {
  return feature.replace(/[_-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export function newClientRequestId(prefix: string): string {
  const rand =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return `${prefix}-${rand}`;
}
