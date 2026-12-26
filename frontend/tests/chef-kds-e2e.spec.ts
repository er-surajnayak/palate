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

  test('running table order: append preserves item status/timestamp, close by customer & owner, new ID after close', async ({
    browser,
  }) => {
    const ownerCtx = await browser.newContext();
    const chefCtx = await browser.newContext();
    const custCtx = await browser.newContext();

    const ownerPage = await ownerCtx.newPage();
    const chefPage = await chefCtx.newPage();
    const custPage = await custCtx.newPage();
    const tableName = `Table R${Math.floor(100 + Math.random() * 899)}`;

    try {
      // Login Owner
      await ownerPage.goto('/login');
      await ownerPage.locator('#dev-email').fill('owner@cafestories.local');
      await ownerPage.getByRole('button', { name: 'Sign in (Development Mode)' }).click();
      await ownerPage.waitForURL(/\/dashboard/);
      const ownerRestSelect = ownerPage.locator('#workspace-restaurant-select');
      await ownerRestSelect.waitFor({ state: 'visible', timeout: 15000 });
      await ownerRestSelect.selectOption({ label: 'Cafe Stories (Dev Preview)' });
      await expect(ownerPage.getByTestId('owner-current-orders')).toBeVisible({ timeout: 15000 });

      // Login Chef
      await chefPage.goto('/chef/login');
      await chefPage.locator('#chef-email').fill(CHEF_EMAIL);
      await chefPage.locator('#chef-password').fill(CHEF_PASS);
      await chefPage.getByRole('button', { name: 'Sign in to Kitchen' }).click();
      await chefPage.waitForURL(/\/chef$/);
      const chefSelect = chefPage.locator('#chef-restaurant-select');
      await chefSelect.waitFor({ state: 'visible', timeout: 15000 });
      await chefSelect.selectOption({ label: 'Cafe Stories (Dev Preview)' });

      // 1. Customer places first item at tableName
      await custPage.goto(`/m/cafe-stories-dev?table=${encodeURIComponent(tableName)}`);
      await expect(custPage.getByText('Garden Burger')).toBeVisible({ timeout: 15000 });
      await custPage.getByText('Garden Burger').first().click();
      await custPage.getByRole('button', { name: /Add to Shortlist/i }).click();
      await custPage.getByRole('button', { name: /Shortlist/i }).click();
      await custPage.getByRole('button', { name: 'Place Order' }).click();
      await expect(custPage.getByText(/Order Sent to Kitchen/i)).toBeVisible({ timeout: 10000 });
      const confirm1 = await custPage.getByText(/Order Sent to Kitchen · ORD-\d+/i).innerText();
      const firstOrderNum = confirm1.match(/ORD-\d+/)![0];

      // 2. Chef starts the first item (per-item Preparing)
      const chefCard = chefPage.getByTestId(`chef-order-${firstOrderNum}`);
      await expect(chefCard).toBeVisible({ timeout: 10000 });
      await chefCard.getByRole('button', { name: /Start Garden Burger/i }).click();
      await expect(chefCard).toContainText('Status: Preparing', { timeout: 10000 });

      // 3. Customer submits a second item on the SAME table -> appends to SAME order ID
      await custPage.getByRole('button', { name: /Close/i }).first().click().catch(() => {});
      await custPage.getByText('Garden Burger').first().click();
      await custPage.getByRole('button', { name: /Add to Shortlist/i }).click();
      await custPage.getByRole('button', { name: /Shortlist/i }).click();
      await custPage.getByPlaceholder(/Special instructions for this item/i).fill('Second round');
      await custPage.getByRole('button', { name: 'Place Order' }).click();
      await expect(
        custPage.getByText(new RegExp(`Order Sent to Kitchen · ${firstOrderNum}`))
      ).toBeVisible({ timeout: 10000 });

      // KDS shows BOTH items under the SAME order card with independent statuses
      await expect(chefCard).toContainText('Second round', { timeout: 10000 });
      await expect(chefCard).toContainText('Status: Preparing');
      await expect(chefCard).toContainText('Status: Pending');

      // Verify unauthenticated caller CANNOT read table's active order without session token
      const unauthActiveRes = await custPage.request.get(
        `http://127.0.0.1:8000/api/v1/public/restaurants/cafe-stories-dev/orders/active?table_number=${encodeURIComponent(tableName)}`
      );
      expect(unauthActiveRes.status()).toBe(401);

      // Completing all items moves order from Active Orders to Completed tab on KDS
      await chefCard.getByRole('button', { name: 'COMPLETE' }).click();
      await expect(chefCard).toBeHidden({ timeout: 10000 });
      await chefPage.getByRole('tab', { name: /Completed/i }).click();
      await expect(chefCard).toBeVisible({ timeout: 10000 });

      // Appending another item moves the SAME order back into Active Orders via SSE
      await custPage.getByRole('button', { name: /Close/i }).first().click().catch(() => {});
      await custPage.getByText('Garden Burger').first().click();
      await custPage.getByRole('button', { name: /Add to Shortlist/i }).click();
      await custPage.getByRole('button', { name: /Shortlist/i }).click();
      await custPage.getByPlaceholder(/Special instructions for this item/i).fill('Third round');
      await custPage.getByRole('button', { name: 'Place Order' }).click();
      await expect(
        custPage.getByText(new RegExp(`Order Sent to Kitchen · ${firstOrderNum}`))
      ).toBeVisible({ timeout: 10000 });
      await chefPage.getByRole('tab', { name: /Active Orders/i }).click();
      await expect(chefCard).toContainText('Third round', { timeout: 10000 });

      // 4. Customer clicks Close Order in the active order card
      const activeBox = custPage.getByTestId(`customer-active-order-${firstOrderNum}`);
      await expect(activeBox).toBeVisible({ timeout: 10000 });
      await activeBox.getByRole('button', { name: 'Close Order' }).click();
      await expect(custPage.getByText(new RegExp(`Order Closed · ${firstOrderNum}`))).toBeVisible({
        timeout: 10000,
      });

      const ownerRow1 = ownerPage.getByTestId(`owner-order-${firstOrderNum}`);
      await expect(ownerRow1).toContainText('Closed', { timeout: 10000 });
      await chefPage.getByRole('tab', { name: /Completed/i }).click();
      await expect(chefCard).toContainText('CLOSED', { timeout: 10000 });

      // 5. Customer orders again on the same table -> brand new ORD number
      await custPage.getByRole('button', { name: /Close/i }).first().click().catch(() => {});
      await custPage.getByText('Garden Burger').first().click();
      await custPage.getByRole('button', { name: /Add to Shortlist/i }).click();
      await custPage.getByRole('button', { name: /Shortlist/i }).click();
      await custPage.getByRole('button', { name: 'Place Order' }).click();
      await expect(custPage.getByText(/Order Sent to Kitchen · ORD-\d+/i)).toBeVisible({
        timeout: 10000,
      });
      const confirm2 = await custPage.getByText(/Order Sent to Kitchen · ORD-\d+/i).innerText();
      const secondOrderNum = confirm2.match(/ORD-\d+/)![0];
      expect(secondOrderNum).not.toBe(firstOrderNum);

      // 6. Owner clicks Close Order from Restaurant Dashboard
      const ownerRow2 = ownerPage.getByTestId(`owner-order-${secondOrderNum}`);
      await expect(ownerRow2).toBeVisible({ timeout: 10000 });
      await ownerRow2.getByRole('button', { name: 'Close Order' }).click();
      await expect(ownerRow2).toContainText('Closed', { timeout: 10000 });
    } finally {
      await ownerCtx.close();
      await chefCtx.close();
      await custCtx.close();
    }
  });
});
