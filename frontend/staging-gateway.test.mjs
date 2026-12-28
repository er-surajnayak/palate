import assert from 'node:assert/strict';
import test from 'node:test';
import { handleStaging } from './staging-gateway.mjs';

const env = {
  PALATE_STAGING_PROXY_TOKEN: 'synthetic-proxy-token-only-for-tests',
  PALATE_STAGING_API_ORIGIN: 'https://backend.example',
  PALATE_STAGING_PUBLIC_ORIGIN: 'https://web.example',
};
const application = () => new Response('application');

test('gateway fails closed on missing config and allows anonymous public routes', async () => {
  assert.equal((await handleStaging(new Request('https://web.example/login'), {}, application)).status, 503);
  for (const path of ['/', '/login', '/m/demo', '/sw.js']) {
    const res = await handleStaging(new Request('https://web.example' + path), env, application);
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('set-cookie'), null);
  }
  assert.equal((await handleStaging(new Request('https://other.example/'), env, application)).status, 403);
});

test('gateway injects proxy token, strips cookies, forwards Bearer/session headers, and blocks cross-origin POST', async () => {
  const request = new Request('https://web.example/api/v1/public/restaurants/test/conversations/messages/stream', {
    method: 'POST', body: '{}', headers: {
      Cookie: 'session=ignored', Origin: 'https://web.example', Authorization: 'Bearer fixture',
      'X-Palate-Session-Token': 'fixture', 'X-Palate-Order-Session': 'order-fixture',
      'X-Palate-Staging-Proxy-Token': 'forged',
    },
  });
  const response = await handleStaging(request, env, application, async (url, init) => {
    assert.equal(url.origin, env.PALATE_STAGING_API_ORIGIN);
    assert.equal(init.redirect, 'manual');
    assert.equal(init.headers.get('authorization'), 'Bearer fixture');
    assert.equal(init.headers.get('x-palate-session-token'), 'fixture');
    assert.equal(init.headers.get('x-palate-order-session'), 'order-fixture');
    assert.equal(init.headers.get('cookie'), null);
    assert.equal(init.headers.get('x-palate-staging-proxy-token'), env.PALATE_STAGING_PROXY_TOKEN);
    return new Response('event: done\ndata: {}\n\n', { headers: { 'Content-Type': 'text/event-stream' } });
  });
  assert.equal(response.headers.get('content-type'), 'text/event-stream');
  assert.equal(response.headers.get('cache-control'), 'private, no-store');
  assert.match(await response.text(), /event: done/);

  const blocked = await handleStaging(new Request('https://web.example/api/v1/auth/login', {
    method: 'POST', headers: { Origin: 'https://other.example' },
  }), env, application, () => assert.fail('Cross-origin request reached backend'));
  assert.equal(blocked.status, 403);
});
