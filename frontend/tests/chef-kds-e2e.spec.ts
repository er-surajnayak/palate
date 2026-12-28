import { expect, test } from '@playwright/test';
import { createRestaurantAndMenu, importMenuFixture, loginDev } from './helpers';

test('Kitchen Manager & Guest Ordering E2E: Manager adds KM, live SSE order sync, tenant isolation, revoke', async ({
  browser,
}) => {
  test.setTimeout(90_000);
  const suffix = Date.now().toString(36);
  const restAName = `KDS Bistro A ${suffix}`;
  const slugA = `kds-bistro-a-${suffix}`;
  const restBName = `KDS Bistro B ${suffix}`;
  const slugB = `kds-bistro-b-${suffix}`;
  const kmEmail = `km-${suffix}@example.test`;
  const kmPassword = `TempKitchen!${suffix}`;

  const ownerACtx = await browser.newContext();
  const ownerBCtx = await browser.newContext();
  const kmCtx = await browser.newContext();
  const guestCtx = await browser.newContext();

  const ownerAPage = await ownerACtx.newPage();
  const ownerBPage = await ownerBCtx.newPage();
  const kmPage = await kmCtx.newPage();
  const guestPage = await guestCtx.newPage();

  try {
    // 1. Owner A creates Restaurant A, imports & publishes synthetic menu
    await ownerAPage.setViewportSize({ width: 1440, height: 900 });
    await loginDev(ownerAPage);
    await createRestaurantAndMenu(ownerAPage, restAName, slugA, 'All Day Menu');
    await importMenuFixture(ownerAPage, 'synthetic_menu.json');
    await ownerAPage.goto('/dashboard/revisions');
    await ownerAPage.getByRole('button', { name: /Approve & Publish Draft/i }).click();
    await ownerAPage.getByRole('button', { name: /Confirm & Publish/i }).click();
    await expect(ownerAPage.getByText('Menu published')).toBeVisible({ timeout: 15_000 });

    // 2. Owner A adds Kitchen Manager A via /dashboard/staff
    await ownerAPage.goto('/dashboard/staff');
    await expect(ownerAPage.getByRole('heading', { name: 'Staff & Kitchen Managers' })).toBeVisible();
    await ownerAPage.getByRole('button', { name: 'Add kitchen manager' }).first().click();
    const addDialog = ownerAPage.getByRole('dialog', { name: 'Add kitchen manager' });
    await addDialog.locator('#km-name').fill('Arjun Kitchen');
    await addDialog.locator('#km-email').fill(kmEmail);
    await addDialog.locator('#km-password').fill(kmPassword);
    await addDialog.getByRole('button', { name: 'Create Kitchen Manager' }).click();
    await expect(ownerAPage.getByTestId(`km-row-${kmEmail}`)).toBeVisible({ timeout: 10_000 });

    // Open Owner A Live Orders page to observe SSE
    await ownerAPage.goto('/dashboard/orders');
    await expect(ownerAPage.getByTestId('owner-current-orders')).toBeVisible({ timeout: 15_000 });

    // 3. Kitchen Manager A signs in at /chef/login -> goes directly to /chef (zero chooser)
    await kmPage.goto('/chef/login');
    await kmPage.locator('#chef-email').fill(kmEmail);
    await kmPage.locator('#chef-password').fill(kmPassword);
    await kmPage.getByRole('button', { name: 'Sign in to Kitchen' }).click();
    await kmPage.waitForURL(/\/chef$/);
    await expect(kmPage.getByRole('heading', { name: 'Kitchen Orders' })).toBeVisible();
    await expect(kmPage.getByText(restAName)).toBeVisible();

    // Verify KM A is redirected away from /dashboard
    await kmPage.goto('/dashboard');
    await kmPage.waitForURL(/\/chef$/);

    // 4. Guest opens Restaurant A menu and places order (Peach Iced Tea Large + Fresh Mint = ₹145)
    await guestPage.setViewportSize({ width: 390, height: 844 });
    await guestPage.goto(`/m/${slugA}?table=Table+7`);
    await expect(guestPage.getByRole('heading', { name: restAName })).toBeVisible({ timeout: 15_000 });
    await guestPage.getByLabel('Search dishes').fill('Peach Iced Tea');
    await guestPage.getByRole('button', { name: /Peach Iced Tea/i }).first().click();
    await guestPage.getByRole('button', { name: /Large/i }).click();
    await guestPage.getByRole('button', { name: /Fresh Mint/i }).click();
    await guestPage.getByRole('button', { name: /Add to Shortlist · ₹145/i }).click();
    await guestPage.getByRole('button', { name: /Shortlist · 1 item/i }).click();
    await guestPage
      .getByPlaceholder(/Special instructions for this item/i)
      .fill('Less ice please');
    await guestPage.getByRole('button', { name: 'Place Order', exact: true }).click();
    await expect(guestPage.getByText(/Order Sent to Kitchen · ORD-0001/)).toBeVisible({
      timeout: 15_000,
    });
    await expect(guestPage.getByTestId('customer-active-order-ORD-0001')).toBeVisible();

    // 5. Verify live SSE sync on KDS (STRICTLY price-free) and Owner Live Orders (₹145)
    const chefCard = kmPage.getByTestId('chef-order-ORD-0001');
    await expect(chefCard).toBeVisible({ timeout: 15_000 });
    await expect(chefCard).toContainText('Peach Iced Tea');
    await expect(chefCard).toContainText('Less ice please');
    await expect(chefCard).not.toContainText('₹');

    const ownerRow = ownerAPage.getByTestId('owner-order-ORD-0001');
    await expect(ownerRow).toBeVisible({ timeout: 15_000 });
    await expect(ownerRow).toContainText('₹145');

    // Kitchen Manager marks order Preparing -> Complete
    await chefCard.getByRole('button', { name: 'PREPARING' }).click();
    await expect(ownerRow).toContainText('Preparing', { timeout: 10_000 });
    await chefCard.getByRole('button', { name: 'COMPLETE' }).click();
    await expect(ownerRow).toContainText('Kitchen Completed', { timeout: 10_000 });

    // Owner A closes order
    await ownerRow.getByRole('button', { name: 'Close Order' }).click();
    await expect(ownerRow).toContainText('Closed', { timeout: 10_000 });

    // 6. Tenant isolation: Owner B creates Restaurant B; KM A CANNOT see Restaurant B
    await ownerBPage.setViewportSize({ width: 1440, height: 900 });
    await ownerBPage.goto('/login');
    await ownerBPage.locator('#dev-email').fill(`owner-b-${suffix}@example.test`);
    await ownerBPage.getByRole('button', { name: /Sign in \(Development Mode\)/i }).click();
    await expect(ownerBPage).toHaveURL(/\/dashboard/);
    await createRestaurantAndMenu(ownerBPage, restBName, slugB, 'Dinner Menu');

    const restBData = await ownerBPage.evaluate(async () => {
      const token = sessionStorage.getItem('palate_access_token');
      const r = await fetch('http://127.0.0.1:8000/api/v1/restaurants', {
        headers: { Authorization: `Bearer ${token}` },
      });
      return r.json();
    });
    const restBId = restBData[0].id as string;

    const kmToken = await kmPage.evaluate(() => sessionStorage.getItem('palate_access_token'));
    const crossTenantStatus = await kmPage.evaluate(
      async ({ tok, targetId }) => {
        const resp = await fetch(`http://127.0.0.1:8000/api/v1/chef/restaurants/${targetId}/orders`, {
          headers: { Authorization: `Bearer ${tok}` },
        });
        return resp.status;
      },
      { tok: kmToken, targetId: restBId }
    );
    expect(crossTenantStatus).toBe(403);

    // 7. Owner A revokes Kitchen Manager A -> sign-in immediately rejected
    await ownerAPage.goto('/dashboard/staff');
    await ownerAPage.getByTestId(`km-row-${kmEmail}`).getByRole('button', { name: 'Revoke' }).click();
    await ownerAPage
      .getByRole('dialog', { name: 'Revoke Kitchen Manager access' })
      .getByRole('button', { name: 'Revoke access' })
      .click();
    await expect(ownerAPage.getByTestId(`km-row-${kmEmail}`)).toBeHidden({ timeout: 10_000 });

    await kmPage.getByRole('button', { name: 'Sign out' }).click();
    await kmPage.waitForURL(/\/chef\/login/);
    await kmPage.locator('#chef-email').fill(kmEmail);
    await kmPage.locator('#chef-password').fill(kmPassword);
    await kmPage.getByRole('button', { name: 'Sign in to Kitchen' }).click();
    await expect(kmPage.getByText(/Invalid Kitchen Manager email or password/i)).toBeVisible();
  } finally {
    await ownerACtx.close();
    await ownerBCtx.close();
    await kmCtx.close();
    await guestCtx.close();
  }
});
