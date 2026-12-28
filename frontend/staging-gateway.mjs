function denied(message, status, extra = {}) {
  return new Response(message, {
    status, headers: { 'Cache-Control': 'no-store', ...extra },
  });
}

function apiResponse(response) {
  const headers = new Headers(response.headers);
  headers.set('Cache-Control', 'private, no-store');
  return new Response(response.body, { status: response.status, statusText: response.statusText, headers });
}

export async function handleStaging(request, env, application, upstreamFetch = fetch) {
  const {
    PALATE_STAGING_PROXY_TOKEN: token,
    PALATE_STAGING_API_ORIGIN: upstream,
    PALATE_STAGING_PUBLIC_ORIGIN: origin,
  } = env;
  if (!token || token.length < 32 || !origin || !upstream) {
    return denied('Gateway configuration is incomplete.', 503);
  }

  const url = new URL(request.url);
  if (url.origin !== origin) return denied('Origin denied.', 403);

  const api = url.pathname.startsWith('/api/');
  if (!api) {
    return application(request);
  }

  const safeMethod = ['GET', 'HEAD', 'OPTIONS'].includes(request.method);
  if (!safeMethod && request.headers.get('origin') !== origin) {
    return denied('Origin denied.', 403);
  }
  const target = new URL(upstream);
  if (target.protocol !== 'https:' || target.origin !== upstream || target.username || target.password) {
    return denied('API configuration is invalid.', 503);
  }
  target.pathname = url.pathname;
  target.search = url.search;
  const headers = new Headers({ 'X-Palate-Staging-Proxy-Token': token });
  for (const name of ['accept', 'content-type', 'idempotency-key', 'x-palate-session-token', 'x-palate-order-session']) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  const authorization = request.headers.get('authorization') ?? '';
  if (authorization.startsWith('Bearer ')) headers.set('Authorization', authorization);
  const originHeader = request.headers.get('origin');
  if (originHeader) headers.set('Origin', originHeader);

  try {
    const response = await upstreamFetch(target, {
      method: request.method, headers, body: request.body, redirect: 'manual',
    });
    return apiResponse(response);
  } catch {
    return denied('The API is unavailable. Retry shortly.', 502);
  }
}
