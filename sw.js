const SHELL_RELEASE = 'v1-7-1-r2';
const CACHE_NAME = 'moba-lab-shell-' + SHELL_RELEASE;
const APP_PAGES = ['./', './index.html'];
const APP_ASSETS = ['./manifest.webmanifest', './icon-192.png', './icon-512.png'];
const SHELL_MARKER = `<meta name="moba-lab-shell" content="${SHELL_RELEASE}">`;

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const pages = await Promise.all(APP_PAGES.map(async path => {
      const request = new Request(new URL(path, self.registration.scope), {cache: 'reload'});
      const response = await fetch(request);
      if (!response.ok || !response.headers.get('Content-Type')?.includes('text/html') ||
          !(await response.clone().text()).includes(SHELL_MARKER)) {
        throw new Error('MOBA LAB HTML does not match the Service Worker release');
      }
      return [request, response];
    }));
    const cache = await caches.open(CACHE_NAME);
    const assets = APP_ASSETS.map(path => new Request(new URL(path, self.registration.scope), {cache: 'reload'}));
    await cache.addAll(assets);
    await Promise.all(pages.map(([request, response]) => cache.put(request, response)));
  })());
});

self.addEventListener('message', event => {
  if (event.data?.type === 'ACTIVATE_UPDATE') event.waitUntil(self.skipWaiting());
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(key => key.startsWith('moba-lab-shell-') && key !== CACHE_NAME).map(key => caches.delete(key)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || new URL(request.url).origin !== self.location.origin) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE_NAME);
    const cached = await cache.match(request);
    if (cached) return cached;
    try {
      return await fetch(request);
    } catch (error) {
      if (request.mode !== 'navigate') throw error;
      return (await cache.match('./index.html')) || Response.error();
    }
  })());
});
