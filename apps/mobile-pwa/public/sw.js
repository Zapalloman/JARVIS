/* Jarvis PWA service worker — app-shell caching only (Phase 4.2 slice 3).
 *
 * Scope is /app/ and the fetch handler additionally ignores anything outside
 * same-origin /app/* — gateway API calls (/v1/*) and WebSockets pass through
 * untouched, so auth and streaming behavior never depend on this file. */

const CACHE = "jarvis-pwa-v1";
const SHELL = "/app/";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(SHELL)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || !url.pathname.startsWith("/app")) return;

  if (url.pathname.startsWith("/app/_next/static/")) {
    // Content-hashed build assets are immutable: cache-first.
    event.respondWith(
      caches.match(request).then((hit) => hit ?? fetchAndCache(request)),
    );
    return;
  }

  // HTML and the rest of the shell: network-first so updates land on next
  // load, falling back to cache when the Hub is unreachable.
  event.respondWith(
    fetchAndCache(request).catch(async () => {
      const hit = await caches.match(request);
      if (hit) return hit;
      if (request.mode === "navigate") {
        const shell = await caches.match(SHELL);
        if (shell) return shell;
      }
      return Response.error();
    }),
  );
});

async function fetchAndCache(request) {
  const resp = await fetch(request);
  if (resp.ok) {
    const copy = resp.clone();
    caches.open(CACHE).then((cache) => cache.put(request, copy));
  }
  return resp;
}
