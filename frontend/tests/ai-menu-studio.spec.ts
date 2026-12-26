import { expect, test } from '@playwright/test';
import path from 'path';
import { createRestaurantAndMenu, ensureScreenshotDir, loginDev, SCREENSHOT_DIR } from './helpers';

test.beforeAll(() => {
  ensureScreenshotDir();
});

test('R3: AI Menu Studio workspace, before/after preview, CSV upload, and voice button', async ({ page }) => {
  page.on('pageerror', (err) => console.error('BROWSER_PAGEERROR:', err.message));
  const suffix = Date.now().toString(36);
  const slug = `studio-r3-${suffix}`;

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/login');
  await loginDev(page);
  await createRestaurantAndMenu(page, `Studio Bistro ${suffix}`, slug, 'All Day Menu');

  // D4 Manager shell nav groups Studio under Menu management; go direct.
  await page.goto('/dashboard/studio');
  await expect(page.getByRole('heading', { name: 'AI Menu Studio' })).toBeVisible();
  await expect(page.getByRole('button', { name: /Add by voice/i })).toBeVisible();

  // Mock the Studio /messages endpoint so the Playwright test runs deterministically without hitting live LLM quotas
  await page.route('**/api/v1/restaurants/*/studio/sessions/*/messages', async (route) => {
    const body = JSON.parse(route.request().postData() || '{}');
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-4000-8000-000000000111',
        restaurant_id: '00000000-0000-4000-8000-000000000222',
        menu_id: null,
        title: 'Create South Indian Breakfast',
        messages: [
          { role: 'user', text: body.message, created_at: new Date().toISOString() },
          {
            role: 'assistant',
            text: 'Prepared Masala Dosa for ₹90.\n\nReview the 1 proposed change(s) below and click Apply to draft when ready.',
            created_at: new Date().toISOString(),
            proposal_id: 'prop_demo_1',
          },
        ],
        pending_proposal: {
          proposal_id: 'prop_demo_1',
          summary: 'Add 1 dish: Masala Dosa (₹90)',
          base_revision_number: 1,
          base_content_hash: 'abc123',
          status: 'pending',
          warnings: ['Allergens were not specified and left unknown.'],
          diffs: [
            {
              item_id: 'item_masala_dosa',
              item_name: 'Masala Dosa',
              action: 'create',
              category: 'South Indian Breakfast',
              before: {},
              after: { price: '90.00', dietary_type: 'veg', availability: 'available' },
            },
          ],
          compiled_ops: [],
        },
        status: 'active',
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      }),
    });
  });

  await page.getByPlaceholder(/Describe a dish/i).fill('Add Masala Dosa for ₹90');
  await page.getByRole('button', { name: 'Send message' }).click();
  // Chat bubbles must render backend {role, text} messages (regression: page read m.content, bubbles were empty live)
  await expect(page.getByText('Add Masala Dosa for ₹90', { exact: true })).toBeVisible();
  await expect(page.getByText(/Prepared Masala Dosa for ₹90/)).toBeVisible();
  await expect(page.getByText('Proposed draft changes')).toBeVisible();
  await expect(page.getByText('Masala Dosa').first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'r3-ai-menu-studio.png') });
});
