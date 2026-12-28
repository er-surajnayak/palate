import { expect, test, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/branch-a-screenshots');
test.use({ serviceWorkers: 'block' });

const REST_ID = '00000000-0000-4000-8000-000000000222';
const MENU_ID = '00000000-0000-4000-8000-000000000333';
const SESSION_ID = '00000000-0000-4000-8000-000000000111';
const PROPOSAL_ID = 'prop_voice_1';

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
  menu_publication_status: 'draft',
  menu_item_count: 1,
  table_count: 4,
  active_qr_count: 4,
};

const menu = {
  id: MENU_ID,
  restaurant_id: REST_ID,
  name: 'All Day Menu',
  status: 'active',
  current_draft_revision_id: '00000000-0000-4000-8000-000000000444',
  current_published_revision_id: null,
  created_at: '2026-12-26T00:00:00Z',
  updated_at: '2026-12-26T00:00:00Z',
};

async function installMediaMocks(page: Page) {
  await page.addInitScript(() => {
    const win = window as unknown as Record<string, unknown>;
    win.__micScenario = 'normal';
    win.__lastConstraints = null;
    sessionStorage.setItem('palate_access_token', 'local-test-token');

    const mockDevices = [
      { kind: 'audioinput', deviceId: 'default', label: 'Default - Laptop Mic', groupId: 'g1' },
      { kind: 'audioinput', deviceId: 'communications', label: 'Communications - Laptop Mic', groupId: 'g1' },
      { kind: 'audioinput', deviceId: 'bt-headset-1', label: 'Headset (boAt Airdopes Flex 454)', groupId: 'g2' },
      { kind: 'audioinput', deviceId: 'usb-mic-1', label: 'External USB Mic', groupId: 'g3' },
    ];

    const mediaDevices = {
      enumerateDevices: async () => mockDevices,
      addEventListener: () => {},
      removeEventListener: () => {},
      getUserMedia: async (constraints: MediaStreamConstraints) => {
        win.__lastConstraints = constraints;
        const scenario = String(win.__micScenario || 'normal');
        if (scenario === 'denied') {
          throw new DOMException('Permission denied', 'NotAllowedError');
        }
        if (scenario === 'not_found') {
          throw new DOMException('Requested device not found', 'NotFoundError');
        }

        const requested =
          constraints.audio && typeof constraints.audio === 'object'
            ? (constraints.audio.deviceId as { exact?: string } | undefined)?.exact
            : undefined;
        const dev = mockDevices.find((d) => d.deviceId === requested) || mockDevices[2];

        const track: Record<string, unknown> = {
          kind: 'audio',
          readyState: 'live',
          muted: false,
          label: dev.label,
          onended: null,
          stop: () => {
            track.readyState = 'ended';
          },
          getSettings: () => ({ deviceId: dev.deviceId, sampleRate: 16000 }),
          addEventListener: () => {},
          removeEventListener: () => {},
        };

        if (scenario === 'disconnect') {
          window.setTimeout(() => {
            track.readyState = 'ended';
            if (typeof track.onended === 'function') {
              (track.onended as () => void)();
            }
          }, 80);
        }

        return {
          getTracks: () => [track],
          getAudioTracks: () => [track],
        };
      },
    };

    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: mediaDevices,
    });

    class MockMediaRecorder {
      static isTypeSupported(mime: string) {
        return mime === 'audio/webm;codecs=opus' || mime === 'audio/webm';
      }
      state: 'inactive' | 'recording' = 'inactive';
      mimeType = 'audio/webm;codecs=opus';
      ondataavailable: ((e: { data: Blob }) => void) | null = null;
      onerror: (() => void) | null = null;
      onstop: (() => void) | null = null;
      private _chunksSent = false;

      start() {
        this.state = 'recording';
        this._chunksSent = false;
      }
      requestData() {
        if (this._chunksSent) return;
        const scenario = String(win.__micScenario || 'normal');
        if (scenario !== 'empty' && this.ondataavailable) {
          this._chunksSent = true;
          this.ondataavailable({ data: new Blob(['fake-audio-bytes'], { type: this.mimeType }) });
        }
      }
      stop() {
        if (this.state === 'inactive') return;
        this.state = 'inactive';
        const scenario = String(win.__micScenario || 'normal');
        if (scenario !== 'empty' && !this._chunksSent && this.ondataavailable) {
          this._chunksSent = true;
          this.ondataavailable({ data: new Blob(['fake-audio-bytes'], { type: this.mimeType }) });
        }
        window.setTimeout(() => {
          this.onstop?.();
        }, 10);
      }
    }

    (window as unknown as Record<string, unknown>).MediaRecorder = MockMediaRecorder;

    // Minimal AudioContext mock that emits non-silent RMS frames
    class MockAudioContext {
      state = 'running';
      destination = {};
      async resume() {}
      async close() {}
      createMediaStreamSource() {
        return { connect: () => {} };
      }
      createGain() {
        return { gain: { value: 1 }, connect: () => {} };
      }
      createAnalyser() {
        return {
          fftSize: 256,
          frequencyBinCount: 128,
          connect: () => {},
          getByteFrequencyData: (arr: Uint8Array) => arr.fill(80),
          getFloatTimeDomainData: (arr: Float32Array) => arr.fill(0.25),
        };
      }
    }

    (window as unknown as Record<string, unknown>).AudioContext = MockAudioContext;
  });
}

function makeProposalSession(userText: string) {
  return {
    id: SESSION_ID,
    restaurant_id: REST_ID,
    menu_id: MENU_ID,
    title: 'Voice Dictation',
    messages: [
      { role: 'user', text: userText, created_at: '2026-12-28T09:00:00Z' },
      {
        role: 'assistant',
        text: 'Prepared 2 menu changes: add Masala Dosa for ₹140 and mark Cold Coffee unavailable.',
        created_at: '2026-12-28T09:00:01Z',
        proposal_id: PROPOSAL_ID,
      },
    ],
    pending_proposal: {
      proposal_id: PROPOSAL_ID,
      summary: 'Add Masala Dosa (₹140) and mark Cold Coffee sold out',
      base_revision_number: 2,
      base_content_hash: 'hash_abc123',
      status: 'pending',
      warnings: [],
      diffs: [
        {
          item_id: 'item_masala_dosa',
          item_name: 'Masala Dosa',
          action: 'create',
          category: 'South Indian',
          before: {},
          after: { price: '140.00', dietary_type: 'veg', availability: 'available' },
        },
        {
          item_id: 'item_cold_coffee',
          item_name: 'Cold Coffee',
          action: 'update',
          category: 'Beverages',
          before: { availability: 'available' },
          after: { availability: 'unavailable' },
        },
      ],
      compiled_ops: [
        {
          op_type: 'create_item',
          category_name: 'South Indian',
          item: {
            item_id: 'item_masala_dosa',
            original_name: 'Masala Dosa',
            normalised_name: 'masala dosa',
            base_price: 140,
            dietary_type: 'veg',
            availability: 'available',
          },
          summary: 'Add Masala Dosa at ₹140',
        },
        {
          op_type: 'change_availability',
          item_id: 'item_cold_coffee',
          availability: 'unavailable',
          summary: 'Mark Cold Coffee sold out',
        },
      ],
    },
    status: 'active',
    created_at: '2026-12-28T09:00:00Z',
    updated_at: '2026-12-28T09:00:01Z',
  };
}

async function setupApiMocks(page: Page) {
  let messagesPostCount = 0;
  let transcribeCount = 0;
  let rejectCount = 0;
  let appliedOpsPayload: Record<string, unknown> | null = null;

  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url());
    const pathname = url.pathname;
    const method = route.request().method();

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
          id: 'user-1',
          email: 'owner@cafestories.local',
          full_name: 'Cafe Owner',
          is_active: true,
        }),
      });
    }
    if (pathname === '/api/v1/restaurants' && method === 'GET') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([restaurant]) });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus` && method === 'GET') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([menu]) });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/studio/sessions` && method === 'GET') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/studio/sessions` && method === 'POST') {
      return route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify({
          id: SESSION_ID,
          restaurant_id: REST_ID,
          menu_id: MENU_ID,
          title: 'Voice Dictation',
          messages: [],
          pending_proposal: null,
          status: 'active',
          created_at: '2026-12-28T09:00:00Z',
          updated_at: '2026-12-28T09:00:00Z',
        }),
      });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/studio/sessions/${SESSION_ID}/messages` && method === 'POST') {
      messagesPostCount += 1;
      const body = route.request().postDataJSON() as { message: string };
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(makeProposalSession(body.message)),
      });
    }
    if (pathname.endsWith(`/proposals/${PROPOSAL_ID}/reject`) && method === 'POST') {
      rejectCount += 1;
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ rejected: true }) });
    }
    if (pathname === `/api/v1/restaurants/${REST_ID}/menus/${MENU_ID}/operations` && method === 'POST') {
      appliedOpsPayload = route.request().postDataJSON() as Record<string, unknown>;
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: '00000000-0000-4000-8000-000000000555',
          menu_id: MENU_ID,
          revision_number: 3,
          parent_revision_id: menu.current_draft_revision_id,
          content_hash: 'hash_new',
          review_status: 'draft',
          change_reason: 'Voice dictation',
          created_at: '2026-12-28T09:01:00Z',
        }),
      });
    }
    if (pathname === '/api/v1/audio/transcribe' && method === 'POST') {
      transcribeCount += 1;
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          text: 'Add Masala Dosa for ₹140 and mark Cold Coffee sold out.',
          language: 'en',
          model: 'whisper-large-v3-turbo',
          latency_ms: 112.4,
        }),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({}) });
  });

  return {
    getMessagesPostCount: () => messagesPostCount,
    getTranscribeCount: () => transcribeCount,
    getRejectCount: () => rejectCount,
    getAppliedOpsPayload: () => appliedOpsPayload,
  };
}

test.beforeAll(() => {
  fs.mkdirSync(screenshotDir, { recursive: true });
});

test('Studio renders {role, text} bubbles and Voice dictation supports mic select, Say-more guard, partial apply, and 1440/390 screenshots', async ({
  page,
}) => {
  page.on('pageerror', (err) => console.error('BROWSER_PAGEERROR:', err.message));
  await installMediaMocks(page);
  const tracker = await setupApiMocks(page);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/studio');
  await expect(page.getByRole('heading', { name: 'AI Menu Studio' })).toBeVisible();

  // 1. Verify Studio chat bubble renders real backend {role, text} shape + proposal
  await page.getByPlaceholder(/Describe a dish/i).fill('Add Masala Dosa for ₹140');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.getByText('Add Masala Dosa for ₹140', { exact: true })).toBeVisible();
  await expect(page.getByText(/Prepared 2 menu changes/)).toBeVisible();
  await expect(page.getByText('Proposed draft changes')).toBeVisible();

  // 2. Open D7 Add by voice sheet and check defaults (English + pseudo-device filtering)
  await page.getByRole('button', { name: /Add by voice/i }).click();
  const dialog = page.getByRole('dialog', { name: 'Add by voice' });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'English' })).toHaveAttribute('aria-pressed', 'true');

  const micSelect = dialog.getByLabel('Microphone device');
  const micLabels = await micSelect.locator('option').allTextContents();
  expect(micLabels).toContain('Headset (boAt Airdopes Flex 454)');
  expect(micLabels).toContain('External USB Mic');
  expect(micLabels.some((l) => l.startsWith('Default -') || l.startsWith('Communications -'))).toBe(false);

  await micSelect.selectOption('bt-headset-1');
  await page.screenshot({ path: path.join(screenshotDir, 'studio-voice-capture-1440.png') });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440);

  // Mobile capture screenshot (390px)
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(screenshotDir, 'studio-voice-capture-390.png') });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 1440, height: 900 });

  // 3. Record on Bluetooth headset -> Stop & review -> transcribe -> preview
  await dialog.getByRole('button', { name: 'Start voice dictation' }).click();
  await expect(dialog.getByRole('button', { name: 'Cancel recording' })).toBeVisible();
  await expect(dialog.getByText(/Listening .*boAt Airdopes Flex 454/)).toBeVisible();

  const lastConstraints = await page.evaluate(
    () => (window as unknown as Record<string, unknown>).__lastConstraints
  );
  expect(lastConstraints).toEqual({
    audio: {
      echoCancellation: false,
      noiseSuppression: true,
      autoGainControl: true,
      deviceId: { exact: 'bt-headset-1' },
    },
  });

  await page.waitForTimeout(100);
  await dialog.getByRole('button', { name: 'Stop & review' }).click();

  await expect(dialog.getByText(/Add Masala Dosa for ₹140 and mark Cold Coffee sold out/)).toBeVisible();
  await expect(dialog.getByText('Masala Dosa · ₹140')).toBeVisible();
  await expect(dialog.getByText('item_cold_coffee')).toBeVisible();
  expect(tracker.getTranscribeCount()).toBe(1);
  const messagesAfterFirstParse = tracker.getMessagesPostCount();

  // Preview screenshots at 1440 and 390
  await page.screenshot({ path: path.join(screenshotDir, 'studio-voice-preview-1440.png') });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(screenshotDir, 'studio-voice-preview-390.png') });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 1440, height: 900 });

  // 4. Say-more guard: returning without new speech must NOT re-POST /messages
  await dialog.getByRole('button', { name: 'Say more' }).click();
  await dialog.getByRole('button', { name: 'Stop & review' }).click();
  await expect(dialog.getByText('Masala Dosa · ₹140')).toBeVisible();
  expect(tracker.getMessagesPostCount()).toBe(messagesAfterFirstParse);

  // 5. Partial apply: edit Masala Dosa price to 155, reject Cold Coffee
  const editButtons = dialog.getByRole('button', { name: 'Edit change' });
  await editButtons.nth(0).click();
  await dialog.getByLabel('Edit dish price').fill('155');
  await dialog.getByRole('button', { name: 'Reject change' }).nth(1).click();

  await expect(dialog.getByRole('button', { name: 'Add 1 change to draft' })).toBeVisible();
  await dialog.getByRole('button', { name: 'Add 1 change to draft' }).click();

  await expect(dialog).toBeHidden();
  const payload = tracker.getAppliedOpsPayload();
  expect(payload).not.toBeNull();
  expect(payload?.expected_revision_number).toBe(2);
  const ops = (payload?.operations ?? []) as Array<Record<string, unknown>>;
  expect(ops).toHaveLength(1);
  expect(ops[0].op_type).toBe('create_item');
  expect((ops[0].item as Record<string, unknown>).base_price).toBe(155);
  expect(tracker.getRejectCount()).toBeGreaterThanOrEqual(1);
});

test('Voice sheet cancels without upload and recovers from denied, not_found, empty, disconnect, and 504 errors', async ({
  page,
}) => {
  await installMediaMocks(page);
  const tracker = await setupApiMocks(page);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard/studio');
  await page.getByRole('button', { name: /Add by voice/i }).click();
  const dialog = page.getByRole('dialog', { name: 'Add by voice' });

  // Cancel recording -> zero uploads
  await dialog.getByRole('button', { name: 'Start voice dictation' }).click();
  await expect(dialog.getByRole('button', { name: 'Cancel recording' })).toBeVisible();
  await dialog.getByRole('button', { name: 'Cancel recording' }).click();
  await expect(dialog.getByRole('button', { name: 'Start voice dictation' })).toBeVisible();
  expect(tracker.getTranscribeCount()).toBe(0);

  // 1. Permission denied -> Retry dictation
  await page.evaluate(() => {
    (window as unknown as Record<string, unknown>).__micScenario = 'denied';
  });
  await dialog.getByRole('button', { name: 'Start voice dictation' }).click();
  await expect(dialog.getByText(/Microphone access was denied/i)).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'Retry dictation' })).toBeVisible();

  // 2. No microphone found
  await dialog.getByRole('button', { name: 'Dismiss error' }).click();
  await page.evaluate(() => {
    (window as unknown as Record<string, unknown>).__micScenario = 'not_found';
  });
  await dialog.getByRole('button', { name: 'Start voice dictation' }).click();
  await expect(dialog.getByText(/No microphone was found/i)).toBeVisible();

  // 3. Empty recording -> no upload
  await page.evaluate(() => {
    (window as unknown as Record<string, unknown>).__micScenario = 'empty';
  });
  await dialog.getByRole('button', { name: 'Retry dictation' }).click();
  await expect(dialog.getByRole('button', { name: 'Cancel recording' })).toBeVisible();
  await page.waitForTimeout(80);
  await dialog.getByRole('button', { name: 'Stop & review' }).click();
  await expect(dialog.getByText(/No audio was recorded/i)).toBeVisible();
  expect(tracker.getTranscribeCount()).toBe(0);

  // 4. Mid-recording disconnect
  await page.evaluate(() => {
    (window as unknown as Record<string, unknown>).__micScenario = 'disconnect';
  });
  await dialog.getByRole('button', { name: 'Retry dictation' }).click();
  await expect(dialog.getByText(/Microphone was disconnected/i)).toBeVisible();

  // 5. Backend 504 timeout -> Retry recovers on 200
  await page.route('**/api/v1/audio/transcribe', async (route) => {
    await route.fulfill({
      status: 504,
      contentType: 'application/json',
      body: JSON.stringify({ detail: 'Voice transcription timed out. Please try again.' }),
    });
  });
  await page.evaluate(() => {
    (window as unknown as Record<string, unknown>).__micScenario = 'normal';
  });
  await dialog.getByRole('button', { name: 'Retry dictation' }).click();
  await page.waitForTimeout(80);
  await dialog.getByRole('button', { name: 'Stop & review' }).click();
  await expect(dialog.getByText(/Voice transcription timed out/i)).toBeVisible();

  // Recover with 200
  await page.unroute('**/api/v1/audio/transcribe');
  await page.route('**/api/v1/audio/transcribe', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        text: 'Add Masala Dosa for ₹140 and mark Cold Coffee sold out.',
        language: 'en',
        model: 'whisper-large-v3-turbo',
        latency_ms: 88.2,
      }),
    });
  });
  await dialog.getByRole('button', { name: 'Retry dictation' }).click();
  await page.waitForTimeout(80);
  await dialog.getByRole('button', { name: 'Stop & review' }).click();
  await expect(dialog.getByText('Masala Dosa · ₹140')).toBeVisible();
});
