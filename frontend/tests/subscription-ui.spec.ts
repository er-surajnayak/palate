import { expect, test, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/subscription-screenshots');
test.use({ serviceWorkers: 'block' });

// Fixture caps/prices below are test-only mocks, never production pricing.
// price_minor stays null so the UI must show "Pricing to be confirmed".
const TABLES = Array.from({ length: 6 }, (_, i) => ({
  id: `table-${i + 1}`,
  restaurant_id: 'rest-sub-1',
  name: `Table ${i + 1}`,
  section: 'Indoor',
  capacity: 4,
  status: 'active',
  is_archived: false,
  public_code: `T${i + 1}`,
}));

interface MockInvoice {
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
  line_items: Array<Record<string, unknown>>;
  payments: Array<Record<string, unknown>>;
}

interface MockPending {
  id: string;
  from_plan: string;
  to_plan: string;
  status: string;
  effective_at: string | null;
  excess_snapshot: Record<string, unknown>;
  resolution: unknown;
}

interface MockState {
  role: string;
  subscription: Record<string, unknown> | null;
  plans: Array<Record<string, unknown>>;
  usage: Record<string, unknown>;
  pending: MockPending | null;
  activations: Array<Record<string, unknown>>;
  invoices: MockInvoice[];
  planChangePosts: Array<Record<string, unknown>>;
  addOnPosts: Array<Record<string, unknown>>;
}

function plan(code: string, tables: number | null, outlets: number | null, features: string[]) {
  return {
    plan_code: code,
    version: 1,
    included_tables: tables,
    included_outlets: outlets,
    features,
    commission_bps: null,
    price_minor: null,
    currency: null,
    is_active: true,
  };
}

function defaultPlans(starterTables = 10) {
  return [
    plan('starter', starterTables, 1, ['qr_menu', 'live_orders']),
    plan('professional', 20, 3, ['qr_menu', 'live_orders', 'analytics', 'billing']),
    plan('enterprise', null, null, ['qr_menu', 'live_orders', 'analytics', 'billing', 'multi_outlet']),
  ];
}

function sub(planCode: string, state = 'active') {
  return {
    id: 'sub-1',
    plan_code: planCode,
    state,
    trial_started_at: state === 'trial' ? '2026-12-29T00:00:00Z' : null,
    trial_ends_at: state === 'trial' ? '2027-01-28T00:00:00Z' : null,
    current_period_started_at: '2026-12-29T00:00:00Z',
    current_period_ends_at: '2027-01-28T00:00:00Z',
    cancelled_at: null,
    entitlement_snapshot: {},
  };
}

const catalog = [
  {
    code: 'extra_tables',
    name: 'Extra tables pack',
    description: 'Additional table capacity beyond your plan.',
    extra_tables: 5,
    extra_outlets: 0,
    features: [],
    price_minor: null,
    currency: null,
    is_active: true,
  },
  {
    code: 'extra_outlet',
    name: 'Extra outlet',
    description: 'One additional outlet.',
    extra_tables: 0,
    extra_outlets: 1,
    features: [],
    price_minor: null,
    currency: null,
    is_active: true,
  },
];

async function setup(page: Page, overrides: Partial<MockState> = {}): Promise<MockState> {
  fs.mkdirSync(screenshotDir, { recursive: true });
  const state: MockState = {
    role: 'owner',
    subscription: null,
    plans: defaultPlans(),
    usage: {
      tables_used: 6,
      tables_allowance: 10,
      tables_excess: 0,
      outlets_used: 1,
      outlets_allowance: 1,
      outlets_excess: 0,
      plan_held_table_ids: [],
    },
    pending: null,
    activations: [],
    invoices: [],
    planChangePosts: [],
    addOnPosts: [],
    ...overrides,
  };

  const restaurant = {
    id: 'rest-sub-1',
    name: 'Spice Courtyard',
    slug: 'spice-courtyard',
    currency: 'INR',
    timezone: 'Asia/Kolkata',
    status: 'active',
    role: state.role,
    description: null,
    address: '12 Church Street',
    city: 'Bengaluru',
    country: 'India',
    phone: null,
    email: null,
    website: null,
    cuisine_types: ['Modern Indian'],
    operating_hours: {},
    branding_metadata: {},
    logo_url: null,
    cover_url: null,
    menu_publication_status: 'published',
    menu_item_count: 14,
    table_count: 6,
    active_qr_count: 6,
  };

  const overview = () => ({
    restaurant_id: restaurant.id,
    subscription: state.subscription,
    plans: state.plans,
    trial_duration_days: 30,
    usage: state.usage,
    add_ons: { catalog, activations: state.activations },
    pending_plan_change: state.pending,
    invoices_summary: {
      open_count: state.invoices.filter((i) => !['paid', 'void'].includes(i.status)).length,
      overdue_count: state.invoices.filter((i) => i.status === 'overdue').length,
      outstanding_minor: state.invoices.reduce((s, i) => s + (i.outstanding_minor ?? 0), 0),
      currency: 'INR',
    },
  });

  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'sub-token'));
  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const pathname = new URL(req.url()).pathname;
    const method = req.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

    if (pathname === '/api/v1/auth/mode')
      return json({ mode: 'development', dev_auth_enabled: true, google_oauth_ready: false });
    if (pathname === '/api/v1/auth/me')
      return json({
        id: 'user-1',
        email: 'maya@spicecourtyard.test',
        full_name: 'Maya Nair',
        is_active: true,
        account_role: 'standard',
      });
    if (pathname === '/api/v1/restaurants') return json([restaurant]);
    if (pathname.endsWith('/menus')) return json([]);
    if (pathname.endsWith('/memberships')) return json([]);
    if (pathname.endsWith('/analytics/summary'))
      return json({ daily_series: [], total_qr_visits: 0, total_menu_views: 0 });
    if (pathname.endsWith('/orders/stream'))
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: `event: snapshot\ndata: ${JSON.stringify({ orders: [] })}\n\n`,
      });
    if (pathname.endsWith('/orders')) return json([]);
    if (pathname.endsWith('/tables')) return json(TABLES);
    if (pathname.endsWith('/bills'))
      return json({
        summary: {
          total_bills: 0,
          paid_bills: 0,
          partially_paid_bills: 0,
          unpaid_bills: 0,
          refunded_bills: 0,
          total_collections_minor: 0,
          collections_by_method: {},
        },
        bills: [],
      });
    if (pathname.endsWith('/billing-config'))
      return json({ restaurant_id: restaurant.id, tax_inclusive: false, tax_components: [], service_charge_bps: 0, invoice_prefix: 'INV' });


    // A2 contract mocks for the A3-wired panel folded into Overview.
    const a2Entitlements = (forCode?: string) => {
      const code = forCode ?? (state.subscription?.plan_code as string) ?? 'starter';
      const planRow = state.plans.find((pl) => pl.plan_code === code) as
        | { included_tables: number | null; included_outlets: number | null }
        | undefined;
      return {
        max_restaurants: planRow?.included_outlets ?? 1,
        max_tables_per_restaurant: planRow?.included_tables ?? 10,
        max_kitchen_managers_per_restaurant: 2,
        max_scheduled_reports_per_restaurant: 0,
        max_ai_insights_per_hour: 2,
        palate_ai_agent: true,
        agent_credits_monthly: 100,
        menu_management: true,
        live_guest_ordering_kds: true,
        offline_billing_receipts_kot: true,
        ai_menu_studio_voice: true,
        ask_palate_ai_concierge: true,
        analytics_core: true,
        analytics_ask_palate_telemetry: true,
        bi_menu_engineering_forecasting: false,
        bi_exports_and_scheduled_reports: false,
        multi_restaurant_portfolio: false,
        custom_branding_white_label: false,
        priority_support_sla: false,
      };
    };
    const a2Subscription = () => {
      const code = (state.subscription?.plan_code as string) ?? 'starter';
      const trialing = state.subscription?.state === 'trial';
      return {
        id: 'sub-1',
        plan_code: code,
        status: trialing ? 'trialing' : 'active',
        effective_status: trialing ? 'trialing' : 'active',
        is_entitled_for_writes: true,
        read_only_access: true,
        data_export_allowed: true,
        plan_selection_allowed: true,
        trial_started_at: trialing ? '2026-12-29T00:00:00Z' : null,
        trial_ends_at: trialing ? '2027-01-28T00:00:00Z' : null,
        trial_days_remaining: trialing ? 30 : null,
        current_period_starts_at: '2026-12-29T00:00:00Z',
        current_period_ends_at: '2027-01-28T00:00:00Z',
        grace_ends_at: null,
        canceled_at: null,
        pricing_status: 'tbd',
        pricing_configured: false,
        credits_status: 'tbd',
        credits_configured: false,
        version: 1,
        usage: { active_restaurants: 1, archived_restaurants: 0, max_restaurants: 1 },
        entitlements: a2Entitlements(),
        active_overrides: [],
      };
    };
    if (pathname === '/api/v1/plans')
      return json({
        schema_version: '1.0',
        pricing_status: 'tbd',
        credits_status: 'tbd',
        trial_defaults: { enabled: true, duration_days: 30, default_plan_code: 'starter' },
        plans: ['starter', 'professional', 'enterprise'].map((code) => ({
          plan_code: code,
          display_name: code[0].toUpperCase() + code.slice(1),
          pricing_status: 'tbd',
          pricing_configured: false,
          currency: null,
          monthly_price_minor: null,
          annual_price_minor: null,
          credits_status: 'tbd',
          credits_configured: false,
          included_credits_monthly: null,
          entitlements: a2Entitlements(code),
        })),
      });
    if (pathname === '/api/v1/subscription' && method === 'GET') return json(a2Subscription());
    if (pathname === '/api/v1/subscription/events')
      return json({ total: 0, limit: 10, offset: 0, items: [] });
    if (pathname.endsWith('/entitlements'))
      return json({
        restaurant_id: restaurant.id,
        plan_code: (state.subscription?.plan_code as string) ?? 'starter',
        effective_status: state.subscription?.state === 'trial' ? 'trialing' : 'active',
        is_entitled_for_writes: true,
        read_only_access: true,
        data_export_allowed: true,
        trial_ends_at: null,
        entitlements: a2Entitlements(),
      });
    if (pathname.endsWith('/agent/credits'))
      return json({
        plan_code: (state.subscription?.plan_code as string) ?? 'starter',
        allowance: 100,
        used: 24,
        remaining: 76,
        soft_warning: false,
        exhausted: false,
        period_start: '2026-12-01T00:00:00Z',
        period_end: '2027-01-01T00:00:00Z',
        weights: { chat: 3, voice_chat: 5, insight: 8, action_execute: 2 },
        credits_status: 'config_default_tbd',
        metering: 'telemetry_stub_until_credits_ledger',
      });

    // Subscription endpoints (owner-only)
    if (pathname.includes('/subscription')) {
      if (state.role !== 'owner')
        return json({ detail: 'Owner role required' }, 403);
      if (pathname.endsWith('/subscription/trial') && method === 'POST') {
        state.subscription = sub('starter', 'trial');
        return json(overview());
      }
      if (pathname.endsWith('/subscription/plan-preview') && method === 'POST') {
        const { target_plan } = req.postDataJSON() as { target_plan: string };
        const order = ['starter', 'professional', 'enterprise'];
        const current = (state.subscription?.plan_code as string) ?? null;
        const target = state.plans.find((p) => p.plan_code === target_plan) as
          | { included_tables: number | null; included_outlets: number | null; features: string[] }
          | undefined;
        const currentPlan = state.plans.find((p) => p.plan_code === current) as
          | { features: string[] }
          | undefined;
        const allowance = target?.included_tables ?? null;
        const used = state.usage.tables_used as number;
        const excess = allowance === null ? 0 : Math.max(0, used - allowance);
        return json({
          current_plan: current,
          target_plan,
          state: state.subscription?.state ?? null,
          is_downgrade: current ? order.indexOf(target_plan) < order.indexOf(current) : false,
          requires_excess_resolution: excess > 0,
          tables: {
            used,
            allowance,
            excess,
            excess_ids: excess ? TABLES.slice(-excess).map((t) => t.id) : [],
          },
          outlets: { used: 1, allowance: target?.included_outlets ?? null, excess: 0, excess_ids: [] },
          gained_features: (target?.features ?? []).filter(
            (f: string) => !(currentPlan?.features ?? []).includes(f),
          ),
          lost_features: (currentPlan?.features ?? []).filter(
            (f: string) => !(target?.features ?? []).includes(f),
          ),
          pricing_status: 'tbd',
          target_price_minor: null,
          currency: null,
        });
      }
      const planChangeAction = pathname.match(/\/subscription\/plan-changes\/([^/]+)\/(apply|cancel)$/);
      if (planChangeAction && method === 'POST') {
        const pending = state.pending;
        if (planChangeAction[2] === 'apply' && pending) {
          state.subscription = sub(pending.to_plan, (state.subscription?.state as string) ?? 'active');
          const applied = { ...pending, status: 'applied' };
          state.pending = null;
          return json(applied);
        }
        const cancelled = { ...(pending ?? {}), status: 'cancelled' };
        state.pending = null;
        return json(cancelled);
      }
      if (pathname.endsWith('/subscription/plan-changes') && method === 'POST') {
        const body = req.postDataJSON() as {
          target_plan: string;
          effective_at?: string | null;
          excess_resolution?: unknown;
        };
        state.planChangePosts.push(body);
        state.pending = {
          id: 'pc-1',
          from_plan: String(state.subscription?.plan_code ?? 'starter'),
          to_plan: body.target_plan,
          status: 'scheduled',
          effective_at: body.effective_at ?? null,
          excess_snapshot: {},
          resolution: body.excess_resolution ?? null,
        };
        return json(state.pending, 201);
      }
      if (pathname.endsWith('/subscription/add-ons/requests') && method === 'POST') {
        const body = req.postDataJSON() as {
          catalog_code: string;
          quantity: number;
          note?: string;
        };
        state.addOnPosts.push(body);
        const act = {
          id: `act-${state.activations.length + 1}`,
          catalog_code: body.catalog_code,
          quantity: body.quantity,
          status: 'requested',
          requested_at: '2026-12-29T00:00:00Z',
          activated_at: null,
          ends_at: null,
          note: body.note ?? null,
        };
        state.activations.push(act);
        return json(act, 201);
      }
      const addOnAction = pathname.match(/\/subscription\/add-ons\/([^/]+)\/(cancel|activate|reject)$/);
      if (addOnAction && method === 'POST') {
        const act = state.activations.find((a) => a.id === addOnAction[1]);
        if (act) act.status = { cancel: 'cancelled', activate: 'active', reject: 'rejected' }[addOnAction[2]];
        return json(act ?? {});
      }
      if (pathname.endsWith('/subscription/add-ons'))
        return json({ catalog, activations: state.activations });

      const paymentMatch = pathname.match(/\/subscription\/invoices\/([^/]+)\/payments$/);
      if (paymentMatch && method === 'POST') {
        const inv = state.invoices.find((i) => i.id === paymentMatch[1]) as MockInvoice;
        const body = req.postDataJSON() as {
          method: string;
          amount_minor: number;
          reference_code?: string;
          notes?: string;
        };
        inv.payments.push({
          id: `pay-${inv.payments.length + 1}`,
          method: body.method,
          amount_minor: body.amount_minor,
          reference_code: body.reference_code ?? null,
          notes: body.notes ?? null,
          recorded_at: '2026-12-29T00:00:00Z',
          recorded_by_email: 'maya@spicecourtyard.test',
        });
        inv.paid_minor += body.amount_minor;
        inv.outstanding_minor = Math.max(0, inv.total_minor - inv.paid_minor);
        inv.status = inv.outstanding_minor === 0 ? 'paid' : 'partially_paid';
        return json(inv, 201);
      }
      const voidMatch = pathname.match(/\/subscription\/invoices\/([^/]+)\/void$/);
      if (voidMatch && method === 'POST') {
        const inv = state.invoices.find((i) => i.id === voidMatch[1]) as MockInvoice;
        inv.status = 'void';
        inv.voided_at = '2026-12-29T00:00:00Z';
        inv.outstanding_minor = 0;
        return json(inv);
      }
      const invoiceMatch = pathname.match(/\/subscription\/invoices\/([^/]+)$/);
      if (invoiceMatch && method === 'GET')
        return json(state.invoices.find((i) => i.id === invoiceMatch[1]) ?? {});
      if (pathname.endsWith('/subscription/invoices') && method === 'POST') {
        const body = req.postDataJSON() as {
          line_items: Array<{
            description: string;
            quantity: number;
            unit_amount_minor: number;
            tax_bps?: number;
          }>;
          issue?: boolean;
          currency?: string;
          period_started_at?: string | null;
          period_ends_at?: string | null;
          due_at?: string | null;
          notes?: string;
        };
        const lineItems = body.line_items.map((li, idx) => {
          const subtotal = Math.round(li.quantity * li.unit_amount_minor);
          const tax = Math.round((subtotal * (li.tax_bps ?? 0)) / 10000);
          return {
            id: `li-${idx + 1}`,
            description: li.description,
            quantity: li.quantity,
            unit_amount_minor: li.unit_amount_minor,
            tax_bps: li.tax_bps ?? 0,
            tax_minor: tax,
            total_minor: subtotal + tax,
          };
        });
        const total = lineItems.reduce((s, l) => s + l.total_minor, 0);
        const inv = {
          id: `inv-${state.invoices.length + 1}`,
          invoice_number: `SUB-${String(state.invoices.length + 1).padStart(4, '0')}`,
          status: body.issue ? 'issued' : 'draft',
          currency: body.currency ?? 'INR',
          subtotal_minor: lineItems.reduce((s, l) => s + l.total_minor - l.tax_minor, 0),
          tax_total_minor: lineItems.reduce((s, l) => s + l.tax_minor, 0),
          total_minor: total,
          paid_minor: 0,
          outstanding_minor: total,
          period_started_at: body.period_started_at ?? null,
          period_ends_at: body.period_ends_at ?? null,
          issued_at: body.issue ? '2026-12-29T00:00:00Z' : null,
          due_at: body.due_at ?? null,
          paid_at: null,
          voided_at: null,
          notes: body.notes ?? null,
          line_items: lineItems,
          payments: [],
        };
        state.invoices.push(inv);
        return json(inv, 201);
      }
      if (pathname.endsWith('/subscription/invoices'))
        return json({ invoices: state.invoices });
      if (pathname.endsWith('/subscription') && method === 'GET') return json(overview());
    }
    return json({});
  });
  return state;
}

async function assertZeroCarbon(page: Page) {
  const hasCarbon = await page.evaluate(() => {
    for (const sheet of Array.from(document.styleSheets)) {
      try {
        if (Array.from(sheet.cssRules).some((r) => r.cssText.includes('.cds--'))) return true;
      } catch {
        // cross-origin
      }
    }
    return false;
  });
  expect(hasCarbon).toBe(false);
}

test('owner: no subscription -> start 30-day Starter trial, overview, mobile, zero Carbon', async ({ page }) => {
  await setup(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/subscription');
  await expect(page.getByRole('heading', { name: 'Subscription', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Subscription' })).toHaveAttribute('aria-current', 'page');
  await expect(page.getByText('Start your 30-day Starter trial')).toBeVisible();
  await assertZeroCarbon(page);
  await page.screenshot({ path: path.join(screenshotDir, 'trial-start-1440.png'), fullPage: true });

  await page.getByRole('button', { name: 'Start 30-day Starter trial' }).click();
  await expect(page.getByRole('heading', { name: 'Starter plan' })).toBeVisible();
  await expect(page.getByText(/Trial ends/)).toBeVisible();
  await expect(page.getByTestId('subscription-panel').getByText('6 / 10')).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, 'overview-trial-1440.png'), fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: path.join(screenshotDir, 'overview-trial-390.png'), fullPage: true });
});

test('owner: upgrade preview, schedule, then apply plan change; pricing TBD', async ({ page }) => {
  const state = await setup(page, { subscription: sub('starter') });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/subscription');
  await page.getByRole('tab', { name: 'Plan & add-ons' }).click();
  await expect(page.getByText('Pricing to be confirmed').first()).toBeVisible();
  await expect(page.getByText('Custom').first()).toBeVisible(); // enterprise null cap
  await page.getByRole('button', { name: 'Preview Professional' }).click();
  const preview = page.getByTestId('plan-preview');
  await expect(preview.getByRole('heading', { name: /Change to Professional/ })).toBeVisible();
  await expect(preview.getByText('Analytics')).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, 'upgrade-preview-1440.png'), fullPage: true });

  await page.getByRole('button', { name: 'Schedule plan change' }).click();
  await expect(page.getByRole('heading', { name: 'Pending plan change' })).toBeVisible();
  expect(state.planChangePosts[0].target_plan).toBe('professional');

  await page.getByRole('button', { name: 'Apply plan change' }).click();
  await page.getByRole('tab', { name: 'Overview' }).click();
  await expect(page.getByRole('heading', { name: 'Professional plan' })).toBeVisible();
  await assertZeroCarbon(page);
});

test('owner: downgrade excess preview with reversible keep / plan-hold resolution', async ({ page }) => {
  const state = await setup(page, {
    subscription: sub('professional'),
    plans: [
      plan('starter', 4, 1, ['qr_menu']),
      plan('professional', 10, 3, ['qr_menu', 'analytics']),
      plan('enterprise', null, null, ['qr_menu', 'analytics', 'multi_outlet']),
    ],
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/subscription?tab=plan');
  await page.getByRole('button', { name: 'Preview Starter' }).click();
  const preview = page.getByTestId('plan-preview');
  await expect(preview.getByRole('heading', { name: /Downgrade to Starter/ })).toBeVisible();
  await expect(preview.getByText(/not deleted/)).toBeVisible();
  await expect(preview.getByText(/reversible/)).toBeVisible();
  // Excess defaults to plan-hold Table 5 + Table 6; swap Table 6 -> keep, Table 1 -> hold.
  await expect(page.getByLabel('Plan-hold Table 5')).toBeChecked();
  await expect(page.getByLabel('Plan-hold Table 6')).toBeChecked();
  await page.getByLabel('Plan-hold Table 6').uncheck();
  await page.getByLabel('Plan-hold Table 1').check();
  await page.screenshot({ path: path.join(screenshotDir, 'downgrade-excess-1440.png'), fullPage: true });

  await page.getByRole('button', { name: 'Schedule plan change' }).click();
  await expect(page.getByRole('heading', { name: 'Pending plan change' })).toBeVisible();
  const resolution = state.planChangePosts[0].excess_resolution as {
    plan_hold_table_ids: string[];
    keep_table_ids: string[];
  };
  expect(resolution.plan_hold_table_ids.sort()).toEqual(['table-1', 'table-5']);
  expect(resolution.keep_table_ids).toContain('table-6');
});

test('owner: add-on request awaits manual activation (no self-serve activate), then cancel', async ({ page }) => {
  const state = await setup(page, { subscription: sub('starter') });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/subscription?tab=plan');
  await expect(page.getByRole('heading', { name: 'Subscription add-ons' })).toBeVisible();
  await page.getByLabel('Quantity').first().fill('2');
  await page.getByRole('button', { name: 'Request Extra tables pack' }).click();
  await expect(page.getByText(/Awaiting manual activation by Palate/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Activate add-on' })).toHaveCount(0);
  expect(state.addOnPosts[0]).toMatchObject({ catalog_code: 'extra_tables', quantity: 2 });
  await page.screenshot({ path: path.join(screenshotDir, 'addon-requested-1440.png'), fullPage: true });

  await page.getByRole('button', { name: 'Cancel add-on' }).click();
  await expect(page.getByText('Cancelled', { exact: true })).toBeVisible();
});

test('owner: manual invoice create, manual payment, void second invoice', async ({ page }) => {
  await setup(page, { subscription: sub('starter') });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/subscription?tab=invoices');
  await expect(page.getByRole('heading', { name: 'Subscription invoices' })).toBeVisible();
  await expect(page.getByText('No subscription invoices yet.')).toBeVisible();

  await page.getByRole('button', { name: 'Create invoice manually' }).click();
  await page.getByLabel('Line description').fill('Subscription period (manual)');
  await page.getByLabel('Unit amount').fill('1000');
  await page.getByRole('button', { name: 'Create subscription invoice' }).click();
  const detail = page.getByTestId('invoice-detail');
  await expect(detail.getByRole('heading', { name: 'SUB-0001' })).toBeVisible();
  await expect(detail.getByText('₹1,000').first()).toBeVisible();

  await page.getByLabel('Payment amount').fill('400');
  await page.getByLabel('Reference (optional)').fill('CASH-1');
  await page.getByRole('button', { name: 'Record payment' }).click();
  await expect(detail.getByText(/partially paid/i)).toBeVisible();
  await expect(detail.getByText(/Ref CASH-1/)).toBeVisible();
  await expect(detail.getByText('₹600').first()).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, 'invoice-payment-1440.png'), fullPage: true });

  // Second invoice, then void it.
  await page.getByRole('button', { name: 'Create invoice manually' }).click();
  await page.getByLabel('Line description').fill('Correction invoice');
  await page.getByLabel('Unit amount').fill('500');
  await page.getByRole('button', { name: 'Create subscription invoice' }).click();
  await expect(detail.getByRole('heading', { name: 'SUB-0002' })).toBeVisible();
  await page.getByLabel('Void reason (optional)').fill('Created in error');
  await page.getByRole('button', { name: 'Void invoice' }).click();
  await expect(detail.getByText('void', { exact: true })).toBeVisible();
  await assertZeroCarbon(page);
});

for (const role of ['manager', 'staff']) {
  test(`${role}: subscription is owner-required`, async ({ page }) => {
    await setup(page, { role, subscription: sub('starter') });
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/dashboard/subscription');
    await expect(page.getByTestId('subscription-owner-required')).toBeVisible();
    await expect(page.getByText('Owner access required')).toBeVisible();
    await expect(page.getByRole('button', { name: /Start 30-day/ })).toHaveCount(0);
    await expect(page.getByRole('tab', { name: 'Invoices' })).toHaveCount(0);
    await assertZeroCarbon(page);
    if (role === 'manager')
      await page.screenshot({ path: path.join(screenshotDir, 'manager-denied-1440.png'), fullPage: true });
  });
}

test('owner reflections: dashboard card, billing link, tables banner, settings card', async ({ page }) => {
  await setup(page, { subscription: sub('starter', 'trial') });
  await page.setViewportSize({ width: 1440, height: 900 });

  await page.goto('/dashboard');
  await expect(page.getByTestId('subscription-summary-card')).toContainText('Starter');
  await expect(page.getByTestId('subscription-summary-card')).toContainText('Trial');

  await page.goto('/dashboard/billing');
  await expect(page.getByTestId('billing-subscription-link')).toBeVisible();
  await page.getByRole('link', { name: 'View subscription invoices' }).click();
  await expect(page.getByRole('heading', { name: 'Subscription invoices' })).toBeVisible();

  await page.goto('/dashboard/tables');
  await expect(page.getByTestId('tables-subscription-banner')).toContainText('6 / 10');

  await page.goto('/dashboard/settings');
  await expect(page.getByTestId('subscription-summary-card')).toContainText('Starter');
  await page.screenshot({ path: path.join(screenshotDir, 'settings-summary-1440.png'), fullPage: true });
});
