import { expect, test } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshots = path.resolve(__dirname, '../test-results/d8-screenshots');
test.use({ serviceWorkers: 'block' });

test('guest menu, filters, sheet and shortlist at 390 and 768', async ({ page }) => {
  await page.route('**/api/v1/public/restaurants/d8-fixture/**', async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });
  await page.route('**/api/v1/public/restaurants/d8-fixture/menu*', async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
      restaurant: { id: 'r1', name: 'Garden Table', slug: 'd8-fixture', currency: 'INR', timezone: 'Asia/Kolkata', branding: {} },
      menu_id: 'm1', menu_name: 'All Day Menu', revision_id: 'rev1', revision_number: 1,
      published_at: '2026-12-26T00:00:00Z', currency: 'INR', tax_status: 'unknown',
      categories: [{ category_id: 'mains', name: 'Mains', subcategories: [], items: [
        { item_id: 'paneer', name: 'Paneer Tikka', description: 'Charred paneer', base_price: '220', dietary_type: 'veg', availability: 'available', is_combo: false, allergen_info: { status: 'stated', declared_allergens: ['dairy'] }, price_variants: [], addon_groups: [], combo_components: [] },
        { item_id: 'salad', name: 'Garden Salad', description: 'Fresh greens', base_price: '160', dietary_type: 'vegan', availability: 'available', is_combo: false, allergen_info: { status: 'unknown', declared_allergens: [] }, price_variants: [], addon_groups: [], combo_components: [] },
      ] }],
    }) });
  });
  fs.mkdirSync(screenshots, { recursive: true });
  for (const width of [390, 768]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/m/d8-fixture?table=7');
    await expect(page.getByRole('heading', { name: 'Garden Table' })).toBeVisible();
    await expect(page.getByText('Table 7')).toBeVisible();
    await page.screenshot({ path: path.join(screenshots, `menu-${width}.png`), fullPage: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
  await page.setViewportSize({ width: 390, height: 900 });
  await page.getByRole('button', { name: 'Filters', exact: true }).click();
  await page.getByRole('dialog', { name: 'Filters' }).getByRole('button', { name: 'dairy', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Apply · 0 dishes' })).toBeVisible();
  await page.getByRole('button', { name: 'Close filters' }).click();
  await page.getByRole('button', { name: 'Filters', exact: true }).click();
  await page.getByRole('dialog', { name: 'Filters' }).getByRole('button', { name: 'dairy', exact: true }).click();
  await page.getByRole('button', { name: 'Apply · 2 dishes' }).click();
  await page.getByRole('button', { name: /Paneer Tikka/ }).click();
  await expect(page.getByRole('dialog', { name: 'Paneer Tikka' })).toBeVisible();
  await page.screenshot({ path: path.join(screenshots, 'dish-390.png'), fullPage: true });
  await page.getByRole('button', { name: /Add to Shortlist/ }).click();
  await page.getByRole('button', { name: /Shortlist · 1 item/ }).click();
  await expect(page.getByText('Estimated total')).toBeVisible();
  await page.getByRole('button', { name: 'Show to server', exact: true }).click();
  await expect(page.getByText(/Ordering is coming soon/)).toBeVisible();
  await page.screenshot({ path: path.join(screenshots, 'shortlist-390.png'), fullPage: true });
});
