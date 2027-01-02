import { expect, test, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/subscription-screenshots');
test.use({ serviceWorkers: 'block' });

const restaurant = {
  id: 'rest-sub-1',
  name: 'Spice Courtyard',
  slug: 'spice-courtyard',
  currency: 'INR',
  timezone: 'Asia/Kolkata',
  status: 'active',
  role: 'owner',
  description: null,
  address: null,
  city: 'Bengaluru',
  country: 'India',
  phone: null,
  email: null,
  website: null,
  cuisine_types: [],
  operating_hours: {},
  branding_metadata: {},
  logo_url: null,
  cover_url: null,
  menu_publication_status: 'published',
  menu_item_count: 0,
  table_count: 12,
  active_qr_count: 12,
};

const entitlements = {
  starter: {
    max_restaurants: 1, max_tables_per_restaurant: 15, max_kitchen_managers_per_restaurant: 2,
    max_scheduled_reports_per_restaurant: 0, max_ai_insights_per_hour: 2, palate_ai_agent: true,
    agent_credits_monthly: 100, menu_management: true, live_guest_ordering_kds: true,
    offline_billing_receipts_kot: true, ai_menu_studio_voice: true, ask_palate_ai_concierge: true,
    analytics_core: true, analytics_ask_palate_telemetry: true, bi_menu_engineering_forecasting: false,
    bi_exports_and_scheduled_reports: false, multi_restaurant_portfolio: false,
    custom_branding_white_label: false, priority_support_sla: false,
  },
  professional: {
    max_restaurants: 5, max_tables_per_restaurant: 75, max_kitchen_managers_per_restaurant: 10,
    max_scheduled_reports_per_restaurant: 5, max_ai_insights_per_hour: 6, palate_ai_agent: true,
    agent_credits_monthly: 1000, menu_management: true, live_guest_ordering_kds: true,
    offline_billing_receipts_kot: true, ai_menu_studio_voice: true, ask_palate_ai_concierge: true,
    analytics_core: true, analytics_ask_palate_telemetry: true, bi_menu_engineering_forecasting: true,
    bi_exports_and_scheduled_reports: true, multi_restaurant_portfolio: true,
    custom_branding_white_label: false, priority_support_sla: false,
  },
  enterprise: {
    max_restaurants: null, max_tables_per_restaurant: null, max_kitchen_managers_per_restaurant: null,
    max_scheduled_reports_per_restaurant: null, max_ai_insights_per_hour: 30, palate_ai_agent: true,
    agent_credits_monthly: 5000, menu_management: true, live_guest_ordering_kds: true,
    offline_billing_receipts_kot: true, ai_menu_studio_voice: true, ask_palate_ai_concierge: true,
    analytics_core: true, analytics_ask_palate_telemetry: true, bi_menu_engineering_forecasting: true,
    bi_exports_and_scheduled_reports: true, multi_restaurant_portfolio: true,
    custom_branding_white_label: true, priority_support_sla: true,
  },
} as const;

type PlanCode = keyof typeof entitlements;

function planEntry(code: PlanCode, name: string) {
  return {
    plan_code: code, display_name: name, pricing_status: 'tbd', pricing_configured: false,
    currency: null, monthly_price_minor: null, annual_price_minor: null,
    credits_status: 'tbd', credits_configured: false, included_credits_monthly: null,
    entitlements: entitlements[code],
  };
}

function subscription(plan: PlanCode, version: number) {
  return {
    id: 'sub-1', plan_code: plan, status: 'trialing', effective_status: 'trialing',
    is_entitled_for_writes: true, read_only_access: true, data_export_allowed: true,
    plan_selection_allowed: true,
    trial_started_at: '2026-12-18T00:00:00Z', trial_ends_at: '2027-01-17T00:00:00Z',
    trial_days_remaining: 18, current_period_starts_at: null, current_period_ends_at: null,
    grace_ends_at: null, canceled_at: null, pricing_status: 'tbd', pricing_configured: false,
    credits_status: 'tbd', credits_configured: false, version,
    usage: { active_restaurants: 1, archived_restaurants: 0, max_restaurants: entitlements[plan].max_restaurants },
    entitlements: entitlements[plan], active_overrides: [],
  };
}

async function mockApi(page: Page) {
  let currentPlan: PlanCode = 'starter';
  let version = 1;
  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'owner-sub-token'));
  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const pathname = new URL(req.url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (pathname === '/api/v1/auth/mode') {
      return json({ mode: 'development', dev_auth_enabled: true, google_oauth_ready: false });
    }
    if (pathname === '/api/v1/auth/me') {
      return json({ id: 'owner-1', email: 'owner@example.test', full_name: 'Test Owner', is_active: true, account_role: 'standard' });
    }
    if (pathname === '/api/v1/restaurants') return json([restaurant]);
    if (pathname === '/api/v1/plans') {
      return json({
        schema_version: '1.0', pricing_status: 'tbd', credits_status: 'tbd',
        trial_defaults: { enabled: true, duration_days: 30, default_plan_code: 'starter' },
        plans: [planEntry('starter', 'Starter'), planEntry('professional', 'Professional'), planEntry('enterprise', 'Enterprise')],
      });
    }
    if (pathname === '/api/v1/subscription' && req.method() === 'GET') {
      return json(subscription(currentPlan, version));
    }
    if (pathname === '/api/v1/subscription/plan' && req.method() === 'PATCH') {
      const body = req.postDataJSON() as { plan_code: PlanCode; expected_version: number };
      expect(body.expected_version).toBe(version);
      expect(req.headers()['idempotency-key']).toBeTruthy();
      currentPlan = body.plan_code;
      version += 1;
      return json(subscription(currentPlan, version));
    }
    if (pathname === '/api/v1/subscription/events') {
      return json({
        total: 1, limit: 10, offset: 0,
        items: [{
          id: 'ev-1', event_type: 'trial_started', actor_email: 'owner@example.test',
          idempotency_key: null, previous_state: {}, new_state: {}, reason: null,
          created_at: '2026-12-18T00:00:00Z',
        }],
      });
    }
    if (pathname.endsWith('/entitlements')) {
      return json({
        restaurant_id: restaurant.id, plan_code: currentPlan, effective_status: 'trialing',
        is_entitled_for_writes: true, read_only_access: true, data_export_allowed: true,
        trial_ends_at: '2027-01-17T00:00:00Z', entitlements: entitlements[currentPlan],
      });
    }
    if (pathname.endsWith('/agent/credits')) {
      return json({
        plan_code: currentPlan, allowance: entitlements[currentPlan].agent_credits_monthly,
        used: 24, remaining: (entitlements[currentPlan].agent_credits_monthly ?? 0) - 24,
        soft_warning: false, exhausted: false,
        period_start: '2026-12-01T00:00:00Z', period_end: '2027-01-01T00:00:00Z',
        weights: { chat: 3, voice_chat: 5, insight: 8, action_execute: 2 },
        credits_status: 'config_default_tbd', metering: 'telemetry_stub_until_credits_ledger',
      });
    }

    // Slice D lifecycle overview (folded tabs around the A3 panel).
    if (pathname === `/api/v1/restaurants/${restaurant.id}/subscription` && req.method() === 'GET') {
      return json({
        restaurant_id: restaurant.id,
        subscription: {
          id: 'sub-1', plan_code: currentPlan, state: 'trial',
          trial_started_at: '2026-12-18T00:00:00Z', trial_ends_at: '2027-01-17T00:00:00Z',
          current_period_started_at: null, current_period_ends_at: null,
          cancelled_at: null, entitlement_snapshot: {},
        },
        plans: [],
        trial_duration_days: 30,
        usage: {
          tables_used: 12, tables_allowance: 15, tables_excess: 0,
          outlets_used: 1, outlets_allowance: 1, outlets_excess: 0,
          plan_held_table_ids: [],
        },
        add_ons: { catalog: [], activations: [] },
        pending_plan_change: null,
        invoices_summary: { open_count: 0, overdue_count: 0, outstanding_minor: 0, currency: 'INR' },
      });
    }
    if (pathname.endsWith('/menus')) return json([]);
    return json({});
  });
}

test('A3 subscription page: real API usage, plans, upgrade/downgrade, trial banner', async ({ page }) => {
  fs.mkdirSync(screenshotDir, { recursive: true });
  await mockApi(page);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/subscription');
  await expect(page.getByRole('heading', { name: 'Subscription', exact: true })).toBeVisible();
  await expect(page.getByTestId('subscription-panel')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Billing' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Subscription' })).toBeVisible();

  // Real data, pricing TBD, no free plan, 30-day trial, no fixtures.
  await expect(page.getByText('Preview with sample data')).toHaveCount(0);
  await expect(page.getByText(/30-day Starter-level trial/)).toBeVisible();
  await expect(page.getByText('Pricing TBD').first()).toBeVisible();
  await expect(page.getByText(/no free plan/i).first()).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Starter plan' })).toBeVisible();
  await expect(page.getByText("You're on a trial")).toBeVisible();
  await expect(page.getByText(/18 of 30 days left/)).toBeVisible();
  await expect(page.getByText('Unlimited', { exact: true })).toBeVisible();
  await expect(page.getByText(/76 left this month/)).toBeVisible();
  await expect(page.getByText(/trial started/i)).toBeVisible();

  // Upgrade via real PATCH.
  await page.getByRole('button', { name: 'Upgrade to Professional' }).click();
  await expect(page.getByTestId('plan-change-confirm')).toContainText('Starter → Professional');
  await page.getByRole('button', { name: /Confirm upgrade/ }).click();
  await expect(page.getByText(/Plan changed to Professional/)).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Professional plan' })).toBeVisible();

  // Downgrade guardrails.
  await page.getByRole('button', { name: 'Downgrade to Starter' }).click();
  await expect(page.getByText(/guest menu stays live/i)).toBeVisible();
  await expect(page.getByText(/No surprise auto-charge/i)).toBeVisible();

  const carbon = await page.evaluate(
    () => document.querySelectorAll('[class*="cds--"]').length
  );
  expect(carbon).toBe(0);

  await page.screenshot({ path: path.join(screenshotDir, 'subscription-1440.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(screenshotDir, 'subscription-390.png'), fullPage: true });
});
