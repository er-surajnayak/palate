/// <reference lib="webworker" />
import type { PrecacheEntry, SerwistGlobalConfig } from 'serwist';
import {
  CacheFirst,
  ExpirationPlugin,
  NetworkFirst,
  Serwist,
  disableNavigationPreload,
} from 'serwist';

declare global {
  interface WorkerGlobalScope extends SerwistGlobalConfig {
    __SW_MANIFEST: (PrecacheEntry | string)[] | undefined;
  }
}

declare const self: ServiceWorkerGlobalScope;

function isBypassedRequest(url: URL, request: Request): boolean {
  return (
    request.method !== 'GET' ||
    request.headers.has('authorization') ||
    url.pathname.startsWith('/api/v1/auth') ||
    url.pathname.startsWith('/api/v1/restaurants') ||
    url.pathname.startsWith('/api/v1/chef') ||
    url.pathname.includes('/conversations') ||
    url.pathname.includes('/orders') ||
    url.pathname.includes('/bills') ||
    url.pathname.includes('/payments') ||
    url.pathname.includes('/analytics') ||
    url.pathname.includes('/receipt') ||
    url.pathname.includes('/kot') ||
    url.pathname.includes('/export') ||
    url.pathname.startsWith('/chef') ||
    url.pathname.startsWith('/dashboard') ||
    url.pathname.startsWith('/login')
  );
}

// Disable navigation preload left enabled by earlier service worker versions so
// bypassed routes (e.g. /dashboard/*) never trigger SW preload/no-response errors.
disableNavigationPreload();

const serwist = new Serwist({
  precacheEntries: self.__SW_MANIFEST,
  skipWaiting: true,
  clientsClaim: true,
  navigationPreload: false,
  runtimeCaching: [
    // Public published menus: NetworkFirst with bounded 24h cache for offline menu access
    {
      matcher: ({ url, request }) =>
        !isBypassedRequest(url, request) &&
        url.pathname.startsWith('/api/v1/public/restaurants/'),
      handler: new NetworkFirst({
        cacheName: 'palate-public-menus-v1',
        networkTimeoutSeconds: 4,
        plugins: [
          new ExpirationPlugin({
            maxEntries: 32,
            maxAgeSeconds: 24 * 60 * 60,
          }),
        ],
      }),
    },
    // Public menu pages (/m/[slug])
    {
      matcher: ({ url, request }) =>
        !isBypassedRequest(url, request) && url.pathname.startsWith('/m/'),
      handler: new NetworkFirst({
        cacheName: 'palate-public-pages-v1',
        networkTimeoutSeconds: 4,
        plugins: [
          new ExpirationPlugin({
            maxEntries: 16,
            maxAgeSeconds: 24 * 60 * 60,
          }),
        ],
      }),
    },
    // Static Next.js chunks & PWA icons
    {
      matcher: ({ url, request }) =>
        !isBypassedRequest(url, request) &&
        (url.pathname.startsWith('/_next/static/') ||
          url.pathname.startsWith('/icons/') ||
          url.pathname === '/manifest.webmanifest'),
      handler: new CacheFirst({
        cacheName: 'palate-static-assets-v1',
        plugins: [
          new ExpirationPlugin({
            maxEntries: 96,
            maxAgeSeconds: 7 * 24 * 60 * 60,
          }),
        ],
      }),
    },
  ],
});

serwist.addEventListeners();
