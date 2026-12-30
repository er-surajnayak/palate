/**
 * A3 subscription display helpers.
 *
 * Plan/entitlement values now come from the real backend
 * (GET /api/v1/plans + GET /api/v1/subscription); this file only holds
 * labels/formatting. Pricing is TBD (never invent amounts), there is no
 * free plan, and the 30-day Starter-level trial is a state, not a plan.
 */

export type PlanId = 'starter' | 'professional' | 'enterprise';

export const PLAN_ORDER: PlanId[] = ['starter', 'professional', 'enterprise'];

export function planRank(id: string): number {
  const rank = PLAN_ORDER.indexOf(id as PlanId);
  return rank === -1 ? 0 : rank;
}

/** Included on every plan (Master Subscription Draft direction). */
export const INCLUDED_EVERYWHERE = [
  'QR menu with manual edits',
  'Unlimited Ask Palate AI search',
  'AI Menu Studio (fair-use safeguards)',
] as const;

/** Human labels for backend entitlement keys (plan_entitlements.json). */
export const ENTITLEMENT_LABELS: Record<string, string> = {
  max_restaurants: 'Outlets',
  max_tables_per_restaurant: 'Tables & QR per outlet',
  max_kitchen_managers_per_restaurant: 'Kitchen managers per outlet',
  max_scheduled_reports_per_restaurant: 'Scheduled reports',
  max_ai_insights_per_hour: 'AI insights / hour',
  agent_credits_monthly: 'AI agent credits / month',
  menu_management: 'Menu management',
  live_guest_ordering_kds: 'Live guest ordering + KDS',
  offline_billing_receipts_kot: 'Billing, receipts & KOT',
  ai_menu_studio_voice: 'AI Menu Studio voice',
  ask_palate_ai_concierge: 'Ask Palate AI search',
  palate_ai_agent: 'Palate AI agent',
  analytics_core: 'Core analytics',
  analytics_ask_palate_telemetry: 'Ask Palate analytics',
  bi_menu_engineering_forecasting: 'BI forecasting',
  bi_exports_and_scheduled_reports: 'BI exports & scheduled reports',
  multi_restaurant_portfolio: 'Multi-outlet portfolio',
  custom_branding_white_label: 'Custom branding',
  priority_support_sla: 'Priority support',
};

/** Rows shown in plan cards / comparison, in display order. */
export const ENTITLEMENT_ROW_KEYS = [
  'max_restaurants',
  'max_tables_per_restaurant',
  'agent_credits_monthly',
  'analytics_core',
  'bi_menu_engineering_forecasting',
  'bi_exports_and_scheduled_reports',
  'multi_restaurant_portfolio',
  'custom_branding_white_label',
  'priority_support_sla',
] as const;

export function formatEntitlementValue(value: boolean | number | null | undefined): string {
  if (value === null || value === undefined) return 'Unlimited';
  if (typeof value === 'boolean') return value ? 'Included' : 'Not included';
  return value.toLocaleString('en-IN');
}

export function priceLabel(plan: {
  plan_code: string;
  pricing_configured: boolean;
  currency?: string | null;
  monthly_price_minor?: number | null;
}): string {
  if (plan.pricing_configured && plan.monthly_price_minor != null) {
    const amount = (plan.monthly_price_minor / 100).toLocaleString('en-IN');
    return `${plan.currency ?? ''} ${amount}/month`.trim();
  }
  return plan.plan_code === 'enterprise' ? 'Custom quote' : 'Pricing TBD';
}
