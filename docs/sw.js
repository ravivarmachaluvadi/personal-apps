/* sw.js — the service worker for every Personal Apps page. Two jobs:
 *
 * 1. Opening with no signal. Each app already keeps its data in the browser (and uploads it on the next
 *    sign-in), but until Dec 2026 the pages themselves came only from the network, so the installed app could
 *    not open at all in a gym basement or on a bus. Now every same-site page and file is copied into a cache
 *    as it loads, and the apps are fetched once when the worker installs, so the installed app opens offline.
 *    It is NETWORK FIRST: online you always get the newest version (and the cached copy is refreshed); the
 *    cached copy is used only when the network fails, or gives no answer within 4 seconds (that slow answer
 *    still refreshes the cache when it arrives). Once a request has failed or timed out, for the next 30 seconds
 *    a page's scripts and files take the saved copy at once (the network is still asked, to refresh it), so
 *    they do not each add 4 seconds to the page's own wait; opening a page always tries the network first, so
 *    coming back into signal gets the newest page at once. Other sites' requests (Google sign-in, the Drive
 *    API, fonts) are never touched: the worker does not answer them, so the browser sends them as it always did.
 *
 * 2. Notifications. Chrome for Android refuses `new Notification()` from a page; it only shows notifications
 *    raised through a service worker registration (`registration.showNotification`). Spine Bell, Tally Board,
 *    Dumbbell Dojo, Event Log and Drop Tray use it for their banners.
 *
 * Limits worth knowing: this does not keep a page alive in the background. A phone browser still pauses a page
 * that is not on screen, so a countdown cannot ring from the background; Spine Bell's "hand off to the Clock
 * app" link (Android) is the reliable route for that. Signing in and Shoebox (which browses Drive itself) need
 * the network by nature.
 *
 * PRECACHE must name files that exist; tools/build-site.py checks that, and that every app in app-nav.js is in
 * it. Changing this file (any byte) makes browsers install it again, which fetches PRECACHE afresh.
 */
var CACHE = 'personal-apps-pages-v1';
var PRECACHE = [
  './', 'index.html', 'app-nav.js', 'drive-sync.js', 'config.js', 'event-core.js', 'sign.js', 'manifest.webmanifest',
  'icons/icon-192.png', 'icons/icon-512.png', 'icons/maskable-512.png', 'data/keycap-atlas.json',
  'asana-rounds.html', 'drop-tray.html', 'strongroom.html', 'hack-shelf.html', 'shoebox.html',
  'tally-board.html', 'spine-bell.html', 'dumbbell-dojo.html', 'keycap-atlas.html', 'event-log.html',
  'sign-desk.html', 'order-again.html', 'time-took.html', 'health-record.html', 'steady-pace.html',
  'flow-lens.html'
];
var WAIT_MS = 4000, BAD_MS = 30000;
var badUntil = 0;   // the network failed or was slow a moment ago: until then, a page's files go out from the saved copy at once

self.addEventListener('install', function (e) {
  /* one file failing (a flaky connection) must not stop the worker installing: the rest are still saved, and
     any page is saved anyway the first time it is opened */
  e.waitUntil(caches.open(CACHE).then(function (c) {
    return Promise.all(PRECACHE.map(function (u) {
      return fetch(u, { cache: 'no-cache' }).then(function (r) { if (r.ok) return c.put(u, r); }).catch(function () {});
    }));
  }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener('activate', function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k.indexOf('personal-apps-pages-') === 0 && k !== CACHE; })
      .map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

function offlinePage() {
  var html = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>Offline</title><body style="font:16px/1.5 system-ui,sans-serif;max-width:32em;margin:3em auto;padding:0 1em">' +
    '<h1 style="font-size:20px">No connection</h1><p>This page has not been saved on this device yet. Open it once ' +
    'while online and it will open without a connection after that.</p><p><a href="./">Home</a></p>';
  return new Response(html, { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}

self.addEventListener('fetch', function (e) {
  var req = e.request;
  if (req.method !== 'GET' || req.headers.has('range')) return;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  var nav = req.mode === 'navigate';
  e.respondWith(caches.open(CACHE).then(function (c) {
    var fromNet = fetch(req).then(function (r) {
      if (r.ok && r.type === 'basic') { var copy = r.clone(); c.put(req, copy).catch(function () {}); }
      return r;
    });
    var cached = function () {
      return c.match(req, { ignoreSearch: nav }).then(function (hit) {
        if (hit) return hit;
        throw new Error('not cached');
      });
    };
    /* quick: the network failed or went quiet a moment ago, so a page's file takes the saved copy at once */
    var quick = !nav && Date.now() < badUntil;
    return new Promise(function (resolve, reject) {
      var done = false;
      function finish(r) { if (!done) { done = true; resolve(r); } }
      var t = setTimeout(function () {
        if (!quick) badUntil = Date.now() + BAD_MS;   // a real 4-second silence
        cached().then(finish, function () {});
      }, quick ? 0 : WAIT_MS);
      /* an answer in time, or any answer after a quick copy went out, means the network is back */
      fromNet.then(function (r) { clearTimeout(t); if (quick || !done) badUntil = 0; finish(r); }, function () {
        clearTimeout(t); badUntil = Date.now() + BAD_MS;
        cached().then(finish, function () { if (nav) finish(offlinePage()); else if (!done) { done = true; reject(new TypeError('offline')); } });
      });
    });
  }));
});

self.addEventListener('notificationclick', function (e) {
  e.notification.close();
  var url = (e.notification.data && e.notification.data.url) || './';
  var base = url.split('#')[0];
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (list) {
    for (var i = 0; i < list.length; i++) {
      if (list[i].url.split('#')[0] === base) return list[i].focus();
    }
    return self.clients.openWindow(url);
  }));
});
