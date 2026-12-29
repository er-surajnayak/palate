import { expect, test, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/v1-screenshots');
test.use({ serviceWorkers: 'block' });

const rest1 = {
  id: 'rest-a',
  name: 'Spice Courtyard',
  slug: 'spice-courtyard',
  currency: 'INR',
  timezone: 'Asia/Kolkata',
  status: 'active',
  role: 'owner',
  description: null,
  address: '14 Residency Road',
  city: 'Bengaluru',
  country: 'India',
  phone: null,
  email: null,
  website: null,
  cuisine_types: ['Coastal Indian'],
  operating_hours: {},
  branding_metadata: {},
  logo_url: null,
  cover_url: null,
  menu_publication_status: 'published',
  menu_item_count: 14,
  table_count: 8,
  active_qr_count: 8,
};

const rest2 = { ...rest1, id: 'rest-b', name: 'Courtyard Express', slug: 'courtyard-express', city: 'Mysuru' };

async function setupMocks(page: Page) {
  await page.addInitScript(() => {
    window.sessionStorage.setItem('palate_access_token', 'tok-owner-test');
    window.localStorage.setItem('palate_active_restaurant_id', 'rest-a');
  });

  await page.route('**/api/v1/**', async (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p === '/api/v1/auth/mode') {
      return route.fulfill({ json: { mode: 'development', dev_auth_enabled: true, google_oauth_ready: false } });
    }
    if (p === '/api/v1/auth/me') {
      return route.fulfill({ json: { id: 'u-1', email: 'owner@example.com', full_name: 'Owner', is_active: true, account_role: 'standard' } });
    }
    if (p === '/api/v1/restaurants') {
      return route.fulfill({ json: [rest1, rest2] });
    }
    if (p.endsWith('/menus')) {
      return route.fulfill({ json: [] });
    }
    if (p.endsWith('/analytics/summary')) {
      return route.fulfill({
        json: {
          restaurant_id: 'rest-a', window_days: 30, total_qr_visits: 120, total_menu_views: 310,
          unique_sessions: 96, active_tables_count: 8, disclaimer: '', table_breakdown: [],
          daily_series: [{ date: '2026-12-27', qr_visits: 40, menu_views: 110, unique_sessions: 35 }, { date: '2026-12-28', qr_visits: 80, menu_views: 200, unique_sessions: 61 }],
        },
      });
    }
    if (p.endsWith('/analytics/revenue')) {
      return route.fulfill({
        json: {
          restaurant_id: 'rest-a', currency: 'INR', timezone: 'Asia/Kolkata', date_from: '2026-12-22', date_to: '2026-12-28',
          window_days: 7, total_orders: 18, completed_orders: 14, closed_orders: 12, cancelled_orders: 0, rejected_orders: 1,
          billed_orders: 12, order_value_minor: 1450000, gross_billed_minor: 1240000, net_billed_minor: 1240000,
          recorded_collections_minor: 0, has_payment_records: false,
          payment_tracking_note: 'Offline payment development is on hold; recorded collections reflect existing payment records only.',
          average_order_value_minor: 85294, average_bill_value_minor: 103333, previous_gross_billed_minor: 1000000, revenue_growth_bps: 2400,
          daily_series: [
            { date: '2026-12-27', orders_count: 8, order_value_minor: 620000, billed_revenue_minor: 540000, billed_count: 5 },
            { date: '2026-12-28', orders_count: 10, order_value_minor: 830000, billed_revenue_minor: 700000, billed_count: 7 },
          ],
          weekly_series: [], monthly_series: [],
          peak_hours: Array.from({ length: 24 }, (_, hour) => ({ hour, orders_count: hour === 20 ? 7 : hour === 13 ? 4 : 0, order_value_minor: 0 })),
        },
      });
    }
    if (p.endsWith('/analytics/dishes')) {
      return route.fulfill({
        json: {
          restaurant_id: 'rest-a', currency: 'INR', timezone: 'Asia/Kolkata', date_from: '2026-12-22', date_to: '2026-12-28',
          total_quantity_sold: 42, total_rejected_quantity: 2, total_revenue_minor: 980000, total_items: 2, offset: 0, limit: 25,
          best_selling: [], least_selling: [],
          category_performance: [{ category: 'Mains', quantity_sold: 30, revenue_minor: 760000, item_count: 1, revenue_share_bps: 7755 }],
          items: [
            { item_id: 'd1', item_name: 'Masala Dosa', category: 'Mains', quantity_sold: 30, rejected_quantity: 1, revenue_minor: 760000, revenue_share_bps: 7755, previous_revenue_minor: 600000, trend_delta_bps: 2667 },
            { item_id: 'd2', item_name: 'Filter Coffee', category: 'Beverages', quantity_sold: 12, rejected_quantity: 1, revenue_minor: 220000, revenue_share_bps: 2245, previous_revenue_minor: 200000, trend_delta_bps: 1000 },
          ],
        },
      });
    }
    if (p.endsWith('/analytics/tables')) {
      return route.fulfill({
        json: {
          restaurant_id: 'rest-a', currency: 'INR', timezone: 'Asia/Kolkata', date_from: '2026-12-22', date_to: '2026-12-28', window_days: 7,
          tables: [{ table_id: 't1', table_name: 'Table 4', section: 'Main Hall', is_archived: false, orders_count: 9, billed_count: 7, order_value_minor: 750000, billed_revenue_minor: 680000, average_bill_minor: 97143, avg_dining_duration_minutes: 42, turnover_per_day_x100: 129, qr_visits: 35, menu_views: 90, visit_to_order_bps: 2571 }],
        },
      });
    }
    if (p === '/api/v1/analytics/portfolio') {
      return route.fulfill({
        json: {
          window_days: 30, restaurant_count: 2, total_orders: 31, total_order_value_minor: 2100000, total_billed_revenue_minor: 1850000, total_qr_visits: 210,
          restaurants: [
            { restaurant_id: 'rest-a', name: 'Spice Courtyard', slug: 'spice-courtyard', role: 'owner', currency: 'INR', city: 'Bengaluru', orders_count: 18, completed_orders: 14, order_value_minor: 1450000, billed_revenue_minor: 1240000, average_order_value_minor: 80556, qr_visits: 120 },
            { restaurant_id: 'rest-b', name: 'Courtyard Express', slug: 'courtyard-express', role: 'owner', currency: 'INR', city: 'Mysuru', orders_count: 13, completed_orders: 11, order_value_minor: 650000, billed_revenue_minor: 610000, average_order_value_minor: 50000, qr_visits: 90 },
          ],
          daily_series: [],
        },
      });
    }
    if (p.endsWith('/analytics/ask-palate')) {
      return route.fulfill({
        json: {
          restaurant_id: 'rest-a', timezone: 'Asia/Kolkata', date_from: '2026-12-22', date_to: '2026-12-28',
          conversation_turns: 24, unique_sessions: 9, recommendations_served_turns: 18, total_recommendations_shown: 36,
          recommendation_clicks: 12, shortlist_adds: 6, order_conversions: 4, unfulfilled_requests_count: 2,
          acceptance_rate_bps: 5000, conversion_rate_bps: 4444, prompt_tokens: 4800, completion_tokens: 2200, embedding_calls: 12,
          estimated_cost_micros: 7180, avg_latency_ms: 410,
          top_recommended_dishes: [{ item_id: 'd1', item_name: 'Masala Dosa', count: 14 }],
          dietary_trends: [{ label: 'vegetarian', count: 8 }],
          taste_trends: [{ label: 'spicy', count: 5 }],
          faq_clusters: [{ query: 'best veg meal under 500', count: 4 }],
          unfulfilled_requests: [{ reason: 'jain pizza', count: 2 }],
          model_usage: [{ model_name: 'gemini-2.5-flash', calls: 24, prompt_tokens: 4800, completion_tokens: 2200, estimated_cost_micros: 7180 }],
        },
      });
    }
    if (p.endsWith('/analytics/menu-engineering')) {
      return route.fulfill({
        json: {
          restaurant_id: 'rest-a', currency: 'INR', date_from: '2026-12-22', date_to: '2026-12-28',
          total_sold_items: 1, costed_items_count: 0, uncosted_items_count: 1,
          avg_unit_margin_minor: null, popularity_threshold_qty: null, total_profit_minor: null,
          quadrant_counts: { star: 0, plowhorse: 0, puzzle: 0, dog: 0, unclassified: 1 },
          empty_cost_notice: 'Add dish costs to unlock margin analysis.',
          items: [{ item_id: 'd1', item_name: 'Masala Dosa', category: 'Mains', quantity_sold: 30, revenue_minor: 760000, avg_unit_price_minor: 25333, ingredient_cost_minor: null, unit_margin_minor: null, total_profit_minor: null, margin_bps: null, menu_mix_bps: 10000, quadrant: 'unclassified' }],
        },
      });
    }
    if (p.endsWith('/analytics/forecast')) {
      return route.fulfill({
        json: {
          restaurant_id: 'rest-a', currency: 'INR', timezone: 'Asia/Kolkata', eligible: false, is_estimate: true,
          history_days: 5, min_required_days: 14, confidence: 'insufficient_data', trend_adjustment_bps: 0,
          forecast_days: [], expected_popular_dishes: [],
          limitations: ['At least 14 days of genuine order history are required before presenting demand forecasts (currently 5 days).'],
        },
      });
    }
    if (p.endsWith('/analytics/scheduled-reports')) {
      return route.fulfill({ json: [] });
    }
    if (p.endsWith('/analytics/ai-insights')) {
      return route.fulfill({
        json: {
          source: 'deterministic_fallback', model_name: null, cached: false,
          summary: 'Deterministic summary over 30 days: 18 orders, 12400.00 gross billed revenue.',
          observations: [{ metric_key: 'total_orders', statement: 'Recorded 18 orders in the selected window.', metric_value: '18' }],
          recommendations: [{ title: 'Add dish ingredient costs', rationale: 'Unlock contribution margin analysis.', priority: 'medium', category: 'menu' }],
          disclaimer: 'Generated deterministically from SQL analytics.',
        },
      });
    }
    return route.fulfill({ json: [] });
  });
}

test('Analytics dashboard renders all 7 tabs cleanly at desktop and mobile', async ({ page }) => {
  fs.mkdirSync(screenshotDir, { recursive: true });
  await setupMocks(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/analytics');

  await expect(page.getByRole('tab', { name: 'Engagement' })).toBeVisible();
  await expect(page.getByRole('tab', { name: 'Portfolio' })).toBeVisible();

  await page.getByRole('tab', { name: 'Revenue & Orders' }).click();
  await expect(page.getByText('₹12,400.00')).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, 'analytics-revenue-1440.png'), fullPage: true });

  await page.getByRole('tab', { name: 'Dishes' }).click();
  await expect(page.getByText('Masala Dosa')).toBeVisible();

  await page.getByRole('tab', { name: 'Tables' }).click();
  await expect(page.getByText('Table 4')).toBeVisible();

  await page.getByRole('tab', { name: 'Portfolio' }).click();
  await expect(page.getByText('Courtyard Express')).toBeVisible();

  await page.getByRole('tab', { name: 'Ask Palate AI' }).click();
  await expect(page.getByText('best veg meal under 500')).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, 'analytics-ask-palate-1440.png'), fullPage: true });

  await page.getByRole('tab', { name: 'Reports & BI' }).click();
  await expect(page.getByText('Add dish costs to unlock margin analysis.')).toBeVisible();
  await expect(page.getByText('More history needed (5 / 14 days)')).toBeVisible();
  await page.getByRole('button', { name: 'Generate Insights' }).click();
  await expect(page.getByText('Deterministic Fallback')).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, 'analytics-reports-bi-1440.png'), fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(screenshotDir, 'analytics-reports-bi-390.png'), fullPage: true });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(2);
});
