import { expect, test } from '@playwright/test';
import { createRestaurantAndMenu, loginDev } from './helpers';

/**
 * Regression: Carbon's global stylesheet must not leak into redesigned
 * (zero-Carbon) routes. Fresh /dashboard was fine, but navigating to a
 * Carbon route (Menu management) and pressing browser Back returned to a
 * broken overview (collapsed sidebar, Carbon-blue links, stacked cards)
 * because client-side navigation never unloads Carbon CSS. Cross-boundary
 * navigation is now full-page (BoundaryLink), so Back restores the clean
 * document.
 */
test('Back from a Carbon route returns to an intact Manager overview', async ({ page }) => {
  const suffix = Date.now().toString(36);
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginDev(page);
  await createRestaurantAndMenu(page, `Boundary Bistro ${suffix}`, `boundary-bistro-${suffix}`);

  await expect(page).toHaveURL(/\/dashboard\/?$/);
  await expect(
    page.getByRole('heading', { name: new RegExp(`Today at Boundary Bistro ${suffix}`) }),
  ).toBeVisible({ timeout: 20_000 });

  // Cross through redesigned Manager shell routes (D5+D6+D7 all zero-Carbon).
  await page.getByRole('link', { name: /^Menu management$/i }).click();
  await expect(page).toHaveURL(/\/dashboard\/menu/);
  await page.getByRole('link', { name: /^Analytics$/i }).click();
  await expect(page).toHaveURL(/\/dashboard\/analytics/);
  await page.goBack();
  await expect(page).toHaveURL(/\/dashboard\/menu/);

  // Browser Back must restore the redesigned overview unpolluted.
  await page.goBack();
  await expect(page).toHaveURL(/\/dashboard\/?$/);
  await expect(
    page.getByRole('heading', { name: new RegExp(`Today at Boundary Bistro ${suffix}`) }),
  ).toBeVisible({ timeout: 20_000 });

  const probe = await page.evaluate(() => {
    const nav = Array.from(document.querySelectorAll('a')).find((a) =>
      a.textContent?.trim().startsWith('Menu management'),
    );
    const aside = document.querySelector('aside');
    let carbon = false;
    for (const sheet of Array.from(document.styleSheets)) {
      try {
        if (Array.from(sheet.cssRules).some((rule) => rule.cssText.includes('.cds--'))) {
          carbon = true;
        }
      } catch {
        // Cross-origin sheet; Carbon ships same-origin.
      }
    }
    return {
      navColor: nav ? getComputedStyle(nav).color : null,
      asideWidth: aside ? aside.getBoundingClientRect().width : null,
      carbon,
    };
  });

  expect(probe.carbon).toBe(false);
  expect(probe.navColor).not.toBe('rgb(0, 98, 254)'); // Carbon link blue
  expect(probe.asideWidth).toBeGreaterThan(200);
});
