// Vaayu Service Worker — Offline-first cache for app shell and safety audio
const CACHE_NAME = "vaayu-v18";

const PRECACHE_URLS = [
  "/",
  "/manifest.json",
  "/static/index.html",
  "/static/js/qr_minimal.js",
  "/static/icons/vaayu-logo.png",
  "/static/icons/vaayu-icon.svg",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/apple-touch-icon.png",
  "/static/audio/safety_guide_te.wav",
  "/static/audio/safety_guide_hi.wav",
  "/static/audio/safety_guide_en.wav",
];

const OFFLINE_503 = () =>
  new Response("Offline — resource not cached.", {
    status: 503,
    statusText: "Service Unavailable",
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      Promise.allSettled(
        PRECACHE_URLS.map((u) =>
          fetch(u).then((resp) => {
            if (resp && resp.ok) return cache.put(u, resp);
          })
        )
      )
    )
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);

  // Network-first for /api/rules so rules stay fresh when online, cache fallback when offline or non-OK
  if (url.pathname === "/api/rules") {
    event.respondWith(
      fetch(event.request)
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            event.waitUntil(caches.open(CACHE_NAME).then((c) => c.put(event.request, copy)));
            return resp;
          }
          return caches
            .match(event.request, { ignoreSearch: true })
            .then((cached) => cached || resp || OFFLINE_503());
        })
        .catch(() =>
          caches
            .match(event.request, { ignoreSearch: true })
            .then((cached) => cached || OFFLINE_503())
        )
    );
    return;
  }

  // CRITICAL: Bypass SW cache completely for ALL other /api/* routes (prevents stale reports & auth bypass)
  if (url.pathname.startsWith("/api/")) return;

  // Stale-while-revalidate for app shell HTML (instant paint, fresh on next load)
  if (url.pathname === "/" || url.pathname === "/static/index.html") {
    event.respondWith(
      caches.open(CACHE_NAME).then((cache) =>
        cache.match(event.request, { ignoreSearch: true }).then((cached) => {
          const networkFetch = fetch(event.request)
            .then((resp) => {
              if (resp && resp.ok) {
                return cache.put(event.request, resp.clone()).then(() => resp);
              }
              return resp;
            })
            .catch(() => cached || OFFLINE_503());
          event.waitUntil(networkFetch);
          return cached || networkFetch;
        })
      )
    );
    return;
  }

  // Cache-first for static audio and other same-origin assets
  event.respondWith(
    caches.match(event.request, { ignoreSearch: true }).then((cached) => {
      if (cached) return cached;
      return fetch(event.request)
        .then((resp) => {
          if (resp && resp.ok && url.origin === self.location.origin) {
            const copy = resp.clone();
            event.waitUntil(caches.open(CACHE_NAME).then((c) => c.put(event.request, copy)));
          }
          return resp;
        })
        .catch(() => OFFLINE_503());
    })
  );
});
