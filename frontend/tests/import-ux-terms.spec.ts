import { expect, test } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/import-ux-terms');
test.use({ serviceWorkers: 'block' });

const REST_ID = '00000000-0000-4000-8000-000000000101';
const MENU_ID = '00000000-0000-4000-8000-000000000202';
const DRAFT_REV_ID = '00000000-0000-4000-8000-000000000444';

const restaurant = {
  id: REST_ID,
  name: 'Suraj Cooks',
  slug: 'suraj-cooks',
  currency: 'INR',
  timezone: 'Asia/Kolkata',
  status: 'active',
  role: 'owner',
  description: null,
  address: null,
  city: 'Navi Mumbai',
  country: 'IN',
  phone: null,
  email: null,
  website: null,
  cuisine_types: [],
  operating_hours: {},
  branding_metadata: {},
  logo_url: null,
  cover_url: null,
  menu_publication_status: 'none',
  menu_item_count: 4,
  table_count: 3,
  active_qr_count: 3,
};

// Real MenuResponse shape; draft revision set, nothing published yet
// (the create_new CSV import end state verified live 2026-12-29).
const menu = {
  id: MENU_ID,
  restaurant_id: REST_ID,
  name: 'Main Menu',
  status: 'active',
  current_draft_revision_id: DRAFT_REV_ID,
  current_published_revision_id: null,
  created_at: '2026-12-29T00:00:00Z',
  updated_at: '2026-12-29T00:00:00Z',
};

// Real RevisionDetailResponse shape with the 4 imported test dishes.
const draftRevision = {
  id: DRAFT_REV_ID,
  menu_id: MENU_ID,
  revision_number: 1,
  parent_revision_id: null,
  content_hash: 'hash_draft_1',
  review_status: 'draft',
  change_reason: 'Menu import',
  snapshot: {
    restaurant_id: REST_ID,
    restaurant_name: 'Suraj Cooks',
    currency: 'INR',
    revision: 1,
    extraction_complete: true,
    categories: [
      {
        category_id: 'test_starters',
        original_name: 'Test Starters',
        normalised_name: 'test starters',
        items: [
          {
            item_id: 'paneer_tikka',
            original_name: 'PR23 Test Paneer Tikka',
            normalised_name: 'pr23 test paneer tikka',
            base_price: '249.00',
            dietary_type: 'veg',
            availability: 'available',
            is_archived: false,
          },
        ],
        subcategories: [],
      },
      {
        category_id: 'test_mains',
        original_name: 'Test Mains',
        normalised_name: 'test mains',
        items: [
          {
            item_id: 'veg_biryani',
            original_name: 'PR23 Test Veg Biryani',
            normalised_name: 'pr23 test veg biryani',
            base_price: '299.00',
            dietary_type: 'veg',
            availability: 'available',
            is_archived: false,
          },
          {
            item_id: 'masala_chai',
            original_name: 'PR23 Test Masala Chai',
            normalised_name: 'pr23 test masala chai',
            base_price: '99.00',
            dietary_type: 'veg',
            availability: 'available',
            is_archived: false,
          },
          {
            item_id: 'gulab_jamun',
            original_name: 'PR23 Test Gulab Jamun',
            normalised_name: 'pr23 test gulab jamun',
            base_price: '129.00',
            dietary_type: 'veg',
            availability: 'available',
            is_archived: false,
          },
        ],
        subcategories: [],
      },
    ],
  },
};

test.beforeAll(() => {
  fs.mkdirSync(screenshotDir, { recursive: true });
});

async function mockDashboardApi(page: import('@playwright/test').Page) {
  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'local-test-token'));
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url());
    const pathname = url.pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

    if (pathname === '/api/v1/auth/mode') {
      return json({ mode: 'live', dev_auth_enabled: false, google_oauth_ready: true });
    }
    if (pathname === '/api/v1/auth/me') {
      return json({
        id: 'user-owner',
        email: 'owner@palate.local',
        full_name: 'Owner User',
        is_active: true,
      });
    }
    if (pathname === '/api/v1/restaurants') return json([restaurant]);
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus`) return json([menu]);
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/draft`) {
      return json(draftRevision);
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/change-sets`) {
      return json([]);
    }
    return json([]);
  });
}

test('Review explains create_new import draft instead of bare empty state', async ({ page }) => {
  await mockDashboardApi(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/review');

  await expect(page.getByText('Your imported menu is in draft')).toBeVisible();
  await expect(page.getByText(/4 dishes/)).toBeVisible();
  await expect(page.getByText('Nothing waiting for review')).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Review draft menu' })).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, '01-review-draft-state.png') });

  await page.getByRole('link', { name: 'Review draft menu' }).click();
  await expect(page).toHaveURL(/\/dashboard\/menu$/);
  await expect(page.getByText('PR23 Test Paneer Tikka').first()).toBeVisible();
  await expect(page.getByText('All dishes')).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, '02-menu-imported-dishes.png') });
});

test('Sign-up terms checkbox gates Create account and Google', async ({ page }) => {
  await page.route('**/api/v1/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname === '/api/v1/auth/mode') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ mode: 'live', dev_auth_enabled: false, google_oauth_ready: true }),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
  });

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/login?tab=register');

  const createBtn = page.getByRole('button', { name: 'Create account' });
  const googleBtn = page.getByRole('button', { name: /Continue with Google/i });
  const terms = page.getByLabel(/I agree to the Terms and Privacy Policy/i);

  await expect(terms).toBeVisible();
  await expect(terms).not.toBeChecked();
  await expect(createBtn).toBeDisabled();
  await expect(googleBtn).toBeDisabled();
  await expect(page.getByText(/Please agree to continue/i)).toBeVisible();
  await expect(page.getByRole('link', { name: 'Privacy Policy' }).first()).toHaveAttribute(
    'href',
    '/privacy'
  );
  await page.screenshot({ path: path.join(screenshotDir, '03-register-terms-unchecked.png') });

  await terms.check();
  await expect(createBtn).toBeEnabled();
  await expect(googleBtn).toBeEnabled();
  await page.screenshot({ path: path.join(screenshotDir, '04-register-terms-checked.png') });

  // Sign-in tab is not gated by the checkbox.
  await page.getByRole('tab', { name: 'Sign in' }).click();
  await expect(page.getByRole('button', { name: /Continue with Google/i })).toBeEnabled();
});
