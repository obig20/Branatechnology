const CACHE = 'daily-close-shell-v4';
const scopePath = new URL(self.registration.scope).pathname;
const basePath = scopePath.endsWith('/') ? scopePath : `${scopePath}/`;
const SHELL = [basePath, `${basePath}index.html`, `${basePath}manifest.webmanifest`, '/icons/icon.svg'];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith('daily-close-shell-') && key !== CACHE)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || request.method !== 'GET') return;

  // Never intercept or cache live API responses or public token endpoints
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/confirm-balance/') || url.pathname === '/health') {
    return;
  }

  // Navigation requests (SPA boot even when server/power is down): return cached shell immediately
  // and refresh index.html in background when reachable
  if (request.mode === 'navigate') {
    event.respondWith(
      caches.open(CACHE).then(async (cache) => {
        const cached = (await cache.match(`${basePath}index.html`)) || (await cache.match(basePath));
        const networkUpdate = fetch(request)
          .then((response) => {
            if (response && response.ok) {
              void cache.put(`${basePath}index.html`, response.clone());
            }
            return response;
          })
          .catch(() => null);

        if (cached) {
          void networkUpdate;
          return cached;
        }
        const live = await networkUpdate;
        return live || new Response('Offline — open from installed Daily Close icon.', { status: 503 });
      }),
    );
    return;
  }

  const isShellAsset =
    url.pathname === basePath ||
    url.pathname === `${basePath}index.html` ||
    url.pathname === `${basePath}manifest.webmanifest` ||
    url.pathname === '/manifest.webmanifest' ||
    url.pathname.startsWith('/assets/') ||
    url.pathname.startsWith(`${basePath}assets/`) ||
    url.pathname.startsWith('/icons/') ||
    url.pathname.startsWith(`${basePath}icons/`);
  if (!isShellAsset) return;

  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            void caches.open(CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => caches.match(`${basePath}index.html`) || caches.match(basePath));
    }),
  );
});
