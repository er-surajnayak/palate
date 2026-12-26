import { expect, test } from '@playwright/test';
import path from 'path';
import {
  createRestaurantAndMenu,
  ensureScreenshotDir,
  importMenuFixture,
  loginDev,
  SCREENSHOT_DIR,
} from './helpers';

test.beforeAll(() => {
  ensureScreenshotDir();
});

test('Menu Editor full schema editing, 409 modal retention, publish, QR, theme, and mobile public menu', async ({
  page,
}) => {
  page.on('pageerror', (err) => console.error('BROWSER_PAGEERROR:', err.message));
  const suffix = Date.now().toString(36);
  const slug = `editor-bistro-${suffix}`; // auto-slug from onboarding name

  await page.setViewportSize({ width: 1440, height: 900 });
  await loginDev(page);
  await createRestaurantAndMenu(page, `Editor Bistro ${suffix}`, slug, 'Main Menu');
  await importMenuFixture(page, 'synthetic_menu.json');

  // 1. Open Menu Editor & verify search
  await page.goto('/dashboard/menu');
  await expect(page.getByRole('heading', { name: 'Menu Editor' })).toBeVisible();
  await page.locator('#menu-search').fill('Garden Burger');
  await expect(page.getByText('Garden Burger').first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '04-menu-editor-desktop.png') });

  // 2. Edit item across tabs + test 409 error keeps modal open and preserves input
  await page.getByRole('button', { name: 'Edit item' }).first().click();
  await page.locator('#edit-price').fill('175');

  // Intercept once with HTTP 409
  let intercepted = false;
  await page.route('**/operations', async (route) => {
    if (!intercepted && route.request().method() === 'POST') {
      intercepted = true;
      await route.fulfill({
        status: 409,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Revision conflict detected during test.' }),
      });
      return;
    }
    await route.continue();
  });

  await page.getByRole('button', { name: 'Save Changes' }).click();
  await expect(page.getByText(/Could not save|conflict/i).first()).toBeVisible({ timeout: 10_000 });
  // Modal MUST stay open with our unsaved 175 price preserved!
  await expect(page.locator('#edit-price')).toHaveValue('175');

  // Also switch to Ingredients & Allergens tab and verify fields are accessible
  await page.getByRole('tab', { name: /Ingredients & Allergens/i }).click();
  await page.getByRole('tab', { name: /^Basic$/i }).click();

  // Retry save (now unmocked)
  await page.getByRole('button', { name: 'Save Changes' }).click();
  await expect(page.locator('#edit-price')).toBeHidden({ timeout: 10_000 });
  await expect(page.getByText(/Revision 2/)).toBeVisible({ timeout: 10_000 });

  // 3. Publish revision
  await page.goto('/dashboard/revisions');
  await page.getByRole('button', { name: /Approve & Publish Draft/i }).click();
  await page.getByRole('button', { name: /Confirm & Publish/i }).click();
  await expect(page.getByText('Menu published')).toBeVisible({ timeout: 15_000 });

  // 4. Scoped live availability toggle
  await page.goto('/dashboard/menu');
  await page.locator('#menu-search').fill('Peach Iced Tea');
  await page.getByRole('button', { name: /Mark Unavailable/i }).first().click();
  await expect(page.getByText('unavailable').first()).toBeVisible({ timeout: 10_000 });

  // 5. QR Code + Dark Theme (zero-Carbon QR page, then theme toggle on Carbon menu route)
  await page.goto('/dashboard/qr');
  await expect(page.getByRole('heading', { name: 'Tables & QR' })).toBeVisible();
  await expect(page.locator('img[alt*="QR code"]').first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '06-qr-desktop.png') });

  await page.goto('/dashboard/menu');
  await expect(page.getByRole('heading', { name: 'Menu Editor' })).toBeVisible();
  await page.getByRole('button', { name: /Toggle light or dark theme/i }).click();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '07-dark-theme-desktop.png') });

  // 6. Mobile viewport (390x844) + Public Menu
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/dashboard/menu');
  await expect(page.getByRole('heading', { name: 'Menu Editor' })).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '08-menu-mobile.png') });

  await page.goto(`/m/${slug}`);
  await expect(page.getByText(`Editor Bistro ${suffix}`)).toBeVisible();
  await expect(page.getByText('Garden Burger')).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '09-public-menu-mobile.png') });
});
