import { expect, test } from '@playwright/test';
import path from 'path';
import { createRestaurantAndMenu, ensureScreenshotDir, importMenuFixture, loginDev, SCREENSHOT_DIR } from './helpers';

test.beforeAll(() => {
  ensureScreenshotDir();
});

test('R1 & R2: Multi-restaurant workspace, profile, bulk tables, QR cards, and analytics', async ({ page }) => {
  page.on('pageerror', (err) => console.error('BROWSER_PAGEERROR:', err.message));
  const suffix = Date.now().toString(36);
  const slugA = `saffron-courtyard-${suffix}`;

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/login');
  await loginDev(page);

  // Create Restaurant A + Menu + import & publish
  await createRestaurantAndMenu(page, `Saffron Courtyard ${suffix}`, slugA, 'All Day Menu');
  await importMenuFixture(page, 'synthetic_menu.json');

  await page.goto('/dashboard/revisions');
  await page.getByRole('button', { name: /Approve & Publish Draft/i }).click();
  await page.getByRole('button', { name: /Confirm & Publish/i }).click();
  await expect(page.getByText('Menu published')).toBeVisible({ timeout: 15_000 });

  // Visit Restaurant Selection page (D3 portfolio: standalone, no dashboard shell)
  // D7 revisions page dropped the Carbon 'All Restaurants' link; the shell's
  // restaurant switcher is the route to the portfolio page.
  await page.getByRole('link', { name: /Switch restaurant/i }).first().click();
  await expect(page.getByRole('heading', { name: 'Choose a restaurant' })).toBeVisible();
  await expect(
    page.getByRole('button', { name: new RegExp(`Saffron Courtyard ${suffix}`) })
  ).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'r1-restaurants-selection.png') });

  // Selecting the card returns to the dashboard shell
  await page.getByRole('button', { name: new RegExp(`Saffron Courtyard ${suffix}`) }).click();
  await expect(page).toHaveURL(/\/dashboard$/);

  // Visit Restaurant Profile & update description + city
  await page.goto('/dashboard/profile');
  await page.locator('#profile-desc').fill('Seasonal plates & wood-fired sourdough');
  await page.locator('#profile-city').fill('Bengaluru');
  await page.getByRole('button', { name: /Save Profile/i }).click();
  await expect(page.getByText(/Restaurant profile saved/i)).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'r1-restaurant-profile.png') });

  // Visit Tables & bulk create Table 01 .. Table 04 (3 created during onboarding)
  await page.getByRole('link', { name: 'Tables & QR', exact: true }).click();
  await page.getByRole('button', { name: /Add in bulk/i }).click();
  await page.locator('#bulk-tbl-count').fill('4');
  await page.locator('#bulk-tbl-prefix').fill('Table');
  await page.locator('#bulk-tbl-start').fill('1');
  await page.getByRole('button', { name: 'Create Tables', exact: true }).click();
  await expect(page.getByText('Table 01').first()).toBeVisible();
  await expect(page.getByText('Table 04').first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'r2-tables-management.png') });

  // Archive & restore Table 04 to keep archival coverage intact
  const table04Card = page.locator('article', { hasText: 'Table 04' }).first();
  await table04Card.getByRole('button', { name: /Archive/i }).click();
  await page.getByRole('dialog', { name: 'Archive Table' }).getByRole('button', { name: /Archive table/i }).click();
  await expect(page.getByText(/Table archived/i)).toBeVisible();
  await page.locator('#table-include-archived').check();
  const archivedCard = page.locator('article', { hasText: 'Table 04' }).first();
  await expect(archivedCard.getByText('Archived')).toBeVisible();
  await archivedCard.getByRole('button', { name: /Restore/i }).click();
  await expect(page.getByText(/restored/i)).toBeVisible();

  // Visit QR codes tab & verify table cards + copyable URL (3 onboarding + 4 bulk = 7)
  await page.getByRole('tab', { name: 'QR codes' }).click();
  await expect(page.getByText(/Active table QR cards \(7\)/i)).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'r2-qr-management.png') });

  // Open Customize panel, select Table 01, extract ?t= public_code, and visit public menu
  await page.getByRole('button', { name: /^Customize$/i }).click();
  const tableOption = page.locator('#qr-target-select option', { hasText: 'Table 01' });
  const optVal = await tableOption.getAttribute('value');
  if (optVal) {
    await page.locator('#qr-target-select').selectOption(optVal);
  }
  const qrUrl = await page.locator('#public-menu-url').inputValue();
  expect(qrUrl).toContain(`/m/${slugA}?t=tbl_`);

  // Open public menu via table QR URL
  const parsed = new URL(qrUrl);
  await page.goto(`${parsed.pathname}${parsed.search}`);
  await expect(page.getByText('Table 01').first()).toBeVisible();
  await page.waitForTimeout(500);

  // Visit Analytics & verify QR visit attributed to Table 01
  await page.goto('/dashboard/analytics');
  await expect(page.getByRole('heading', { name: 'Analytics', exact: true })).toBeVisible();
  await expect(page.getByText(/Not orders, footfall, or revenue/)).toBeVisible();
  await expect(page.getByText('Table 01').first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'r2-analytics-foundation.png') });
});
