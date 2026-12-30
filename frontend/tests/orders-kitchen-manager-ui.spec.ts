import { expect, test, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/pr-c-screenshots');
test.use({ serviceWorkers: 'block' });

const restaurant = {
  id: 'rest-prc-a',
  name: 'Spice Courtyard',
  slug: 'spice-courtyard',
  currency: 'INR',
  timezone: 'Asia/Kolkata',
  status: 'active',
  role: 'owner',
  description: null,
  address: '12 Church Street',
  city: 'Bengaluru',
  country: 'India',
  phone: '+91 9876543210',
  email: null,
  website: null,
  cuisine_types: ['Modern Indian'],
  operating_hours: {},
  branding_metadata: {},
  logo_url: null,
  cover_url: null,
  menu_publication_status: 'published',
  menu_item_count: 14,
  table_count: 6,
  active_qr_count: 6,
};

const chefOrders = [
  {
    id: 'ord-1',
    restaurant_id: restaurant.id,
    order_number: 'ORD-0042',
    table_number: 'Table 7',
    status: 'preparing',
    is_active: true,
    customer_notes: 'Serve starters first',
    rejection_reason: null,
    version: 3,
    created_at: '2026-12-28T10:12:00Z',
    updated_at: '2026-12-28T10:15:00Z',
    preparing_at: '2026-12-28T10:13:00Z',
    completed_at: null,
    rejected_at: null,
    closed_at: null,
    closed_by: null,
    items: [
      {
        id: 'oi-1',
        item_id: 'paneer-tikka',
        item_name: 'Smoked Paneer Tikka',
        quantity: 2,
        variant_label: 'Full Plate',
        addon_labels: ['Mint Chutney'],
        combo_labels: [],
        specifications: 'Medium spice, no onion',
        status: 'preparing',
        created_at: '2026-12-28T10:12:00Z',
        updated_at: '2026-12-28T10:13:00Z',
      },
      {
        id: 'oi-2',
        item_id: 'peach-tea',
        item_name: 'Peach Iced Tea',
        quantity: 1,
        variant_label: 'Large',
        addon_labels: ['Fresh Mint'],
        combo_labels: [],
        specifications: 'Less ice',
        status: 'pending',
        created_at: '2026-12-28T10:15:00Z',
        updated_at: '2026-12-28T10:15:00Z',
      },
    ],
  },
  {
    id: 'ord-2',
    restaurant_id: restaurant.id,
    order_number: 'ORD-0043',
    table_number: 'Table 3',
    status: 'placed',
    is_active: true,
    customer_notes: null,
    rejection_reason: null,
    version: 1,
    created_at: '2026-12-28T10:16:00Z',
    updated_at: '2026-12-28T10:16:00Z',
    preparing_at: null,
    completed_at: null,
    rejected_at: null,
    closed_at: null,
    closed_by: null,
    items: [
      {
        id: 'oi-3',
        item_id: 'masala-dosa',
        item_name: 'Ghee Roast Masala Dosa',
        quantity: 1,
        variant_label: null,
        addon_labels: ['Extra Sambar'],
        combo_labels: [],
        specifications: 'Extra crisp',
        status: 'pending',
        created_at: '2026-12-28T10:16:00Z',
        updated_at: '2026-12-28T10:16:00Z',
      },
    ],
  },
];

const ownerOrders = chefOrders.map((o, idx) => ({
  ...o,
  currency: 'INR',
  total_minor: idx === 0 ? 58500 : 18000,
  items: o.items.map((it, i) => ({
    ...it,
    unit_price_minor: idx === 0 ? (i === 0 ? 22000 : 14500) : 18000,
    line_total_minor: idx === 0 ? (i === 0 ? 44000 : 14500) : 18000,
  })),
}));

async function assertZeroCarbon(page: Page) {
  const hasCarbon = await page.evaluate(() => {
    for (const sheet of Array.from(document.styleSheets)) {
      try {
        if (Array.from(sheet.cssRules).some((rule) => rule.cssText.includes('.cds--'))) {
          return true;
        }
      } catch {
        // cross-origin sheet
      }
    }
    return false;
  });
  expect(hasCarbon).toBe(false);
}

test('PR C screenshots & zero-Carbon verification: KM login, KDS, Staff, Orders, Guest ordering', async ({
  page,
}) => {
  fs.mkdirSync(screenshotDir, { recursive: true });

  // 1. Kitchen Manager Login (/chef/login) at 1440 & 390
  await page.route('**/api/v1/**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ mode: 'live', dev_auth_enabled: false, google_oauth_ready: false }),
    });
  });

  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/chef/login');
    await expect(page.getByRole('heading', { name: 'Kitchen Manager sign in' })).toBeVisible();
    await assertZeroCarbon(page);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.screenshot({
      path: path.join(screenshotDir, `km-login-${width}.png`),
      fullPage: true,
    });
  }

  // 2. KDS (/chef) at 390, 768, 1440 — strictly price-free
  await page.unrouteAll();
  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'km-fixture-token'));
  await page.route('**/api/v1/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname === '/api/v1/auth/mode') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ mode: 'live', dev_auth_enabled: false, google_oauth_ready: false }),
      });
    }
    if (pathname === '/api/v1/auth/me') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 'km-1',
          email: 'arjun.kitchen@spicecourtyard.test',
          full_name: 'Arjun Rao',
          is_active: true,
          account_role: 'chef',
        }),
      });
    }
    if (pathname === '/api/v1/chef/restaurants') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([{ id: restaurant.id, name: restaurant.name, slug: restaurant.slug }]),
      });
    }
    if (pathname.endsWith('/orders/stream')) {
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: `event: snapshot\ndata: ${JSON.stringify({ orders: chefOrders })}\n\n`,
      });
    }
    if (pathname.endsWith('/orders')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(chefOrders),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });

  for (const width of [390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/chef');
    await expect(page.getByRole('heading', { name: 'Kitchen Orders' })).toBeVisible();
    await expect(page.getByTestId('chef-order-ORD-0042')).toBeVisible();
    await expect(page.getByText('KITCHEN MANAGER')).toBeVisible();
    await expect(page.locator('body')).not.toContainText('₹');
    await assertZeroCarbon(page);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.screenshot({
      path: path.join(screenshotDir, `kds-${width}.png`),
      fullPage: true,
    });
  }

  // 3. Manager Staff (/dashboard/staff) + Add kitchen manager modal & Owner Live Orders (/dashboard/orders)
  await page.unrouteAll();
  const kmList = [
    {
      user_id: 'km-1',
      restaurant_id: restaurant.id,
      email: 'arjun.kitchen@spicecourtyard.test',
      full_name: 'Arjun Rao',
      is_active: true,
      role: 'chef',
      created_at: '2026-12-27T09:00:00Z',
      updated_at: '2026-12-27T09:00:00Z',
    },
  ];
  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'owner-fixture-token'));
  await page.route('**/api/v1/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname === '/api/v1/auth/mode') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ mode: 'development', dev_auth_enabled: true, google_oauth_ready: false }),
      });
    }
    if (pathname === '/api/v1/auth/me') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 'owner-1',
          email: 'maya@spicecourtyard.test',
          full_name: 'Maya Nair',
          is_active: true,
          account_role: 'standard',
        }),
      });
    }
    if (pathname === '/api/v1/restaurants') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([restaurant]) });
    }
    if (pathname.endsWith('/menus')) {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) });
    }
    if (pathname.endsWith('/kitchen-managers')) {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(kmList) });
    }
    if (pathname.endsWith('/memberships')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          { id: 'm-1', restaurant_id: restaurant.id, user_id: 'owner-1', email: 'maya@spicecourtyard.test', role: 'owner' },
          { id: 'm-2', restaurant_id: restaurant.id, user_id: 'km-1', email: 'arjun.kitchen@spicecourtyard.test', role: 'chef' },
        ]),
      });
    }
    if (pathname.endsWith('/orders/stream')) {
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: `event: snapshot\ndata: ${JSON.stringify({ orders: ownerOrders })}\n\n`,
      });
    }
    if (pathname.endsWith('/orders')) {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(ownerOrders) });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });

  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/dashboard/staff');
    await expect(page.getByRole('heading', { name: 'Staff & Kitchen Managers' })).toBeVisible();
    await expect(page.getByText('Arjun Rao')).toBeVisible();
    await assertZeroCarbon(page);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    if (width === 1440) {
      await page.getByRole('button', { name: 'Add kitchen manager' }).first().click();
      await expect(page.getByRole('dialog', { name: 'Add kitchen manager' })).toBeVisible();
      await page.locator('#km-name').fill('Kavya Shetty');
      await page.locator('#km-email').fill('kavya.kitchen@spicecourtyard.test');
    }
    await page.screenshot({
      path: path.join(screenshotDir, `manager-staff-${width}.png`),
      fullPage: true,
    });
  }

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/orders');
  await expect(page.getByRole('heading', { name: 'Live orders' })).toBeVisible();
  await expect(page.getByTestId('owner-order-ORD-0042')).toBeVisible();
  await assertZeroCarbon(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440);
  await page.screenshot({
    path: path.join(screenshotDir, 'owner-orders-1440.png'),
    fullPage: true,
  });

  // 4. Guest ordering & active order (/m/spice-courtyard?table=Table+7) at 390
  await page.unrouteAll();
  let placed = false;
  await page.addInitScript(() => sessionStorage.clear());
  await page.route('**/api/v1/public/restaurants/spice-courtyard/**', async (route) => {
    const reqUrl = new URL(route.request().url());
    if (reqUrl.pathname.endsWith('/menu')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          restaurant: {
            name: restaurant.name,
            slug: restaurant.slug,
            currency: 'INR',
            timezone: 'Asia/Kolkata',
            cuisine_types: ['Modern Indian'],
            branding_metadata: {},
          },
          menu_id: 'menu-1',
          menu_name: 'All Day Menu',
          currency: 'INR',
          revision_number: 2,
          published_at: '2026-12-28T08:00:00Z',
          categories: [
            {
              category_id: 'mains',
              name: 'Small Plates & Drinks',
              subcategories: [],
              items: [
                {
                  item_id: 'paneer-tikka',
                  name: 'Smoked Paneer Tikka',
                  description: 'Char-grilled cottage cheese with mint emulsion',
                  base_price: '220',
                  dietary_type: 'veg',
                  availability: 'available',
                  is_combo: false,
                  allergen_info: { status: 'stated', declared_allergens: ['dairy'] },
                  price_variants: [],
                  addon_groups: [],
                  combo_components: [],
                },
                {
                  item_id: 'peach-tea',
                  name: 'Peach Iced Tea',
                  description: 'House-brewed Assam tea with white peach',
                  base_price: '145',
                  dietary_type: 'vegan',
                  availability: 'available',
                  is_combo: false,
                  allergen_info: { status: 'none_declared', declared_allergens: [] },
                  price_variants: [],
                  addon_groups: [],
                  combo_components: [],
                },
              ],
            },
          ],
        }),
      });
    }
    if (reqUrl.pathname.endsWith('/orders') && route.request().method() === 'POST') {
      placed = true;
      return route.fulfill({
        status: 201,
        contentType: 'application/json',
        headers: {
          'X-Palate-Order-Session': 'guest-session-tok-123',
          'Access-Control-Expose-Headers': 'X-Palate-Order-Session',
        },
        body: JSON.stringify(ownerOrders[0]),
      });
    }
    if (reqUrl.pathname.endsWith('/orders/active')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(placed ? ownerOrders[0] : null),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/m/spice-courtyard?table=Table+7');
  await expect(page.getByRole('heading', { name: restaurant.name })).toBeVisible();
  await page.getByRole('button', { name: /Smoked Paneer Tikka/ }).click();
  await page.getByRole('button', { name: /Add to Shortlist/ }).click();
  await page.getByRole('button', { name: /Shortlist · 1 item/ }).click();
  await expect(page.getByText('Estimated subtotal')).toBeVisible();
  await expect(page.getByText(/no payment is taken in this app/i)).toBeVisible();
  await page.waitForTimeout(450);
  await page.screenshot({
    path: path.join(screenshotDir, 'guest-order-390.png'),
    fullPage: true,
  });

  await page.getByRole('button', { name: 'Place Order', exact: true }).click();
  await expect(page.getByText(/Order Sent to Kitchen · ORD-0042/)).toBeVisible();
  await expect(page.getByTestId('customer-active-order-ORD-0042')).toBeVisible();
  await page.waitForTimeout(300);
  await page.screenshot({
    path: path.join(screenshotDir, 'guest-active-order-390.png'),
    fullPage: true,
  });
});
