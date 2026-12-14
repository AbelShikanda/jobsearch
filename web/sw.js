/* LeadForge service worker.
   Served dynamically by web_app.py with the current app version, cache
   fingerprint, and precache list injected. Updates wait until the user
   explicitly chooses to apply them in Settings → App & Updates. */
const APP_VERSION = __APP_VERSION__;
const CACHE_VERSION = __CACHE_VERSION__;
const CACHE_NAME = `leadforge-cache-${CACHE_VERSION}`;
const PRECACHE = __PRECACHE__;

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE_NAME);
      await Promise.all(
        PRECACHE.map(async (url) => {
          try {
            const response = await fetch(url, { cache: "reload" });
            if (response && response.ok) {
              await cache.put(url, response.clone());
            }
          } catch (error) {
            /* A single missing optional asset must not abort install. */
          }
        }),
      );
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter((key) => key.startsWith("leadforge-cache-") && key !== CACHE_NAME)
          .map((key) => caches.delete(key)),
      );
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("message", (event) => {
  const data = event.data || {};
  if (data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
  if (data.type === "GET_VERSION") {
    const port = event.ports && event.ports[0];
    if (port) {
      port.postMessage({ version: APP_VERSION, cache: CACHE_NAME });
    }
  }
});

function offlineJson() {
  return new Response(
    JSON.stringify({
      ok: false,
      error: "LeadForge is offline. Start the local LeadForge server and try again.",
      code: "OFFLINE",
    }),
    {
      status: 503,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    },
  );
}

async function networkFirst(request, fallbackUrl) {
  try {
    const response = await fetch(request);
    if (response && response.ok) {
      const cache = await caches.open(CACHE_NAME);
      cache.put(request, response.clone()).catch(() => {});
    }
    return response;
  } catch (error) {
    const cached = await caches.match(request);
    if (cached) return cached;
    if (fallbackUrl) {
      const fallback = await caches.match(fallbackUrl);
      if (fallback) return fallback;
    }
    return new Response("LeadForge is offline.", {
      status: 503,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }
}

async function cacheFirst(request) {
  const cached = await caches.match(request);
  if (cached) return cached;
  try {
    const response = await fetch(request);
    if (response && response.ok) {
      const cache = await caches.open(CACHE_NAME);
      cache.put(request, response.clone()).catch(() => {});
    }
    return response;
  } catch (error) {
    return new Response("LeadForge asset unavailable offline.", {
      status: 503,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) {
    event.respondWith(fetch(request).catch(() => offlineJson()));
    return;
  }
  if (url.pathname === "/sw.js") return;
  if (request.mode === "navigate") {
    event.respondWith(networkFirst(request, "/app.html"));
    return;
  }
  event.respondWith(cacheFirst(request));
});
