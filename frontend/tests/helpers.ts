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

  // Ensure the shared dev E2E account is upgraded to Enterprise so legacy
  // multi-restaurant, tables, KM, and AI Studio E2E specs pass Slice A2 gates.
  const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://127.0.0.1:8000';
  await page.evaluate(async (baseUrl) => {
    try {
      const token = sessionStorage.getItem('palate_access_token');
      if (!token) return;
      const headers = {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      };
      const subRes = await fetch(`${baseUrl}/api/v1/subscription`, { headers });
      if (!subRes.ok) return;
      const sub = (await subRes.json()) as {
        plan_code?: string;
        version?: number;
        is_entitled_for_writes?: boolean;
      };
      if (sub.plan_code !== 'enterprise' && sub.is_entitled_for_writes && typeof sub.version === 'number') {
        await fetch(`${baseUrl}/api/v1/subscription/plan`, {
          method: 'PATCH',
          headers: { ...headers, 'Idempotency-Key': `e2e-dev-enterprise-${sub.version}-${Date.now()}` },
          body: JSON.stringify({
            plan_code: 'enterprise',
            expected_version: sub.version,
            reason: 'playwright_e2e_fixture',
          }),
        });
      }
    } catch {
      // Ignore in mocked-route specs without a live backend API.
    }
  }, apiBase);
}

export async function createRestaurantAndMenu(
  page: Page,
  name: string,
  _slug: string,
  menuName = 'Main Menu',
) {
  // Wait for initial document load and any immediate client redirect
  // (e.g. /dashboard with no restaurant -> /dashboard/restaurants) without
  // blocking on persistent SSE streams like /orders/stream.
  await page.waitForLoadState('domcontentloaded').catch(() => {});
  await page.waitForTimeout(400);
  try {
    await page.goto('/dashboard/onboarding', { waitUntil: 'domcontentloaded' });
  } catch {
    await page.waitForTimeout(500);
    await page.goto('/dashboard/onboarding', { waitUntil: 'domcontentloaded' });
  }
  await page.locator('#restaurant-name').waitFor({ state: 'visible', timeout: 25_000 });
  await page.locator('#restaurant-name').fill(name);
  const [restResp] = await Promise.all([
    page.waitForResponse(
      (r) => r.url().endsWith('/api/v1/restaurants') && r.request().method() === 'POST',
      { timeout: 15_000 },
    ),
    page.getByRole('button', { name: /^Continue$/i }).click(),
  ]);
  expect(restResp.status()).toBe(201);

  await expect(page.getByRole('heading', { name: 'Add your tables' })).toBeVisible({ timeout: 15_000 });
  await page.getByRole('button', { name: /Finish setup/i }).click();
  await expect(page).toHaveURL(/\/dashboard\/?$/, { timeout: 20_000 });
  await expect(page.getByRole('heading', { name: new RegExp(`Today at ${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`) })).toBeVisible({ timeout: 20_000 });

  await page.getByRole('button', { name: /New menu/i }).click();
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
}

export async function importMenuFixture(page: Page, fixtureFilename: string) {
  await page.goto('/dashboard/import');
  await expect(page.getByText('Universal Menu Import')).toBeVisible();
  const fileInput = page.locator('input[type="file"]');
  await fileInput.setInputFiles(path.join(FIXTURES_DIR, fixtureFilename));
  await page.getByRole('button', { name: /Start Menu Import/i }).click();
  await expect(page.getByText('completed')).toBeVisible({ timeout: 25_000 });
}
