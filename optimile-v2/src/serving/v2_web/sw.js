/* Same-origin app shell and bundled Cairo basemap only. No OSM tile or
 * per-user API response caching. Route/checkpoint data lives in IndexedDB.
 */
"use strict";
// Bump this version whenever the app shell or bundled map changes.
const CACHE = "optimile-shell-v2-20261225-4";
const ROOT = "/static/v2/";
const SHELL = ["/", "/brand/logo-dark.png", "/brand/logo-light.png",
  ROOT + "manifest.webmanifest", ROOT + "icon-192.png", ROOT + "icon-512.png",
  ...["product.css", "rtl.css", "i18n.js", "offline.js", "map.js", "saved.js", "app.js", "dynamic.js",
    "vendor/leaflet/leaflet.css", "vendor/leaflet/leaflet.js"].map(x => ROOT + x),
  ...["layers.png","layers-2x.png","marker-icon.png","marker-icon-2x.png","marker-shadow.png"]
    .map(x => ROOT + "vendor/leaflet/images/" + x)];
const MAP = "/api/v2/basemap", CATALOG = "/api/v2/dispatch/catalog";
async function warm() {
  const cache = await caches.open(CACHE);
  for (const path of [MAP, CATALOG]) {
    if (await cache.match(path)) continue;
    try {
      const response = await fetch(path, { cache: "no-cache" });
      if (response.ok) await cache.put(path, response);
    } catch { /* optional assets can be prepared later */ }
  }
  return Boolean(await cache.match(MAP) && await cache.match("/"));
}
self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await cache.addAll(SHELL.map(x => new Request(x, {cache: "reload"})));
    await warm();
    await self.skipWaiting();
  })());
});
self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const name of await caches.keys())
      if (name.startsWith("optimile-shell-") && name !== CACHE) await caches.delete(name);
    await self.clients.claim();
  })());
});
self.addEventListener("message", (event) => {
  if (event.data?.kind !== "prepare-offline") return;
  event.waitUntil(warm().then(ready => event.source?.postMessage({kind: "offline-prepared", ready})));
});
async function serve(request, path, networkFirst) {
  const cache = await caches.open(CACHE);
  if (!networkFirst) {
    const cached = await cache.match(path);
    if (cached) return cached;
  }
  try {
    const response = await fetch(request);
    if (response.ok) await cache.put(path, response.clone());
    return response;
  } catch (error) {
    const cached = await cache.match(path);
    if (cached) return cached;
    throw error;
  }
}
self.addEventListener("fetch", (event) => {
  const {request} = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  const path = url.pathname;
  if (request.mode === "navigate" && path === "/")
    // Serve this worker's coherent version of HTML and scripts. A new SW
    // installs a complete new shell before replacing this version.
    event.respondWith(serve(request, "/", false));
  else if (path === MAP || SHELL.includes(path) || path === CATALOG)
    event.respondWith(serve(request, path, path === CATALOG));
});
