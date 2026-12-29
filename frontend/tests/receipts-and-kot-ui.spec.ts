import { expect, test, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/v1-screenshots');
test.use({ serviceWorkers: 'block' });

const restaurant = {
  id: 'rest-rec-1',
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
  cuisine_types: ['Coastal Indian'],
  operating_hours: {},
  branding_metadata: {},
  logo_url: null,
  cover_url: null,
  menu_publication_status: 'published',
  menu_item_count: 18,
  table_count: 8,
  active_qr_count: 8,
};

const bill = {
  id: 'bill-pos-1',
  restaurant_id: restaurant.id,
  order_id: 'ord-pos-1',
  order_number: 'ORD-0101',
  table_number: 'Table 4',
  bill_number: 'INV-0101',
  status: 'finalized',
  currency: 'INR',
  subtotal_minor: 60500,
  discount_type: 'percent',
  discount_bps: 1000,
  discount_minor: 6050,
  discount_reason: 'Opening offer',
  service_charge_minor: 2723,
  round_off_minor: -31,
  tax_breakdown: [
    { name: 'CGST', bps: 250, amount_minor: 1429 },
    { name: 'SGST', bps: 250, amount_minor: 1429 },
  ],
  tax_total_minor: 2858,
  grand_total_minor: 60000,
  paid_minor: 0,
  refunded_minor: 0,
  outstanding_minor: 60000,
  customer_name: 'Aarav',
  split_config: {
    mode: 'equal',
    num_ways: 2,
    total_minor: 60000,
    shares: [
      { label: 'Guest 1', amount_minor: 30000, item_names: [] },
      { label: 'Guest 2', amount_minor: 30000, item_names: [] },
    ],
  },
  receipt_snapshot: {
    bill_number: 'INV-0101',
    order_id: 'ord-pos-1',
    order_number: 'ORD-0101',
    table_number: 'Table 4',
    customer_name: 'Aarav',
    currency: 'INR',
    tax_inclusive: false,
    finalized_at: '2026-12-28T13:30:00Z',
    restaurant: {
      name: restaurant.name,
      legal_name: 'Spice Courtyard Hospitality Pvt Ltd',
      slug: restaurant.slug,
      address: '14 Residency Road',
      city: 'Bengaluru',
      state: 'Karnataka',
      pin_code: '560025',
      phone: '+91 80 4123 4567',
      website: 'https://spicecourtyard.example',
      tagline: 'Coastal & Tandoor Kitchen',
      gstin: '29ABCDE1234F1Z5',
      has_logo: false,
      receipt_header: 'Tax Invoice',
      receipt_footer: 'Thank you for dining with us!',
      receipt_return_message: 'Visit again soon.',
      receipt_terms: 'Subject to Bengaluru jurisdiction.',
    },
    items: [
      {
        item_name: 'Slow-Cooked Malabar Pepper Chicken With Extra Flaky Layered Parotta',
        quantity: 2,
        unit_price_minor: 24000,
        line_total_minor: 48000,
        variant_label: 'Full',
        addon_labels: ['Extra Gravy'],
        specifications: 'Less spicy please',
      },
      {
        item_name: 'Fresh Lime Soda',
        quantity: 1,
        unit_price_minor: 12500,
        line_total_minor: 12500,
        variant_label: 'Sweet & Salted',
      },
    ],
    subtotal_minor: 60500,
    discount_minor: 6050,
    discount_reason: 'Opening offer',
    service_charge_minor: 2723,
    round_off_minor: -31,
    tax_breakdown: [
      { name: 'CGST', bps: 250, amount_minor: 1429 },
      { name: 'SGST', bps: 250, amount_minor: 1429 },
    ],
    tax_total_minor: 2858,
    grand_total_minor: 60000,
  },
  version: 1,
  created_by: 'owner@spicecourtyard.example',
  finalized_at: '2026-12-28T13:30:00Z',
  finalized_by: 'owner@spicecourtyard.example',
  created_at: '2026-12-28T13:30:00Z',
  updated_at: '2026-12-28T13:30:00Z',
  payments: [],
  refunds: [],
};

async function setupMocks(page: Page) {
  await page.addInitScript(() => {
    window.sessionStorage.setItem('palate_access_token', 'tok-owner-test');
    window.localStorage.setItem('palate_active_restaurant_id', 'rest-rec-1');
  });

  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const p = url.pathname;
    if (p === '/api/v1/auth/mode') {
      return route.fulfill({ json: { mode: 'development', dev_auth_enabled: true, google_oauth_ready: false } });
    }
    if (p === '/api/v1/auth/me') {
      return route.fulfill({ json: { id: 'u-1', email: 'owner@spicecourtyard.example', full_name: 'Suraj', account_role: 'standard' } });
    }
    if (p === '/api/v1/restaurants') {
      return route.fulfill({ json: [restaurant] });
    }
    if (p === `/api/v1/restaurants/${restaurant.id}/billing-config`) {
      return route.fulfill({
        json: {
          restaurant_id: restaurant.id,
          legal_name: 'Spice Courtyard Hospitality Pvt Ltd',
          gstin: '29ABCDE1234F1Z5',
          state: 'Karnataka',
          pin_code: '560025',
          tagline: 'Coastal & Tandoor Kitchen',
          show_gstin: true,
          tax_inclusive: false,
          tax_components: [
            { name: 'CGST', bps: 250 },
            { name: 'SGST', bps: 250 },
          ],
          service_charge_bps: 500,
          rounding_mode: 'nearest_rupee',
          invoice_prefix: 'INV',
          receipt_header: 'Tax Invoice',
          receipt_footer: 'Thank you for dining with us!',
          receipt_terms: 'Subject to Bengaluru jurisdiction.',
          receipt_return_message: 'Visit again soon.',
          kot_header: 'MAIN KITCHEN · NO PRICES',
          show_receipt_qr: false,
          paper_width_mm: 80,
        },
      });
    }
    if (p === `/api/v1/restaurants/${restaurant.id}/bills`) {
      return route.fulfill({
        json: {
          summary: {
            total_bills: 1,
            paid_bills: 0,
            partially_paid_bills: 0,
            unpaid_bills: 1,
            refunded_bills: 0,
            total_collections_minor: 0,
            collections_by_method: { cash: 0, upi_offline: 0, card_pos: 0, other: 0 },
          },
          bills: [bill],
        },
      });
    }
    if (p.endsWith('/receipt.pdf')) {
      return route.fulfill({ contentType: 'application/pdf', body: Buffer.from('%PDF-1.4\n%%EOF') });
    }
    return route.fulfill({ json: [] });
  });
}

test('POS receipt modal, paper sizes, split summary, and Receipt & KOT templates tab', async ({ page }) => {
  fs.mkdirSync(screenshotDir, { recursive: true });
  await setupMocks(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/billing');

  await expect(page.getByText('INV-0101')).toBeVisible();
  await page.getByRole('button', { name: /^Receipt$/ }).click();
  const receipt = page.getByTestId('printable-receipt');
  await expect(receipt).toBeVisible();
  await expect(receipt).toContainText('Spice Courtyard Hospitality Pvt Ltd');
  await expect(receipt).toContainText('29ABCDE1234F1Z5');
  await expect(receipt).toContainText('Slow-Cooked Malabar Pepper Chicken');
  await expect(receipt).toContainText('₹600.00');
  await expect(receipt).toContainText('Status: Bill Finalized');
  await expect(receipt).not.toContainText('Payments Received');
  await page.screenshot({ path: path.join(screenshotDir, 'pos-receipt-80mm-1440.png') });

  await page.getByRole('button', { name: 'a4' }).click();
  await expect(receipt).toHaveAttribute('data-print-paper', 'a4');
  await page.screenshot({ path: path.join(screenshotDir, 'pos-receipt-a4-1440.png') });

  await page.getByRole('button', { name: 'Close receipt' }).click();
  await page.getByRole('tab', { name: /Receipt & KOT Templates/i }).click();
  await expect(page.getByText('Live POS Receipt Preview')).toBeVisible();
  await expect(page.getByText('KOT Preview (Price-Free)')).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, 'billing-templates-1440.png'), fullPage: true });
});

test('Kitchen Order Ticket modal is strictly price-free on /chef KDS', async ({ page }) => {
  fs.mkdirSync(screenshotDir, { recursive: true });
  await page.addInitScript(() => {
    window.sessionStorage.setItem('palate_access_token', 'tok-chef-test');
  });
  await page.route('**/api/v1/**', async (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p === '/api/v1/auth/mode') {
      return route.fulfill({ json: { mode: 'development', dev_auth_enabled: true, google_oauth_ready: false } });
    }
    if (p === '/api/v1/auth/me') {
      return route.fulfill({ json: { id: 'chef-1', email: 'km@spicecourtyard.example', full_name: 'Chef Ravi', account_role: 'chef' } });
    }
    if (p === '/api/v1/chef/restaurants') {
      return route.fulfill({ json: [{ id: restaurant.id, name: restaurant.name, slug: restaurant.slug }] });
    }
    if (p.endsWith('/orders/stream')) {
      return route.fulfill({ status: 200, contentType: 'text/event-stream', body: ': keepalive\n\n' });
    }
    if (p.endsWith('/orders')) {
      return route.fulfill({
        json: [
          {
            id: 'ord-kds-1',
            restaurant_id: restaurant.id,
            order_number: 'ORD-0205',
            table_number: 'Table 4',
            status: 'placed',
            is_active: true,
            customer_notes: 'Allergy: peanuts',
            rejection_reason: null,
            version: 1,
            created_at: '2026-12-28T13:30:00Z',
            updated_at: '2026-12-28T13:30:00Z',
            items: [
              {
                id: 'oi-1',
                item_id: 'd1',
                item_name: 'Paneer Butter Masala',
                quantity: 2,
                variant_label: 'Large',
                addon_labels: ['Extra Butter'],
                combo_labels: [],
                specifications: 'No onion',
                status: 'pending',
                created_at: '2026-12-28T13:30:00Z',
                updated_at: '2026-12-28T13:30:00Z',
              },
            ],
          },
        ],
      });
    }
    if (p.endsWith('/kot.pdf')) {
      return route.fulfill({ contentType: 'application/pdf', body: Buffer.from('%PDF-1.4\n%%EOF') });
    }
    return route.fulfill({ json: [] });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/chef');
  await expect(page.getByText('ORD-0205')).toBeVisible();
  await page.getByRole('button', { name: 'Print KOT for ORD-0205' }).click();
  const kot = page.getByTestId('printable-kot');
  await expect(kot).toBeVisible();
  await expect(kot).toContainText('Paneer Butter Masala');
  await expect(kot).toContainText('Allergy: peanuts');
  await expect(kot).not.toContainText('₹');
  await expect(kot).not.toContainText('Rs.');
  await page.screenshot({ path: path.join(screenshotDir, 'kot-80mm-1440.png') });
});
