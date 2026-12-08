import { expect, test } from '@playwright/test';
import path from 'path';
import { createRestaurantAndMenu, ensureScreenshotDir, importMenuFixture, loginDev, SCREENSHOT_DIR } from './helpers';

test.beforeAll(() => {
  ensureScreenshotDir();
});

test('Auth, restaurant onboarding, switching isolation, and logout', async ({ page }) => {
  page.on('pageerror', (err) => console.error('BROWSER_PAGEERROR:', err.message));
  const suffix = Date.now().toString(36);
  const slugA = `bistro-a-${suffix}`;
  const slugB = `bistro-b-${suffix}`;

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/login');
  await expect(page.getByText('Palate Restaurant Portal')).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01-login-desktop.png') });

  await loginDev(page);

  // Create Restaurant A + Menu + import synthetic_menu.json
  await createRestaurantAndMenu(page, `Bistro A ${suffix}`, slugA, 'Lunch Menu');
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '02-overview-desktop.png') });
  await importMenuFixture(page, 'synthetic_menu.json');

  await page.goto('/dashboard/menu');
  await expect(page.getByText('Peach Iced Tea').first()).toBeVisible();

  // Create Restaurant B (empty) and verify Restaurant A items do not leak
  await page.goto('/dashboard');
  await createRestaurantAndMenu(page, `Bistro B ${suffix}`, slugB, 'Dinner Menu');

  await page.goto('/dashboard/menu');
  await expect(page.getByText('Peach Iced Tea')).toHaveCount(0);

  // Logout & verify redirect back to /login
  const logoutBtn = page.getByRole('button', { name: /Sign out|Log out|Logout/i });
  if ((await logoutBtn.count()) > 0) {
    await logoutBtn.first().click();
    await expect(page).toHaveURL(/\/login/);
  }
});
