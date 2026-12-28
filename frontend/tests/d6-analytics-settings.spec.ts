import { expect, test } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/d6-screenshots');
test.use({ serviceWorkers: 'block' });
const restaurant = {
  id: 'd6-restaurant', name: 'Sample Restaurant', slug: 'sample-restaurant',
  currency: 'INR', timezone: 'Asia/Kolkata', status: 'active', role: 'owner',
  description: null, address: null, city: null, country: null, phone: null,
  email: null, website: null, cuisine_types: [], operating_hours: {},
  branding_metadata: {}, logo_url: null, cover_url: null,
  menu_publication_status: 'none', menu_item_count: 0, table_count: 3, active_qr_count: 0,
};

test.beforeEach(async ({ page }) => {
  let current = { ...restaurant };
  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'local-test-token'));
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url());
    const pathname = url.pathname;
    const method = route.request().method();
    let body: unknown = {};
    if (pathname === '/api/v1/auth/mode') body = { mode: 'development', dev_auth_enabled: true, google_oauth_ready: false };
    else if (pathname === '/api/v1/auth/me') body = { id: 'user-1', email: 'owner@example.test', full_name: 'Sample Owner', is_active: true };
    else if (pathname === '/api/v1/restaurants' && method === 'GET') body = [current];
    else if (pathname === '/api/v1/restaurants/d6-restaurant/menus') body = [];
    else if (pathname === '/api/v1/restaurants/d6-restaurant/tables') body = [];
    else if (pathname === '/api/v1/restaurants/d6-restaurant/orders/stream') {
      await route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: 'event: snapshot\ndata: {"orders":[]}\n\n',
      });
      return;
    } else if (pathname === '/api/v1/restaurants/d6-restaurant/orders') body = [];
    else if (pathname.endsWith('/analytics/summary')) body = {
      restaurant_id: current.id, window_days: Number(url.searchParams.get('days')),
      total_qr_visits: 0, total_menu_views: 0, unique_sessions: 0, active_tables_count: 0,
      table_breakdown: [], daily_series: [], disclaimer: 'Privacy-conscious QR engagement signals.',
    };
    else if (pathname.endsWith('/memberships')) body = [{ id: 'member-1', restaurant_id: current.id, user_id: 'user-1', email: 'owner@example.test', role: 'owner' }];
    else if (pathname === '/api/v1/restaurants/d6-restaurant' && method === 'PATCH') {
      current = { ...current, ...route.request().postDataJSON() };
      body = current;
    } else if (pathname.includes('/assets/') && method === 'POST') body = current;
    else if (pathname.includes('/assets/') && method === 'DELETE') body = current;
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
});

for (const width of [390, 768, 1440]) {
  test(`D6 analytics and settings at ${width}px`, async ({ page }) => {
    fs.mkdirSync(screenshotDir, { recursive: true });
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/dashboard/analytics');
    await expect(page.getByRole('heading', { name: 'Analytics', exact: true })).toBeVisible();
    await expect(page.getByText('No guest activity yet').first()).toBeVisible();
    await expect(page.getByText(/Not orders, footfall, or revenue/)).toBeVisible();
    await expect(page.getByRole('button', { name: '90 days' })).toBeVisible();
    await page.screenshot({ path: path.join(screenshotDir, `analytics-${width}.png`), fullPage: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);

    await page.goto('/dashboard/settings');
    await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Members' })).toBeVisible();
    await expect(page.getByText('owner@example.test')).toBeVisible();
    await page.screenshot({ path: path.join(screenshotDir, `settings-${width}.png`), fullPage: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });
}

test('profile checklist fields save', async ({ page }) => {
  await page.goto('/dashboard/profile');
  await page.locator('#profile-city').fill('Mumbai');
  await page.locator('#profile-address').fill('Bandra West');
  await page.locator('#profile-phone').fill('1234567890');
  const profileSave = page.waitForRequest((request) => request.url().endsWith('/api/v1/restaurants/d6-restaurant') && request.method() === 'PATCH');
  await page.getByRole('button', { name: 'Save profile' }).click();
  expect((await profileSave).postDataJSON()).toMatchObject({ city: 'Mumbai', address: 'Bandra West', phone: '1234567890' });
  await expect(page.getByText('Restaurant profile saved')).toBeVisible();

});

test('settings retain general save', async ({ page }) => {
  await page.goto('/dashboard/settings');
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
  await page.locator('#set-currency').fill('USD');
  const settingsSave = page.waitForRequest((request) => request.url().endsWith('/api/v1/restaurants/d6-restaurant') && request.method() === 'PATCH');
  await page.getByRole('button', { name: 'Save settings' }).click();
  expect((await settingsSave).postDataJSON()).toMatchObject({ currency: 'USD' });
});

test('analytics renders real summary fields and preserves the range request', async ({ page }) => {
  await page.route('**/analytics/summary?days=*', async (route) => {
    const days = Number(new URL(route.request().url()).searchParams.get('days'));
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
      restaurant_id: restaurant.id, window_days: days,
      total_qr_visits: 12, total_menu_views: 8, unique_sessions: 5, active_tables_count: 1,
      disclaimer: 'Privacy-conscious QR engagement signals.',
      daily_series: [{ date: '2026-12-26', qr_visits: 12, menu_views: 8, unique_sessions: 5 }],
      table_breakdown: [{ table_id: 'table-1', table_name: 'Table 1', section: 'Terrace', is_archived: false, qr_visits: 12, menu_views: 8, unique_sessions: 5 }],
    }) });
  });
  await page.goto('/dashboard/analytics');
  await expect(page.getByRole('heading', { name: 'Per-table breakdown' })).toBeVisible();
  await expect(page.getByText('Most scanned')).toBeVisible();
  await expect(page.getByRole('cell', { name: /Table 1.*Terrace.*Most scanned/ })).toBeVisible();
  const rangeRequest = page.waitForRequest((request) => request.url().includes('/analytics/summary?days=90'));
  await page.getByRole('button', { name: '90 days' }).click();
  await rangeRequest;
  await expect(page.getByText('Daily QR visits and menu views, UTC · last 90 days')).toBeVisible();
});

test('profile asset upload keeps multipart API behavior', async ({ page }) => {
  await page.goto('/dashboard/profile');
  const uploadRequest = page.waitForRequest((request) => request.url().endsWith('/assets/logo') && request.method() === 'POST');
  await page.getByRole('button', { name: 'Upload logo' }).setInputFiles({
    name: 'sample.png', mimeType: 'image/png', buffer: Buffer.from('sample image'),
  });
  const request = await uploadRequest;
  expect(request.headers()['content-type']).toContain('multipart/form-data');
  await expect(page.getByText('Logo uploaded')).toBeVisible();
});

test('overview, Carbon menu, and browser Back retain the style boundary', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard');
  await expect(page.getByRole('heading', { name: /Today at Sample Restaurant/ })).toBeVisible();
  await page.getByRole('link', { name: 'Menu management' }).click();
  await expect(page).toHaveURL(/\/dashboard\/menu/);
  // D7 zero-Carbon menu page: no Carbon 'No Active Menu' empty state.
  await expect(page.getByRole('heading', { name: 'Menu management' })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole('heading', { name: /Today at Sample Restaurant/ })).toBeVisible();
  const probe = await page.evaluate(() => {
    const asideWidth = document.querySelector('aside')?.getBoundingClientRect().width ?? 0;
    let carbon = false;
    for (const sheet of Array.from(document.styleSheets)) {
      try {
        if (Array.from(sheet.cssRules).some((rule) => rule.cssText.includes('.cds--'))) carbon = true;
      } catch { /* Cross-origin stylesheet. */ }
    }
    return { asideWidth, carbon };
  });
  expect(probe.asideWidth).toBeGreaterThan(200);
  expect(probe.carbon).toBe(false);
});
