/* Alerte trottoir — fonctionnement hors ligne
   - la page est gardée en mémoire (réseau d'abord, mémoire si pas d'Internet)
   - les fonds de carte déjà affichés sont gardés (au plus MAX_TILES tuiles)
   - rues.json et les serveurs OpenStreetMap passent directement (les rues sont dans IndexedDB) */
const APP = 'trottoir-app-v15';
const TILES = 'trottoir-tuiles-v1';
const MAX_TILES = 4000;
const SHELL = ['./', './index.html', './manifest.json', './icon.svg'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(APP).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((ks) => Promise.all(ks.filter((k) => k !== APP && k !== TILES).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

let puts = 0;
async function trim() {
  const c = await caches.open(TILES);
  const ks = await c.keys();
  for (let i = 0; i < ks.length - MAX_TILES; i++) await c.delete(ks[i]);
}

self.addEventListener('fetch', (e) => {
  const r = e.request;
  if (r.method !== 'GET') return;
  const u = new URL(r.url);

  if (/arcgisonline\.com$|tile\.openstreetmap\.org$/.test(u.hostname)) {
    e.respondWith(
      caches.open(TILES).then((c) =>
        c.match(r).then((hit) =>
          hit ||
          fetch(r).then((res) => {
            if (res.ok && res.type !== 'opaque') {
              c.put(r, res.clone());
              if (++puts % 100 === 0) trim();
            }
            return res;
          }).catch(() => new Response('', { status: 504 }))
        )
      )
    );
    return;
  }

  if (u.origin === self.location.origin && !/(rues[^/]*\.json|\.apk)$/.test(u.pathname)) {
    e.respondWith(
      fetch(r).then((res) => {
        if (res.ok) caches.open(APP).then((c) => c.put(r, res.clone()));
        return res;
      }).catch(() => caches.match(r, { ignoreSearch: true }).then((h) => h || caches.match('./index.html')))
    );
  }
});
