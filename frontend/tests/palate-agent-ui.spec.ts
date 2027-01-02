import { expect, test, type Page } from '@playwright/test';

test.use({ serviceWorkers: 'block' });

const restaurant = {
  id: 'rest-agent-1',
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
  menu_item_count: 12,
  table_count: 10,
  active_qr_count: 10,
};

async function mockApi(page: Page, credits: Record<string, unknown>) {
  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'owner-agent-token'));
  await page.route('**/api/v1/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (pathname === '/api/v1/auth/mode') {
      return json({ mode: 'development', dev_auth_enabled: true, google_oauth_ready: false });
    }
    if (pathname === '/api/v1/auth/me') {
      return json({
        id: 'owner-1', email: 'owner@example.test', full_name: 'Test Owner',
        is_active: true, account_role: 'standard',
      });
    }
    if (pathname === '/api/v1/restaurants') return json([restaurant]);
    // A3: subscription page now loads the real catalog/subscription/events.
    if (pathname === '/api/v1/plans') {
      const entry = (plan_code: string, display_name: string) => ({
        plan_code, display_name, pricing_status: 'tbd', pricing_configured: false,
        currency: null, monthly_price_minor: null, annual_price_minor: null,
        credits_status: 'tbd', credits_configured: false, included_credits_monthly: null,
        entitlements: { max_restaurants: 1, max_tables_per_restaurant: 15, agent_credits_monthly: 100 },
      });
      return json({
        schema_version: '1.0', pricing_status: 'tbd', credits_status: 'tbd',
        trial_defaults: { enabled: true, duration_days: 30, default_plan_code: 'starter' },
        plans: [entry('starter', 'Starter'), entry('professional', 'Professional'), entry('enterprise', 'Enterprise')],
      });
    }
    if (pathname === '/api/v1/subscription') {
      return json({
        id: 'sub-1', plan_code: 'starter', status: 'trialing', effective_status: 'trialing',
        is_entitled_for_writes: true, read_only_access: true, data_export_allowed: true,
        plan_selection_allowed: true, trial_started_at: '2026-12-18T00:00:00Z',
        trial_ends_at: '2027-01-17T00:00:00Z', trial_days_remaining: 18,
        current_period_starts_at: null, current_period_ends_at: null, grace_ends_at: null,
        canceled_at: null, pricing_status: 'tbd', pricing_configured: false,
        credits_status: 'tbd', credits_configured: false, version: 1,
        usage: { active_restaurants: 1, archived_restaurants: 0, max_restaurants: 1 },
        entitlements: {
          max_restaurants: 1, max_tables_per_restaurant: 15, agent_credits_monthly: 100,
          ask_palate_ai_concierge: true, palate_ai_agent: true,
          bi_menu_engineering_forecasting: false,
        },
        active_overrides: [],
      });
    }
    if (pathname === '/api/v1/subscription/events') {
      return json({ total: 0, limit: 10, offset: 0, items: [] });
    }
    if (pathname.endsWith('/entitlements')) {
      return json({
        restaurant_id: restaurant.id, plan_code: 'starter', effective_status: 'trialing',
        is_entitled_for_writes: true, read_only_access: true, data_export_allowed: true,
        trial_ends_at: null,
        entitlements: {
          palate_ai_agent: true, agent_credits_monthly: 100,
          bi_menu_engineering_forecasting: false,
        },
      });
    }
    if (pathname.endsWith('/agent/credits')) return json(credits);
    if (pathname.endsWith('/agent/chat')) {
      return json({
        answer: 'Push Masala Dosa tonight.',
        suggested_actions: [{
          type: 'mark_sold_out', label: 'Mark sold out: Dal Makhani',
          item_id: 'dal_1', item_name: 'Dal Makhani', menu_id: 'menu-1',
        }],
        credits_used: 3, credits_remaining: 69, credits_allowance: 100,
        soft_warning: false, plan_code: 'starter', model_name: 'fake',
      });
    }
    if (pathname.endsWith('/agent/actions/execute')) {
      const body = route.request().postDataJSON() as { confirmed?: boolean };
      expect(body.confirmed).toBe(true);
      return json({
        executed: true, action_type: 'mark_sold_out', item_id: 'dal_1',
        item_name: 'Dal Makhani', availability: 'unavailable', credits_used: 2,
        credits_remaining: 67, credits_allowance: 100, soft_warning: false,
      });
    }

    // Slice D lifecycle overview (folded tabs around the A3 panel).
    if (pathname === `/api/v1/restaurants/${restaurant.id}/subscription`) {
      return json({
        restaurant_id: restaurant.id,
        subscription: {
          id: 'sub-1', plan_code: 'starter', state: 'trial',
          trial_started_at: '2026-12-18T00:00:00Z', trial_ends_at: '2027-01-17T00:00:00Z',
          current_period_started_at: null, current_period_ends_at: null,
          cancelled_at: null, entitlement_snapshot: {},
        },
        plans: [],
        trial_duration_days: 30,
        usage: {
          tables_used: 6, tables_allowance: 15, tables_excess: 0,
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

const baseCredits = {
  plan_code: 'starter', allowance: 100, used: 28, remaining: 72,
  soft_warning: false, exhausted: false,
  period_start: '2026-12-01T00:00:00Z', period_end: '2027-01-01T00:00:00Z',
  weights: { chat: 3, voice_chat: 5, insight: 8, action_execute: 2 },
  credits_status: 'config_default_tbd', metering: 'telemetry_stub_until_credits_ledger',
};

test('Palate Agent FAB, panel, credit meter, confirm-before-execute', async ({ page }) => {
  await mockApi(page, baseCredits);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/subscription');

  const fab = page.getByTestId('palate-agent-fab');
  await expect(fab).toBeVisible();
  await expect(fab).toContainText('72 / 100 credits left');
  // BI Forecasting nav is visible-but-locked on Starter.
  await expect(page.getByRole('link', { name: /BI Forecasting/ })).toContainText('PRO');

  await fab.click();
  const panel = page.getByTestId('palate-agent-panel');
  await expect(panel).toBeVisible();
  await expect(panel.getByTestId('agent-credits-label')).toContainText('72 / 100 left');
  await expect(panel).toContainText('not per question');

  await panel.getByLabel('Ask Palate Agent').fill('What should I push tonight?');
  await panel.getByLabel('Send to Palate Agent').click();
  await expect(panel).toContainText('Push Masala Dosa tonight.');
  await expect(panel).toContainText('Used 3 credits · 69 left');

  await panel.getByRole('button', { name: 'Mark sold out: Dal Makhani' }).click();
  await expect(panel).toContainText('Confirm?');
  await panel.getByRole('button', { name: 'Yes, do it' }).click();
  await expect(panel).toContainText('Dal Makhani is now sold out');
});

test('BI Forecasting locked-but-visible on Starter', async ({ page }) => {
  await mockApi(page, baseCredits);
  await page.goto('/dashboard/analytics?tab=reports-bi');
  const locked = page.getByTestId('bi-locked-feature');
  await expect(locked).toBeVisible();
  await expect(locked).toContainText('BI Forecasting is a premium feature');
  await expect(locked.getByRole('link', { name: /Upgrade to unlock/ })).toBeVisible();
});

test('Agent credits exhausted lock with upgrade CTA', async ({ page }) => {
  await mockApi(page, { ...baseCredits, used: 100, remaining: 0, exhausted: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/dashboard/subscription');
  await page.getByTestId('palate-agent-fab').click();
  const exhausted = page.getByTestId('agent-credits-exhausted');
  await expect(exhausted).toBeVisible();
  await expect(exhausted).toContainText('Credits exhausted');
  await expect(exhausted.getByRole('link', { name: /Upgrade for more credits/ })).toBeVisible();
  await expect(page.getByLabel('Ask Palate Agent')).toHaveCount(0);
});
