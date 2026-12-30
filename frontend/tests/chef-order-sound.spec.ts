import { expect, test } from '@playwright/test';

test.use({ serviceWorkers: 'block' });

const restaurant = { id: 'rest-k12-a', name: 'Spice Courtyard', slug: 'spice-courtyard' };

function chefOrder(id: string, orderNumber: string, status = 'placed') {
  return {
    id,
    restaurant_id: restaurant.id,
    order_number: orderNumber,
    table_number: 'Table 7',
    status,
    is_active: true,
    customer_notes: null,
    rejection_reason: null,
    version: 1,
    created_at: '2026-12-30T10:12:00Z',
    updated_at: '2026-12-30T10:12:00Z',
    preparing_at: null,
    completed_at: null,
    rejected_at: null,
    closed_at: null,
    closed_by: null,
    items: [
      {
        id: `${id}-item-1`,
        item_id: 'masala-dosa',
        item_name: 'Ghee Roast Masala Dosa',
        quantity: 1,
        variant_label: null,
        addon_labels: [],
        combo_labels: [],
        specifications: null,
        status: 'pending',
        created_at: '2026-12-30T10:12:00Z',
        updated_at: '2026-12-30T10:12:00Z',
      },
    ],
  };
}

const existingOrder = chefOrder('ord-k12-1', 'ORD-0042', 'preparing');
const newOrder = chefOrder('ord-k12-2', 'ORD-0043');
const updatedOnlyOrder = chefOrder('ord-k12-3', 'ORD-0044', 'preparing');

test('K12: kitchen chimes once per new order_created, tap-to-enable, mute persists', async ({
  page,
}) => {
  // Mock AudioContext: starts suspended (browser autoplay policy), counts
  // oscillator starts so the test can assert chimes (2 tones per chime).
  await page.addInitScript(() => {
    sessionStorage.setItem('palate_access_token', 'km-fixture-token');
    const w = window as unknown as { __chimeOscillators: number };
    w.__chimeOscillators = 0;
    class MockAudioContext {
      state = 'suspended';
      currentTime = 0;
      destination = {};
      async resume() {
        this.state = 'running';
      }
      createOscillator() {
        return {
          type: 'sine',
          frequency: { setValueAtTime: () => undefined },
          connect: () => undefined,
          start: () => {
            w.__chimeOscillators += 1;
          },
          stop: () => undefined,
        };
      }
      createGain() {
        return {
          gain: {
            setValueAtTime: () => undefined,
            exponentialRampToValueAtTime: () => undefined,
          },
          connect: () => undefined,
        };
      }
    }
    (window as unknown as { AudioContext: unknown }).AudioContext = MockAudioContext;
  });

  let streamRequests = 0;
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
        body: JSON.stringify([restaurant]),
      });
    }
    if (pathname.endsWith('/orders/stream')) {
      streamRequests += 1;
      if (streamRequests === 1) {
        // Hold the first stream open briefly so the test can tap-to-enable
        // sound before any new-order event arrives. Snapshot only: no chime.
        await new Promise((resolve) => setTimeout(resolve, 2_000));
        return route.fulfill({
          status: 200,
          contentType: 'text/event-stream',
          body: `event: snapshot\ndata: ${JSON.stringify({ orders: [existingOrder] })}\n\n`,
        });
      }
      // Reconnect: snapshot catch-up + one genuinely new order, a duplicate
      // replay of it, a replay of the known order, and an order_updated for
      // an unseen id. Exactly one chime (2 oscillators) must play.
      const body = [
        `event: snapshot\ndata: ${JSON.stringify({ orders: [existingOrder] })}`,
        `event: order_created\ndata: ${JSON.stringify({ order: newOrder })}`,
        `event: order_created\ndata: ${JSON.stringify({ order: newOrder })}`,
        `event: order_created\ndata: ${JSON.stringify({ order: existingOrder })}`,
        `event: order_updated\ndata: ${JSON.stringify({ order: updatedOnlyOrder })}`,
        '',
      ].join('\n\n');
      return route.fulfill({ status: 200, contentType: 'text/event-stream', body });
    }
    if (pathname.endsWith('/orders')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([existingOrder]),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });

  const oscillatorCount = () =>
    page.evaluate(
      () => (window as unknown as { __chimeOscillators: number }).__chimeOscillators
    );

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/chef');
  await expect(page.getByRole('heading', { name: 'Kitchen Orders' })).toBeVisible();
  await expect(page.getByTestId('chef-order-ORD-0042')).toBeVisible();

  // Enabled by default but locked until a gesture: tap-to-enable state.
  const toggle = page.getByTestId('kitchen-sound-toggle');
  await expect(toggle).toContainText('Tap to enable sound');
  expect(await oscillatorCount()).toBe(0);

  // Tap unlocks audio and plays one confirmation chime (2 tones).
  await toggle.click();
  await expect(toggle).toContainText('Sound on');
  await expect.poll(oscillatorCount).toBe(2);

  // New order arrives over SSE: exactly one more chime despite duplicate
  // order_created, known-order replay, snapshot and order_updated events.
  await expect(page.getByTestId('chef-order-ORD-0043')).toBeVisible({ timeout: 15_000 });
  await expect.poll(oscillatorCount).toBe(4);
  await page.waitForTimeout(500);
  expect(await oscillatorCount()).toBe(4);

  // Mute persists via localStorage palate.kitchen.sound.
  await toggle.click();
  await expect(toggle).toContainText('Sound off');
  expect(await page.evaluate(() => localStorage.getItem('palate.kitchen.sound'))).toBe('off');

  await page.reload();
  await expect(page.getByRole('heading', { name: 'Kitchen Orders' })).toBeVisible();
  await expect(page.getByTestId('kitchen-sound-toggle')).toContainText('Sound off');
});
