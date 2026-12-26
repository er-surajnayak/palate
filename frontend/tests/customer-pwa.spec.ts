import { expect, test } from '@playwright/test';
import { createRestaurantAndMenu, importMenuFixture, loginDev } from './helpers';

test('Customer Mobile PWA: QR entry, discovery, variants/addons/combo, shortlist, offline, and Ask Palate', async ({
  page,
  context,
}) => {
  page.on('pageerror', (err) => console.error('BROWSER_PAGEERROR:', err.message));
  const suffix = Date.now().toString(36);
  const slug = `bistro-${suffix}`; // auto-slug from onboarding name

  // Seed & publish synthetic_menu.json via dashboard
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginDev(page);
  await createRestaurantAndMenu(page, `Bistro ${suffix}`, slug, 'All Day Menu');
  await importMenuFixture(page, 'synthetic_menu.json');

  await page.goto('/dashboard/revisions');
  await page.getByRole('button', { name: /Approve & Publish Draft/i }).click();
  await page.getByRole('button', { name: /Confirm & Publish/i }).click();
  await expect(page.getByText('Menu published')).toBeVisible({ timeout: 15_000 });

  // Verify PWA manifest & Serwist service worker in production build
  const manifestRes = await page.request.get('/manifest.webmanifest');
  expect(manifestRes.status()).toBe(200);
  const manifestJson = await manifestRes.json();
  expect(manifestJson.short_name).toBe('Palate');
  expect(manifestJson.display).toBe('standalone');

  const swRes = await page.request.get('/sw.js');
  expect(swRes.status()).toBe(200);

  // Switch to iPhone 15 viewport & open QR entry URL with table param
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/m/${slug}?table=7`);
  await expect(page.getByRole('heading', { name: `Bistro ${suffix}` })).toBeVisible();
  await expect(page.getByText('Table 7')).toBeVisible();

  // Search & open Peach Iced Tea -> select Large (130) + Fresh Mint (15) = 145
  await page.getByLabel('Search dishes').fill('Peach Iced Tea');
  await page.getByRole('button', { name: /Peach Iced Tea/i }).first().click();
  await page.getByRole('button', { name: /Large/i }).click();
  await page.getByRole('button', { name: /Fresh Mint/i }).click();
  await page.getByRole('button', { name: /Add to Shortlist · ₹145/i }).click();

  // Floating shortlist bar should show 1 item · ₹145
  await expect(page.getByRole('button', { name: /Shortlist · 1 item/i })).toBeVisible();
  await page.getByLabel('Clear search').click();

  // Open Bistro Lunch Combo -> verify combo components & add to shortlist
  await page.getByRole('button', { name: /Bistro Lunch Combo/i }).first().click();
  await expect(page.getByText('Combo Components')).toBeVisible();
  await page.getByRole('button', { name: /Add to Shortlist · ₹220/i }).click();

  // Open Shortlist sheet -> total 145 + 220 = ₹365
  await page.getByRole('button', { name: /Shortlist · 2 items/i }).click();
  await expect(page.getByText('₹365', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Continue Browsing' }).click();

  // Reload and verify localStorage persistence
  await page.reload();
  await expect(page.getByRole('button', { name: /Shortlist · 2 items/i })).toBeVisible();

  // Offline mode: cached menu must remain visible even across a full page reload, then auto-refresh on reconnect
  await page.evaluate(() => navigator.serviceWorker?.ready);
  await context.setOffline(true);
  await page.reload({ waitUntil: 'domcontentloaded' }).catch(() => {});
  await expect(page.getByRole('heading', { name: `Bistro ${suffix}` })).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText(/Offline mode/i)).toBeVisible();
  await context.setOffline(false);
  await page.waitForLoadState('networkidle').catch(() => {});
  await page.evaluate(() => window.dispatchEvent(new Event('online'))).catch(() => {});
  await expect(page.getByText(/Offline mode/i)).toBeHidden({ timeout: 10_000 });

  // Ask Palate live conversational UI (deterministic SSE route mock for CI)
  const seenRequestIds = new Set<string>();
  await page.route(`**/api/v1/public/restaurants/${slug}/conversations`, async (route) => {
    if (route.request().method() === 'POST') {
      await route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify({
          session_token: 'pw-sess-1',
          restaurant_id: '00000000-0000-0000-0000-000000000001',
          menu_id: '00000000-0000-0000-0000-000000000002',
          published_revision_number: 2,
          table_number: '7',
          status: 'active',
          preferences: {
            group_size: 1,
            diners: [],
            budget_minor: null,
            budget_scope: 'total',
            exclusions: [],
            allergens_to_avoid: [],
            taste_preferences: [],
            preferred_categories: [],
            meal_composition: [],
            require_confirmed_available: false,
          },
          messages: [],
          created_at: new Date().toISOString(),
          expires_at: new Date(Date.now() + 3600_000).toISOString(),
        }),
      });
      return;
    }
    await route.continue();
  });

  await page.route(`**/api/v1/public/restaurants/${slug}/conversations/messages/stream`, async (route) => {
    const body = route.request().postDataJSON() as { message: string; client_request_id?: string };
    if (body.client_request_id) {
      seenRequestIds.add(body.client_request_id);
    }
    const turnPayload = {
      session_token: 'pw-sess-1',
      status: 'ok',
      message: 'Here is a great vegetarian pick within your budget! 1x Paneer Tikka Wrap (₹180).',
      recommendations: [
        {
          item_id: 'item_wrap',
          name: 'Paneer Tikka Wrap',
          category: 'Mains',
          subcategory: null,
          variant_id: null,
          variant_label: null,
          addon_ids: [],
          addon_labels: [],
          combo_selections: [],
          combo_labels: [],
          quantity: 1,
          unit_price_minor: 18000,
          price_display: '₹180',
          dietary_type: 'veg',
          availability: 'available',
          allergen_status: 'unknown',
          declared_allergens: [],
          assigned_diner: 'Diner 1',
          explanation: 'Spicy grilled paneer wrap under ₹200.',
        },
      ],
      comparison: null,
      meal_combination: null,
      budget_summary: {
        budget_minor: 20000,
        budget_display: '₹200',
        estimated_total_minor: 18000,
        estimated_total_display: '₹180',
        within_budget: true,
      },
      clarification_options: ['Show drinks too'],
      safety_warnings: ['Allergen information is unknown for one or more dishes — please verify with staff.'],
      preferences: {
        group_size: 1,
        diners: [{ diner_label: 'Diner 1', dietary_types: ['veg'], allergens_to_avoid: [], exclusions: [] }],
        budget_minor: 20000,
        budget_scope: 'total',
        exclusions: [],
        allergens_to_avoid: [],
        taste_preferences: ['spicy'],
        preferred_categories: [],
        meal_composition: [],
        require_confirmed_available: false,
      },
      menu_id: '00000000-0000-0000-0000-000000000002',
      revision_number: 2,
      published_at: new Date().toISOString(),
    };
    const sse = `event: status\ndata: {"stage":"validated"}\n\nevent: validated_response\ndata: ${JSON.stringify(turnPayload)}\n\nevent: done\ndata: {"status":"ok"}\n\n`;
    await route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      headers: { 'Cache-Control': 'no-store' },
      body: sse,
    });
  });

  await page.getByRole('button', { name: /Ask Palate/i }).click();
  await page.getByRole('button', { name: /What vegetarian dishes are under ₹200/i }).click();
  await expect(page.getByRole('heading', { name: 'Paneer Tikka Wrap' })).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText('Within budget')).toBeVisible();
  await expect(page.getByText('Budget ₹200 (total)')).toBeVisible();
  expect(seenRequestIds.size).toBe(1);

  // Capture iPhone 15 Ask Palate screenshot
  await page.screenshot({ path: '../.cache/phase4c_iphone15_ask_palate.png', fullPage: true });

  // Offline state inside Ask Palate must clearly indicate internet is required
  await context.setOffline(true);
  await expect(page.getByText(/Ask Palate requires an internet connection/i)).toBeVisible();
  await context.setOffline(false);
  await page.evaluate(() => window.dispatchEvent(new Event('online'))).catch(() => {});

  await page.getByRole('button', { name: 'Browse Menu', exact: true }).click();

  // Theme toggle
  await page.getByLabel('Toggle theme').click();
  await expect(page.locator('html')).toHaveClass(/dark/);
});
