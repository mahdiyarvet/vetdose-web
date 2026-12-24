// VetDose Pro Service Worker
//
// The free host goes to sleep when nobody visits and takes about a minute to wake.
// So: ask the network first (dose fixes reach users), but if it has not answered in a
// few seconds, show the stored copy instead and let the request finish in the background.
// A stored dose is marked with the header X-From-Cache so the app can say so and fetch
// the fresh one (X-Fresh: 1 means "network only, no waiting rule").
//
// Bump CACHE when this logic changes. Bump DATA when the shape of the /api/ answers
// changes (a stored answer from the old shape must never be shown).
const CACHE = "vetdose-v36";
const DATA = "vetdose-data-v1";
// Short: from Iran even an awake host takes a few seconds, and the fresh answer still replaces
// the stored one (app.js keepFresh), so the vet should not stare at a blank screen meanwhile.
const PAGE_WAIT = 1000;
const DATA_WAIT = 1500;

// The page, its scripts, styles and fonts: stored when the worker installs, so the very
// next visit opens at once even if the server is asleep
async function precache() {
  const cache = await caches.open(CACHE);
  const add = url => cache.add(new Request(url, {cache: "reload"})).catch(() => {});
  const html = await (await fetch("/", {cache: "reload"})).text();
  const urls = new Set(["/", "/manifest.json", "/static/icon_192.png?v=2", "/static/icon_96.png?v=2"]);
  for (const m of html.matchAll(/(?:href|src)="(\/static\/[^"]+)"/g)) urls.add(m[1]);
  await Promise.all([...urls].map(add));
  // fonts and icons are named inside the stylesheets
  for (const css of [...urls].filter(u => /\.css(\?|$)/.test(u))) {
    const text = await (await cache.match(css))?.clone().text() || "";
    const base = new URL(css, location.origin);
    for (const m of text.matchAll(/url\(\s*['"]?([^'")]+?)['"]?\s*\)/g)) {
      if (m[1].startsWith("data:")) continue;
      const font = new URL(m[1], base);
      if (font.origin === location.origin) await add(font.pathname + font.search);
    }
  }
}

self.addEventListener("install", e => {
  e.waitUntil(precache().catch(() => {}));
  self.skipWaiting();
});

self.addEventListener("activate", e => {
  e.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE && k !== DATA).map(k => caches.delete(k)))
    )
  );
  self.clients.claim();
});

function marked(response) {
  const headers = new Headers(response.headers);
  headers.set("X-From-Cache", "1");
  return new Response(response.body, {status: response.status, statusText: response.statusText, headers});
}

self.addEventListener("fetch", e => {
  const req = e.request;
  const url = new URL(req.url);
  // Only our own GET requests; the wake-up call must really reach the server
  if (req.method !== "GET" || url.origin !== location.origin
      || url.pathname === "/health" || url.pathname === "/sw.js") return;
  // Only the app itself has a stored copy. Sign-in, sign-up, profile and admin pages always
  // come from the server: the stored app must never appear in their place on a slow network.
  if (req.mode === "navigate" && url.pathname !== "/") return;

  const isApi = url.pathname.startsWith("/api/");
  const cacheName = isApi ? DATA : CACHE;
  const offline = () => isApi
    ? new Response('{"error":"offline"}', {status: 503, headers: {"Content-Type": "application/json"}})
    : Response.error();

  // Store only what is really ours: the host's "waking up" page must never replace the app
  const genuine = async res => {
    if (!res.ok) return false;
    const type = res.headers.get("Content-Type") || "";
    if (isApi) return type.includes("application/json");
    if (type.includes("text/html")) return (await res.clone().text()).includes('id="refChooser"');
    return true;
  };
  const network = fetch(req).then(res => {
    const copy = res.clone();
    genuine(res).then(ok => ok && caches.open(cacheName).then(c => c.put(req, copy)));
    return res;
  });
  e.waitUntil(network.catch(() => {}));   // let it finish and refresh the store

  if (req.headers.get("X-Fresh") === "1") {
    e.respondWith(network);
    return;
  }

  e.respondWith((async () => {
    const cache = await caches.open(cacheName);
    // Scripts, styles and fonts: use the stored one at once (their address carries the version,
    // and the request above refreshes the store for next time). Pages and doses wait for the server.
    if (!isApi && req.mode !== "navigate") {
      const hit = await cache.match(req);
      if (hit) return hit;
    }
    const wait = new Promise(resolve => setTimeout(() => resolve(null), isApi ? DATA_WAIT : PAGE_WAIT));
    let early = null;
    try {
      early = await Promise.race([network, wait]);
      if (early && early.status < 500) return early;
    } catch (err) { /* the network failed at once: fall through to the store */ }
    // a page is the same page whatever the query string; a script or a dose is not
    const stored = await cache.match(req) || (req.mode === "navigate"
      ? await cache.match("/", {ignoreSearch: true}) : null);
    if (stored) return isApi ? marked(stored) : stored;
    // nothing stored: show the host's own answer, or wait for the server if it has not spoken
    return early || network.catch(offline);
  })());
});
