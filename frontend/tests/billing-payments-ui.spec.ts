import { expect, test, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/billing-screenshots');
test.use({ serviceWorkers: 'block' });

const restaurant = {
  id: 'rest-bill-1',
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

interface MockPayment {
  id: string;
  restaurant_id: string;
  bill_id: string;
  method: string;
  status: string;
  amount_minor: number;
  refunded_amount_minor: number;
  refundable_minor: number;
  reference_code: string | null;
  notes: string | null;
  recorded_by: string;
  recorded_by_email: string;
  recorded_at: string;
  updated_at: string;
}

interface MockBill {
  id: string;
  restaurant_id: string;
  order_id: string;
  order_number: string;
  table_number: string;
  bill_number: string;
  status: string;
  currency: string;
  subtotal_minor: number;
  discount_minor: number;
  discount_reason: string | null;
  service_charge_minor: number;
  tax_breakdown: Array<{ name: string; bps: number; amount_minor: number }>;
  tax_total_minor: number;
  grand_total_minor: number;
  paid_minor: number;
  refunded_minor: number;
  outstanding_minor: number;
  receipt_snapshot: Record<string, unknown>;
  version: number;
  created_by: string;
  finalized_at: string;
  finalized_by: string;
  voided_at: string | null;
  voided_by: string | null;
  void_reason: string | null;
  created_at: string;
  updated_at: string;
  payments: MockPayment[];
  refunds: Array<Record<string, unknown>>;
}

function makeInitialBill(): MockBill {
  return {
    id: 'bill-1',
    restaurant_id: restaurant.id,
    order_id: 'ord-1',
    order_number: 'ORD-0042',
    table_number: 'Table 7',
    bill_number: 'INV-0001',
    status: 'finalized',
    currency: 'INR',
    subtotal_minor: 95238,
    discount_minor: 0,
    discount_reason: null,
    service_charge_minor: 0,
    tax_breakdown: [
      { name: 'CGST', bps: 250, amount_minor: 2381 },
      { name: 'SGST', bps: 250, amount_minor: 2381 },
    ],
    tax_total_minor: 4762,
    grand_total_minor: 100000,
    paid_minor: 0,
    refunded_minor: 0,
    outstanding_minor: 100000,
    receipt_snapshot: {
      bill_number: 'INV-0001',
      order_id: 'ord-1',
      order_number: 'ORD-0042',
      table_number: 'Table 7',
      currency: 'INR',
      restaurant: {
        name: restaurant.name,
        legal_name: 'Spice Courtyard Hospitality LLP',
        address: '12 Church Street',
        city: 'Bengaluru',
        phone: '+91 9876543210',
        gstin: '29ABCDE1234F1Z5',
        receipt_header: 'Tax Invoice',
        receipt_footer: 'Thank you for dining with us!',
      },
      items: [
        {
          item_name: 'Smoked Paneer Tikka',
          quantity: 2,
          variant_label: 'Full Plate',
          addon_labels: ['Mint Chutney'],
          combo_labels: [],
          unit_price_minor: 35000,
          line_total_minor: 70000,
        },
        {
          item_name: 'Masala Kulcha',
          quantity: 2,
          variant_label: null,
          addon_labels: [],
          combo_labels: [],
          unit_price_minor: 12619,
          line_total_minor: 25238,
        },
      ],
      subtotal_minor: 95238,
      discount_minor: 0,
      service_charge_minor: 0,
      tax_inclusive: false,
      tax_breakdown: [
        { name: 'CGST', bps: 250, amount_minor: 2381 },
        { name: 'SGST', bps: 250, amount_minor: 2381 },
      ],
      tax_total_minor: 4762,
      grand_total_minor: 100000,
      finalized_at: '2026-12-28T10:30:00Z',
    },
    version: 1,
    created_by: 'maya@spicecourtyard.test',
    finalized_at: '2026-12-28T10:30:00Z',
    finalized_by: 'maya@spicecourtyard.test',
    voided_at: null,
    voided_by: null,
    void_reason: null,
    created_at: '2026-12-28T10:30:00Z',
    updated_at: '2026-12-28T10:30:00Z',
    payments: [],
    refunds: [],
  };
}

async function assertZeroCarbon(page: Page) {
  const hasCarbon = await page.evaluate(() => {
    for (const sheet of Array.from(document.styleSheets)) {
      try {
        if (Array.from(sheet.cssRules).some((r) => r.cssText.includes('.cds--'))) return true;
      } catch {
        // cross-origin
      }
    }
    return false;
  });
  expect(hasCarbon).toBe(false);
}

test('Offline payment recording: split tender (Cash/UPI/Card), validation, idempotency, Billing dashboard & Receipt', async ({
  page,
}) => {
  fs.mkdirSync(screenshotDir, { recursive: true });

  const bills: MockBill[] = [];
  const paymentPosts: Array<Record<string, unknown>> = [];
  let failNextPayment = false;
  const seenKeys = new Set<string>();

  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'owner-bill-token'));

  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    const method = req.method();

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
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([restaurant]),
      });
    }
    if (pathname.endsWith('/menus')) {
      return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    }
    if (pathname.endsWith('/orders/stream')) {
      const b = bills[0];
      const order = {
        id: 'ord-1',
        restaurant_id: restaurant.id,
        order_number: 'ORD-0042',
        table_number: 'Table 7',
        status: 'kitchen_completed',
        is_active: true,
        version: 2,
        currency: 'INR',
        total_minor: 95238,
        created_at: '2026-12-28T10:15:00Z',
        updated_at: '2026-12-28T10:28:00Z',
        bill_id: b?.id ?? null,
        bill_number: b?.bill_number ?? null,
        bill_status: b?.status ?? null,
        bill_grand_total_minor: b?.grand_total_minor ?? null,
        bill_paid_minor: b?.paid_minor ?? 0,
        items: [
          {
            id: 'oi-1',
            item_id: 'paneer',
            item_name: 'Smoked Paneer Tikka',
            quantity: 2,
            unit_price_minor: 35000,
            line_total_minor: 70000,
            addon_labels: ['Mint Chutney'],
            combo_labels: [],
            status: 'completed',
            created_at: '2026-12-28T10:15:00Z',
            updated_at: '2026-12-28T10:25:00Z',
          },
        ],
      };
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: `event: snapshot\ndata: ${JSON.stringify({ orders: [order] })}\n\n`,
      });
    }
    if (pathname.endsWith('/orders')) {
      const b = bills[0];
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          {
            id: 'ord-1',
            restaurant_id: restaurant.id,
            order_number: 'ORD-0042',
            table_number: 'Table 7',
            status: 'kitchen_completed',
            is_active: true,
            version: 2,
            currency: 'INR',
            total_minor: 95238,
            created_at: '2026-12-28T10:15:00Z',
            updated_at: '2026-12-28T10:28:00Z',
            bill_id: b?.id ?? null,
            bill_number: b?.bill_number ?? null,
            bill_status: b?.status ?? null,
            bill_grand_total_minor: b?.grand_total_minor ?? null,
            bill_paid_minor: b?.paid_minor ?? 0,
            items: [
              {
                id: 'oi-1',
                item_id: 'paneer',
                item_name: 'Smoked Paneer Tikka',
                quantity: 2,
                unit_price_minor: 35000,
                line_total_minor: 70000,
                addon_labels: ['Mint Chutney'],
                combo_labels: [],
                status: 'completed',
                created_at: '2026-12-28T10:15:00Z',
                updated_at: '2026-12-28T10:25:00Z',
              },
            ],
          },
        ]),
      });
    }
    if (pathname.endsWith('/orders/ord-1/bill') && method === 'POST') {
      if (bills.length === 0) bills.push(makeInitialBill());
      return route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify(bills[0]),
      });
    }
    if (pathname.endsWith('/bills/bill-1/payments') && method === 'POST') {
      if (failNextPayment) {
        failNextPayment = false;
        return route.fulfill({
          status: 409,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'Simulated conflict — please retry.' }),
        });
      }
      const body = req.postDataJSON() as {
        method: string;
        amount_minor: number;
        reference_code?: string | null;
        notes?: string | null;
        client_request_id?: string;
      };
      paymentPosts.push(body);
      const reqId = body.client_request_id ?? req.headers()['idempotency-key'] ?? '';
      const bill = bills[0];
      if (!seenKeys.has(reqId)) {
        seenKeys.add(reqId);
        bill.payments.push({
          id: `pay-${bill.payments.length + 1}`,
          restaurant_id: restaurant.id,
          bill_id: bill.id,
          method: body.method,
          status: 'recorded',
          amount_minor: body.amount_minor,
          refunded_amount_minor: 0,
          refundable_minor: body.amount_minor,
          reference_code: body.reference_code ?? null,
          notes: body.notes ?? null,
          recorded_by: 'owner-1',
          recorded_by_email: 'maya@spicecourtyard.test',
          recorded_at: '2026-12-28T10:35:00Z',
          updated_at: '2026-12-28T10:35:00Z',
        });
        bill.paid_minor = bill.payments.reduce((s, p) => s + p.amount_minor, 0);
        bill.outstanding_minor = Math.max(0, bill.grand_total_minor - bill.paid_minor);
        bill.status =
          bill.paid_minor >= bill.grand_total_minor ? 'paid' : bill.paid_minor > 0 ? 'partially_paid' : 'finalized';
        bill.version += 1;
      }
      return route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify(bill),
      });
    }
    if (pathname.endsWith('/bills/bill-1')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(bills[0]),
      });
    }
    if (pathname.endsWith('/bills')) {
      const mFilter = url.searchParams.get('method');
      const sFilter = url.searchParams.get('status');
      const filtered = bills.filter((b) => {
        if (mFilter && !b.payments.some((p) => p.method === mFilter)) return false;
        if (sFilter === 'unpaid' && !['draft', 'finalized'].includes(b.status)) return false;
        if (sFilter && sFilter !== 'unpaid' && b.status !== sFilter) return false;
        return true;
      });
      const collections: Record<string, number> = { cash: 0, upi_offline: 0, card_pos: 0, other: 0 };
      let totalColl = 0;
      for (const b of filtered) {
        for (const p of b.payments) {
          collections[p.method] = (collections[p.method] ?? 0) + p.amount_minor;
          totalColl += p.amount_minor;
        }
      }
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          summary: {
            total_bills: filtered.length,
            paid_bills: filtered.filter((b) => b.status === 'paid').length,
            partially_paid_bills: filtered.filter((b) => b.status === 'partially_paid').length,
            unpaid_bills: filtered.filter((b) => b.status === 'finalized').length,
            refunded_bills: filtered.filter((b) => b.status === 'refunded').length,
            total_collections_minor: totalColl,
            collections_by_method: collections,
          },
          bills: filtered,
        }),
      });
    }
    if (pathname.endsWith('/billing-config')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          restaurant_id: restaurant.id,
          legal_name: 'Spice Courtyard Hospitality LLP',
          gstin: '29ABCDE1234F1Z5',
          tax_inclusive: false,
          tax_components: [
            { name: 'CGST', bps: 250 },
            { name: 'SGST', bps: 250 },
          ],
          service_charge_bps: 0,
          invoice_prefix: 'INV',
          receipt_header: 'Tax Invoice',
          receipt_footer: 'Thank you for dining with us!',
        }),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });

  // 1. Check empty state on /dashboard/billing first
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/billing');
  await expect(page.getByRole('heading', { name: 'Billing & Payments' })).toBeVisible();
  await expect(page.getByText('No bills recorded in this period')).toBeVisible();
  await assertZeroCarbon(page);

  // 2. Open /dashboard/orders -> Generate Bill -> Record Payment flow
  await page.goto('/dashboard/orders');
  await expect(page.getByRole('heading', { name: 'Live orders' })).toBeVisible();
  await assertZeroCarbon(page);
  await page.getByRole('button', { name: 'Generate Bill' }).click();
  await expect(page.getByRole('dialog', { name: 'INV-0001' })).toBeVisible();
  await page.getByRole('button', { name: 'Close dialog' }).click();
  await page.screenshot({ path: path.join(screenshotDir, 'orders-panel-billing-1440.png'), fullPage: true });

  // 3. Payment 1: Cash ₹300 (no reference) — test amount validation first & failed API error
  await page.getByRole('button', { name: 'Record Payment' }).click();
  await page.locator('#payment-amount').fill('1500');
  await page.getByRole('button', { name: 'Review Payment' }).click();
  await expect(page.getByText(/exceeds outstanding balance/i)).toBeVisible();

  await page.locator('#payment-amount').fill('300');
  await page.getByRole('button', { name: 'Review Payment' }).click();
  await expect(page.getByTestId('payment-confirmation-step')).toContainText('Cash');
  await expect(page.getByTestId('payment-confirmation-step')).toContainText('₹300');
  await expect(page.getByTestId('payment-confirmation-step')).toContainText('₹700');

  // Verify failed API shows inline error cleanly
  failNextPayment = true;
  await page.getByRole('button', { name: 'Confirm & Record Payment' }).click();
  await expect(page.getByText(/Simulated conflict/i)).toBeVisible();

  // Retry cleanly with double-click protection -> only 1 POST sent for Cash
  await page.getByRole('button', { name: 'Review Payment' }).click();
  const confirmBtn = page.getByRole('button', { name: 'Confirm & Record Payment' });
  await confirmBtn.dblclick();
  await expect(page.getByRole('dialog', { name: 'INV-0001' })).toBeVisible();
  await expect(page.getByTestId('payment-history-heading').or(page.getByRole('heading', { name: 'Payment history' }))).toBeVisible();
  await expect(page.getByRole('dialog').getByText('Cash')).toBeVisible();
  await expect(page.getByRole('dialog').getByText('Partially Paid')).toBeVisible();

  // 4. Payment 2: UPI ₹500 with UTR & manual verification reminder
  await page.getByRole('dialog').getByRole('button', { name: 'Record Payment' }).click();
  await page.getByTestId('payment-method-upi_offline').click();
  await expect(page.getByText(/does not automatically verify offline UPI transactions/i)).toBeVisible();
  await page.locator('#payment-amount').fill('500');
  await page.locator('#payment-reference').fill('UTR123456789');
  await page.locator('#payment-notes').fill('Verified in merchant UPI app');
  await page.screenshot({ path: path.join(screenshotDir, 'record-payment-upi-1440.png') });
  await page.getByRole('button', { name: 'Review Payment' }).click();
  await expect(page.getByTestId('payment-confirmation-step')).toContainText('UPI');
  await expect(page.getByTestId('payment-confirmation-step')).toContainText('UTR123456789');
  await expect(page.getByTestId('payment-confirmation-step')).toContainText('₹200');
  await page.screenshot({ path: path.join(screenshotDir, 'payment-confirm-1440.png') });
  await page.getByRole('button', { name: 'Confirm & Record Payment' }).click();
  await expect(page.getByRole('dialog').getByText('UTR123456789')).toBeVisible();

  // 5. Payment 3: Card ₹200 with POS ref -> Bill becomes Paid
  await page.getByRole('dialog').getByRole('button', { name: 'Record Payment' }).click();
  await page.getByTestId('payment-method-card_pos').click();
  await page.locator('#payment-reference').fill('POS-TRANSACTION-123');
  await page.getByRole('button', { name: 'Review Payment' }).click();
  await page.getByRole('button', { name: 'Confirm & Record Payment' }).click();
  await expect(page.getByRole('dialog').getByText('POS-TRANSACTION-123')).toBeVisible();
  await expect(page.getByRole('dialog').getByText('Paid', { exact: true })).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, 'payment-history-split-1440.png') });

  // Confirm double-click did NOT create duplicate Cash payment (3 total recorded payments)
  expect(paymentPosts.length).toBe(3);

  // 6. Receipt modal shows frozen GSTIN + all 3 split payments
  await page.getByRole('dialog').getByRole('button', { name: 'View / Print Receipt' }).click();
  const receipt = page.getByTestId('printable-receipt');
  await expect(receipt).toBeVisible();
  await expect(receipt).toContainText('GSTIN: 29ABCDE1234F1Z5');
  await expect(receipt).toContainText('CGST (2.5%)');
  await expect(receipt).toContainText('UTR123456789');
  await expect(receipt).toContainText('POS-TRANSACTION-123');
  await expect(receipt).toContainText('₹1,000.00');
  await page.screenshot({ path: path.join(screenshotDir, 'receipt-modal-1440.png') });
  await page.getByRole('button', { name: 'Close receipt' }).click();

  // 7. Billing dashboard shows real KPIs, method collections & filters at 1440 and 390
  await page.goto('/dashboard/billing');
  await expect(page.getByTestId('billing-total-collections')).toHaveText('₹1000');
  await expect(page.getByTestId('billing-row-INV-0001')).toBeVisible();
  await assertZeroCarbon(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440);
  await page.screenshot({ path: path.join(screenshotDir, 'billing-dashboard-1440.png'), fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: path.join(screenshotDir, 'billing-dashboard-390.png'), fullPage: true });
});
