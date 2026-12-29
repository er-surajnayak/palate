import { expect, test } from '@playwright/test';
import fs from 'fs';
import path from 'path';

const screenshotDir = path.resolve(__dirname, '../test-results/reset-password');
test.use({ serviceWorkers: 'block' });

test.beforeAll(() => {
  fs.mkdirSync(screenshotDir, { recursive: true });
});

// Real GoTrue shapes (subset the client reads).
const user = {
  id: '00000000-0000-4000-8000-000000000001',
  aud: 'authenticated',
  role: 'authenticated',
  email: 'owner@example.com',
  app_metadata: { provider: 'email', providers: ['email'] },
  user_metadata: {},
  created_at: '2026-12-29T00:00:00Z',
  updated_at: '2026-12-29T00:00:00Z',
};

async function mockSupabase(page: import('@playwright/test').Page) {
  await page.route('**/api/v1/**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ mode: 'live', dev_auth_enabled: false, google_oauth_ready: true }),
    })
  );
  await page.route('**/auth/v1/**', async (route) => {
    const req = route.request();
    const pathname = new URL(req.url()).pathname;
    if (pathname.endsWith('/auth/v1/user') && req.method() === 'GET') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(user) });
    }
    if (pathname.endsWith('/auth/v1/user') && req.method() === 'PUT') {
      const body = req.postDataJSON() as { password?: string };
      expect(body.password).toBe('new-password-123');
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(user) });
    }
    if (pathname.endsWith('/auth/v1/logout')) {
      return route.fulfill({ status: 204, body: '' });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });
}

// Well-formed (unsigned) JWT: supabase-js decodes exp before setSession.
const fakeJwt =
  'eyJhbGciOiAiSFMyNTYiLCAidHlwIjogIkpXVCJ9.eyJzdWIiOiAiMDAwMDAwMDAtMDAwMC00MDAwLTgwMDAtMDAwMDAwMDAwMDAxIiwgImF1ZCI6ICJhdXRoZW50aWNhdGVkIiwgInJvbGUiOiAiYXV0aGVudGljYXRlZCIsICJlbWFpbCI6ICJvd25lckBleGFtcGxlLmNvbSIsICJleHAiOiA0MTAyNDQ0ODAwLCAiaWF0IjogMTc2NzAwMDAwMH0.test-signature';
const recoveryHash = `#access_token=${fakeJwt}&refresh_token=test-refresh-token&expires_in=3600&token_type=bearer&type=recovery`;

test('recovery link sets a new password', async ({ page }) => {
  await mockSupabase(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`/reset-password${recoveryHash}`);
  await expect(page.getByRole('heading', { name: 'Set a new password' })).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, '1440-ready.png') });

  await page.getByLabel('New password', { exact: true }).fill('new-password-123');
  await page.getByLabel('Confirm new password').fill('different-123');
  await page.getByRole('button', { name: 'Update password' }).click();
  await expect(page.getByText('Passwords do not match.')).toBeVisible();

  await page.getByLabel('Confirm new password').fill('new-password-123');
  await page.getByRole('button', { name: 'Update password' }).click();
  await expect(page.getByRole('heading', { name: 'Password updated' })).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, '1440-done.png') });
  await expect(page).toHaveURL(/\/login\?tab=signin/, { timeout: 10_000 });
});

test('expired link shows request-new-link state (mobile)', async ({ page }) => {
  await mockSupabase(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(
    '/reset-password#error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired'
  );
  await expect(page.getByRole('heading', { name: 'This link has expired' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Request a new recovery link' })).toHaveAttribute(
    'href',
    '/login?tab=recover'
  );
  await page.screenshot({ path: path.join(screenshotDir, '390-expired.png') });
});

test('signup confirmation link shows confirmed state (mobile)', async ({ page }) => {
  await mockSupabase(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/reset-password${recoveryHash.replace('type=recovery', 'type=signup')}`);
  await expect(page.getByRole('heading', { name: 'Email confirmed' })).toBeVisible();
  await page.screenshot({ path: path.join(screenshotDir, '390-confirmed.png') });
});
