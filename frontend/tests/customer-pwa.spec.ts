import { expect, test } from '@playwright/test';
import { createRestaurantAndMenu, importMenuFixture, loginDev } from './helpers';

test('Customer Mobile PWA: QR entry, discovery, variants/addons/combo, shortlist, offline, and Ask Palate', async ({
  page,
  context,
}) => {
  page.on('pageerror', (err) => console.error('BROWSER_PAGEERROR:', err.message));
  const suffix = Date.now().toString(36);
  const slug = `cust-pwa-${suffix}`;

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

  // Ask Palate view + honest Phase 4 notice
  await page.getByRole('button', { name: /Ask Palate/i }).click();
  await expect(page.getByText(/Under Development — Phase 4/i)).toBeVisible();
  await page.getByRole('button', { name: /What vegetarian dishes are under ₹200/i }).click();
  await expect(page.getByText(/will connect in Phase 4/i)).toBeVisible();
  await page.getByRole('button', { name: /Back to Menu/i }).click();

  // Theme toggle
  await page.getByLabel('Toggle theme').click();
  await expect(page.locator('html')).toHaveClass(/dark/);
});
