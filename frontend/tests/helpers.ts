import { expect, Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

export const SCREENSHOT_DIR = path.resolve(__dirname, '../../datasets/processed/cafe-stories/screenshots');
export const FIXTURES_DIR = path.resolve(__dirname, 'fixtures');

export function ensureScreenshotDir() {
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
}

export async function loginDev(page: Page) {
  await page.goto('/login');
  await expect(page.getByText('Palate Restaurant Portal')).toBeVisible();
  await page.getByRole('button', { name: /Sign in \(Development Mode\)/i }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

export async function createRestaurantAndMenu(
  page: Page,
  name: string,
  slug: string,
  menuName = 'Main Menu',
) {
  await page.getByRole('button', { name: /Create Restaurant|New Restaurant/i }).first().click();
  const restDialog = page.getByRole('dialog', { name: 'Create Restaurant' });
  await expect(restDialog).toBeVisible({ timeout: 10_000 });
  await restDialog.locator('#new-rest-name').fill(name);
  await restDialog.locator('#new-rest-slug').fill(slug);
  const [restResp] = await Promise.all([
    page.waitForResponse(
      (r) => r.url().endsWith('/api/v1/restaurants') && r.request().method() === 'POST',
      { timeout: 15_000 },
    ),
    restDialog.getByRole('button', { name: /^Create$/ }).click(),
  ]);
  expect(restResp.status()).toBe(201);
  await expect(restDialog).toBeHidden({ timeout: 10_000 });
  await expect(page.getByRole('heading', { name })).toBeVisible({ timeout: 15_000 });

  await page.getByRole('button', { name: /New Menu/i }).click();
  const menuDialog = page.getByRole('dialog', { name: 'Create Menu' });
  await expect(menuDialog).toBeVisible({ timeout: 10_000 });
  await menuDialog.locator('#new-menu-name').fill(menuName);
  const [menuResp] = await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes('/menus') && r.request().method() === 'POST',
      { timeout: 15_000 },
    ),
    menuDialog.getByRole('button', { name: /^Create$/ }).click(),
  ]);
  expect(menuResp.status()).toBe(201);
  await expect(menuDialog).toBeHidden({ timeout: 10_000 });
  await expect(page.locator('option', { hasText: menuName }).first()).toBeAttached({ timeout: 10_000 });
}

export async function importMenuFixture(page: Page, fixtureFilename: string) {
  await page.goto('/dashboard/import');
  await expect(page.getByText('Universal Menu Import')).toBeVisible();
  const fileInput = page.locator('input[type="file"]');
  await fileInput.setInputFiles(path.join(FIXTURES_DIR, fixtureFilename));
  await page.getByRole('button', { name: /Start Menu Import/i }).click();
  await expect(page.getByText('completed')).toBeVisible({ timeout: 25_000 });
}
