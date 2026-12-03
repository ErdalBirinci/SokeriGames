/* SOKERI — offline cache for the collection page and its legal pages.
   Navigations go to the network first so a changed page is never stale; static
   files are served from the cache and refreshed in the background. Bump CACHE
   when the shell changes. */

var CACHE = 'sokeri-v1';

var CORE = [
  './',
  './index.html',
  './styles.css',
  './main.js',
  './manifest.webmanifest',
  './for-educators.html',
  './privacy.html',
  './terms.html',
  './medical-disclaimer.html',
  './accessibility.html',
  './licences.html',
  './404.html',
  './assets/fonts/inter-latin.woff2',
  './assets/fonts/space-grotesk-latin.woff2',
  './assets/fonts/jetbrains-mono-latin.woff2'
];

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE)
      .then(function (cache) { return cache.addAll(CORE); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys()
      .then(function (keys) {
        return Promise.all(keys.filter(function (key) { return key !== CACHE; })
          .map(function (key) { return caches.delete(key); }));
      })
      .then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('fetch', function (event) {
  var request = event.request;
  if (request.method !== 'GET') return;

  var url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then(function (response) {
          var copy = response.clone();
          caches.open(CACHE).then(function (cache) { cache.put(request, copy); });
          return response;
        })
        .catch(function () {
          return caches.match(request).then(function (hit) {
            return hit || caches.match('./index.html');
          });
        })
    );
    return;
  }

  event.respondWith(
    caches.match(request).then(function (hit) {
      var network = fetch(request)
        .then(function (response) {
          if (response && response.ok) {
            var copy = response.clone();
            caches.open(CACHE).then(function (cache) { cache.put(request, copy); });
          }
          return response;
        })
        .catch(function () { return hit; });
      return hit || network;
    })
  );
});
