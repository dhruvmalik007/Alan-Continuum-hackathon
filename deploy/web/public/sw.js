/* Network-only service worker: it makes the build installable without
 * serving a stale patient app from a cache. */
const VERSION = 'alf-pwa-v1';

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', () => {
  // Intentionally empty: fetch events exist for installability; requests go
  // to the network so a Qovery redeploy is visible immediately.
});
