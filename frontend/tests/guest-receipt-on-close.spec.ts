import { expect, test, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/guest-receipt-screenshots');
test.use({ serviceWorkers: 'block' });

const restaurant = {
  id: 'rest-gr-1',
  name: 'Spice Courtyard',
  slug: 'spice-courtyard',
  currency: 'INR',
  timezone: 'Asia/Kolkata',
  status: 'active',
  role: 'owner',
  description: null,
  address: '14 Residency Road',
  city: 'Bengaluru',
  country: 'India',
  phone: '+91 80 4123 4567',
  email: 'hello@spicecourtyard.example',
  website: 'https://spicecourtyard.example',
  cuisine_types: ['Modern Coastal Indian'],
  operating_hours: {},
  branding_metadata: {},
  logo_url: null,
  cover_url: null,
  menu_publication_status: 'published',
  menu_item_count: 12,
  table_count: 6,
  active_qr_count: 6,
};

const publicMenu = {
  menu_id: 'menu-gr-1',
  menu_name: 'Dinner Menu',
  currency: 'INR',
  revision_number: 2,
  published_at: '2026-12-29T10:00:00Z',
  restaurant: {
    id: restaurant.id,
    name: restaurant.name,
    slug: restaurant.slug,
    cuisine_types: restaurant.cuisine_types,
    currency: 'INR',
  },
  categories: [
    {
      category_id: 'mains',
      name: 'Signature Mains',
      subcategories: [],
      items: [
        {
          item_id: 'd-biryani',
          name: 'Hyderabadi Dum Biryani',
          description: 'Slow-cooked basmati rice layered with saffron and tender spiced chicken.',
          dietary_type: 'non_veg',
          availability: 'available',
          base_price: 400,
          is_combo: false,
          allergen_info: { status: 'none_declared', declared_allergens: [] },
          price_variants: [],
          addon_groups: [],
          combo_components: [],
        },
      ],
    },
  ],
};

const baseOrder = {
  id: 'ord-gr-1',
  restaurant_id: restaurant.id,
  order_number: 'ORD-0108',
  table_number: 'Table 5',
  status: 'preparing',
  is_active: true,
  customer_notes: 'Serve with extra salan',
  rejection_reason: null,
  version: 1,
  created_at: '2026-12-29T12:00:00Z',
  updated_at: '2026-12-29T12:05:00Z',
  closed_at: null,
  closed_by: null,
  currency: 'INR',
  total_minor: 80000,
  bill_id: null as string | null,
  bill_number: null as string | null,
  bill_status: null as string | null,
  bill_grand_total_minor: null as number | null,
  bill_paid_minor: 0,
  items: [
    {
      id: 'oi-1',
      item_id: 'd-biryani',
      item_name: 'Hyderabadi Dum Biryani',
      quantity: 2,
      unit_price_minor: 40000,
      line_total_minor: 80000,
      variant_label: 'Full',
      addon_labels: ['Mirchi Ka Salan'],
      combo_labels: [],
      specifications: 'Medium spice',
      status: 'preparing',
      created_at: '2026-12-29T12:00:00Z',
      updated_at: '2026-12-29T12:05:00Z',
    },
  ],
};

const finalizedReceipt = {
  bill_id: 'bill-gr-1',
  bill_number: 'INV-0108',
  order_id: 'ord-gr-1',
  order_number: 'ORD-0108',
  bill_status: 'finalized',
  bill_status_label: 'Bill Finalized',
  table_number: 'Table 5',
  customer_name: 'Aarav',
  cashier_email: 'owner@spicecourtyard.example',
  branch_label: 'Bengaluru',
  currency: 'INR',
  timezone: 'Asia/Kolkata',
  display_date: '29 Dec 2026',
  display_time: '05:45 PM',
  finalized_at: '2026-12-29T12:15:00Z',
  is_draft: false,
  tax_inclusive: false,
  restaurant: {
    name: 'Spice Courtyard',
    legal_name: 'Spice Courtyard Hospitality Pvt Ltd',
    slug: 'spice-courtyard',
    address: '14 Residency Road',
    city: 'Bengaluru',
    state: 'Karnataka',
    pin_code: '560025',
    country: 'India',
    phone: '+91 80 4123 4567',
    website: 'https://spicecourtyard.example',
    gstin: '29ABCDE1234F1Z5',
    tagline: 'Modern Coastal & Tandoor Kitchen',
    receipt_header: 'Tax Invoice',
    receipt_footer: 'Thank you for dining with us!',
    receipt_terms: 'Subject to Bengaluru jurisdiction.',
    receipt_return_message: 'We look forward to hosting you again.',
    has_logo: false,
    logo_url: null,
  },
  items: [
    {
      item_name: 'Hyderabadi Dum Biryani',
      quantity: 2,
      unit_price_minor: 40000,
      line_total_minor: 80000,
      variant_label: 'Full',
      addon_labels: ['Mirchi Ka Salan'],
      combo_labels: [],
      specifications: 'Medium spice',
    },
  ],
  subtotal_minor: 80000,
  discount_type: 'flat',
  discount_bps: 0,
  discount_minor: 0,
  discount_reason: null,
  service_charge_minor: 4000,
  tax_breakdown: [
    { name: 'CGST', bps: 250, amount_minor: 2100 },
    { name: 'SGST', bps: 250, amount_minor: 2100 },
  ],
  tax_total_minor: 4200,
  round_off_minor: 0,
  grand_total_minor: 88200,
  has_payment_records: false,
  paid_minor: 0,
  refunded_minor: 0,
  outstanding_minor: 0,
  payments: [],
  split_mode: null,
  split_shares: [],
  receipt_qr_url: null,
};

async function assertZeroCarbon(page: Page) {
  const hasCarbon = await page.evaluate(() => {
    for (const sheet of Array.from(document.styleSheets)) {
      try {
        if (Array.from(sheet.cssRules).some((r) => r.cssText.includes('.cds--'))) {
          return true;
        }
      } catch {
        // cross-origin
      }
    }
    return false;
  });
  expect(hasCarbon).toBe(false);
}

test('Restaurant close via SSE auto-opens guest receipt at 390 & 1440, hides Close Order, zero Order Closed button', async ({
  page,
}) => {
  fs.mkdirSync(screenshotDir, { recursive: true });
  let isClosed = false;
  let capturedPdfHeader: string | null = null;

  await page.addInitScript(() => {
    window.sessionStorage.setItem('palate:order-session:spice-courtyard', 'guest-sess-tok-1');
    window.sessionStorage.setItem(
      'palate:order-meta:spice-courtyard',
      JSON.stringify({ orderId: 'ord-gr-1', orderNumber: 'ORD-0108', tableNumber: 'Table 5' })
    );
  });

  await page.route('**/api/v1/**', async (route) => {
    const reqUrl = new URL(route.request().url());
    const p = reqUrl.pathname;
    if (p.endsWith('/menu')) {
      return route.fulfill({ json: publicMenu });
    }
    if (p.endsWith('/events')) {
      return route.fulfill({ status: 204, body: '' });
    }
    if (p.endsWith('/orders/active')) {
      if (isClosed) return route.fulfill({ status: 401, json: { detail: 'Invalid or expired order session.' } });
      return route.fulfill({ json: baseOrder });
    }
    if (p.endsWith('/orders/ord-gr-1/stream')) {
      isClosed = true;
      const closedEvt = {
        ...baseOrder,
        status: 'closed',
        is_active: false,
        closed_at: '2026-12-29T12:15:00Z',
        closed_by: 'owner@spicecourtyard.example',
        version: 2,
        bill_id: finalizedReceipt.bill_id,
        bill_number: finalizedReceipt.bill_number,
        bill_status: 'finalized',
        bill_grand_total_minor: finalizedReceipt.grand_total_minor,
      };
      const body = `event: snapshot\ndata: ${JSON.stringify({ order: baseOrder })}\n\nevent: order_updated\ndata: ${JSON.stringify({ order: closedEvt })}\n\n`;
      return route.fulfill({ status: 200, contentType: 'text/event-stream', body });
    }
    if (p.endsWith('/orders/ord-gr-1/receipt')) {
      expect(route.request().headers()['x-palate-order-session']).toBe('guest-sess-tok-1');
      return route.fulfill({ json: finalizedReceipt });
    }
    if (p.endsWith('/orders/ord-gr-1/receipt.pdf')) {
      capturedPdfHeader = route.request().headers()['x-palate-order-session'] ?? null;
      return route.fulfill({ contentType: 'application/pdf', body: Buffer.from('%PDF-1.4\n%%EOF') });
    }
    return route.fulfill({ json: {} });
  });

  // 390px mobile screenshot
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/m/spice-courtyard?table=Table+5');

  const modal = page.getByTestId('guest-receipt-modal');
  await expect(modal).toBeVisible({ timeout: 10_000 });
  const receipt = page.getByTestId('guest-printable-receipt');
  await expect(receipt).toContainText('Spice Courtyard Hospitality Pvt Ltd');
  await expect(receipt).toContainText('29ABCDE1234F1Z5');
  await expect(receipt).toContainText('Hyderabadi Dum Biryani');
  await expect(receipt).toContainText('CGST (2.5%)');
  await expect(receipt).toContainText('SGST (2.5%)');
  await expect(receipt).toContainText('Service charge');
  await expect(receipt).toContainText('₹882.00');
  await expect(receipt).toHaveAttribute('data-print-surface', 'true');
  await expect(receipt).toHaveAttribute('data-print-paper', '80mm');
  await expect(page.getByRole('button', { name: /Close Order/i })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Order Closed/i })).toHaveCount(0);
  await assertZeroCarbon(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: path.join(screenshotDir, 'guest-receipt-closed-390.png') });
  await receipt.evaluate((el) => el.scrollIntoView({ block: 'end' }));
  await page.screenshot({ path: path.join(screenshotDir, 'guest-receipt-total-390.png') });

  // 1440px desktop screenshot + paper toggle + PDF download auth header check
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(modal).toBeVisible();
  await receipt.evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await assertZeroCarbon(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440);
  await page.screenshot({ path: path.join(screenshotDir, 'guest-receipt-closed-1440.png') });

  await page.getByRole('button', { name: 'a4' }).click();
  await expect(receipt).toHaveAttribute('data-print-paper', 'a4');
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(screenshotDir, 'guest-receipt-a4-1440.png') });

  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Download PDF' }).click(),
  ]);
  expect(download.suggestedFilename()).toBe('receipt-INV-0108-a4.pdf');
  expect(capturedPdfHeader).toBe('guest-sess-tok-1');

  // Dismiss modal -> Close Order stays gone, ZERO Order Closed button, View Receipt reopen works at 390 & 1440
  await page.getByRole('button', { name: 'Done' }).click();
  await expect(modal).toBeHidden();
  await expect(page.getByRole('button', { name: /Close Order/i })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Order Closed/i })).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: path.join(screenshotDir, 'guest-after-close-390.png') });
  await page.getByTestId('guest-reopen-receipt-btn').click();
  await expect(modal).toBeVisible();
});

test('Restaurant Generate Bill auto-opens guest receipt while draft bills do not', async ({ page }) => {
  await page.addInitScript(() => {
    window.sessionStorage.setItem('palate:order-session:spice-courtyard', 'guest-sess-tok-2');
    window.sessionStorage.setItem(
      'palate:order-meta:spice-courtyard',
      JSON.stringify({ orderId: 'ord-gr-1', orderNumber: 'ORD-0108', tableNumber: 'Table 5' })
    );
  });

  await page.route('**/api/v1/**', async (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p.endsWith('/menu')) return route.fulfill({ json: publicMenu });
    if (p.endsWith('/events')) return route.fulfill({ status: 204, body: '' });
    if (p.endsWith('/orders/active')) {
      return route.fulfill({
        json: {
          ...baseOrder,
          bill_id: finalizedReceipt.bill_id,
          bill_number: finalizedReceipt.bill_number,
          bill_status: 'finalized',
          bill_grand_total_minor: finalizedReceipt.grand_total_minor,
        },
      });
    }
    if (p.endsWith('/orders/ord-gr-1/stream')) {
      const draftIgnored = {
        ...baseOrder,
        bill_id: null,
        bill_number: null,
        bill_status: null,
      };
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: `event: snapshot\ndata: ${JSON.stringify({ order: draftIgnored })}\n\n`,
      });
    }
    if (p.endsWith('/orders/ord-gr-1/receipt')) {
      return route.fulfill({ json: finalizedReceipt });
    }
    return route.fulfill({ json: {} });
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/m/spice-courtyard?table=Table+5');
  const modal = page.getByTestId('guest-receipt-modal');
  await expect(modal).toBeVisible({ timeout: 10_000 });
  await expect(modal).toContainText('Bill Generated');
  await expect(page.getByTestId('guest-receipt-grand-total')).toHaveText('₹882.00');
});

test('Guest Close Order waits for server ack: failure shows error without synthetic receipt, success opens receipt', async ({
  page,
}) => {
  let failClose = true;
  await page.addInitScript(() => {
    window.sessionStorage.setItem('palate:order-session:spice-courtyard', 'guest-sess-tok-3');
    window.sessionStorage.setItem(
      'palate:order-meta:spice-courtyard',
      JSON.stringify({ orderId: 'ord-gr-1', orderNumber: 'ORD-0108', tableNumber: 'Table 5' })
    );
  });

  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    if (p.endsWith('/menu')) return route.fulfill({ json: publicMenu });
    if (p.endsWith('/events')) return route.fulfill({ status: 204, body: '' });
    if (p.endsWith('/orders/active')) return route.fulfill({ json: baseOrder });
    if (p.endsWith('/orders/ord-gr-1/stream')) {
      return route.fulfill({ status: 200, contentType: 'text/event-stream', body: ': keepalive\n\n' });
    }
    if (p.endsWith('/orders/ord-gr-1/close') && req.method() === 'POST') {
      if (failClose) {
        return route.fulfill({ status: 500, json: { detail: 'Temporary server error' } });
      }
      return route.fulfill({
        json: {
          ...baseOrder,
          status: 'closed',
          is_active: false,
          closed_at: '2026-12-29T12:15:00Z',
          bill_id: finalizedReceipt.bill_id,
          bill_number: finalizedReceipt.bill_number,
          bill_status: 'finalized',
          bill_grand_total_minor: finalizedReceipt.grand_total_minor,
        },
      });
    }
    if (p.endsWith('/orders/ord-gr-1/receipt')) {
      return route.fulfill({ json: finalizedReceipt });
    }
    return route.fulfill({ json: {} });
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/m/spice-courtyard?table=Table+5');
  await page.getByRole('button', { name: /Active Order · ORD-0108/i }).click();
  await expect(page.getByTestId('customer-active-order-ORD-0108')).toBeVisible();

  // First attempt fails -> NO receipt modal, error shown, Close Order remains available
  await page.getByRole('button', { name: 'Close Order', exact: true }).click();
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText('Temporary server error');
  await expect(page.getByTestId('guest-receipt-modal')).toHaveCount(0);

  // Second attempt succeeds -> receipt modal auto-opens, Close Order removed, ZERO Order Closed button
  failClose = false;
  await page.getByRole('button', { name: 'Close Order', exact: true }).click();
  await expect(page.getByTestId('guest-receipt-modal')).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole('button', { name: /Close Order/i })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Order Closed/i })).toHaveCount(0);
});

test('Dashboard CurrentOrdersPanel Close Order displays auto-generated bill and hides Close Order', async ({
  page,
}) => {
  fs.mkdirSync(screenshotDir, { recursive: true });
  let closed = false;

  await page.addInitScript(() => {
    window.sessionStorage.setItem('palate_access_token', 'tok-owner-gr');
  });
  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    if (p === '/api/v1/auth/mode') {
      return route.fulfill({ json: { mode: 'development', dev_auth_enabled: true, google_oauth_ready: false } });
    }
    if (p === '/api/v1/auth/me') {
      return route.fulfill({
        json: { id: 'owner-1', email: 'owner@spicecourtyard.example', full_name: 'Owner', account_role: 'standard' },
      });
    }
    if (p === '/api/v1/restaurants') {
      return route.fulfill({ json: [restaurant] });
    }
    if (p.endsWith('/orders/stream')) {
      return route.fulfill({ status: 200, contentType: 'text/event-stream', body: ': keepalive\n\n' });
    }
    if (p.endsWith('/orders/ord-gr-1/close') && req.method() === 'POST') {
      closed = true;
      return route.fulfill({
        json: {
          ...baseOrder,
          status: 'closed',
          is_active: false,
          closed_at: '2026-12-29T12:15:00Z',
          closed_by: 'owner@spicecourtyard.example',
          version: 2,
          bill_id: finalizedReceipt.bill_id,
          bill_number: finalizedReceipt.bill_number,
          bill_status: 'finalized',
          bill_grand_total_minor: finalizedReceipt.grand_total_minor,
        },
      });
    }
    if (p.endsWith('/orders')) {
      return route.fulfill({
        json: [
          closed
            ? {
                ...baseOrder,
                status: 'closed',
                is_active: false,
                closed_at: '2026-12-29T12:15:00Z',
                closed_by: 'owner@spicecourtyard.example',
                version: 2,
                bill_id: finalizedReceipt.bill_id,
                bill_number: finalizedReceipt.bill_number,
                bill_status: 'finalized',
                bill_grand_total_minor: finalizedReceipt.grand_total_minor,
              }
            : baseOrder,
        ],
      });
    }
    return route.fulfill({ json: [] });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/orders');
  const row = page.getByTestId('owner-order-ORD-0108');
  await expect(row).toBeVisible();
  await row.getByRole('button', { name: 'Close Order' }).click();
  await expect(row).toContainText('Closed');
  await expect(row).toContainText('INV-0108');
  await expect(row.getByRole('button', { name: 'Close Order' })).toHaveCount(0);
  await expect(row.getByRole('button', { name: 'Receipt' })).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, 'dashboard-orders-closed-1440.png'), fullPage: true });
});
