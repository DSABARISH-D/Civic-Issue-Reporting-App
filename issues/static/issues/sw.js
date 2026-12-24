// CivicConnect service worker.
// Privacy rule: only static assets and the generic offline page are cached.
// API calls, account pages and report pages are never stored, so one
// resident's private data can never appear for another user of the device.
const CACHE = "civicconnect-shell-v2";
const SHELL = [
  "/offline/",
  "/static/issues/site.css",
  "/static/issues/citizen.js",
  "/static/issues/pwa.js",
  "/static/issues/drafts.js",
  "/static/issues/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // Page navigations: network first, generic offline page as fallback.
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match("/offline/")));
    return;
  }

  // Static assets: cache first, then network (and refresh the cache).
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(request).then(
        (cached) =>
          cached ||
          fetch(request).then((response) => {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy));
            return response;
          })
      )
    );
  }
  // Everything else (API, photos, account data) goes straight to network.
});
