import { expect, test } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/help-center');
test.use({ serviceWorkers: 'block' });

test.beforeAll(() => {
  fs.mkdirSync(screenshotDir, { recursive: true });
});

test('public /help renders 7 categories, search, deep-link, and zero Carbon', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/help');

  await expect(page.getByRole('heading', { name: 'How can we help?' })).toBeVisible();

  const expectedCategories = [
    'Getting started',
    'Menu Studio & imports',
    'Ask Palate & AI credits',
    'Tables/QR & guest ordering help',
    'Billing & subscription',
    'Account & access',
    'Troubleshooting',
  ];
  for (const title of expectedCategories) {
    await expect(page.getByRole('button', { name: title, exact: true })).toBeVisible();
  }

  // Verify no Free tier anywhere on page
  const bodyText = await page.locator('body').innerText();
  expect(bodyText.toLowerCase()).not.toContain('free tier');
  expect(bodyText.toLowerCase()).not.toContain('free plan');

  // Verify zero Carbon styles loaded
  const hasCarbon = await page.evaluate(() => {
    for (const sheet of Array.from(document.styleSheets)) {
      try {
        for (const rule of Array.from(sheet.cssRules)) {
          if (rule.cssText.includes('.cds--')) return true;
        }
      } catch {
        // Cross-origin sheet
      }
    }
    return false;
  });
  expect(hasCarbon).toBe(false);

  await page.screenshot({ path: path.join(screenshotDir, 'public-help-desktop.png') });

  // Search filters to limit-reached article
  const searchInput = page.getByLabel('Search help articles');
  await searchInput.fill('limit');
  await expect(
    page.getByRole('link', { name: /What happens when AI credits reach their limit/i }),
  ).toBeVisible();

  // Open article and verify deep-link URL and TBD copy
  await page
    .getByRole('link', { name: /What happens when AI credits reach their limit/i })
    .click();
  await expect(page).toHaveURL(
    /\/help\?category=ask-palate-ai-credits&article=ai-credits-limit-reached/,
  );
  await expect(
    page.getByRole('heading', { name: 'What happens when AI credits reach their limit' }),
  ).toBeVisible();
  await expect(page.getByText(/Exact credit allocations per plan are TBD/i)).toBeVisible();

  await page.screenshot({ path: path.join(screenshotDir, 'public-help-article.png') });
});

test('deep-link opens category and article directly on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/help?category=billing-subscription&article=paid-plans-and-trials');

  await expect(
    page.getByRole('heading', { name: 'Subscription plans, trials, and pricing status' }),
  ).toBeVisible();
  await expect(page.getByText(/There is no free tier/i)).toBeVisible();
  await expect(page.getByText(/currently TBD/i)).toBeVisible();

  await page.screenshot({ path: path.join(screenshotDir, 'public-help-mobile.png') });
});

test('dashboard /dashboard/help renders inside ManagerShell with Help nav active', async ({
  page,
}) => {
  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'local-test-token'));
  await page.route('**/api/v1/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname;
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
        body: JSON.stringify({ id: 'owner-1', email: 'owner@palate.test', full_name: 'Sample Owner', is_active: true }),
      });
    }
    if (pathname === '/api/v1/restaurants') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          {
            id: 'rest-1',
            name: 'Spice Garden',
            slug: 'spice-garden',
            currency: 'INR',
            timezone: 'Asia/Kolkata',
            status: 'active',
            role: 'owner',
            description: null,
            address: null,
            city: null,
            country: null,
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
            active_qr_count: 0,
          },
        ]),
      });
    }
    if (pathname.endsWith('/menus')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({}),
    });
  });

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/dashboard/help');

  await expect(page.getByRole('heading', { name: 'How can we help?' })).toBeVisible();
  const helpNav = page.getByRole('link', { name: 'Help', exact: true });
  await expect(helpNav).toHaveAttribute('aria-current', 'page');

  await page.screenshot({ path: path.join(screenshotDir, 'dashboard-help-desktop.png') });
});
