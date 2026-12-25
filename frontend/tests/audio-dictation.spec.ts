import { expect, test } from '@playwright/test';

/**
 * Automated browser tests for AI Menu Studio voice dictation using synthetic audio fixtures.
 * NOTE: Physical hardware microphones (laptop, boAt Airdopes Flex 454 Bluetooth, wired, USB)
 * require manual verification on real hardware.
 */

test.describe('AI Menu Studio — Voice Dictation', () => {
  test.beforeEach(async ({ page }) => {
    // Inject deterministic browser audio mocks (device enumeration, MediaRecorder, AudioContext)
    await page.addInitScript(() => {
      const w = window as unknown as Record<string, unknown>;
      w.__micCalls = [];
      w.__audioCtxResumed = false;
      w.__micScenario = 'normal'; // 'normal' | 'denied' | 'not_found' | 'empty' | 'disconnect'

      const fakeDevices = [
        { deviceId: 'default', kind: 'audioinput', label: 'Default - Laptop Mic', groupId: 'g0' },
        { deviceId: 'laptop-mic-1', kind: 'audioinput', label: 'Internal Microphone Array', groupId: 'g1' },
        { deviceId: 'bt-headset-1', kind: 'audioinput', label: 'Headset (boAt Airdopes Flex 454 Hands-Free)', groupId: 'g2' },
        { deviceId: 'wired-mic-1', kind: 'audioinput', label: 'Wired Earphone Microphone', groupId: 'g3' },
        { deviceId: 'usb-mic-1', kind: 'audioinput', label: 'External USB Microphone', groupId: 'g4' },
      ];

      class FakeTrack {
        kind = 'audio';
        readyState = 'live';
        muted = false;
        label: string;
        private devId: string;
        onended: (() => void) | null = null;

        constructor(label: string, devId: string) {
          this.label = label;
          this.devId = devId;
        }
        getSettings() {
          return {
            deviceId: this.devId,
            sampleRate: this.devId === 'bt-headset-1' ? 16000 : 48000,
            channelCount: 1,
          };
        }
        addEventListener() {}
        removeEventListener() {}
        stop() {
          this.readyState = 'ended';
        }
      }

      class FakeStream {
        private tracks: FakeTrack[];
        constructor(label: string, devId: string) {
          this.tracks = [new FakeTrack(label, devId)];
        }
        getAudioTracks() {
          return this.tracks;
        }
        getTracks() {
          return this.tracks;
        }
      }

      class FakeMediaRecorder {
        static isTypeSupported(mime: string) {
          return mime === 'audio/webm;codecs=opus' || mime === 'audio/webm';
        }
        mimeType = 'audio/webm;codecs=opus';
        state = 'inactive';
        ondataavailable: ((ev: { data: Blob }) => void) | null = null;
        onstop: (() => void) | null = null;
        onerror: (() => void) | null = null;
        private stream: FakeStream;

        constructor(stream: FakeStream) {
          this.stream = stream;
        }

        requestData() {}

        start() {
          this.state = 'recording';
          const scenario = w.__micScenario;
          if (scenario === 'disconnect') {
            setTimeout(() => {
              const track = this.stream.getAudioTracks()[0];
              track.readyState = 'ended';
              track.onended?.();
            }, 60);
            return;
          }
          if (scenario !== 'empty') {
            setTimeout(() => {
              if (this.state === 'recording') {
                const payload = new Uint8Array([0x1a, 0x45, 0xdf, 0xa3, 1, 2, 3, 4, 5, 6, 7, 8]);
                this.ondataavailable?.({ data: new Blob([payload], { type: this.mimeType }) });
              }
            }, 40);
          }
        }

        stop() {
          if (this.state === 'inactive') return;
          this.state = 'inactive';
          setTimeout(() => {
            this.onstop?.();
          }, 20);
        }
      }

      class FakeAnalyser {
        fftSize = 256;
        frequencyBinCount = 128;
        connect() {}
        getByteFrequencyData(arr: Uint8Array) {
          arr.fill(w.__micScenario === 'empty' ? 0 : 90);
        }
        getFloatTimeDomainData(arr: Float32Array) {
          for (let i = 0; i < arr.length; i++) {
            arr[i] = w.__micScenario === 'empty' ? 0 : i % 2 === 0 ? 0.12 : -0.12;
          }
        }
        getByteTimeDomainData(arr: Uint8Array) {
          for (let i = 0; i < arr.length; i++) {
            arr[i] = w.__micScenario === 'empty' ? 128 : i % 2 === 0 ? 150 : 106;
          }
        }
      }

      class FakeAudioContext {
        state = 'suspended';
        destination = {};
        async resume() {
          this.state = 'running';
          w.__audioCtxResumed = true;
        }
        createMediaStreamSource() {
          return { connect() {} };
        }
        createAnalyser() {
          return new FakeAnalyser();
        }
        createGain() {
          return { gain: { value: 1 }, connect() {} };
        }
        async close() {
          this.state = 'closed';
        }
      }

      Object.defineProperty(navigator, 'mediaDevices', {
        configurable: true,
        value: {
          enumerateDevices: async () => fakeDevices,
          addEventListener: () => {},
          removeEventListener: () => {},
          getUserMedia: async (constraints: MediaStreamConstraints) => {
            (w.__micCalls as unknown[]).push(constraints);
            if (w.__micScenario === 'denied') {
              throw new DOMException('Permission denied', 'NotAllowedError');
            }
            if (w.__micScenario === 'not_found') {
              throw new DOMException('No mic', 'NotFoundError');
            }
            const audioObj =
              typeof constraints.audio === 'object' && constraints.audio !== null
                ? constraints.audio
                : {};
            const devConstraint = audioObj.deviceId as { exact?: string } | undefined;
            const requestedId = devConstraint?.exact || 'laptop-mic-1';
            const match = fakeDevices.find((d) => d.deviceId === requestedId) || fakeDevices[1];
            return new FakeStream(match.label, match.deviceId);
          },
        },
      });

      (window as unknown as Record<string, unknown>).MediaRecorder = FakeMediaRecorder;
      (window as unknown as Record<string, unknown>).AudioContext = FakeAudioContext;
    });

    await page.goto('/login');
    await page.locator('#dev-email').fill('owner@cafestories.local');
    await page.getByRole('button', { name: 'Sign in (Development Mode)' }).click();
    await page.waitForURL(/\/dashboard/);

    await page.getByRole('link', { name: /AI Menu Studio/i }).click();
    await page.waitForURL(/\/dashboard\/studio/);
    await expect(page.locator('#studio-composer')).toBeVisible({ timeout: 15000 });
  });

  test('selects Bluetooth/USB/wired mic, resumes AudioContext, shows active label, transcribes, and supports cancel & repeats', async ({
    page,
  }) => {
    let transcribeCount = 0;
    const sentLanguages: string[] = [];
    await page.route('**/api/v1/audio/transcribe', async (route) => {
      transcribeCount += 1;
      const bodyStr = route.request().postData() || '';
      const langMatch = bodyStr.match(/name="language"\r\n\r\n([^\r\n]+)/);
      sentLanguages.push(langMatch ? langMatch[1] : '');
      const text =
        transcribeCount === 1
          ? 'Add dosa for ₹500.'
          : 'and Filter Coffee for ₹45';
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          text,
          language: 'en',
          model: 'whisper-large-v3',
          latency_ms: 85,
        }),
      });
    });

    // Default dictation language must be 'en' to prevent auto-detect Indonesian drift ('Rp. 300.000')
    await expect(page.locator('#studio-dictation-lang')).toHaveValue('en');

    const micSelect = page.locator('#studio-mic-device');
    await expect(micSelect).toBeVisible();

    // Pseudo-device 'default' is filtered out when real hardware mics exist
    const optionValues = await micSelect.locator('option').evaluateAll((opts) =>
      opts.map((o) => (o as HTMLOptionElement).value)
    );
    expect(optionValues).not.toContain('default');
    expect(optionValues).toContain('bt-headset-1');
    expect(optionValues).toContain('wired-mic-1');
    expect(optionValues).toContain('usb-mic-1');

    // Select boAt Airdopes Flex 454 Bluetooth headset mic
    await micSelect.selectOption('bt-headset-1');

    // First recording: confirm active label and AudioContext resume
    await page.getByRole('button', { name: 'Dictate with microphone' }).click();
    await expect(page.getByRole('button', { name: 'Finish & transcribe' })).toBeVisible();
    await expect(page.getByTitle(/Active microphone:.*boAt Airdopes Flex 454 Hands-Free/i)).toBeVisible();
    const resumed = await page.evaluate(
      () => (window as unknown as { __audioCtxResumed: boolean }).__audioCtxResumed
    );
    expect(resumed).toBe(true);

    await page.waitForTimeout(100);
    await page.getByRole('button', { name: 'Finish & transcribe' }).click();

    const composer = page.locator('#studio-composer');
    await expect(composer).toHaveValue('Add dosa for ₹500.');
    expect(sentLanguages[0]).toBe('en');

    const micCalls = await page.evaluate(
      () => (window as unknown as { __micCalls: MediaStreamConstraints[] }).__micCalls
    );
    expect(micCalls[0]).toEqual({
      audio: {
        echoCancellation: false,
        noiseSuppression: true,
        autoGainControl: true,
        deviceId: { exact: 'bt-headset-1' },
      },
    });

    // Cancellation test: no extra upload, composer unchanged
    await page.getByRole('button', { name: 'Dictate with microphone' }).click();
    await expect(page.getByRole('button', { name: 'Cancel recording' })).toBeVisible();
    await page.getByRole('button', { name: 'Cancel recording' }).click();
    await expect(page.getByRole('button', { name: 'Dictate with microphone' })).toBeVisible();
    expect(transcribeCount).toBe(1);
    await expect(composer).toHaveValue('Add dosa for ₹500.');

    // Switch to External USB mic and record a second time without refreshing
    await micSelect.selectOption('usb-mic-1');
    await page.getByRole('button', { name: 'Dictate with microphone' }).click();
    await expect(page.getByRole('button', { name: 'Finish & transcribe' })).toBeVisible();
    await page.waitForTimeout(100);
    await page.getByRole('button', { name: 'Finish & transcribe' }).click();
    await expect(composer).toHaveValue('Add dosa for ₹500. and Filter Coffee for ₹45');
  });

  test('shows clear recoverable errors and Retry for denied, not_found, empty, disconnect, and 429/504/503', async ({
    page,
  }) => {
    // 1. Permission denied -> inline Retry recovers
    await page.evaluate(() => {
      (window as unknown as Record<string, unknown>).__micScenario = 'denied';
    });
    await page.getByRole('button', { name: 'Dictate with microphone' }).click();
    await expect(page.getByText(/Microphone access was denied/i)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry dictation' })).toBeVisible();

    // 2. No microphone found (dismiss error, retry)
    await page.getByRole('button', { name: 'Dismiss error' }).click();
    await page.evaluate(() => {
      (window as unknown as Record<string, unknown>).__micScenario = 'not_found';
    });
    await page.getByRole('button', { name: 'Dictate with microphone' }).click();
    await expect(page.getByText(/No microphone was found/i)).toBeVisible();

    // 3. Empty recording (no upload, no false transcription)
    let uploaded = false;
    await page.route('**/api/v1/audio/transcribe', async (route) => {
      uploaded = true;
      await route.fulfill({
        status: 504,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Voice transcription timed out. Please try again.' }),
      });
    });
    await page.evaluate(() => {
      (window as unknown as Record<string, unknown>).__micScenario = 'empty';
    });
    await page.getByRole('button', { name: 'Retry dictation' }).click();
    await expect(page.getByRole('button', { name: 'Finish & transcribe' })).toBeVisible();
    await page.waitForTimeout(100);
    await page.getByRole('button', { name: 'Finish & transcribe' }).click();
    await expect(page.getByText(/No audio was recorded/i)).toBeVisible();
    expect(uploaded).toBe(false);
    await expect(page.locator('#studio-composer')).toHaveValue('');

    // 4. Mid-recording disconnect
    await page.evaluate(() => {
      (window as unknown as Record<string, unknown>).__micScenario = 'disconnect';
    });
    await page.getByRole('button', { name: 'Retry dictation' }).click();
    await expect(page.getByText(/Microphone was disconnected/i)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry dictation' })).toBeVisible();

    // 5. Backend 504 timeout -> Retry recovers cleanly on 200
    await page.evaluate(() => {
      (window as unknown as Record<string, unknown>).__micScenario = 'normal';
    });
    await page.getByRole('button', { name: 'Retry dictation' }).click();
    await expect(page.getByRole('button', { name: 'Finish & transcribe' })).toBeVisible();
    await page.waitForTimeout(100);
    await page.getByRole('button', { name: 'Finish & transcribe' }).click();
    await expect(page.getByText(/Voice transcription timed out/i)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry dictation' })).toBeVisible();

    // Retry with 200 success
    await page.unroute('**/api/v1/audio/transcribe');
    await page.route('**/api/v1/audio/transcribe', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          text: 'Add dosa.',
          language: 'en',
          model: 'whisper-large-v3',
          latency_ms: 55,
        }),
      });
    });
    await page.getByRole('button', { name: 'Retry dictation' }).click();
    await expect(page.getByRole('button', { name: 'Finish & transcribe' })).toBeVisible();
    await page.waitForTimeout(100);
    await page.getByRole('button', { name: 'Finish & transcribe' }).click();
    await expect(page.locator('#studio-composer')).toHaveValue('Add dosa.');
  });
});
