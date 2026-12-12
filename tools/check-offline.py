"""Offline checker: the installed app opens with no signal (docs/sw.js), and online it is never stale.

  python tools/check-offline.py            # about 30 seconds, headless Chrome
  python tools/check-offline.py --headed   # watch it

It copies docs/ to a temporary folder and serves that, so it can change a page (to prove the newest version wins
when online) and switch the server off (a real "no signal": the connection is refused, not just emulated). Every
request that leaves the local server is aborted, so nothing can reach Google; the page is never signed in.

  1. Online: open Home once. The worker installs and saves the apps (PRECACHE in sw.js) before it takes over.
  2. Server off: Home, every app on the strip, Steady Pace and Flow Lens open from the saved copies, with their
     strip and the same title as online, and no page error. A to-do added with no signal is still there after a
     reload. A page never opened and not saved in advance (a game) shows the worker's "No connection" page.
  3. Server on again, with a page changed on it: the changed page is what opens (network first), and with the
     server off again the saved copy is now the changed one.
  4. Server slow (answers after 15 s): a page still opens, from the saved copy, within about 4 seconds.

Exit code 0 means every check passed; each failure is printed with the section it came from.
"""
import functools, http.server, os, re, shutil, socket, sys, tempfile, threading, time, urllib.parse
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, 'docs')
HEADED = '--headed' in sys.argv
FAILS, PASSES = [], [0]
SECTION = ['']


def check(cond, msg):
    if cond:
        PASSES[0] += 1
    else:
        FAILS.append('[%s] %s' % (SECTION[0], msg))
        print('  FAIL', msg)
    return cond


def run_section(name, fn, *a):
    SECTION[0] = name
    print('-', name)
    try:
        fn(*a)
    except Exception as e:
        check(False, 'crashed: %s: %s' % (type(e).__name__, str(e).splitlines()[0][:300] if str(e) else ''))


class Server:
    """docs/ copy on a fixed port that can be switched off, on, or made slow."""

    def __init__(self, directory):
        self.dir, self.httpd, self.slow = directory, None, 0
        s = socket.socket(); s.bind(('127.0.0.1', 0)); self.port = s.getsockname()[1]; s.close()
        self.base = 'http://127.0.0.1:%d/' % self.port

    def on(self):
        owner = self

        class Handler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if owner.slow:
                    time.sleep(owner.slow)
                return super().do_GET()
        h = functools.partial(Handler, directory=self.dir)
        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', self.port), h)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def off(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None


def pages_from_sw():
    src = open(os.path.join(DOCS, 'sw.js'), encoding='utf-8').read()
    pre = re.findall(r"'([^']+)'", re.search(r'var PRECACHE = \[(.*?)\];', src, re.S).group(1))
    return ['index.html'] + [f for f in pre if f.endswith('.html') and f != 'index.html']


def main():
    tmp = tempfile.mkdtemp(prefix='pa-offline-')
    site = os.path.join(tmp, 'docs')
    shutil.copytree(DOCS, site)
    srv = Server(site)
    srv.on()
    pages = pages_from_sw()
    errors, blocked = [], []

    def route(r, req):
        if req.url.startswith(srv.base) or urllib.parse.urlsplit(req.url).scheme in ('data', 'blob'):
            return r.continue_()
        if not re.match(r'https://fonts\.(googleapis|gstatic)\.com/', req.url):
            blocked.append(req.url)
        return r.abort()

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome', headless=not HEADED)
            ctx = browser.new_context(viewport={'width': 390, 'height': 844})
            ctx.route('**/*', route)
            p = ctx.new_page()
            p.set_default_timeout(10000)
            p.on('pageerror', lambda e: errors.append('%s: %s' % (p.url.rsplit('/', 1)[-1] or 'index.html', str(e)[:200])))
            titles = {}

            def goto(page):
                return p.goto(srv.base + ('' if page == 'index.html' else page), wait_until='load')

            def first_visit():
                goto('index.html')
                p.wait_for_function('navigator.serviceWorker.controller!==null', timeout=15000)
                check(True, 'opened once online, the worker takes over Home')
                n = p.evaluate("caches.keys().then(ks=>Promise.all(ks.map(k=>caches.open(k).then(c=>c.keys())))).then(a=>a.flat().length)")
                check(n >= len(pages) + 8, 'it has saved the apps and their shared files in advance (%d saved)' % n)
                for pg in pages:
                    goto(pg)
                    p.locator('nav.appnav').wait_for(state='attached')
                    titles[pg] = p.title()

            def no_signal():
                srv.off()
                errors.clear()
                for pg in pages:
                    r = goto(pg)
                    ok = r is not None and r.ok
                    has_nav = p.locator('nav.appnav').count() == 1
                    check(ok and has_nav and p.title() == titles[pg],
                          'with no signal %s opens, strip and all (%s, %r)' % (pg, r and r.status, p.title()))
                p.wait_for_timeout(500)
                check(not errors, 'and no page throws an error offline (%s)' % errors[:3])

            def todo_offline():
                goto('index.html')
                p.locator('#todoText').fill('Added with no signal')
                p.locator('#todoAddBtn').click()
                p.wait_for_timeout(300)
                p.reload(wait_until='load')
                texts = [x.strip() for x in p.locator('#todoOpen li.todo .t').all_inner_texts()]
                check('Added with no signal' in texts, 'a to-do added with no signal is still there after a reload (%s)' % texts)

            def never_saved():
                r = goto('word-racer/word-racer.html')
                body = p.locator('body').inner_text()
                check(r is not None and r.status == 503 and 'No connection' in body,
                      'a page never opened shows the worker\'s No connection page (%s, %r)' % (r and r.status, body[:60]))
                check(p.locator('a[href="./"]').count() == 1, 'with a link Home')

            def newest_online():
                path = os.path.join(site, 'asana-rounds.html')
                html = open(path, encoding='utf-8').read()
                open(path, 'w', encoding='utf-8', newline='').write(html.replace('</head>', '<meta name="offline-check" content="v2">\n</head>', 1))
                srv.on()
                goto('asana-rounds.html')
                v = p.evaluate("(document.querySelector('meta[name=offline-check]')||{}).content||''")
                check(v == 'v2', 'online, the changed page is what opens, not the saved copy (%r)' % v)
                srv.off()
                goto('asana-rounds.html')
                v = p.evaluate("(document.querySelector('meta[name=offline-check]')||{}).content||''")
                check(v == 'v2', 'and the saved copy is now the changed one (%r)' % v)

            def slow():
                srv.slow = 15
                srv.on()
                t0 = time.time()
                r = goto('spine-bell.html')
                took = time.time() - t0
                check(r is not None and r.ok and p.title() == titles['spine-bell.html'] and took < 6,
                      'on a connection that does not answer, a page opens from the saved copy in about 4 s (%.1f s)' % took)
                srv.slow = 0

            for name, fn in (('first visit, online', first_visit), ('no signal', no_signal), ('a to-do with no signal', todo_offline),
                             ('a page never opened', never_saved), ('online gets the newest', newest_online), ('a slow connection', slow)):
                run_section(name, fn)
            SECTION[0] = 'browser'
            check(not blocked, 'no request to an unexpected host: %s' % blocked[:3])
            ctx.close()
            browser.close()
    finally:
        srv.off()
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n%d checks passed, %d failed' % (PASSES[0], len(FAILS)))
    for x in FAILS:
        print('  ' + x)
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
