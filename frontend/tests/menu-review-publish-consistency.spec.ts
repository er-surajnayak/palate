import { expect, test } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/branch-b-screenshots');
test.use({ serviceWorkers: 'block' });

const REST_ID = '00000000-0000-4000-8000-000000000222';
const MENU_ID = '00000000-0000-4000-8000-000000000333';
const DRAFT_REV_ID = '00000000-0000-4000-8000-000000000444';
const PUB_REV_ID = '00000000-0000-4000-8000-000000000445';
const REVIEWED_REV_ID = '00000000-0000-4000-8000-000000000446';
const CS_ID = '00000000-0000-4000-8000-000000000777';

const restaurant = {
  id: REST_ID,
  name: 'Cafe Stories',
  slug: 'cafe-stories',
  currency: 'INR',
  timezone: 'Asia/Kolkata',
  status: 'active',
  role: 'owner',
  description: null,
  address: null,
  city: 'Bengaluru',
  country: 'IN',
  phone: null,
  email: null,
  website: null,
  cuisine_types: [],
  operating_hours: {},
  branding_metadata: {},
  logo_url: null,
  cover_url: null,
  menu_publication_status: 'published',
  menu_item_count: 3,
  table_count: 4,
  active_qr_count: 4,
};

function makeSnapshot(items: Array<{ id: string; name: string; price: string; archived?: boolean }>) {
  return {
    restaurant_id: REST_ID,
    restaurant_name: 'Cafe Stories',
    currency: 'INR',
    revision: 2,
    extraction_complete: true,
    categories: [
      {
        category_id: 'south_indian',
        original_name: 'South Indian',
        normalised_name: 'south indian',
        items: items.map((it) => ({
          item_id: it.id,
          original_name: it.name,
          normalised_name: it.name.toLowerCase(),
          base_price: it.price,
          dietary_type: 'veg',
          availability: 'available',
          is_archived: Boolean(it.archived),
        })),
        subcategories: [],
      },
    ],
  };
}

test.beforeAll(() => {
  fs.mkdirSync(screenshotDir, { recursive: true });
});

test('Review gates zero-approved apply, sends selected_existing_item_id, confirms counts, and Revisions shows active item counts + D7 parity', async ({
  page,
}) => {
  page.on('pageerror', (err) => console.error('BROWSER_PAGEERROR:', err.message));
  await page.addInitScript(() => sessionStorage.setItem('palate_access_token', 'local-test-token'));

  let currentMenu = {
    id: MENU_ID,
    restaurant_id: REST_ID,
    name: 'All Day Menu',
    status: 'active',
    current_draft_revision_id: DRAFT_REV_ID,
    current_published_revision_id: PUB_REV_ID,
    created_at: '2026-12-26T00:00:00Z',
    updated_at: '2026-12-26T00:00:00Z',
  };

  let csRecord = {
    id: CS_ID,
    restaurant_id: REST_ID,
    menu_id: MENU_ID,
    base_revision_number: 1,
    base_content_hash: 'hash_base',
    mode: 'merge_update',
    applied: false,
    resulting_revision_id: null as string | null,
    change_set: {
      change_set_id: CS_ID,
      restaurant_id: REST_ID,
      menu_id: MENU_ID,
      base_revision: 1,
      base_content_hash: 'hash_base',
      mode: 'merge_update',
      applied: false,
      changes: [
        {
          change_id: 'chg-1',
          change_type: 'new_item',
          target_category_name: 'South Indian',
          approval_status: 'pending',
          proposed_item: { item_id: 'masala_dosa', original_name: 'Masala Dosa', base_price: '80.00' },
          field_changes: [],
          candidate_item_ids: [],
          resolution_action: null as string | null,
        },
        {
          change_id: 'chg-2',
          change_type: 'new_item',
          target_category_name: 'Beverages',
          approval_status: 'pending',
          proposed_item: { item_id: 'cold_coffee', original_name: 'Cold Coffee', base_price: '90.00' },
          field_changes: [],
          candidate_item_ids: [],
          resolution_action: null as string | null,
        },
        {
          change_id: 'chg-3',
          change_type: 'ambiguous_match',
          target_category_name: 'South Indian',
          approval_status: 'pending',
          proposed_item: { item_id: 'idli_dup', original_name: 'Idli (2 pcs)', base_price: '40.00' },
          field_changes: [],
          candidate_item_ids: ['existing_idli_1'],
          resolution_action: null as string | null,
        },
      ],
    },
  };

  let resolvePayload: Record<string, unknown> | null = null;
  let applyCalled = false;
  let syncCalled = false;
  let publishCalled = false;

  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url());
    const pathname = url.pathname;
    const method = route.request().method();

    if (pathname === '/api/v1/auth/mode') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ mode: 'development', dev_auth_enabled: true, google_oauth_ready: false }) });
    }
    if (pathname === '/api/v1/auth/me') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ id: 'user-1', email: 'owner@cafestories.local', full_name: 'Cafe Owner', is_active: true }) });
    }
    if (pathname === '/api/v1/restaurants' && method === 'GET') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([restaurant]) });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus` && method === 'GET') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([currentMenu]) });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/change-sets` && method === 'GET') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([csRecord]) });
    }
    if (pathname.endsWith('/changes/chg-3/resolve') && method === 'POST') {
      resolvePayload = route.request().postDataJSON() as Record<string, unknown>;
      csRecord = {
        ...csRecord,
        change_set: {
          ...csRecord.change_set,
          changes: csRecord.change_set.changes.map((c) =>
            c.change_id === 'chg-3' ? { ...c, resolution_action: 'select_existing' } : c
          ),
        },
      };
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(csRecord) });
    }
    if (pathname.endsWith('/approve-all') && method === 'POST') {
      csRecord = {
        ...csRecord,
        change_set: {
          ...csRecord.change_set,
          changes: csRecord.change_set.changes.map((c) => ({ ...c, approval_status: 'approved' })),
        },
      };
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(csRecord) });
    }
    if (pathname.endsWith(`/change-sets/${CS_ID}/apply`) && method === 'POST') {
      applyCalled = true;
      csRecord = { ...csRecord, applied: true, resulting_revision_id: DRAFT_REV_ID };
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: DRAFT_REV_ID,
          menu_id: MENU_ID,
          revision_number: 2,
          parent_revision_id: PUB_REV_ID,
          content_hash: 'hash_draft',
          review_status: 'draft',
          change_reason: 'Applied CSV import',
          created_at: '2026-12-28T09:00:00Z',
        }),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/revisions` && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          {
            id: DRAFT_REV_ID,
            menu_id: MENU_ID,
            revision_number: 2,
            parent_revision_id: PUB_REV_ID,
            content_hash: 'hash_draft',
            review_status: 'draft',
            change_reason: 'CSV import applied',
            created_at: '2026-12-28T09:05:00Z',
          },
          {
            id: PUB_REV_ID,
            menu_id: MENU_ID,
            revision_number: 1,
            parent_revision_id: null,
            content_hash: 'hash_pub',
            review_status: 'reviewed',
            change_reason: 'Initial menu',
            created_at: '2026-12-27T09:00:00Z',
          },
        ]),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/draft` && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: DRAFT_REV_ID,
          menu_id: MENU_ID,
          revision_number: 2,
          parent_revision_id: PUB_REV_ID,
          content_hash: 'hash_draft',
          review_status: 'draft',
          change_reason: 'CSV import applied',
          created_at: '2026-12-28T09:05:00Z',
          snapshot: makeSnapshot([
            { id: 'curd', name: 'Curd', price: '5.00' },
            { id: 'masala_dosa', name: 'Masala Dosa', price: '80.00' },
            { id: 'cold_coffee', name: 'Cold Coffee', price: '90.00' },
            { id: 'old_item', name: 'Old Seasonal', price: '50.00', archived: true },
          ]),
        }),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/published` && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: PUB_REV_ID,
          menu_id: MENU_ID,
          revision_number: 1,
          parent_revision_id: null,
          content_hash: 'hash_pub',
          review_status: 'reviewed',
          change_reason: 'Initial menu',
          created_at: '2026-12-27T09:00:00Z',
          snapshot: makeSnapshot([{ id: 'curd', name: 'Curd', price: '5.00' }]),
        }),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/embedding-status` && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ status: 'synced', total_items: 1, valid_items: 1, missing_items: 0, stale_items: 0 }),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/embedding-sync` && method === 'POST') {
      syncCalled = true;
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'synced' }) });
    }
    if (pathname.endsWith(`/revisions/${DRAFT_REV_ID}/review`) && method === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: REVIEWED_REV_ID,
          menu_id: MENU_ID,
          revision_number: 2,
          parent_revision_id: DRAFT_REV_ID,
          content_hash: 'hash_draft',
          review_status: 'reviewed',
          change_reason: 'Reviewed for publish',
          created_at: '2026-12-28T09:06:00Z',
        }),
      });
    }
    if (pathname.endsWith(`/revisions/${REVIEWED_REV_ID}/publish`) && method === 'POST') {
      publishCalled = true;
      currentMenu = { ...currentMenu, current_published_revision_id: REVIEWED_REV_ID };
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(currentMenu) });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({}) });
  });

  // 1. Review page: conflict warning + disabled Apply button
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/review');
  await expect(page.getByRole('heading', { name: 'Review changes' })).toBeVisible();
  await expect(page.getByText(/Resolve 1 conflict before applying/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Add 0 approved to draft' })).toBeDisabled();

  await page.screenshot({ path: path.join(screenshotDir, 'review-1440.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(screenshotDir, 'review-390.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 1440, height: 900 });

  // Resolve conflict -> must send selected_existing_item_id (NOT existing_item_id)
  await page.getByRole('button', { name: 'Use existing' }).click();
  await expect(page.getByText('No changes approved yet')).toBeVisible();
  expect(resolvePayload).toEqual({
    action: 'select_existing',
    selected_existing_item_id: 'existing_idli_1',
  });

  // Approve all -> Apply button enabled with exact count -> confirmation modal -> apply
  await page.getByRole('button', { name: 'Approve all' }).click();
  await expect(page.getByRole('button', { name: 'Add 3 approved to draft' })).toBeEnabled();
  await page.getByRole('button', { name: 'Add 3 approved to draft' }).click();
  const applyDialog = page.getByRole('dialog', { name: 'Confirm apply changes' });
  await expect(applyDialog).toBeVisible();
  await expect(applyDialog.getByText(/Apply 3 approved changes to draft/)).toBeVisible();
  await applyDialog.getByRole('button', { name: 'Apply 3' }).click();
  await expect(page.getByText('Approved changes applied to draft')).toBeVisible();
  expect(applyCalled).toBe(true);

  // 2. Revisions page: active item counts (archived excluded) + D7 parity + publish
  await page.goto('/dashboard/revisions');
  await expect(page.getByRole('heading', { name: 'Publish & History' })).toBeVisible();
  await expect(page.getByText('Draft: Revision 2 · 3 items')).toBeVisible();
  await expect(page.getByText('Live: Revision 1 · 1 item')).toBeVisible();
  await expect(page.getByText('AI search index: 1/1 synced')).toBeVisible();
  await expect(page.getByText('Published', { exact: true })).toBeVisible();

  await page.screenshot({ path: path.join(screenshotDir, 'revisions-1440.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(screenshotDir, 'revisions-390.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 1440, height: 900 });

  await page.getByRole('button', { name: 'Sync search index' }).click();
  await expect(page.getByText('AI search index synced')).toBeVisible();
  expect(syncCalled).toBe(true);

  await page.getByRole('button', { name: 'Approve & Publish Draft' }).click();
  const pubDialog = page.getByRole('dialog', { name: 'Confirm publish' });
  await expect(pubDialog.getByText(/Revision 2 \(3 items\)/)).toBeVisible();
  await pubDialog.getByRole('button', { name: 'Confirm & Publish' }).click();
  await expect(page.getByText('Menu published')).toBeVisible();
  expect(publishCalled).toBe(true);
});
