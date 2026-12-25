import { expect, test } from '@playwright/test';

const CHEF_EMAIL = process.env.PALATE_CHEF_EMAIL || 'chef@gmail.com';
const CHEF_PASS = process.env.PALATE_CHEF_PASSWORD || 'iwillcook';

test.describe('Chef Dashboard (KDS) — Auth, RBAC & Real-Time Order Sync', () => {
  test('chef auth, persistence, strict dashboard isolation, and logout', async ({ page }) => {
    // 1. Unauthenticated /chef redirects to /chef/login
    await page.goto('/chef');
    await page.waitForURL(/\/chef\/login/);

    // 2. Invalid credentials rejected
    await page.locator('#chef-email').fill(CHEF_EMAIL);
    await page.locator('#chef-password').fill('wrongpass');
    await page.getByRole('button', { name: 'Sign in to Kitchen' }).click();
    await expect(page.getByText(/Invalid chef email or password/i)).toBeVisible();

    // 3. Valid login navigates directly to Chef Dashboard
    await page.locator('#chef-password').fill(CHEF_PASS);
    await page.getByRole('button', { name: 'Sign in to Kitchen' }).click();
    await page.waitForURL(/\/chef$/);
    await expect(page.getByRole('heading', { name: 'Kitchen Orders' })).toBeVisible();

    // 4. Session persists after refresh
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Kitchen Orders' })).toBeVisible();

    // 5. Chef navigating to /dashboard is redirected back to /chef
    await page.goto('/dashboard');
    await page.waitForURL(/\/chef$/);
    await expect(page.getByRole('heading', { name: 'Kitchen Orders' })).toBeVisible();

    // 6. Logout clears session and returns to /chef/login
    await page.getByRole('button', { name: 'Sign out' }).click();
    await page.waitForURL(/\/chef\/login/);
  });

  test('real-time Customer -> Chef (price-free) -> Owner sync for PREPARING, COMPLETE, and REJECT', async ({
    browser,
  }) => {
    const ownerCtx = await browser.newContext();
    const chefCtx = await browser.newContext();
    const chefCtx2 = await browser.newContext();
    const custCtx = await browser.newContext();

    const ownerPage = await ownerCtx.newPage();
    const chefPage = await chefCtx.newPage();
    const chefPage2 = await chefCtx2.newPage();
    const custPage = await custCtx.newPage();

    try {
      // Open Owner Dashboard
      await ownerPage.goto('/login');
      await ownerPage.locator('#dev-email').fill('owner@cafestories.local');
      await ownerPage.getByRole('button', { name: 'Sign in (Development Mode)' }).click();
      await ownerPage.waitForURL(/\/dashboard/);
      const ownerRestSelect = ownerPage.locator('#workspace-restaurant-select');
      await ownerRestSelect.waitFor({ state: 'visible', timeout: 15000 });
      await ownerRestSelect.selectOption({ label: 'Cafe Stories (Dev Preview)' });
      await expect(ownerPage.getByRole('heading', { name: 'Cafe Stories (Dev Preview)' })).toBeVisible({
        timeout: 15000,
      });
      await expect(ownerPage.getByTestId('owner-current-orders')).toBeVisible({ timeout: 15000 });

      // Open Chef Dashboard
      await chefPage.goto('/chef/login');
      await chefPage.locator('#chef-email').fill(CHEF_EMAIL);
      await chefPage.locator('#chef-password').fill(CHEF_PASS);
      await chefPage.getByRole('button', { name: 'Sign in to Kitchen' }).click();
      await chefPage.waitForURL(/\/chef$/);
      await expect(chefPage.getByRole('heading', { name: 'Kitchen Orders' })).toBeVisible();
      const chefSelect1 = chefPage.locator('#chef-restaurant-select');
      await chefSelect1.waitFor({ state: 'visible', timeout: 15000 });
      await chefSelect1.selectOption({ label: 'Cafe Stories (Dev Preview)' });

      // Second concurrent Chef session to verify multi-session real-time sync
      await chefPage2.goto('/chef/login');
      await chefPage2.locator('#chef-email').fill(CHEF_EMAIL);
      await chefPage2.locator('#chef-password').fill(CHEF_PASS);
      await chefPage2.getByRole('button', { name: 'Sign in to Kitchen' }).click();
      await chefPage2.waitForURL(/\/chef$/);
      await expect(chefPage2.getByRole('heading', { name: 'Kitchen Orders' })).toBeVisible();
      const chefSelect2 = chefPage2.locator('#chef-restaurant-select');
      await chefSelect2.waitFor({ state: 'visible', timeout: 15000 });
      await chefSelect2.selectOption({ label: 'Cafe Stories (Dev Preview)' });

      // Customer places Order 1 on /m/cafe-stories-dev?table=Table+7
      await custPage.goto('/m/cafe-stories-dev?table=Table+7');
      await expect(custPage.getByText('Garden Burger')).toBeVisible({ timeout: 15000 });
      await custPage.getByText('Garden Burger').first().click();
      await custPage.getByRole('button', { name: /Add to Shortlist/i }).click();
      await custPage.getByRole('button', { name: /Shortlist/i }).click();

      const specInput = custPage.getByPlaceholder(/Special instructions for this item/i);
      await specInput.fill('Extra spicy, no onion');
      await custPage.getByRole('button', { name: 'Place Order' }).click();
      await expect(custPage.getByText(/Order Sent to Kitchen/i)).toBeVisible({ timeout: 10000 });
      const confirmText = await custPage.getByText(/Order Sent to Kitchen · ORD-\d+/i).innerText();
      const order1Num = confirmText.match(/ORD-\d+/)![0];

      // BOTH Chef sessions IMMEDIATELY receive Order 1 without refresh — NO prices shown
      const chefCard1 = chefPage.getByTestId(`chef-order-${order1Num}`);
      const chef2Card1 = chefPage2.getByTestId(`chef-order-${order1Num}`);
      await expect(chefCard1).toBeVisible({ timeout: 10000 });
      await expect(chef2Card1).toBeVisible({ timeout: 10000 });
      await expect(chefCard1).toContainText('Table 7');
      await expect(chefCard1).toContainText('Garden Burger');
      await expect(chefCard1).toContainText('Extra spicy, no onion');
      await expect(chefCard1).not.toContainText('₹');

      // Chef clicks PREPARING -> BOTH Chef session 2 AND Owner IMMEDIATELY show PREPARING
      await chefCard1.getByRole('button', { name: 'PREPARING' }).click();
      await expect(chef2Card1).toContainText('PREPARING', { timeout: 10000 });
      const ownerRow1 = ownerPage.getByTestId(`owner-order-${order1Num}`);
      await expect(ownerRow1).toContainText('Preparing', { timeout: 10000 });

      // Chef clicks COMPLETE -> Owner IMMEDIATELY shows Kitchen Completed
      await chefCard1.getByRole('button', { name: 'COMPLETE' }).click();
      await expect(ownerRow1).toContainText('Kitchen Completed', { timeout: 10000 });

      // Customer places Order 2 for REJECT flow
      await custPage.getByRole('button', { name: /Close/i }).first().click().catch(() => {});
      await custPage.goto('/m/cafe-stories-dev?table=Table+9');
      await expect(custPage.getByText('Garden Burger')).toBeVisible({ timeout: 15000 });
      await custPage.getByText('Garden Burger').first().click();
      await custPage.getByRole('button', { name: /Add to Shortlist/i }).click();
      await custPage.getByRole('button', { name: /Shortlist/i }).click();
      await custPage.getByRole('button', { name: 'Place Order' }).click();
      await expect(custPage.getByText(/Order Sent to Kitchen/i)).toBeVisible({ timeout: 10000 });
      const confirm2Text = await custPage.getByText(/Order Sent to Kitchen · ORD-\d+/i).innerText();
      const order2Num = confirm2Text.match(/ORD-\d+/)![0];

      // Chef clicks REJECT -> confirmation modal -> Owner IMMEDIATELY shows Rejected
      const chefCard2 = chefPage.getByTestId(`chef-order-${order2Num}`);
      await expect(chefCard2).toBeVisible({ timeout: 10000 });
      await chefCard2.getByRole('button', { name: 'REJECT' }).click();
      await chefPage.locator('#chef-reject-reason').fill('Kitchen out of batter');
      await chefPage.getByRole('button', { name: 'Confirm Reject' }).click();

      const ownerRow2 = ownerPage.getByTestId(`owner-order-${order2Num}`);
      await expect(ownerRow2).toContainText('Rejected', { timeout: 10000 });
      await expect(ownerRow2).toContainText('Kitchen out of batter');

      // Browser refresh preserves orders on Owner Dashboard
      await ownerPage.reload();
      await expect(ownerPage.getByTestId(`owner-order-${order1Num}`)).toContainText('Kitchen Completed');
      await expect(ownerPage.getByTestId(`owner-order-${order2Num}`)).toContainText('Rejected');
    } finally {
      await ownerCtx.close();
      await chefCtx.close();
      await chefCtx2.close();
      await custCtx.close();
    }
  });
});
