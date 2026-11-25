const CACHE = 'daily-close-shell-v3';
const SHELL = ['/', '/index.html', '/manifest.webmanifest', '/icons/icon.svg'];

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
        const cached = (await cache.match('/index.html')) || (await cache.match('/'));
        const networkUpdate = fetch(request)
          .then((response) => {
            if (response && response.ok) {
              void cache.put('/index.html', response.clone());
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
    url.pathname === '/' ||
    url.pathname === '/index.html' ||
    url.pathname.startsWith('/assets/') ||
    url.pathname === '/manifest.webmanifest' ||
    url.pathname.startsWith('/icons/');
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
        .catch(() => caches.match('/index.html') || caches.match('/'));
    }),
  );
});
