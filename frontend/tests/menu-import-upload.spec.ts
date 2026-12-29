import { expect, test } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/menu-import-fix');

const REST_ID = '00000000-0000-4000-8000-000000000101';
const MENU_ID = '00000000-0000-4000-8000-000000000202';
const JOB_ID = '00000000-0000-4000-8000-000000000303';

const CSV_NAME = 'palate_dummy_menu.csv';
const CSV_CONTENT = [
  'item_name,category,price_inr,description,dietary_type',
  'Masala Dosa,South Indian,80,Crispy dosa,Vegetarian',
  '',
].join('\n');

const restaurant = {
  id: REST_ID,
  name: 'Staging Test Bistro',
  slug: 'staging-test-bistro',
  currency: 'INR',
  timezone: 'Asia/Kolkata',
  status: 'active',
  role: 'owner',
  description: null,
  address: null,
  city: 'Bengaluru',
  country: 'IN',
  phone: null,
  email: null,
  website: null,
  cuisine_types: [],
  operating_hours: {},
  branding_metadata: {},
  logo_url: null,
  cover_url: null,
  menu_publication_status: 'none',
  menu_item_count: 0,
  table_count: 3,
  active_qr_count: 3,
};

function makeMenu(id: string, name: string) {
  return {
    id,
    restaurant_id: REST_ID,
    name,
    status: 'active',
    current_draft_revision_id: null,
    current_published_revision_id: null,
    created_at: '2026-12-29T00:00:00Z',
    updated_at: '2026-12-29T00:00:00Z',
  };
}

function makeQueuedJob(menuId: string) {
  return {
    id: JOB_ID,
    restaurant_id: REST_ID,
    menu_id: menuId,
    mode: 'create_new',
    status: 'queued',
    source_filenames: [CSV_NAME],
    extraction_metrics: {},
    validation_results: {},
    warnings: [],
    error_message: null,
    attempt_count: 0,
    resulting_revision_id: null,
    resulting_change_set_id: null,
    created_at: '2026-12-29T09:00:00Z',
    completed_at: null,
  };
}

test.beforeAll(() => {
  fs.mkdirSync(screenshotDir, { recursive: true });
});

test('No-menu restaurant uploads palate_dummy_menu.csv with live SW active and auto-creates Main Menu', async ({
  page,
}) => {
  const swConsoleErrors: string[] = [];
  const pageErrors: string[] = [];
  page.on('console', (msg) => {
    const text = msg.text();
    if (/no-response|FetchEvent.*network error/i.test(text)) {
      swConsoleErrors.push(text);
    }
  });
  page.on('pageerror', (err) => {
    pageErrors.push(err.message);
  });

  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'local-test-token'));

  const menus: Array<ReturnType<typeof makeMenu>> = [];
  const jobs: Array<ReturnType<typeof makeQueuedJob>> = [];
  const createMenuPayloads: Array<Record<string, unknown>> = [];
  const uploadCaptures: Array<{ url: string; contentType: string; body: string }> = [];

  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    const method = req.method();

    if (pathname === '/api/v1/auth/mode') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ mode: 'development', dev_auth_enabled: true, google_oauth_ready: false }),
      });
    }
    if (pathname === '/api/v1/auth/me') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 'user-owner',
          email: 'owner@palate.local',
          full_name: 'Owner User',
          is_active: true,
        }),
      });
    }
    if (pathname === '/api/v1/restaurants' && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([restaurant]),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus` && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(menus),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus` && method === 'POST') {
      const payload = (req.postDataJSON() ?? {}) as Record<string, unknown>;
      createMenuPayloads.push(payload);
      const created = makeMenu(MENU_ID, String(payload.name ?? 'Main Menu'));
      menus.push(created);
      return route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify(created),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/ingestion-jobs` && method === 'POST') {
      const contentType = req.headers()['content-type'] ?? '';
      const rawBuf = req.postDataBuffer();
      const bodyText = rawBuf ? rawBuf.toString('utf8') : '';
      uploadCaptures.push({ url: pathname, contentType, body: bodyText });
      const createdJob = makeQueuedJob(MENU_ID);
      jobs.unshift(createdJob);
      return route.fulfill({
        status: 202,
        contentType: 'application/json',
        body: JSON.stringify(createdJob),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/ingestion-jobs` && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(jobs),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/analytics/summary`) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          restaurant_id: REST_ID,
          window_days: 7,
          total_qr_visits: 0,
          total_menu_views: 0,
          unique_sessions: 0,
          active_tables_count: 3,
          table_breakdown: [],
          daily_series: [],
        }),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/tables`) {
      return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/orders`) {
      return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
  });

  await page.setViewportSize({ width: 1440, height: 900 });

  // Register the compiled production service worker from /sw.js, then exercise
  // reload and /dashboard -> /dashboard/import navigation under SW control.
  await page.goto('/dashboard/import');
  await expect(page.getByRole('heading', { name: 'Universal Menu Import' })).toBeVisible();

  await page.evaluate(async () => {
    if ('serviceWorker' in navigator) {
      await navigator.serviceWorker.register('/sw.js');
      await navigator.serviceWorker.ready;
    }
  });

  await page.reload();
  await expect(page.getByRole('heading', { name: 'Universal Menu Import' })).toBeVisible();

  await page.goto('/dashboard');
  await expect(page.getByRole('heading', { name: /Today at Staging Test Bistro/i })).toBeVisible();
  await page.getByRole('link', { name: /Add menu/i }).click();
  await expect(page).toHaveURL(/\/dashboard\/import$/);
  await expect(page.getByRole('heading', { name: 'Universal Menu Import' })).toBeVisible();

  // Select palate_dummy_menu.csv with zero menus on the restaurant.
  await page.locator('input[type="file"]').setInputFiles({
    name: CSV_NAME,
    mimeType: 'text/csv',
    buffer: Buffer.from(CSV_CONTENT, 'utf8'),
  });

  await expect(page.getByText(/Palate will create .*Main Menu.* automatically/i)).toBeVisible();
  const startBtn = page.getByRole('button', { name: /Start Menu Import/i });
  await expect(startBtn).toBeEnabled();
  await page.screenshot({ path: path.join(screenshotDir, '01-csv-selected-enabled.png') });

  await startBtn.click();

  await expect(page.getByText('Import started')).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText(CSV_NAME).first()).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText('queued').first()).toBeVisible({ timeout: 10_000 });
  await page.screenshot({ path: path.join(screenshotDir, '02-import-queued.png') });

  expect(createMenuPayloads).toHaveLength(1);
  expect(createMenuPayloads[0].name).toBe('Main Menu');
  expect(uploadCaptures).toHaveLength(1);
  expect(uploadCaptures[0].contentType).toContain('multipart/form-data');
  expect(uploadCaptures[0].body).toContain(`filename="${CSV_NAME}"`);
  expect(uploadCaptures[0].body).toContain('create_new');

  expect(swConsoleErrors, `Unexpected SW errors: ${swConsoleErrors.join('; ')}`).toEqual([]);
  expect(pageErrors, `Unexpected page errors: ${pageErrors.join('; ')}`).toEqual([]);
});

test('Existing-menu restaurant uploads palate_dummy_menu.csv without creating a duplicate menu', async ({
  page,
}) => {
  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'local-test-token'));

  const existingMenu = makeMenu(MENU_ID, 'Dinner Menu');
  const jobs: Array<ReturnType<typeof makeQueuedJob>> = [];
  let postMenuCalls = 0;
  let uploadedUrl = '';

  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    const method = req.method();

    if (pathname === '/api/v1/auth/mode') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ mode: 'development', dev_auth_enabled: true, google_oauth_ready: false }),
      });
    }
    if (pathname === '/api/v1/auth/me') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 'user-owner',
          email: 'owner@palate.local',
          full_name: 'Owner User',
          is_active: true,
        }),
      });
    }
    if (pathname === '/api/v1/restaurants' && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([restaurant]),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus` && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([existingMenu]),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus` && method === 'POST') {
      postMenuCalls += 1;
      return route.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"unexpected"}' });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/ingestion-jobs` && method === 'POST') {
      uploadedUrl = pathname;
      const createdJob = makeQueuedJob(MENU_ID);
      jobs.unshift(createdJob);
      return route.fulfill({
        status: 202,
        contentType: 'application/json',
        body: JSON.stringify(createdJob),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/ingestion-jobs` && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(jobs),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/import');
  await expect(page.getByRole('heading', { name: 'Universal Menu Import' })).toBeVisible();

  await page.locator('input[type="file"]').setInputFiles({
    name: CSV_NAME,
    mimeType: 'text/csv',
    buffer: Buffer.from(CSV_CONTENT, 'utf8'),
  });

  await expect(page.getByText(/Palate will create .*Main Menu.* automatically/i)).toBeHidden();
  await page.getByRole('button', { name: /Start Menu Import/i }).click();

  await expect(page.getByText('Import started')).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText(CSV_NAME).first()).toBeVisible({ timeout: 10_000 });
  expect(postMenuCalls).toBe(0);
  expect(uploadedUrl).toBe(`/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/ingestion-jobs`);
});

test('Compiled /sw.js keeps public/static caching and bypasses dashboard/private routes without navigationPreload', async ({
  page,
}) => {
  const res = await page.request.get('/sw.js');
  expect(res.status()).toBe(200);
  const body = await res.text();

  expect(body).toContain('palate-public-menus-v1');
  expect(body).toContain('palate-public-pages-v1');
  expect(body).toContain('palate-static-assets-v1');
  expect(body).not.toContain('navigationPreload:!0');
  expect(body).not.toContain('navigationPreload: true');
  expect(body).not.toContain('matcher:()=>!0');
  expect(body).not.toMatch(/NetworkOnly/);
});
