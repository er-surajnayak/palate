import assert from 'node:assert/strict';
import test from 'node:test';
import { handleStaging } from './staging-gateway.mjs';

const env = {
  PALATE_STAGING_PASSWORD: 'synthetic-password-only-for-tests',
  PALATE_STAGING_PROXY_TOKEN: 'synthetic-proxy-token-only-for-tests',
  PALATE_STAGING_API_ORIGIN: 'https://backend.example',
  PALATE_STAGING_PUBLIC_ORIGIN: 'https://web.example',
};
const application = () => new Response('application');
const basic = 'Basic ' + btoa('tester:' + env.PALATE_STAGING_PASSWORD);

test('staging fails closed and denies direct page and asset requests', async () => {
  assert.equal((await handleStaging(new Request('https://web.example/login'), {}, application)).status, 503);
  for (const path of ['/login', '/m/demo', '/sw.js']) {
    assert.equal((await handleStaging(new Request('https://web.example' + path), env, application)).status, 401);
  }
});

test('tester cookie gates the proxy and the streaming body is passed through', async () => {
  const page = await handleStaging(new Request('https://web.example/login', {
    headers: { Authorization: basic },
  }), env, application);
  const cookie = page.headers.get('set-cookie').split(';')[0];
  assert.match(page.headers.get('set-cookie'), /Secure; HttpOnly/);
  const request = new Request('https://web.example/api/v1/public/restaurants/test/conversations/messages/stream', {
    method: 'POST', body: '{}', headers: {
      Cookie: cookie, Origin: 'https://web.example', Authorization: 'Bearer fixture',
      'X-Palate-Session-Token': 'fixture', 'X-Palate-Staging-Proxy-Token': 'forged',
    },
  });
  const response = await handleStaging(request, env, application, async (url, init) => {
    assert.equal(url.origin, env.PALATE_STAGING_API_ORIGIN);
    assert.equal(init.redirect, 'manual');
    assert.equal(init.headers.get('authorization'), 'Bearer fixture');
    assert.equal(init.headers.get('x-palate-session-token'), 'fixture');
    assert.equal(init.headers.get('cookie'), null);
    assert.equal(init.headers.get('x-palate-staging-proxy-token'), env.PALATE_STAGING_PROXY_TOKEN);
    return new Response('event: done\ndata: {}\n\n', { headers: { 'Content-Type': 'text/event-stream' } });
  });
  assert.equal(response.headers.get('content-type'), 'text/event-stream');
  assert.equal(response.headers.get('cache-control'), 'private, no-store');
  assert.match(await response.text(), /event: done/);

  const blocked = await handleStaging(new Request('https://web.example/api/v1/auth/login', {
    method: 'POST', headers: { Cookie: cookie, Origin: 'https://other.example' },
  }), env, application, () => assert.fail('Cross-origin request reached backend'));
  assert.equal(blocked.status, 403);
});
