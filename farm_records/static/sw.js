/* Caches the app shell and the entry pages (they hold only a batch name and date) so entry works with no signal.
   Network first with a short timeout: on slow data the cached page appears fast. POSTs are never cached. */
var V = 'farm-v44', SHELL = ['/static/css/farm.css', '/static/js/queue.js', '/static/js/reveal.js', '/static/manifest.json', '/static/icon.svg', '/static/fonts/nunito-400.woff2', '/static/fonts/nunito-600.woff2', '/static/fonts/nunito-700.woff2', '/static/fonts/nunito-800.woff2'];
var PAGES = /^\/(worker\/|worker\/entries\/|worker\/add\/|more\/|waiting\/|notes\/new\/|vaccines\/|vaccines\/\d+\/given\/|batch\/\d+\/(daily|weekly|feed|lights)\/)?$/;  // query strings are part of the cache key, so week and month pages work offline once visited
self.addEventListener('install', function (e) { e.waitUntil(caches.open(V).then(function (c) { return c.addAll(SHELL); }).then(function () { return self.skipWaiting(); })); });
self.addEventListener('activate', function (e) {
  e.waitUntil(caches.keys().then(function (ks) { return Promise.all(ks.filter(function (k) { return k !== V; }).map(function (k) { return caches.delete(k); })); }).then(function () { return self.clients.claim(); }));
});
self.addEventListener('message', function (e) { if (e.data === 'clear') caches.delete(V); });
self.addEventListener('fetch', function (e) {
  var r = e.request, u = new URL(r.url);
  if (r.method !== 'GET' || u.origin !== location.origin) return;
  if (u.pathname.indexOf('/static/') === 0) {
    // stale-while-revalidate: instant from cache, refreshed in the background so updates reach phones
    e.respondWith(caches.open(V).then(function (c) {
      return c.match(r).then(function (hit) {
        var net = fetch(r).then(function (res) { if (res.ok) c.put(r, res.clone()); return res; }).catch(function () { return hit; });
        return hit || net;
      });
    }));
    return;
  }
  if ((r.mode === 'navigate' || u.pathname === '/waiting/') && PAGES.test(u.pathname)) {
    e.respondWith(new Promise(function (resolve) {
      var done = false;
      var timer = setTimeout(function () { caches.match(r).then(function (hit) { if (hit && !done) { done = true; resolve(hit); } }); }, 4000);
      fetch(r).then(function (res) {
        clearTimeout(timer);
        if (res.ok && !res.redirected) { var cp = res.clone(); caches.open(V).then(function (c) { c.put(r, cp); }); }
        if (!done) { done = true; resolve(res); }
      }).catch(function () {
        clearTimeout(timer);
        caches.match(r).then(function (hit) { if (!done) { done = true; resolve(hit || new Response('You are offline and this page was not saved yet. Open it once with signal.', { status: 503, headers: { 'Content-Type': 'text/plain' } })); } });
      });
    }));
  }
});
