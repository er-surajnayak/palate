/// <reference lib="webworker" />
import { defaultCache } from '@serwist/next/worker';
import type { PrecacheEntry, SerwistGlobalConfig } from 'serwist';
import { NetworkFirst, NetworkOnly, Serwist } from 'serwist';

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
    // NEVER cache authenticated dashboard, auth, or private API routes
    {
      matcher: ({ url }) =>
        url.pathname.startsWith('/api/v1/auth') ||
        url.pathname.startsWith('/api/v1/restaurants') ||
        url.pathname.startsWith('/dashboard') ||
        url.pathname.startsWith('/login'),
      handler: new NetworkOnly(),
    },
    // Cache ONLY public published menu endpoints for offline fallback
    {
      matcher: ({ url, request }) =>
        request.method === 'GET' && url.pathname.startsWith('/api/v1/public/restaurants/'),
      handler: new NetworkFirst({
        cacheName: 'palate-public-menus-v1',
        networkTimeoutSeconds: 4,
      }),
    },
    ...defaultCache,
  ],
});

serwist.addEventListeners();
