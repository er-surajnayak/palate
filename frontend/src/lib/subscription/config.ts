/**
 * Slice B subscription entitlements (R154 / R143 / R147 + trial banners).
 *
 * Config-driven on purpose: pricing is TBD (Suraj decides) and the feature
 * matrix may change, so plans/entitlements live here, not in components.
 * When Slice A's entitlement contract freezes, replace FIXTURE_SUBSCRIPTION
 * with the contract response; the shapes below are the frontend contract.
 * There is no free plan. The 30-day Starter-level trial is a state/banner,
 * never a plan.
 */

export type PlanId = 'starter' | 'professional' | 'enterprise';

export interface PlanEntitlements {
  outlets: string;
  tablesQr: string;
  analytics: string;
  crm: string;
  kitchen: string;
  aiAgent: string;
  support: string;
}

export interface SubscriptionPlan {
  id: PlanId;
  name: string;
  /** Display price. Pricing is TBD — never invent amounts. */
  priceLabel: string;
  recommended?: boolean;
  /** Commission on orders, percent. Sheet values 1 / 0 / 0 — NOT yet confirmed by Suraj. */
  commissionPercent: number;
  entitlements: PlanEntitlements;
}

export const TRIAL_DAYS = 30;

export const SUBSCRIPTION_PLANS: SubscriptionPlan[] = [
  {
    id: 'starter',
    name: 'Starter',
    priceLabel: 'Pricing TBD',
    commissionPercent: 1,
    entitlements: {
      outlets: '1 outlet',
      tablesQr: 'Table cap + paid extras (TBD)',
      analytics: 'Basic analytics',
      crm: 'Basic guest insights',
      kitchen: 'Basic KDS',
      aiAgent: 'Trial credits included',
      support: 'Standard support',
    },
  },
  {
    id: 'professional',
    name: 'Professional',
    priceLabel: 'Pricing TBD',
    recommended: true,
    commissionPercent: 0,
    entitlements: {
      outlets: 'Multiple outlets (paid extras)',
      tablesQr: 'Higher table cap + paid extras (TBD)',
      analytics: 'Advanced analytics',
      crm: 'CRM included',
      kitchen: 'Station routing',
      aiAgent: 'Monthly credits · owner-approved edits',
      support: 'Priority support',
    },
  },
  {
    id: 'enterprise',
    name: 'Enterprise',
    priceLabel: 'Custom quote',
    commissionPercent: 0,
    entitlements: {
      outlets: 'Custom outlets',
      tablesQr: 'Custom table cap',
      analytics: 'Enterprise analytics',
      crm: 'Enterprise CRM',
      kitchen: 'Multi-station / POS',
      aiAgent: 'Highest monthly credits · full workflows',
      support: 'Dedicated support',
    },
  },
];

/** Included on every plan (Master Subscription Draft direction). */
export const INCLUDED_EVERYWHERE = [
  'QR menu with manual edits',
  'Unlimited Ask Palate AI search',
  'AI Menu Studio (fair-use safeguards)',
] as const;

export type TrialState = 'active' | 'ending' | 'expired' | 'none';

export interface SubscriptionUsage {
  planId: PlanId;
  trialState: TrialState;
  trialDaysLeft: number;
  renewalLabel: string;
  outletsUsed: number;
  outletsCap: number | null;
  tablesUsed: number;
  tablesCap: number | null;
  /** Insight only — Ask Palate search is unlimited, never capped here. */
  askPalateSearchesThisMonth: number;
}

/**
 * Fixture data (labelled in the UI) until Slice A's entitlement contract
 * freezes. Do not treat these numbers as real account data.
 */
export const FIXTURE_SUBSCRIPTION: SubscriptionUsage = {
  planId: 'starter',
  trialState: 'active',
  trialDaysLeft: 18,
  renewalLabel: 'Trial ends in 18 days (fixture)',
  outletsUsed: 1,
  outletsCap: 1,
  tablesUsed: 12,
  tablesCap: 20,
  askPalateSearchesThisMonth: 1240,
};

export function planById(id: PlanId): SubscriptionPlan {
  return SUBSCRIPTION_PLANS.find((p) => p.id === id) ?? SUBSCRIPTION_PLANS[0];
}

export function planRank(id: PlanId): number {
  return SUBSCRIPTION_PLANS.findIndex((p) => p.id === id);
}
