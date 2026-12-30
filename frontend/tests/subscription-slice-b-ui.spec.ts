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

async function mockApi(page: Page) {
  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'owner-sub-token'));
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
        body: JSON.stringify({
          id: 'owner-1',
          email: 'owner@example.test',
          full_name: 'Test Owner',
          is_active: true,
          account_role: 'standard',
        }),
      });
    }
    if (pathname === '/api/v1/restaurants') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([restaurant]),
      });
    }
    if (pathname.endsWith('/menus')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });
}

test('Slice B subscription page: usage, plans, upgrade guardrails, trial banners', async ({ page }) => {
  fs.mkdirSync(screenshotDir, { recursive: true });
  await mockApi(page);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/subscription');
  await expect(page.getByRole('heading', { name: 'Subscription', exact: true })).toBeVisible();
  await expect(page.getByTestId('subscription-panel')).toBeVisible();
  // Separate sidebar items: Billing (guest) vs Subscription (Palate plan).
  await expect(page.getByRole('link', { name: 'Billing' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Subscription' })).toBeVisible();

  // Fixtures labelled, pricing TBD, no free plan, 30-day trial.
  await expect(page.getByText('Preview with sample data')).toBeVisible();
  await expect(page.getByText(/30-day Starter-level trial/)).toBeVisible();
  await expect(page.getByText('Pricing TBD').first()).toBeVisible();
  await expect(page.getByText(/free plan/i).first()).toBeVisible(); // "there is no free plan"
  await expect(page.getByRole('heading', { name: 'Starter plan' })).toBeVisible();
  await expect(page.getByText('Unlimited', { exact: true })).toBeVisible();

  // Trial banner states. The "Preview banner" toggle is dev-only
  // (stripped from production builds), and CI runs `npm run start`,
  // so only exercise it when present; in production assert it is absent.
  await expect(page.getByText("You're on a trial")).toBeVisible();
  const expiredToggle = page.getByRole('button', { name: 'expired', exact: true });
  if ((await expiredToggle.count()) > 0) {
    await expiredToggle.click();
    await expect(page.getByText('Your trial has ended')).toBeVisible();
    await page.getByRole('button', { name: 'active', exact: true }).click();
    await expect(page.getByText("You're on a trial")).toBeVisible();
  } else {
    await expect(page.getByText('Preview banner:')).toHaveCount(0);
  }

  // Upgrade flow (fixture confirm, no charge).
  await page.getByRole('button', { name: 'Upgrade to Professional' }).click();
  await expect(page.getByTestId('plan-change-confirm')).toContainText('Starter → Professional');
  await page.getByRole('button', { name: /Confirm upgrade/ }).click();
  await expect(page.getByText(/No charge was made/)).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Professional plan' })).toBeVisible();

  // Downgrade guardrails.
  await page.getByRole('button', { name: 'Downgrade to Starter' }).click();
  await expect(page.getByText(/guest menu stays live/i)).toBeVisible();
  await expect(page.getByText(/No surprise auto-charge/i)).toBeVisible();

  // Zero Carbon.
  const carbon = await page.evaluate(
    () => document.querySelectorAll('[class*="cds--"]').length
  );
  expect(carbon).toBe(0);

  await page.screenshot({
    path: path.join(screenshotDir, 'subscription-1440.png'),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: path.join(screenshotDir, 'subscription-390.png'),
    fullPage: true,
  });
});
