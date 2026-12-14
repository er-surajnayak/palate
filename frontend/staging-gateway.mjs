const encoder = new TextEncoder();
const cookieName = '__Host-palate-staging';

function equals(actual, expected) {
  const left = encoder.encode(actual);
  const right = encoder.encode(expected);
  if (left.length !== right.length) return false;
  let diff = 0;
  for (let i = 0; i < left.length; i++) diff |= left[i] ^ right[i];
  return diff === 0;
}

function denied(message, status, extra = {}) {
  return new Response(message, {
    status, headers: { 'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow', ...extra },
  });
}

function protectedResponse(response, cookie) {
  const headers = new Headers(response.headers);
  headers.set('Cache-Control', 'private, no-store');
  headers.set('X-Robots-Tag', 'noindex, nofollow');
  if (cookie) headers.append('Set-Cookie', cookie);
  return new Response(response.body, { status: response.status, statusText: response.statusText, headers });
}

export async function handleStaging(request, env, application, upstreamFetch = fetch) {
  const { PALATE_STAGING_PASSWORD: password, PALATE_STAGING_PROXY_TOKEN: token,
    PALATE_STAGING_API_ORIGIN: upstream, PALATE_STAGING_PUBLIC_ORIGIN: origin } = env;
  if (!/^[\x21-\x7e]{24,}$/.test(password ?? '') || !token || token.length < 32 || !origin || !upstream) {
    return denied('Staging configuration is incomplete.', 503);
  }

  const url = new URL(request.url);
  if (url.origin !== origin) return denied('Staging origin denied.', 403);

  const api = url.pathname.startsWith('/api/');
  const authorization = request.headers.get('authorization') ?? '';
  const basic = equals(authorization, 'Basic ' + btoa('tester:' + password));
  const proofKey = await crypto.subtle.importKey('raw', encoder.encode(token), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const proof = Array.from(new Uint8Array(await crypto.subtle.sign('HMAC', proofKey, encoder.encode(password))),
    (byte) => byte.toString(16).padStart(2, '0')).join('');
  const cookie = (request.headers.get('cookie') ?? '').split('; ')
    .find((entry) => entry.startsWith(cookieName + '='))?.slice(cookieName.length + 1) ?? '';
  if (!basic && !equals(cookie, proof)) {
    return denied('Tester access required.', api ? 403 : 401,
      api ? {} : { 'WWW-Authenticate': 'Basic realm="Palate Staging"' });
  }

  if (!api) {
    const response = await application(request);
    return protectedResponse(response, basic && !cookie
      ? `${cookieName}=${proof}; Secure; HttpOnly; SameSite=Lax; Path=/; Max-Age=28800`
      : undefined);
  }

  const safeMethod = ['GET', 'HEAD', 'OPTIONS'].includes(request.method);
  if (!safeMethod && request.headers.get('origin') !== origin) {
    return denied('Origin denied.', 403);
  }
  const target = new URL(upstream);
  if (target.protocol !== 'https:' || target.origin !== upstream || target.username || target.password) {
    return denied('Staging API configuration is invalid.', 503);
  }
  target.pathname = url.pathname;
  target.search = url.search;
  const headers = new Headers({ 'X-Palate-Staging-Proxy-Token': token });
  for (const name of ['accept', 'content-type', 'idempotency-key', 'x-palate-session-token']) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  if (authorization.startsWith('Bearer ')) headers.set('Authorization', authorization);
  const originHeader = request.headers.get('origin');
  if (originHeader) headers.set('Origin', originHeader);

  try {
    const response = await upstreamFetch(target, {
      method: request.method, headers, body: request.body, redirect: 'manual',
    });
    return protectedResponse(response);
  } catch {
    return denied('The staging API is unavailable. Retry shortly.', 502);
  }
}
