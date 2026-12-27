/* app-nav.js — the strip across the top of every Personal Apps page: Home, the apps you use most, then More with
 * the rest and Games.
 *
 * tools/build-site.py puts <script src="app-nav.js"></script> right after each app page's <body>, and Home has
 * it by hand, so the strip is in place before the page's own content is parsed and nothing jumps on load.
 *
 * Where a link opens:
 *   - in an app, every strip link opens in the same tab (Ctrl+click or middle-click still gives a new one);
 *   - on Home in a browser tab, strip links open new tabs, like Home's cards, so Home stays open;
 *   - in the installed app (display-mode standalone), every same-site link on Home opens in the same window
 *     as well, so the phone's Back works and you never drop out into Chrome. A Back arrow is shown, only in the
 *     installed app (a browser tab has its own) and only when there is a page to go back to.
 * Before leaving through the strip, or through a Home link in the installed app, any change still waiting is
 * saved to Drive first (DriveStore.flushAll, at most 2.5 s), instead of being left behind on this device.
 *
 * A page can ask to be left only on purpose: if it defines window.APPNAV_GUARD and that returns a sentence (Spine
 * Bell and Asana Rounds do, while a countdown runs), the strip and the Back arrow first ask "Leave this page?"
 * with that sentence: Stay (already chosen; Esc and a tap outside do the same), Open in a new tab (browser tab
 * only; installed, a new tab would drop you out of the app) or Leave anyway. Ctrl+click never asks: it keeps this
 * page open.
 *
 * Keys (laptop): Alt+0 is Home and Alt+1 to Alt+9 the first nine apps in the strip's order, the same as a click on
 * the strip (so the question above and the save still happen; on Home in a browser tab it opens a new tab, like
 * Home's links). They do nothing while you type in a box, while a dialog is open, with Ctrl, Shift or Cmd held,
 * or when the page has already used the key (it called preventDefault: Keycap Atlas's drill does).
 *
 * This file also registers sw.js on every page (the cache that lets the installed app open with no signal), and
 * marks <html data-installed> in the installed app, so Home can hide its "Install it on a phone" card.
 *
 * The page list below must match Home's app cards (file, order, icon); the build refuses to ship them apart.
 * window.APPNAV_TEST_INSTALLED === true (set by tools/check-nav.py) counts as installed: Chrome cannot fake
 * display-mode for a test. Everything is built with createElement/textContent, and every class name starts with
 * appnav- so a page's own rules (Dumbbell Dojo's .more, for one) never reach the strip.
 */
(function () {
  'use strict';
  if (window.__appnav) return;
  window.__appnav = true;

  /* most used first, by when each app last saved something to Drive (checked 27 Dec 2026). The first SHOWN are in the
     strip and the rest are under More; an app from there joins the strip while you are on it */
  var PAGES = [
    { file: 'dumbbell-dojo.html', name: 'Dumbbell Dojo', short: 'Dojo', icon: '🏋️' },
    { file: 'asana-rounds.html', name: 'Asana Rounds', short: 'Asana', icon: '🧘' },
    { file: 'spine-bell.html', name: 'Spine Bell', short: 'Spine Bell', icon: '🔔' },
    { file: 'time-took.html', name: 'Time Took', short: 'Time Took', icon: '⏳' },
    { file: 'event-log.html', name: 'Event Log', short: 'Event Log', icon: '🗓️' },
    { file: 'order-again.html', name: 'Order Again', short: 'Order Again', icon: '🍽️' },
    { file: 'strongroom.html', name: 'Strongroom', short: 'Strongroom', icon: '🔐' },
    { file: 'drop-tray.html', name: 'Drop Tray', short: 'Drop Tray', icon: '📋' },
    { file: 'health-record.html', name: 'Health Record', short: 'Health', icon: '🩺' },
    { file: 'hack-shelf.html', name: 'Hack Shelf', short: 'Hack Shelf', icon: '🧰' },
    { file: 'sign-desk.html', name: 'Sign Desk', short: 'Sign Desk', icon: '✍️' },
    { file: 'shoebox.html', name: 'Shoebox', short: 'Shoebox', icon: '📦' },
    { file: 'tally-board.html', name: 'Tally Board', short: 'Tally', icon: '📌' },
    { file: 'keycap-atlas.html', name: 'Keycap Atlas', short: 'Keycap', icon: '⌨️' }
  ];
  var SHOWN = 8;
  var NS = 'http://www.w3.org/2000/svg';
  var ICON = { home: 'M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z', back: 'M15 5l-7 7 7 7', more: 'M5 9l7 7 7-7' };

  var path = location.pathname, FILE = path.slice(path.lastIndexOf('/') + 1) || 'index.html';
  var ON_HOME = FILE === 'index.html';
  var INSTALLED = (function () {
    if (window.APPNAV_TEST_INSTALLED === true || navigator.standalone === true) return true;
    try { return ['standalone', 'window-controls-overlay', 'fullscreen'].some(function (m) { return window.matchMedia('(display-mode: ' + m + ')').matches; }); }
    catch (e) { return false; }
  })();
  if (INSTALLED) document.documentElement.setAttribute('data-installed', '');

  /* the offline cache (sw.js); registered once the page has loaded, so it never competes with the page itself */
  if ('serviceWorker' in navigator && /^https?:$/.test(location.protocol)) {
    var reg = function () { try { navigator.serviceWorker.register('sw.js').catch(function () {}); } catch (e) {} };
    if (document.readyState === 'complete') reg(); else window.addEventListener('load', reg);
  }

  /* at 1280 px every name in the strip fits, also with a ninth app that has joined it (tools/check-nav.py); when they do
     not fit, the strip shows icons only (appnav-compact). More sits outside the part that scrolls, so it is always there */
  var CSS = '.appnav{display:block;position:sticky;top:0;z-index:15;margin:0;padding:0;background:var(--surface,#fff);color:var(--text,#1c2129);' +
      'border-bottom:1px solid var(--line,#d4d9e1);font:600 13.5px/1.2 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;letter-spacing:0;' +
      '-webkit-font-smoothing:antialiased;-webkit-tap-highlight-color:transparent;text-align:left}' +
    '.appnav-in{display:flex;align-items:center;gap:6px;max-width:1280px;margin:0 auto;padding:4px 8px;box-sizing:border-box}' +
    '.appnav-fixed{display:flex;align-items:center;gap:2px;flex:none;padding-right:6px;border-right:1px solid var(--line,#d4d9e1)}' +
    '.appnav-list{display:flex;align-items:center;gap:0;flex:1 1 auto;min-width:0;overflow-x:auto;overflow-y:hidden;overscroll-behavior-x:contain;scrollbar-width:none;position:relative}' +
    '.appnav-list::-webkit-scrollbar{display:none}' +
    '.appnav-list.appnav-more{-webkit-mask-image:linear-gradient(to right,#000 calc(100% - 28px),transparent);mask-image:linear-gradient(to right,#000 calc(100% - 28px),transparent)}' +
    '.appnav a.appnav-item,.appnav button.appnav-back,.appnav button.appnav-rest{display:inline-flex;align-items:center;justify-content:center;gap:6px;flex:none;box-sizing:border-box;' +
      'min-width:38px;height:38px;margin:0;padding:0 8px;border:0;border-radius:9px;background:transparent;color:inherit;font:inherit;' +
      'text-decoration:none;white-space:nowrap;cursor:pointer;box-shadow:none}' +
    '.appnav a.appnav-item:hover,.appnav button.appnav-back:hover,.appnav button.appnav-rest:hover,.appnav button.appnav-rest[aria-expanded="true"]{background:var(--surface-2,#f2f4f7);text-decoration:none}' +
    '.appnav a.appnav-item[aria-current="page"]{background:var(--surface-2,#f2f4f7);box-shadow:inset 0 -3px 0 var(--accent,#e0562b)}' +
    '.appnav .appnav-ic{font-size:18px;line-height:1;font-weight:400}' +
    '.appnav svg{width:19px;height:19px;flex:none;display:block}' +
    '.appnav .appnav-t{display:inline}' +
    '.appnav button.appnav-rest{padding:0 10px;font-size:13.5px;text-transform:none;letter-spacing:0;width:auto}' +
    '.appnav button.appnav-rest svg{width:14px;height:14px}' +
    '.appnav button.appnav-rest[aria-expanded="true"] svg{transform:rotate(180deg)}' +
    '.appnav.appnav-compact .appnav-in a.appnav-item{padding:0 4px}' +
    '.appnav.appnav-compact .appnav-in a.appnav-item .appnav-t{display:none}' +
    '.appnav .appnav-menu{position:absolute;top:100%;right:max(8px,calc((100% - 1280px)/2 + 8px));box-sizing:border-box;width:min(400px,calc(100% - 16px));max-height:calc(100vh - 56px);overflow:auto;' +
      'display:grid;grid-template-columns:1fr 1fr;gap:4px;margin:4px 0 0;padding:8px;border:1px solid var(--line,#d4d9e1);border-radius:14px;background:var(--surface,#fff);color:var(--text,#1c2129);' +
      'box-shadow:0 18px 50px rgba(0,0,0,.28)}' +
    '.appnav .appnav-menu a.appnav-item{height:46px;justify-content:flex-start;gap:10px;padding:0 10px;font-size:14.5px;min-width:0}' +
    '.appnav.appnav-compact .appnav-in a.appnav-item[aria-current="page"] .appnav-t{display:inline}' +
    '.appnav.appnav-compact .appnav-in a.appnav-item[aria-current="page"]{padding:0 8px}' +
    '.appnav a.appnav-item:focus-visible,.appnav button.appnav-back:focus-visible,.appnav button.appnav-rest:focus-visible{outline:3px solid var(--accent,#e0562b);outline-offset:-3px}' +
    '.appnav [hidden]{display:none!important}' +
    '@media print{.appnav{display:none!important}}' +
    /* the question before leaving a running timer; every property set, so a page's own dialog/button/p rules cannot reach it */
    'dialog.appnav-dlg{box-sizing:border-box;width:min(420px,calc(100vw - 32px));max-width:none;max-height:calc(100vh - 32px);margin:auto;padding:0;' +
      'border:1px solid var(--line,#d4d9e1);border-radius:16px;background:var(--surface,#fff);color:var(--text,#1c2129);overflow:auto;' +
      'box-shadow:0 30px 80px rgba(0,0,0,.35);font:400 15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;letter-spacing:0;text-align:left}' +
    'dialog.appnav-dlg::backdrop{background:rgba(0,0,0,.45)}' +
    '.appnav-dlg .appnav-dlg-in{padding:20px 20px 18px}' +
    '.appnav-dlg h2.appnav-dlg-t{margin:0 0 8px;padding:0;font:700 18px/1.3 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--text,#1c2129);letter-spacing:0;text-transform:none}' +
    '.appnav-dlg p.appnav-dlg-p{margin:0 0 18px;padding:0;font:inherit;color:var(--text,#1c2129)}' +
    '.appnav-dlg .appnav-dlg-b{display:flex;flex-wrap:wrap;gap:8px;justify-content:flex-end}' +
    '.appnav-dlg button.appnav-dlg-btn{box-sizing:border-box;min-height:42px;margin:0;padding:8px 14px;border:1px solid var(--line,#d4d9e1);border-radius:10px;' +
      'background:var(--surface-2,#f2f4f7);color:var(--text,#1c2129);font:600 14.5px/1.2 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;cursor:pointer;box-shadow:none;text-transform:none;width:auto}' +
    '.appnav-dlg button.appnav-dlg-btn:hover{border-color:var(--accent,#e0562b)}' +
    '.appnav-dlg button.appnav-dlg-stay{border:2px solid var(--accent,#e0562b)}' +
    '.appnav-dlg button.appnav-dlg-btn:focus-visible{outline:3px solid var(--accent,#e0562b);outline-offset:2px}' +
    '.appnav-dlg [hidden]{display:none!important}';

  function svg(d) {
    var s = document.createElementNS(NS, 'svg'), p = document.createElementNS(NS, 'path');
    [['viewBox', '0 0 24 24'], ['fill', 'none'], ['stroke', 'currentColor'], ['stroke-width', '2'], ['stroke-linecap', 'round'], ['stroke-linejoin', 'round'], ['aria-hidden', 'true']]
      .forEach(function (a) { s.setAttribute(a[0], a[1]); });
    p.setAttribute('d', d); s.appendChild(p); return s;
  }
  function text(cls, t) { var s = document.createElement('span'); s.className = cls; s.textContent = t; return s; }
  function item(href, name, short, icon, current, key) {
    var a = document.createElement('a');
    a.className = 'appnav-item'; a.href = href; a.setAttribute('aria-label', name); a.title = key ? name + ' (Alt+' + key + ')' : name;
    if (key) a.setAttribute('aria-keyshortcuts', 'Alt+' + key);
    if (current) a.setAttribute('aria-current', 'page');
    if (typeof icon === 'string') { var i = text('appnav-ic', icon); i.setAttribute('aria-hidden', 'true'); a.appendChild(i); } else a.appendChild(icon);
    a.appendChild(text('appnav-t', short));
    return a;
  }

  /* ---- leaving: save what is waiting, then go */
  var leaving = false;   // only while the save is under way: a second tap then would start a second save
  function leave(go) {
    if (leaving) return;
    leaving = true;
    /* cleared before going, not after: Back can restore this page from the back/forward cache exactly as it was
       left, and a flag still set then would make every tap on the strip do nothing */
    function now() { leaving = false; go(); }
    var p = null;
    try { p = window.DriveStore && window.DriveStore.flushAll ? window.DriveStore.flushAll(2500) : null; } catch (e) { p = null; }
    if (!p || typeof p.then !== 'function') return now();
    p.then(now, now);
  }
  function plain(ev) { return !(ev.defaultPrevented || ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey); }

  /* ---- a running timer: ask before leaving */
  function guard() {
    try { var g = window.APPNAV_GUARD; return typeof g === 'function' ? String(g() || '') : ''; } catch (e) { return ''; }
  }
  var dlg = null;
  function dialog() {
    if (dlg) return dlg;
    var d = document.createElement('dialog'), inner = document.createElement('div'), h = document.createElement('h2'), p = document.createElement('p'), row = document.createElement('div');
    d.className = 'appnav-dlg'; d.setAttribute('aria-labelledby', 'appnavDlgT'); d.setAttribute('aria-describedby', 'appnavDlgP');
    inner.className = 'appnav-dlg-in'; row.className = 'appnav-dlg-b';
    h.className = 'appnav-dlg-t'; h.id = 'appnavDlgT'; h.textContent = 'Leave this page?';
    p.className = 'appnav-dlg-p'; p.id = 'appnavDlgP';
    function btn(label, cls) { var b = document.createElement('button'); b.type = 'button'; b.className = 'appnav-dlg-btn ' + cls; b.textContent = label; row.appendChild(b); return b; }
    var stay = btn('Stay', 'appnav-dlg-stay'), tab = btn('Open in a new tab', 'appnav-dlg-tab'), go = btn('Leave anyway', 'appnav-dlg-go');
    inner.appendChild(h); inner.appendChild(p); inner.appendChild(row); d.appendChild(inner);
    dlg = { el: d, text: p, stay: stay, tab: tab, go: go, href: '', then: null };
    stay.addEventListener('click', function () { d.close(); });
    tab.addEventListener('click', function () { d.close(); window.open(dlg.href, '_blank', 'noopener'); });
    go.addEventListener('click', function () { var then = dlg.then; d.close(); if (then) leave(then); });
    d.addEventListener('click', function (ev) { if (ev.target === d) d.close(); });   // a tap on the dimmed page around it
    d.addEventListener('close', function () { dlg.then = null; });
    document.body.appendChild(d);
    return dlg;
  }
  /* go(), unless the page has a reason to stay; then ask. href is for "Open in a new tab" ('' for Back). */
  function maybeLeave(href, go) {
    var why = guard();
    if (!why) return leave(go);
    var x = dialog();
    x.text.textContent = why;
    x.href = href; x.then = go;
    x.tab.hidden = !href || INSTALLED;
    if (!x.el.open) x.el.showModal();
    x.stay.focus();
  }
  function follow(a, ev) {
    if (!plain(ev)) return;                                    // a new tab or window: this page stays open
    if (a.getAttribute('aria-current') === 'page') {           // already here: back to the top instead
      ev.preventDefault();
      var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      window.scrollTo({ top: 0, behavior: still ? 'auto' : 'smooth' });
      return;
    }
    if (a.target === '_blank' || (a.getAttribute('href') || '').charAt(0) === '#') return;
    ev.preventDefault();
    var href = a.href;
    maybeLeave(href, function () { location.assign(href); });
  }

  function build() {
    var css = document.createElement('style');
    css.textContent = CSS;
    (document.head || document.documentElement).appendChild(css);

    var nav = document.createElement('nav'), inner = document.createElement('div'), fixed = document.createElement('div'), list = document.createElement('div');
    nav.className = 'appnav'; nav.setAttribute('aria-label', 'Personal Apps');
    inner.className = 'appnav-in'; fixed.className = 'appnav-fixed'; list.className = 'appnav-list';

    var back = document.createElement('button');
    back.type = 'button'; back.className = 'appnav-back'; back.title = 'Back'; back.setAttribute('aria-label', 'Back'); back.hidden = true;
    back.appendChild(svg(ICON.back));
    back.addEventListener('click', function () { maybeLeave('', function () { history.back(); }); });
    fixed.appendChild(back);
    var keyed = {};
    var home = item('./', 'Home', 'Home', svg(ICON.home), ON_HOME, '0');
    keyed['0'] = home; fixed.appendChild(home);
    var rest = document.createElement('button'), menu = document.createElement('div');
    rest.type = 'button'; rest.className = 'appnav-rest'; rest.title = 'More apps, and the games';
    rest.setAttribute('aria-expanded', 'false'); rest.setAttribute('aria-controls', 'appnavMenu');
    rest.appendChild(document.createTextNode('More')); rest.appendChild(svg(ICON.more));
    menu.className = 'appnav-menu'; menu.id = 'appnavMenu'; menu.hidden = true;
    PAGES.forEach(function (pg, i) {
      var here = pg.file === FILE, strip = i < SHOWN || here;
      var k = i < 9 ? String(i + 1) : '', a = item(pg.file, pg.name, strip ? pg.short : pg.name, pg.icon, here, k);
      if (k) keyed[k] = a;
      (strip ? list : menu).appendChild(a);
    });
    menu.appendChild(item(ON_HOME ? '#games' : './#games', 'Games', 'Games', '🎮', false));

    inner.appendChild(fixed); inner.appendChild(list); inner.appendChild(rest); nav.appendChild(inner); nav.appendChild(menu);
    function showMenu(on) { menu.hidden = !on; rest.setAttribute('aria-expanded', on ? 'true' : 'false'); }
    [].slice.call(nav.getElementsByTagName('a')).forEach(function (a) {
      if (ON_HOME && !INSTALLED && a.getAttribute('href').charAt(0) !== '#') { a.target = '_blank'; a.rel = 'noopener'; }
      a.addEventListener('click', function (ev) { if (plain(ev)) showMenu(false); follow(a, ev); });
    });
    rest.addEventListener('click', function () { showMenu(menu.hidden); });
    /* closed by Esc, by a tap elsewhere, and when the keyboard moves on; Esc leaves you on the button */
    nav.addEventListener('keydown', function (ev) {
      if (ev.key !== 'Escape' || menu.hidden) return;
      ev.preventDefault(); ev.stopPropagation(); showMenu(false); rest.focus();
    });
    document.addEventListener('pointerdown', function (ev) { if (!menu.hidden && !menu.contains(ev.target) && !rest.contains(ev.target)) showMenu(false); }, true);
    nav.addEventListener('focusin', function (ev) { if (!menu.hidden && !menu.contains(ev.target) && ev.target !== rest) showMenu(false); });
    nav.addEventListener('focusout', function (ev) { if (!menu.hidden && ev.relatedTarget && !nav.contains(ev.relatedTarget)) showMenu(false); });
    document.body.insertBefore(nav, document.body.firstChild);

    /* names when they all fit, icons otherwise (the current page keeps its name); the strip scrolls, the page never */
    function more() { list.classList.toggle('appnav-more', list.scrollLeft + list.clientWidth < list.scrollWidth - 2); }
    function fit() {
      /* edge to edge and flush with the top, whatever padding the page gives its <body> */
      var bs = window.getComputedStyle(document.body);
      nav.style.marginLeft = '-' + bs.paddingLeft; nav.style.marginRight = '-' + bs.paddingRight; nav.style.marginTop = '-' + bs.paddingTop;
      nav.classList.remove('appnav-compact');
      if (list.scrollWidth > list.clientWidth + 1) nav.classList.add('appnav-compact');
      var cur = list.querySelector('[aria-current="page"]');
      if (cur && list.scrollWidth > list.clientWidth + 1) {
        var x = cur.getBoundingClientRect().left - list.getBoundingClientRect().left + list.scrollLeft;
        list.scrollLeft = Math.max(0, x - (list.clientWidth - cur.offsetWidth) / 2);
      }
      more();
      document.documentElement.style.setProperty('--appnav-h', nav.offsetHeight + 'px');
    }
    function showBack() {
      var can = false;
      try { can = !!(window.navigation && window.navigation.canGoBack); } catch (e) { can = false; }
      var hide = !(INSTALLED && can);
      if (back.hidden !== hide) { back.hidden = hide; fit(); }
    }
    list.addEventListener('scroll', more, { passive: true });
    window.addEventListener('resize', fit);
    window.addEventListener('load', fit);
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fit);   /* older pages set their body padding further down */
    if (window.navigation && window.navigation.addEventListener) window.navigation.addEventListener('currententrychange', showBack);
    window.addEventListener('pageshow', showBack);
    fit();
    showBack();

    /* Alt+0 Home, Alt+1..9 the first nine apps: what a plain click on that strip item does. On window, in the bubble
       phase, so a page that uses the key itself gets it first and calls preventDefault. e.code, not e.key, so a Mac's
       Option+digit characters do not matter */
    window.addEventListener('keydown', function (ev) {
      if (!ev.altKey || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.defaultPrevented || ev.repeat) return;
      var m = /^(?:Digit|Numpad)([0-9])$/.exec(ev.code || ''); if (!m) return;
      var a = keyed[m[1]]; if (!a) return;
      var t = ev.target, tag = t && t.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (t && t.isContentEditable)) return;
      if (document.querySelector('dialog[open]')) return;
      ev.preventDefault();
      if (a.target === '_blank') { window.open(a.href, '_blank', 'noopener'); return; }
      follow(a, { button: 0, defaultPrevented: false, preventDefault: function () {} });
    });

    /* installed, Home's own same-site links stay in the app window too, and save first like the strip */
    if (ON_HOME && INSTALLED) {
      var keep = function () {
        [].slice.call(document.querySelectorAll('a[href]')).forEach(function (a) {
          if (nav.contains(a) || a.origin !== location.origin) return;
          a.removeAttribute('target');
          a.addEventListener('click', function (ev) { follow(a, ev); });
        });
      };
      if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', keep); else keep();
      /* and those Home adds as it goes (what is due in Event Log): the ones above no longer have a target */
      document.addEventListener('click', function (ev) {
        var a = ev.target && ev.target.closest && ev.target.closest('a[href][target="_blank"]');
        if (!a || nav.contains(a) || a.origin !== location.origin) return;
        a.removeAttribute('target');
        follow(a, ev);
      });
    }
  }

  /* a page shown inside another app gets no strip: Flow Lens marks <html data-embed> when Review Buddy, an IntelliJ
     plugin, shows it with ?embed=1 */
  if (document.documentElement.hasAttribute('data-embed')) return;
  if (document.body) build();
  else document.addEventListener('DOMContentLoaded', build);
})();
