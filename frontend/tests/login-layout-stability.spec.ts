import { expect, test } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/login-layout');
test.use({ serviceWorkers: 'block' });

test.beforeAll(() => {
  fs.mkdirSync(screenshotDir, { recursive: true });
});

async function mockAuthMode(page: import('@playwright/test').Page) {
  await page.route('**/api/v1/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname === '/api/v1/auth/mode') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ mode: 'live', dev_auth_enabled: false, google_oauth_ready: true }),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
  });
}

const tabs = [
  { name: 'Sign in', heading: 'Welcome back', shot: 'signin' },
  { name: 'Register', heading: 'Add your restaurant', shot: 'register' },
  { name: 'Recover', heading: 'Reset your password', shot: 'recover' },
] as const;

test('Login header and tablist stay fixed across tabs at desktop', async ({ page }) => {
  await mockAuthMode(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/login');
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();

  const positions: Record<string, { logoY: number; headingY: number; tablistY: number }> = {};
  for (const tab of tabs) {
    await page.getByRole('tab', { name: tab.name }).click();
    await expect(page.getByRole('heading', { name: tab.heading })).toBeVisible();
    const logo = await page.getByText('palate.', { exact: true }).boundingBox();
    const heading = await page.getByRole('heading', { name: tab.heading }).boundingBox();
    const tablist = await page.getByRole('tablist', { name: 'Authentication options' }).boundingBox();
    expect(logo).not.toBeNull();
    expect(heading).not.toBeNull();
    expect(tablist).not.toBeNull();
    positions[tab.shot] = { logoY: logo!.y, headingY: heading!.y, tablistY: tablist!.y };
    await page.screenshot({ path: path.join(screenshotDir, `1440-${tab.shot}.png`) });
  }

  for (const key of ['logoY', 'headingY', 'tablistY'] as const) {
    expect(Math.abs(positions.register[key] - positions.signin[key])).toBeLessThanOrEqual(1);
    expect(Math.abs(positions.recover[key] - positions.signin[key])).toBeLessThanOrEqual(1);
  }

  // Terms hint reserves space: checking the box must not move Create account.
  await page.getByRole('tab', { name: 'Register' }).click();
  const createBtn = page.getByRole('button', { name: 'Create account' });
  const before = await createBtn.boundingBox();
  await page.getByLabel(/I agree to the Terms and Privacy Policy/i).check();
  const after = await createBtn.boundingBox();
  expect(Math.abs(after!.y - before!.y)).toBeLessThanOrEqual(1);
});

test('Login header stays fixed across tabs on mobile', async ({ page }) => {
  await mockAuthMode(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/login');
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();

  const ys: number[] = [];
  for (const tab of tabs) {
    await page.getByRole('tab', { name: tab.name }).click();
    await expect(page.getByRole('heading', { name: tab.heading })).toBeVisible();
    const tablist = await page.getByRole('tablist', { name: 'Authentication options' }).boundingBox();
    ys.push(tablist!.y);
    await page.screenshot({ path: path.join(screenshotDir, `390-${tab.shot}.png`) });
  }
  expect(Math.abs(ys[1] - ys[0])).toBeLessThanOrEqual(1);
  expect(Math.abs(ys[2] - ys[0])).toBeLessThanOrEqual(1);
});
