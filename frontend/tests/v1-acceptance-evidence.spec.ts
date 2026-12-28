import { expect, test, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const evidenceDir = path.resolve(__dirname, '../test-results/v1-acceptance-evidence');
test.use({ serviceWorkers: 'block' });

const restA = {
  id: 'rest-a',
  name: 'Palate Test Bistro',
  slug: 'palate-test-bistro',
  currency: 'INR',
  timezone: 'Asia/Kolkata',
  status: 'active',
  role: 'owner',
  description: 'Modern Coastal & Tandoor Kitchen',
  address: '14 Residency Road',
  city: 'Bengaluru',
  country: 'India',
  phone: '+91 80 4123 4567',
  email: 'hello@palate-audit.test',
  website: 'https://palate-audit.example',
  cuisine_types: ['Coastal Indian'],
  operating_hours: {},
  branding_metadata: {},
  logo_url: null,
  cover_url: null,
  menu_publication_status: 'published',
  menu_item_count: 12,
  table_count: 4,
  active_qr_count: 4,
};

const restB = {
  ...restA,
  id: 'rest-b',
  name: 'Palate Portfolio Test',
  slug: 'palate-portfolio-test',
  address: '88 Indiranagar 100ft Rd',
  city: 'Bengaluru',
};

const sampleBill = {
  id: 'bill-a-1',
  restaurant_id: restA.id,
  order_id: 'ord-a-1',
  order_number: 'ORD-0035',
  table_number: 'Table 1',
  bill_number: 'PTB-0032',
  status: 'finalized',
  currency: 'INR',
  subtotal_minor: 110000,
  discount_type: 'percent',
  discount_bps: 1000,
  discount_minor: 11000,
  discount_reason: 'Audit 10% off',
  service_charge_minor: 4950,
  round_off_minor: -2,
  tax_breakdown: [
    { name: 'CGST', bps: 250, amount_minor: 2599 },
    { name: 'SGST', bps: 250, amount_minor: 2599 },
  ],
  tax_total_minor: 5198,
  grand_total_minor: 109100,
  paid_minor: 0,
  refunded_minor: 0,
  outstanding_minor: 109100,
  customer_name: 'Aarav',
  split_config: {
    mode: 'equal',
    num_ways: 2,
    total_minor: 109100,
    shares: [
      { label: 'Guest 1', amount_minor: 54550, item_names: [] },
      { label: 'Guest 2', amount_minor: 54550, item_names: [] },
    ],
  },
  receipt_snapshot: {
    bill_number: 'PTB-0032',
    order_id: 'ord-a-1',
    order_number: 'ORD-0035',
    table_number: 'Table 1',
    customer_name: 'Aarav',
    currency: 'INR',
    tax_inclusive: false,
    finalized_at: '2026-12-28T13:30:00Z',
    restaurant: {
      name: restA.name,
      legal_name: 'Palate Test Bistro Hospitality Pvt Ltd',
      slug: restA.slug,
      address: restA.address,
      city: restA.city,
      state: 'Karnataka',
      pin_code: '560025',
      phone: restA.phone,
      website: restA.website,
      tagline: 'Modern Coastal & Tandoor Kitchen',
      gstin: '29ABCDE1234F1Z5',
      has_logo: false,
      receipt_header: 'Tax Invoice',
      receipt_footer: 'Thank you for dining at Palate Test Bistro!',
      receipt_return_message: 'Visit us again soon!',
      receipt_terms: 'Subject to Bengaluru jurisdiction.',
    },
    items: [
      {
        item_name: 'Malabar Pepper Chicken With Extra Flaky Parotta',
        quantity: 2,
        unit_price_minor: 40000,
        line_total_minor: 80000,
        variant_label: 'Full',
        addon_labels: ['Extra Gravy'],
        specifications: 'Less spicy',
      },
      {
        item_name: 'Masala Dosa',
        quantity: 2,
        unit_price_minor: 15000,
        line_total_minor: 30000,
      },
    ],
    subtotal_minor: 110000,
    discount_minor: 11000,
    discount_reason: 'Audit 10% off',
    service_charge_minor: 4950,
    round_off_minor: -2,
    tax_breakdown: [
      { name: 'CGST', bps: 250, amount_minor: 2599 },
      { name: 'SGST', bps: 250, amount_minor: 2599 },
    ],
    tax_total_minor: 5198,
    grand_total_minor: 109100,
  },
  version: 1,
  created_by: 'manager@palate-audit.test',
  finalized_at: '2026-12-28T13:30:00Z',
  finalized_by: 'manager@palate-audit.test',
  created_at: '2026-12-28T13:30:00Z',
  updated_at: '2026-12-28T13:30:00Z',
  payments: [],
  refunds: [],
};

const sampleOrder = {
  id: 'ord-a-1',
  restaurant_id: restA.id,
  order_number: 'ORD-0035',
  table_number: 'Table 1',
  status: 'placed',
  is_active: true,
  currency: 'INR',
  total_minor: 110000,
  customer_notes: 'Allergy: peanuts',
  rejection_reason: null,
  version: 1,
  created_at: '2026-12-28T13:30:00Z',
  updated_at: '2026-12-28T13:30:00Z',
  bill_id: sampleBill.id,
  bill_number: sampleBill.bill_number,
  bill_status: sampleBill.status,
  bill_grand_total_minor: sampleBill.grand_total_minor,
  bill_paid_minor: 0,
  items: [
    {
      id: 'oi-1',
      item_id: 'd-star',
      item_name: 'Malabar Pepper Chicken With Extra Flaky Parotta',
      quantity: 2,
      unit_price_minor: 40000,
      line_total_minor: 80000,
      variant_label: 'Full',
      addon_labels: ['Extra Gravy'],
      combo_labels: [],
      specifications: 'Less spicy',
      status: 'pending',
      created_at: '2026-12-28T13:30:00Z',
      updated_at: '2026-12-28T13:30:00Z',
    },
    {
      id: 'oi-2',
      item_id: 'd-plow',
      item_name: 'Masala Dosa',
      quantity: 2,
      unit_price_minor: 15000,
      line_total_minor: 30000,
      variant_label: null,
      addon_labels: [],
      combo_labels: [],
      specifications: null,
      status: 'pending',
      created_at: '2026-12-28T13:30:00Z',
      updated_at: '2026-12-28T13:30:00Z',
    },
  ],
};

async function installOwnerMocks(page: Page) {
  await page.addInitScript(() => {
    window.sessionStorage.setItem('palate_access_token', 'tok-owner-audit');
    window.localStorage.setItem('palate_active_restaurant_id', 'rest-a');
  });
  await page.route('**/api/v1/**', async (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p === '/api/v1/auth/mode') return route.fulfill({ json: { mode: 'development', dev_auth_enabled: true, google_oauth_ready: false } });
    if (p === '/api/v1/auth/me') return route.fulfill({ json: { id: 'owner-a', email: 'owner@palate-audit.test', full_name: 'Audit Owner', is_active: true, account_role: 'standard' } });
    if (p === '/api/v1/restaurants') return route.fulfill({ json: [restA, restB] });
    if (p.endsWith('/menus')) return route.fulfill({ json: [] });
    if (p.endsWith('/billing-config')) {
      return route.fulfill({
        json: {
          restaurant_id: restA.id, legal_name: 'Palate Test Bistro Hospitality Pvt Ltd', gstin: '29ABCDE1234F1Z5',
          state: 'Karnataka', pin_code: '560025', tagline: 'Modern Coastal & Tandoor Kitchen', show_gstin: true,
          tax_inclusive: false, tax_components: [{ name: 'CGST', bps: 250 }, { name: 'SGST', bps: 250 }],
          service_charge_bps: 500, rounding_mode: 'nearest_rupee', invoice_prefix: 'PTB', receipt_header: 'Tax Invoice',
          receipt_footer: 'Thank you for dining at Palate Test Bistro!', receipt_terms: 'Subject to Bengaluru jurisdiction.',
          receipt_return_message: 'Visit us again soon!', kot_header: 'MAIN KITCHEN - NO PRICES', show_receipt_qr: true, paper_width_mm: 80,
        },
      });
    }
    if (p.endsWith('/bills')) {
      return route.fulfill({
        json: {
          summary: { total_bills: 29, paid_bills: 0, partially_paid_bills: 0, unpaid_bills: 29, refunded_bills: 0, total_collections_minor: 0, collections_by_method: { cash: 0, upi_offline: 0, card_pos: 0, other: 0 } },
          bills: [sampleBill],
        },
      });
    }
    if (p.endsWith(`/bills/${sampleBill.id}`)) return route.fulfill({ json: sampleBill });
    if (p.endsWith('/orders/stream')) return route.fulfill({ status: 200, contentType: 'text/event-stream', body: ': keepalive\n\n' });
    if (p.endsWith('/orders')) return route.fulfill({ json: [sampleOrder] });
    if (p.endsWith('/receipt.pdf') || p.endsWith('/kot.pdf')) return route.fulfill({ contentType: 'application/pdf', body: Buffer.from('%PDF-1.4\n%%EOF') });
    if (p.endsWith('/analytics/summary')) {
      return route.fulfill({
        json: {
          restaurant_id: restA.id, window_days: 30, total_qr_visits: 180, total_menu_views: 490, unique_sessions: 145, active_tables_count: 4,
          disclaimer: '',
          table_breakdown: [
            { table_id: 't1', table_name: 'Table 1', section: 'Main Hall', is_archived: false, qr_visits: 78, menu_views: 210, unique_sessions: 62 },
            { table_id: 't2', table_name: 'Table 2', section: 'Main Hall', is_archived: false, qr_visits: 55, menu_views: 150, unique_sessions: 44 },
            { table_id: 't3', table_name: 'Table 3', section: 'Patio', is_archived: false, qr_visits: 47, menu_views: 130, unique_sessions: 39 },
          ],
          daily_series: [
            { date: '2026-12-24', qr_visits: 25, menu_views: 70, unique_sessions: 21 },
            { date: '2026-12-25', qr_visits: 40, menu_views: 110, unique_sessions: 31 },
            { date: '2026-12-26', qr_visits: 35, menu_views: 95, unique_sessions: 29 },
            { date: '2026-12-27', qr_visits: 38, menu_views: 105, unique_sessions: 30 },
            { date: '2026-12-28', qr_visits: 42, menu_views: 110, unique_sessions: 34 },
          ],
        },
      });
    }
    if (p.endsWith('/analytics/revenue')) {
      return route.fulfill({
        json: {
          restaurant_id: restA.id, currency: 'INR', timezone: 'Asia/Kolkata', date_from: '2026-11-29', date_to: '2026-12-28', window_days: 30,
          total_orders: 30, completed_orders: 26, closed_orders: 26, cancelled_orders: 1, rejected_orders: 1, billed_orders: 25,
          order_value_minor: 3140000, gross_billed_minor: 3085000, net_billed_minor: 3085000, recorded_collections_minor: 0, has_payment_records: false,
          payment_tracking_note: 'Offline payment development is on hold; recorded collections reflect existing payment records only.',
          average_order_value_minor: 112143, average_bill_value_minor: 123400, previous_gross_billed_minor: 2480000, revenue_growth_bps: 2440,
          daily_series: [
            { date: '2026-12-24', orders_count: 4, order_value_minor: 440000, billed_revenue_minor: 420000, billed_count: 4 },
            { date: '2026-12-25', orders_count: 6, order_value_minor: 680000, billed_revenue_minor: 650000, billed_count: 5 },
            { date: '2026-12-26', orders_count: 5, order_value_minor: 520000, billed_revenue_minor: 510000, billed_count: 5 },
            { date: '2026-12-27', orders_count: 7, order_value_minor: 790000, billed_revenue_minor: 785000, billed_count: 6 },
            { date: '2026-12-28', orders_count: 8, order_value_minor: 710000, billed_revenue_minor: 720000, billed_count: 5 },
          ],
          weekly_series: [], monthly_series: [],
          peak_hours: Array.from({ length: 24 }, (_, hour) => ({ hour, orders_count: hour === 20 ? 9 : hour === 13 ? 7 : hour === 19 ? 5 : hour === 21 ? 4 : 0, order_value_minor: 0 })),
        },
      });
    }
    if (p.endsWith('/analytics/dishes')) {
      return route.fulfill({
        json: {
          restaurant_id: restA.id, currency: 'INR', timezone: 'Asia/Kolkata', date_from: '2026-11-29', date_to: '2026-12-28',
          total_quantity_sold: 102, total_rejected_quantity: 1, total_revenue_minor: 3140000, total_items: 5, offset: 0, limit: 25,
          best_selling: [], least_selling: [],
          category_performance: [
            { category: 'Mains', quantity_sold: 94, revenue_minor: 2460000, item_count: 3, revenue_share_bps: 7834 },
            { category: 'Starters', quantity_sold: 2, revenue_minor: 600000, item_count: 1, revenue_share_bps: 1911 },
            { category: 'Beverages', quantity_sold: 6, revenue_minor: 80000, item_count: 1, revenue_share_bps: 255 },
          ],
          items: [
            { item_id: 'd-star', item_name: 'Malabar Pepper Chicken With Extra Flaky Parotta', category: 'Mains', quantity_sold: 56, rejected_quantity: 0, revenue_minor: 2240000, revenue_share_bps: 7134, previous_revenue_minor: 1800000, trend_delta_bps: 2444 },
            { item_id: 'd-puzzle', item_name: 'Artisan Truffle Paneer Platter', category: 'Starters', quantity_sold: 1, rejected_quantity: 0, revenue_minor: 60000, revenue_share_bps: 191, previous_revenue_minor: 0, trend_delta_bps: null },
            { item_id: 'd-plow', item_name: 'Masala Dosa', category: 'Mains', quantity_sold: 36, rejected_quantity: 0, revenue_minor: 540000, revenue_share_bps: 1720, previous_revenue_minor: 450000, trend_delta_bps: 2000 },
            { item_id: 'd-dog', item_name: 'Plain Steamed Rice Bowl', category: 'Mains', quantity_sold: 1, rejected_quantity: 0, revenue_minor: 10000, revenue_share_bps: 32, previous_revenue_minor: 20000, trend_delta_bps: -5000 },
            { item_id: 'd-bv3', item_name: 'Seasonal Mango Lassi', category: 'Beverages', quantity_sold: 0, rejected_quantity: 1, revenue_minor: 0, revenue_share_bps: 0, previous_revenue_minor: 0, trend_delta_bps: null },
          ],
        },
      });
    }
    if (p.endsWith('/analytics/tables')) {
      return route.fulfill({
        json: {
          restaurant_id: restA.id, currency: 'INR', timezone: 'Asia/Kolkata', date_from: '2026-11-29', date_to: '2026-12-28', window_days: 30,
          tables: [
            { table_id: 't1', table_name: 'Table 1', section: 'Main Hall', is_archived: false, orders_count: 11, billed_count: 10, order_value_minor: 1210000, billed_revenue_minor: 1185000, average_bill_minor: 118500, avg_dining_duration_minutes: 45, turnover_per_day_x100: 37, qr_visits: 78, menu_views: 210, visit_to_order_bps: 1410 },
            { table_id: 't2', table_name: 'Table 2', section: 'Main Hall', is_archived: false, orders_count: 10, billed_count: 9, order_value_minor: 1080000, billed_revenue_minor: 1040000, average_bill_minor: 115556, avg_dining_duration_minutes: 52, turnover_per_day_x100: 33, qr_visits: 55, menu_views: 150, visit_to_order_bps: 1818 },
            { table_id: 't3', table_name: 'Table 3', section: 'Patio', is_archived: false, orders_count: 7, billed_count: 6, order_value_minor: 850000, billed_revenue_minor: 860000, average_bill_minor: 143333, avg_dining_duration_minutes: 60, turnover_per_day_x100: 23, qr_visits: 47, menu_views: 130, visit_to_order_bps: 1489 },
            { table_id: 't4', table_name: 'Table 4', section: 'Patio', is_archived: false, orders_count: 0, billed_count: 0, order_value_minor: 0, billed_revenue_minor: 0, average_bill_minor: 0, avg_dining_duration_minutes: null, turnover_per_day_x100: 0, qr_visits: 0, menu_views: 0, visit_to_order_bps: null },
          ],
        },
      });
    }
    if (p === '/api/v1/analytics/portfolio') {
      return route.fulfill({
        json: {
          window_days: 30, restaurant_count: 2, total_orders: 34, total_order_value_minor: 3340000, total_billed_revenue_minor: 3295000, total_qr_visits: 235,
          restaurants: [
            { restaurant_id: restA.id, name: restA.name, slug: restA.slug, role: 'owner', currency: 'INR', city: 'Bengaluru', orders_count: 30, completed_orders: 26, order_value_minor: 3140000, billed_revenue_minor: 3085000, average_order_value_minor: 104667, qr_visits: 180 },
            { restaurant_id: restB.id, name: restB.name, slug: restB.slug, role: 'owner', currency: 'INR', city: 'Bengaluru', orders_count: 4, completed_orders: 4, order_value_minor: 200000, billed_revenue_minor: 210000, average_order_value_minor: 50000, qr_visits: 55 },
          ],
          daily_series: [],
        },
      });
    }
    if (p.endsWith('/analytics/ask-palate')) {
      return route.fulfill({
        json: {
          restaurant_id: restA.id, timezone: 'Asia/Kolkata', date_from: '2026-11-29', date_to: '2026-12-28',
          conversation_turns: 42, unique_sessions: 18, recommendations_served_turns: 36, total_recommendations_shown: 72,
          recommendation_clicks: 28, shortlist_adds: 14, order_conversions: 7, unfulfilled_requests_count: 3,
          acceptance_rate_bps: 5833, conversion_rate_bps: 3889, prompt_tokens: 14800, completion_tokens: 6400, embedding_calls: 24,
          estimated_cost_micros: 20920, avg_latency_ms: 390,
          top_recommended_dishes: [
            { item_id: 'd-star', item_name: 'Malabar Pepper Chicken', count: 24 },
            { item_id: 'd-plow', item_name: 'Masala Dosa', count: 18 },
          ],
          dietary_trends: [{ label: 'vegetarian', count: 14 }],
          taste_trends: [{ label: 'spicy', count: 11 }],
          faq_clusters: [
            { query: 'best spicy dinner under [redacted]', count: 9 },
            { query: 'gluten free starters', count: 5 },
          ],
          unfulfilled_requests: [{ reason: 'jain pizza', count: 3 }],
          model_usage: [{ model_name: 'gemini-2.5-flash', calls: 42, prompt_tokens: 14800, completion_tokens: 6400, estimated_cost_micros: 20920 }],
        },
      });
    }
    if (p.endsWith('/analytics/menu-engineering')) {
      return route.fulfill({
        json: {
          restaurant_id: restA.id, currency: 'INR', date_from: '2026-11-29', date_to: '2026-12-28',
          total_sold_items: 4, costed_items_count: 4, uncosted_items_count: 0,
          avg_unit_margin_minor: 18250, popularity_threshold_qty: 16, total_profit_minor: 1796000,
          quadrant_counts: { star: 1, plowhorse: 1, puzzle: 1, dog: 1, unclassified: 0 },
          empty_cost_notice: null,
          items: [
            { item_id: 'd-star', item_name: 'Malabar Pepper Chicken', category: 'Mains', quantity_sold: 56, revenue_minor: 2240000, avg_unit_price_minor: 40000, ingredient_cost_minor: 12000, unit_margin_minor: 28000, total_profit_minor: 1568000, margin_bps: 7000, menu_mix_bps: 5957, quadrant: 'star' },
            { item_id: 'd-plow', item_name: 'Masala Dosa', category: 'Mains', quantity_sold: 36, revenue_minor: 540000, avg_unit_price_minor: 15000, ingredient_cost_minor: 10000, unit_margin_minor: 5000, total_profit_minor: 180000, margin_bps: 3333, menu_mix_bps: 3830, quadrant: 'plowhorse' },
            { item_id: 'd-puzzle', item_name: 'Artisan Truffle Paneer Platter', category: 'Starters', quantity_sold: 1, revenue_minor: 60000, avg_unit_price_minor: 60000, ingredient_cost_minor: 15000, unit_margin_minor: 45000, total_profit_minor: 45000, margin_bps: 7500, menu_mix_bps: 106, quadrant: 'puzzle' },
            { item_id: 'd-dog', item_name: 'Plain Steamed Rice Bowl', category: 'Mains', quantity_sold: 1, revenue_minor: 10000, avg_unit_price_minor: 10000, ingredient_cost_minor: 8000, unit_margin_minor: 2000, total_profit_minor: 2000, margin_bps: 2000, menu_mix_bps: 106, quadrant: 'dog' },
          ],
        },
      });
    }
    if (p.endsWith('/analytics/forecast')) {
      return route.fulfill({
        json: {
          restaurant_id: restA.id, currency: 'INR', timezone: 'Asia/Kolkata', eligible: true, is_estimate: true,
          history_days: 33, min_required_days: 14, confidence: 'medium', trend_adjustment_bps: 800,
          forecast_days: [
            { date: '2026-12-29', weekday: 'Tue', expected_orders: 5, low_orders: 4, high_orders: 6, expected_order_value_minor: 550000 },
            { date: '2026-12-30', weekday: 'Wed', expected_orders: 6, low_orders: 5, high_orders: 7, expected_order_value_minor: 640000 },
            { date: '2026-12-31', weekday: 'Thu', expected_orders: 8, low_orders: 6, high_orders: 10, expected_order_value_minor: 890000 },
            { date: '2027-01-01', weekday: 'Fri', expected_orders: 9, low_orders: 7, high_orders: 11, expected_order_value_minor: 980000 },
            { date: '2027-01-02', weekday: 'Sat', expected_orders: 11, low_orders: 9, high_orders: 13, expected_order_value_minor: 1210000 },
            { date: '2027-01-03', weekday: 'Sun', expected_orders: 10, low_orders: 8, high_orders: 12, expected_order_value_minor: 1090000 },
            { date: '2027-01-04', weekday: 'Mon', expected_orders: 4, low_orders: 3, high_orders: 5, expected_order_value_minor: 430000 },
          ],
          expected_popular_dishes: [{ item_id: 'd-star', item_name: 'Malabar Pepper Chicken', recent_28d_quantity: 56, expected_next_7d_quantity: 14 }],
          limitations: ['Estimates are based on a rolling 4-week day-of-week moving average and are NOT actual sales.'],
        },
      });
    }
    if (p.endsWith('/analytics/scheduled-reports')) {
      return route.fulfill({
        json: [
          {
            id: 'sched-1', restaurant_id: restA.id, name: 'Weekly Revenue Summary', report_category: 'revenue', export_format: 'pdf',
            cadence: 'weekly', window_days: 7, timezone: 'Asia/Kolkata', delivery_mode: 'in_app_archive', is_active: true,
            last_run_at: '2026-12-28T06:00:00Z', next_run_at: '2027-01-04T06:00:00Z', created_at: '2026-12-21T06:00:00Z', recent_runs: [],
          },
        ],
      });
    }
    if (p.endsWith('/analytics/ai-insights')) {
      return route.fulfill({
        json: {
          source: 'deterministic_fallback', model_name: null, cached: false,
          summary: 'Deterministic summary over 30 days: 30 orders, 30850.00 gross billed revenue.',
          observations: [
            { metric_key: 'total_orders', statement: 'Recorded 30 orders in the selected window.', metric_value: '30' },
            { metric_key: 'gross_billed_minor', statement: 'Finalized bills totaled 30850.00 in restaurant currency.', metric_value: '30850.00' },
            { metric_key: 'top_dish_name', statement: 'Top-performing dish by revenue was Malabar Pepper Chicken.', metric_value: 'Malabar Pepper Chicken' },
          ],
          recommendations: [
            { title: 'Review rejected orders', rationale: 'Check rejection reasons on the Kitchen Dashboard.', priority: 'high', category: 'operations' },
          ],
          disclaimer: 'Generated deterministically from SQL analytics because live Gemini returned HTTP 400 in this environment.',
        },
      });
    }
    return route.fulfill({ json: [] });
  });
}

test('Capture full Palate V1 acceptance screenshots (01–26)', async ({ page }) => {
  fs.mkdirSync(evidenceDir, { recursive: true });
  await installOwnerMocks(page);
  await page.setViewportSize({ width: 1440, height: 900 });

  // A. Billing & Receipts
  await page.goto('/dashboard/billing');
  await expect(page.getByText('PTB-0032')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '01-billing-dashboard.png'), fullPage: true });

  await page.getByRole('tab', { name: 'Billing Settings' }).click();
  await expect(page.getByText('GSTIN (optional)')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '02-billing-settings.png'), fullPage: true });

  await page.getByRole('tab', { name: /Bills & Transactions/i }).click();
  await page.getByRole('button', { name: /^Details$/ }).click();
  await expect(page.getByText('Payment History')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '03-generated-bill.png') });
  await page.getByRole('button', { name: 'Close dialog' }).click();

  await page.getByRole('button', { name: /^Receipt$/ }).click();
  const receipt = page.getByTestId('printable-receipt');
  await expect(receipt).toBeVisible();
  await page.getByRole('button', { name: 'a4' }).click();
  await page.emulateMedia({ media: 'print' });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(evidenceDir, '04-receipt-a4.png'), fullPage: true });
  await page.emulateMedia({ media: 'screen' });
  await page.getByRole('button', { name: '80mm' }).click();
  await page.emulateMedia({ media: 'print' });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(evidenceDir, '05-receipt-80mm.png'), fullPage: true });
  await page.emulateMedia({ media: 'screen' });
  await page.getByRole('button', { name: '58mm' }).click();
  await page.emulateMedia({ media: 'print' });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(evidenceDir, '06-receipt-58mm.png'), fullPage: true });
  await page.emulateMedia({ media: 'screen' });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(evidenceDir, '07-receipt-mobile.png') });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole('button', { name: 'Close receipt' }).click();

  // Mobile billing
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(392);
  await page.screenshot({ path: path.join(evidenceDir, '22-billing-mobile.png'), fullPage: true });
  await page.setViewportSize({ width: 1440, height: 900 });

  // C, D, E. Analytics & BI
  await page.goto('/dashboard/analytics');
  await expect(page.getByRole('tab', { name: 'Engagement' })).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '11-analytics-engagement.png'), fullPage: true });

  await page.getByRole('tab', { name: 'Revenue & Orders' }).click();
  await expect(page.getByText('₹30,850.00')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '12-analytics-revenue.png'), fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(392);
  await page.screenshot({ path: path.join(evidenceDir, '23-analytics-mobile.png'), fullPage: true });
  await page.setViewportSize({ width: 1440, height: 900 });

  await page.getByRole('tab', { name: 'Dishes' }).click();
  await expect(page.getByText('Seasonal Mango Lassi')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '13-analytics-dishes.png'), fullPage: true });

  await page.getByRole('tab', { name: 'Tables' }).click();
  await expect(page.getByText('Table 4')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '14-analytics-tables.png'), fullPage: true });

  await page.getByRole('tab', { name: 'Portfolio' }).click();
  await expect(page.getByText('Palate Portfolio Test')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '15-analytics-portfolio.png'), fullPage: true });

  await page.getByRole('tab', { name: 'Ask Palate AI' }).click();
  await expect(page.getByText('gemini-2.5-flash')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '16-ask-palate-analytics.png'), fullPage: true });

  await page.getByRole('tab', { name: 'Reports & BI' }).click();
  await page.getByRole('button', { name: 'Generate Insights' }).click();
  await expect(page.getByText('Deterministic Fallback')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '20-reports-bi.png'), fullPage: true });
  await page.getByText('Grounded AI Business Insights').scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(evidenceDir, '17-ai-business-insights.png') });
  await page.getByText('Menu Engineering & Margin Analysis').scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(evidenceDir, '18-menu-engineering.png') });
  await page.getByText('Demand Forecast (Deterministic)').scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(evidenceDir, '19-demand-forecast.png') });

  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(392);
  await page.screenshot({ path: path.join(evidenceDir, '24-reports-mobile.png'), fullPage: true });

  // B. Manager live orders -> KOT
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/orders');
  await expect(page.getByText('ORD-0035')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '08-kitchen-orders.png'), fullPage: true });
});

test('Capture Chef KDS, KOT print previews, and Chef access denied (09, 10, 25, 26)', async ({ page }) => {
  fs.mkdirSync(evidenceDir, { recursive: true });
  await page.addInitScript(() => window.sessionStorage.setItem('palate_access_token', 'tok-chef-audit'));
  await page.route('**/api/v1/**', async (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p === '/api/v1/auth/mode') return route.fulfill({ json: { mode: 'development', dev_auth_enabled: true, google_oauth_ready: false } });
    if (p === '/api/v1/auth/me') return route.fulfill({ json: { id: 'chef-a', email: 'chef@palate-audit.test', full_name: 'Audit Kitchen Manager', is_active: true, account_role: 'chef' } });
    if (p === '/api/v1/chef/restaurants') return route.fulfill({ json: [{ id: restA.id, name: restA.name, slug: restA.slug }] });
    if (p.endsWith('/orders/stream')) return route.fulfill({ status: 200, contentType: 'text/event-stream', body: ': keepalive\n\n' });
    if (p.endsWith('/orders')) {
      return route.fulfill({
        json: [
          {
            id: sampleOrder.id, restaurant_id: restA.id, order_number: sampleOrder.order_number, table_number: sampleOrder.table_number,
            status: 'placed', is_active: true, customer_notes: sampleOrder.customer_notes, rejection_reason: null, version: 1,
            created_at: sampleOrder.created_at, updated_at: sampleOrder.updated_at,
            items: sampleOrder.items.map((it) => ({
              id: it.id, item_id: it.item_id, item_name: it.item_name, quantity: it.quantity, variant_label: it.variant_label,
              addon_labels: it.addon_labels, combo_labels: it.combo_labels, specifications: it.specifications,
              status: it.status, created_at: it.created_at, updated_at: it.updated_at,
            })),
          },
        ],
      });
    }
    if (p.endsWith('/kot.pdf')) return route.fulfill({ contentType: 'application/pdf', body: Buffer.from('%PDF-1.4\n%%EOF') });
    return route.fulfill({ json: [] });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  // Defer /chef RSC/document fetch strictly during screenshot capture so we see the
  // explicit access-denied banner before client redirect completes (production code untouched).
  let releaseChefNav!: () => void;
  const chefNavGate = new Promise<void>((resolve) => {
    releaseChefNav = resolve;
  });
  const chefGateHandler = async (route: import('@playwright/test').Route) => {
    await chefNavGate;
    await route.continue();
  };
  await page.route(/^https?:\/\/[^/]+\/chef(?:\?.*)?$/, chefGateHandler);

  await page.goto('/dashboard/billing', { waitUntil: 'domcontentloaded' });
  const denied = page.getByTestId('chef-access-denied');
  await denied.waitFor({ state: 'visible', timeout: 10000 });
  await page.screenshot({ path: path.join(evidenceDir, '26-chef-access-denied.png') });
  releaseChefNav();
  await page.unroute(/^https?:\/\/[^/]+\/chef(?:\?.*)?$/, chefGateHandler);
  await page.waitForURL('**/chef', { timeout: 10000 });

  await expect(page.getByText('ORD-0035')).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, '25-chef-kitchen-view.png'), fullPage: true });

  await page.getByRole('button', { name: 'Print KOT for ORD-0035' }).click();
  const kot = page.getByTestId('printable-kot');
  await expect(kot).toBeVisible();
  await expect(kot).not.toContainText('₹');
  await expect(kot).not.toContainText('Rs.');
  await page.emulateMedia({ media: 'print' });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(evidenceDir, '09-kot-preview-80mm.png'), fullPage: true });
  await page.emulateMedia({ media: 'screen' });
  await page.getByRole('button', { name: '58mm' }).click();
  await page.emulateMedia({ media: 'print' });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(evidenceDir, '10-kot-preview-58mm.png'), fullPage: true });
});
