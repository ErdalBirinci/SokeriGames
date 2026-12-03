/* SOKERI — retirement worker.
   The site no longer caches itself: GitHub Pages already sends ETag and
   Last-Modified, and the old cache-first worker could serve a stylesheet from
   before a deploy. This file exists only so a browser that installed the old
   worker can fetch an update, delete that worker's cache and unregister it.
   It handles no fetch events and caches nothing. */

self.addEventListener('install', function () {
  self.skipWaiting();
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys()
      .then(function (keys) {
        return Promise.all(keys.filter(function (key) {
          return key.indexOf('sokeri-') === 0;
        }).map(function (key) {
          return caches.delete(key);
        }));
      })
      .then(function () {
        return self.registration.unregister();
      })
  );
});
