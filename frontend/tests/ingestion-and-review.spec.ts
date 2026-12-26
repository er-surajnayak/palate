import { expect, test } from '@playwright/test';
import path from 'path';
import {
  createRestaurantAndMenu,
  ensureScreenshotDir,
  FIXTURES_DIR,
  importMenuFixture,
  loginDev,
  SCREENSHOT_DIR,
} from './helpers';

test.beforeAll(() => {
  ensureScreenshotDir();
});

test('Universal ingestion: CSV, ambiguous CSV mapping, full replacement confirmation, and review', async ({ page }) => {
  page.on('pageerror', (err) => console.error('BROWSER_PAGEERROR:', err.message));
  const suffix = Date.now().toString(36);
  const slug = `ingest-${suffix}`;

  await page.setViewportSize({ width: 1440, height: 900 });
  await loginDev(page);
  await createRestaurantAndMenu(page, `Ingest Bistro ${suffix}`, slug, 'Main Menu');

  // 1. Clean CSV import
  await importMenuFixture(page, 'synthetic_menu.csv');
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03-import-desktop.png') });

  await page.goto('/dashboard/menu');
  await expect(page.getByText('Filter Coffee').first()).toBeVisible();
  await expect(page.getByText('Paneer Wrap').first()).toBeVisible();

  // 2. Ambiguous CSV upload (verify mapping preview or ingestion handling)
  await page.goto('/dashboard/import');
  await page.locator('input[type="file"]').setInputFiles(path.join(FIXTURES_DIR, 'synthetic_ambiguous.csv'));
  await page.getByRole('button', { name: /Start Menu Import/i }).click();
  await expect(page.getByText(/completed|needs_review|Column Mapping/i).first()).toBeVisible({ timeout: 25_000 });

  // 3. Review & Approve draft
  await page.goto('/dashboard/revisions');
  await expect(page.getByRole('heading', { name: 'Publish & History' })).toBeVisible();
  await page.getByRole('button', { name: /Approve & Publish Draft/i }).click();
  await page.getByRole('button', { name: /Confirm & Publish/i }).click();
  await expect(page.getByText('Menu published')).toBeVisible({ timeout: 15_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '05-revisions-desktop.png') });
});
