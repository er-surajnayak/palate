/// <reference lib="webworker" />
import type { PrecacheEntry, SerwistGlobalConfig } from 'serwist';
import { CacheFirst, ExpirationPlugin, NetworkFirst, NetworkOnly, Serwist } from 'serwist';

declare global {
  interface WorkerGlobalScope extends SerwistGlobalConfig {
    __SW_MANIFEST: (PrecacheEntry | string)[] | undefined;
  }
}

declare const self: ServiceWorkerGlobalScope;

const serwist = new Serwist({
  precacheEntries: self.__SW_MANIFEST,
  skipWaiting: true,
  clientsClaim: true,
  navigationPreload: true,
  runtimeCaching: [
    // NEVER cache authenticated requests, auth endpoints, conversation sessions, private APIs, or dashboard routes
    {
      matcher: ({ url, request }) =>
        request.headers.has('authorization') ||
        url.pathname.startsWith('/api/v1/auth') ||
        url.pathname.startsWith('/api/v1/restaurants') ||
        url.pathname.startsWith('/api/v1/chef') ||
        url.pathname.includes('/conversations') ||
        url.pathname.includes('/orders') ||
        url.pathname.startsWith('/chef') ||
        url.pathname.startsWith('/dashboard') ||
        url.pathname.startsWith('/login'),
      handler: new NetworkOnly(),
    },
    // Public published menus: NetworkFirst with bounded 24h cache for offline menu access
    {
      matcher: ({ url, request }) =>
        request.method === 'GET' && url.pathname.startsWith('/api/v1/public/restaurants/'),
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
        request.method === 'GET' && url.pathname.startsWith('/m/'),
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
        request.method === 'GET' &&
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
    // Default deny caching for anything else
    {
      matcher: () => true,
      handler: new NetworkOnly(),
    },
  ],
});

serwist.addEventListeners();
