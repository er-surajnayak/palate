import { expect, test } from '@playwright/test';
import path from 'path';
import fs from 'fs';

const SCREENSHOT_DIR = path.resolve(__dirname, '../../datasets/processed/cafe-stories/screenshots');
const FIXTURE_MENU = path.resolve(__dirname, '../../datasets/processed/cafe-stories/menu.json');

test.beforeAll(() => {
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
});

test('Phase 2C End-to-End Restaurant Dashboard Workflow (Cafe Stories Fixture)', async ({ page }) => {
  page.on('pageerror', (err) => console.error('BROWSER_PAGEERROR:', err.message));
  const uniqueSuffix = Date.now().toString(36);
  const slug = `cafe-stories-ui-${uniqueSuffix}`;

  // 1. Login via Development Auth Fixture
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/login');
  await expect(page.getByText('Palate Restaurant Portal')).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01-login-desktop.png') });

  await page.getByRole('button', { name: /Sign in \(Development Mode\)/i }).click();
  await expect(page).toHaveURL(/\/dashboard/);

  // 2. Restaurant Onboarding & Menu Creation
  await page.getByRole('button', { name: /Create Restaurant|New Restaurant/i }).first().click();
  await page.locator('#new-rest-name').fill('Cafe Stories (UI Eval)');
  await page.locator('#new-rest-slug').fill(slug);
  await page.getByRole('button', { name: /^Create$/ }).click();
  await expect(page.getByRole('heading', { name: 'Cafe Stories (UI Eval)' })).toBeVisible();

  await page.getByRole('button', { name: /New Menu/i }).click();
  await page.locator('#new-menu-name').fill('Main Menu');
  await page.getByRole('button', { name: /^Create$/ }).click();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '02-overview-desktop.png') });

  // 3. Universal Menu Import (Cafe Stories 273-item fixture)
  await page.goto('/dashboard/import');
  await expect(page.getByText('Universal Menu Import')).toBeVisible();
  const fileInput = page.locator('input[type="file"]');
  await fileInput.setInputFiles(FIXTURE_MENU);
  await page.getByRole('button', { name: /Start Menu Import/i }).click();
  await expect(page.getByText('completed')).toBeVisible({ timeout: 25_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03-import-desktop.png') });

  // 4. Menu Editor: search & edit Chicken Burger price 110 -> 120
  await page.goto('/dashboard/menu');
  await expect(page.getByRole('heading', { name: 'Menu Editor' })).toBeVisible();
  await page.locator('#menu-search').fill('Chicken Burger');
  await expect(page.getByText('Chicken Burger').first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '04-menu-editor-desktop.png') });

  await page.getByRole('button', { name: 'Edit item' }).first().click();
  await page.locator('#edit-price').fill('120');
  await page.getByRole('button', { name: 'Save Changes' }).click();
  await expect(page.getByText('Draft updated')).toBeVisible({ timeout: 10_000 });

  // 5. Publication & Revision History
  await page.goto('/dashboard/revisions');
  await expect(page.getByText('Publication & Version History')).toBeVisible();
  await page.getByRole('button', { name: /Approve & Publish Draft/i }).click();
  await page.getByRole('button', { name: /Confirm & Publish/i }).click();
  await expect(page.getByText('Menu published')).toBeVisible({ timeout: 15_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '05-revisions-desktop.png') });

  // 6. Scoped Availability Update on Menu Editor
  await page.goto('/dashboard/menu');
  await page.locator('#menu-search').fill('Gobi Manchurian');
  await page.getByRole('button', { name: /Mark Unavailable/i }).first().click();
  await expect(page.getByText('unavailable').first()).toBeVisible({ timeout: 10_000 });

  // 7. QR Code Generation
  await page.goto('/dashboard/qr');
  await expect(page.getByRole('heading', { name: 'QR Code Management' })).toBeVisible();
  await expect(page.locator('img[alt*="QR code"]')).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '06-qr-desktop.png') });

  // 8. Theme Toggle (Light -> Dark)
  await page.getByRole('button', { name: /Toggle light or dark theme/i }).click();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '07-dark-theme-desktop.png') });

  // 9. Mobile Responsiveness (390x844)
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/dashboard/menu');
  await expect(page.getByRole('heading', { name: 'Menu Editor' })).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '08-menu-mobile.png') });

  // 10. Public Customer Menu Preview
  await page.goto(`/m/${slug}`);
  await expect(page.getByText('Cafe Stories (UI Eval)')).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '09-public-menu-mobile.png') });
});
