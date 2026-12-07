// VetDose Pro Service Worker
const CACHE = "vetdose-v19";
const OFFLINE_URLS = ["/", "/api/drugs"];

self.addEventListener("install", e => {
  e.waitUntil(
    caches.open(CACHE).then(cache =>
      cache.addAll(OFFLINE_URLS).catch(() => {})
    )
  );
  self.skipWaiting();
});

self.addEventListener("activate", e => {
  e.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))
    )
  );
  self.clients.claim();
});

// Network first, so dose fixes reach users; the cache is only for offline use.
self.addEventListener("fetch", e => {
  const isApi = e.request.url.includes("/api/");
  const offline = () => new Response('{"error":"offline"}',
    {status: 503, headers: {"Content-Type": "application/json"}});

  // Dose data and calculations are never cached
  if (isApi) {
    e.respondWith(fetch(e.request).catch(offline));
    return;
  }
  e.respondWith(
    fetch(e.request).then(res => {
      if (res.ok && e.request.method === "GET") {
        const clone = res.clone();
        caches.open(CACHE).then(c => c.put(e.request, clone));
      }
      return res;
    }).catch(() => caches.match(e.request).then(c => c || caches.match("/")))
  );
});
