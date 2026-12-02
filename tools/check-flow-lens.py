"""Flow Lens checker: drives docs/flow-lens.html in headless Chrome.

  python -I tools/check-flow-lens.py            # docs/flow-lens.html
  python -I tools/check-flow-lens.py --headed   # watch it
  FLOW_SHOTS=<folder> python -I tools/check-flow-lens.py   # also save screenshots of each layout

The page draws Mermaid flowcharts with the vendored Mermaid (docs/vendor), numbers every arrow in walk order, and
lights up everything downstream of a clicked box or arrow, with the separate paths listed. It signs in to nothing and
stores only its own settings and the last diagram. Every request that leaves the local server is aborted, and any
host other than Google Fonts is reported as a failure, so a pass also proves it works with no internet. One section
opens the built file straight from disk (file://), the way it is used offline on the laptop.

Exit code 0 means every check passed; each failure is printed with the section it came from.
"""
import functools, http.server, os, re, socket, sys, threading, time, urllib.parse
import xml.etree.ElementTree as ET
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding='utf-8', errors='replace')  # the Windows console is cp1252; page text has arrows
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, 'docs')
PAGE = 'flow-lens.html'
MERMAID = 'vendor/mermaid@11.15.0/mermaid.min.js'
HEADED = '--headed' in sys.argv
SHOTS = os.environ.get('FLOW_SHOTS', '')
FAILS, PASSES = [], [0]
SECTION = ['']

EXAMPLE = """flowchart TD
  Start([Start]) --> Check{Valid?}
  Check -->|yes| Save[Save it]
  Check -->|no| Retry[Retry<br>again]
  Save --> Done((Done))
  Retry --> Check"""
# arrow id -> (from, to, walk-order number)
EXAMPLE_NUMS = {'L_Start_Check_0': ('Start', 'Check', 1), 'L_Check_Save_0': ('Check', 'Save', 2),
                'L_Check_Retry_0': ('Check', 'Retry', 3), 'L_Save_Done_0': ('Save', 'Done', 4),
                'L_Retry_Check_0': ('Retry', 'Check', 5)}

# ids with _ and -, a chain, &, a duplicate arrow, a self-loop, an invisible link, labels, <br>, thick/circle/cross
# arrows, a subgraph with an arrow out of it, and a node with its own style
HARD = """graph LR
  a_1 --> b-2 --> c
  a_1 & c --> d
  a_1 --> b-2
  d -.-> d
  c ~~~ e
  b-2 -- long text --> f[Two<br>lines]
  f ==> g
  g --o h
  g --x i
  subgraph G1 [Group one]
    x --> y
  end
  G1 --> d
  style d fill:#f9f
"""
HARD_EDGES = [('a_1', 'b-2'), ('b-2', 'c'), ('a_1', 'd'), ('c', 'd'), ('a_1', 'b-2'), ('d', 'd'), ('b-2', 'f'),
              ('f', 'g'), ('g', 'h'), ('g', 'i'), ('x', 'y'), ('G1', 'd')]

MD_TWO = """# Notes

Some text.

```mermaid
flowchart TD
  A --> B
```

More text.

```mermaid
flowchart LR
  P --> Q --> R
  P --> R
```
"""


def lattice(layers=20, width=10):
    """200 boxes where every box splits in two: about half a million paths from the top."""
    out = ['flowchart TD']
    for l in range(layers - 1):
        for i in range(width):
            out.append('  n%d_%d --> n%d_%d' % (l, i, l + 1, i))
            out.append('  n%d_%d --> n%d_%d' % (l, i, l + 1, (i + 1) % width))
    return '\n'.join(out)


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


def serve(directory):
    s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = functools.partial(Quiet, directory=directory)
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, 'http://127.0.0.1:%d/' % port


class Session:
    """One browser context; everything off the local server is aborted."""

    def __init__(self, browser, base, viewport=(1280, 800), scheme='light', init=None, motion='no-preference'):
        self.blocked, self.errors = [], []
        self.ctx = browser.new_context(viewport={'width': viewport[0], 'height': viewport[1]}, color_scheme=scheme,
                                       reduced_motion=motion, accept_downloads=True)
        if init:
            self.ctx.add_init_script(init)
        self.ctx.route('**/*', self.route)
        self.page = self.ctx.new_page()
        self.page.on('console', self.console)
        self.page.on('pageerror', lambda e: self.errors.append('pageerror: ' + str(e)[:300]))
        self.base = base

    def console(self, msg):
        if msg.type == 'error' and not re.search(r'Failed to load resource|net::ERR_', msg.text):
            self.errors.append('console: ' + msg.text[:300])

    def route(self, route, req):
        u = urllib.parse.urlsplit(req.url)
        if (self.base and req.url.startswith(self.base)) or u.scheme in ('data', 'blob', 'file'):
            return route.continue_()
        if not re.match(r'https://fonts\.(googleapis|gstatic)\.com/', req.url):
            self.blocked.append(req.url)
        return route.abort()

    def open(self, url=None):
        self.page.goto(url or (self.base + PAGE))
        self.page.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)

    def clean(self):
        check(self.blocked == [], 'no request left the site except Google Fonts (%s)' % self.blocked[:3])
        check(self.errors == [], 'no page errors (%s)' % self.errors[:3])

    def close(self):
        self.ctx.close()


def style_menu(p):
    """The theme, arrows, look and the three switches live in the Style pop-up: open it if it is closed."""
    if not p.locator('#styleMenu').evaluate('d=>d.open'):
        p.locator('#styleMenu > summary').click()


def renders(p):
    return int(p.evaluate("()=>+document.documentElement.dataset.flRenders||0"))


def draw(p, src):
    """Type a diagram, press Ctrl+Enter, wait for the drawing to finish. On a narrow screen the text starts hidden,
    so open it for the typing and close it again, as a person would."""
    n = renders(p)
    opened = not p.locator('#src').is_visible()
    if opened:
        p.locator('#editorBtn').click()
    p.locator('#src').fill(src)
    p.locator('#src').press('Control+Enter')
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=90000)
    if opened:
        p.locator('#editorBtn').click()


def badges(p):
    return p.evaluate("""()=>[...document.querySelectorAll('#stage svg .fl-badge')].map(b=>({edge:b.dataset.flEdge,
        from:b.dataset.flFrom,to:b.dataset.flTo,num:+b.querySelector('text').textContent,
        shown:getComputedStyle(b).display!=='none'}))""")


def lit(p):
    return p.evaluate("""()=>{const svg=document.querySelector('#stage svg');
        const nodes=[...new Set([...svg.querySelectorAll('[data-fl-node].fl-lit')].map(e=>e.dataset.flNode))].sort();
        const edges=[...new Set([...svg.querySelectorAll('path.flowchart-link.fl-lit')].map(e=>e.dataset.flEdge))].sort();
        return {nodes,edges,dim:svg.classList.contains('fl-dim')};}""")


def nums_of(p, edge_ids):
    by = {b['edge']: b['num'] for b in badges(p)}
    return sorted(by.get(e, -1) for e in edge_ids)


def edge_point(p, edge_id, frac=0.6):
    """Screen point on an arrow's drawn line (not its badge or label), to click the line itself."""
    return p.evaluate("""([id,f])=>{const el=[...document.querySelectorAll('#stage svg path.flowchart-link')].find(e=>e.dataset.flEdge===id);
        const L=el.getTotalLength(),pt=el.getPointAtLength(L*f).matrixTransform(el.getScreenCTM());return [pt.x,pt.y];}""", [edge_id, frac])


def view(p):
    return p.evaluate("()=>document.querySelector('#stage svg').getAttribute('viewBox').split(/[ ,]+/).map(Number)")


def fills(p, node):
    """Computed fills of a box's own shape (not its text), ignoring parts drawn with no fill."""
    return p.evaluate("""n=>{const g=[...document.querySelectorAll('#stage svg [data-fl-node]')].find(e=>e.dataset.flNode===n);
        const out=[];[...g.children].filter(c=>!c.classList.contains('label')).forEach(c=>{
          [c,...c.querySelectorAll('*')].forEach(e=>{if(/^(path|rect|polygon|circle|ellipse)$/.test(e.tagName)){
            const f=getComputedStyle(e).fill;if(f&&f!=='none')out.push(f);}});});return out;}""", node)


# ------------------------------------------------------------------ the file itself
def source():
    path = os.path.join(DOCS, PAGE)
    if not check(os.path.isfile(path), 'docs/%s exists' % PAGE):
        return
    src = open(path, encoding='utf-8').read()
    check('<meta name="robots" content="noindex">' in src, 'the page asks search engines not to list it')
    check(src.count('<script src="app-nav.js"></script>') == 1, 'the strip is loaded exactly once')
    check(re.search(r'<body[^>]*>\n<script src="app-nav\.js"></script>', src), 'the strip loads right after <body>')
    check('drive-sync.js' not in src, 'the page has nothing to sync, so it loads no Drive code')
    check('<html lang="en" data-rcv-mounted="true">' in src,
          'the page opts out of the laptop\'s Raw Code Highlight extension, which would show it from disk as text')
    check(os.path.isfile(os.path.join(DOCS, *MERMAID.split('/'))), 'the vendored Mermaid is in docs/%s' % MERMAID)
    scripts = sorted(re.findall(r'<script src="([^"]+)"', src))
    check(scripts == sorted(['app-nav.js', MERMAID]), 'only local scripts load: the strip and the vendored Mermaid (%s)' % scripts)
    for api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
        check(api not in src, 'no markup-string API in the page (%s)' % api)


def home_row():
    idx = open(os.path.join(DOCS, 'index.html'), encoding='utf-8').read()
    rows = [r for r in re.findall(r'<li>.*?</li>', idx) if PAGE in r]
    if not check(len(rows) == 1, 'Home links the page exactly once (%d)' % len(rows)):
        return
    check('<a href="%s" target="_blank" rel="noopener">Flow Lens</a>' % PAGE in rows[0], 'the Home link opens a new tab')
    check(re.search(r'<section id="career".*?%s.*?</section>' % re.escape(PAGE), idx, re.S), 'the link sits in Career')


# ------------------------------------------------------------------ numbering
def numbering(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    bs = badges(p)
    check(len(bs) == 5, 'one badge per arrow (%d)' % len(bs))
    got = {b['edge']: (b['from'], b['to'], b['num']) for b in bs}
    check(got == EXAMPLE_NUMS, 'walk order: Start-Check 1, yes 2, no 3, Save-Done 4, Retry-Check 5 (%s)' % got)
    check(all(b['shown'] for b in bs), 'the badges are visible')
    vb = p.evaluate("()=>{const r=document.querySelector('#stage svg').getBoundingClientRect();return [r.width,r.height]}")
    check(vb[0] > 300 and vb[1] > 300, 'the drawing fills the stage (%s)' % vb)
    p.locator('#panelBtn').click()
    rows = p.locator('#arrowList li').all_inner_texts()
    # the panel shows what the boxes say (Check reads "Valid?"), not their ids
    check(len(rows) == 5 and rows[0].startswith('1') and 'Start' in rows[0] and 'Valid?' in rows[0],
          'the panel lists the arrows by number (%s)' % rows[:2])
    check('yes' in rows[1] and 'Save it' in rows[1], 'arrow 2 is the "yes" branch (%s)' % rows[1:2])
    check(p.locator('#legend').is_visible(), 'the colour legend is shown')
    st = p.locator('#status').inner_text()
    check('5 boxes' in st and '5 arrows' in st, 'status counts boxes and arrows (%r)' % st)
    s.clean()


# ------------------------------------------------------------------ click to trace
def tracing(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    p.locator('#stage [data-fl-node="Check"]').click()
    L = lit(p)
    check(L['nodes'] == ['Check', 'Done', 'Retry', 'Save'], 'a click on Check lights Check, Save, Retry, Done (%s)' % L['nodes'])
    check(nums_of(p, L['edges']) == [2, 3, 4, 5], 'and arrows 2 to 5 (%s)' % nums_of(p, L['edges']))
    check(L['dim'], 'the rest is dimmed')
    try:
        p.wait_for_function("()=>+getComputedStyle([...document.querySelectorAll('#stage [data-fl-node]')].find(e=>e.dataset.flNode==='Start')).opacity<0.5", timeout=2000)
        faded = True
    except Exception:
        faded = False
    check(faded, 'Start is faded')
    check(p.locator('#panel').is_visible(), 'the side panel opens')
    paths = p.locator('#pathList .fl-path').all_inner_texts()
    check(len(paths) == 2, 'two paths from Check (%d)' % len(paths))
    check(any('Done' in t and 'Save it' in t for t in paths), 'one path runs Check, Save, Done (%s)' % paths)
    check(any('loops back to Valid?' in t and 'Retry again' in t for t in paths), 'one path loops back to Check (%s)' % paths)
    stats = p.locator('#selStats').inner_text()
    check('4 boxes' in stats and '4 arrows' in stats and '2 paths' in stats and '1 end box' in stats,
          'the counts read 4 boxes, 4 arrows, 1 end box, 2 paths (%r)' % stats)

    # one path only
    i = [n for n, t in enumerate(paths) if 'Done' in t][0]
    p.locator('#pathList .fl-path').nth(i).click()
    L = lit(p)
    check(L['nodes'] == ['Check', 'Done', 'Save'], 'picking the Save path lights only it (%s)' % L['nodes'])
    check(nums_of(p, L['edges']) == [2, 4], 'arrows 2 and 4 (%s)' % nums_of(p, L['edges']))
    p.locator('#allPaths').click()
    check(nums_of(p, lit(p)['edges']) == [2, 3, 4, 5], 'All paths brings the whole set back')

    # hovering a path previews it, leaving restores
    j = [n for n, t in enumerate(paths) if 'loops' in t][0]
    p.locator('#pathList .fl-path').nth(j).hover()
    check(nums_of(p, lit(p)['edges']) == [3, 5], 'hovering the loop path previews arrows 3 and 5 (%s)' % nums_of(p, lit(p)['edges']))
    p.mouse.move(5, 5)
    check(nums_of(p, lit(p)['edges']) == [2, 3, 4, 5], 'moving away restores the selection')

    # click an arrow's line (the wide hit area, not its badge)
    x, y = edge_point(p, 'L_Check_Retry_0', 0.55)
    p.mouse.click(x, y)
    L = lit(p)
    check(L['nodes'] == ['Check', 'Done', 'Retry', 'Save'], 'arrow 3 lights its start, Retry and everything after (%s)' % L['nodes'])
    check(nums_of(p, L['edges']) == [2, 3, 4, 5], 'arrow 3, then 5 and on round the loop (%s)' % nums_of(p, L['edges']))
    paths = p.locator('#pathList .fl-path').all_inner_texts()
    check(len(paths) == 1 and 'loops back to Valid?' in paths[0], 'one path from arrow 3, looping back (%s)' % paths)
    check('Arrow 3' in p.locator('#selTitle').inner_text(), 'the panel names Arrow 3 (%r)' % p.locator('#selTitle').inner_text())

    # a badge selects its arrow too
    p.locator('#stage .fl-badge[data-fl-edge="L_Save_Done_0"]').click()
    L = lit(p)
    check(L['nodes'] == ['Done', 'Save'] and nums_of(p, L['edges']) == [4], 'the badge 4 selects arrow 4 (%s)' % L)

    # Esc clears
    p.keyboard.press('Escape')
    L = lit(p)
    check(L['nodes'] == [] and L['edges'] == [] and not L['dim'], 'Esc clears the highlight (%s)' % L)
    check(not p.locator('#panel').is_visible(), 'and closes the panel it opened')

    # empty space clears too
    p.locator('#stage [data-fl-node="Retry"]').click()
    check(lit(p)['nodes'] == ['Check', 'Done', 'Retry', 'Save'], 'a click on Retry lights the loop round')
    box = p.locator('#stage').bounding_box()
    p.mouse.click(box['x'] + 8, box['y'] + box['height'] - 8)
    check(lit(p)['nodes'] == [] and not lit(p)['dim'], 'a click on empty space clears')

    # a drag pans and selects nothing
    before = view(p)
    nb = p.locator('#stage [data-fl-node="Save"]').bounding_box()
    p.mouse.move(nb['x'] + nb['width'] / 2, nb['y'] + nb['height'] / 2)
    p.mouse.down()
    p.mouse.move(nb['x'] + nb['width'] / 2 + 60, nb['y'] + nb['height'] / 2 + 30, steps=6)
    p.mouse.up()
    after = view(p)
    check(after[0] != before[0] and after[2] == before[2], 'a drag pans the drawing (%s -> %s)' % (before, after))
    check(lit(p)['nodes'] == [], 'and selects nothing')
    s.clean()


# ------------------------------------------------------------------ awkward syntax
def hard(s):
    p = s.page
    s.open()
    draw(p, HARD)
    bs = badges(p)
    pairs = sorted((b['from'], b['to']) for b in bs)
    check(pairs == sorted(HARD_EDGES), 'one badge per visible arrow, matched to its ends\n      got:  %s\n      want: %s' % (pairs, sorted(HARD_EDGES)))
    check(sorted(b['num'] for b in bs) == list(range(1, 13)), 'numbers run 1 to 12 with no gaps (%s)' % sorted(b['num'] for b in bs))
    check(not any(b['to'] == 'e' for b in bs), 'the invisible ~~~ link gets no badge')
    a1 = sorted(b['num'] for b in bs if b['from'] == 'a_1')
    check(a1 == [1, 2, 3], 'the start box a_1 owns the first numbers (%s)' % a1)
    dup = [b for b in bs if (b['from'], b['to']) == ('a_1', 'b-2')]
    check(len({b['edge'] for b in dup}) == 2, 'the duplicate a_1 -> b-2 arrows keep separate badges')
    mapped = p.evaluate("""()=>[...document.querySelectorAll('#stage svg path.flowchart-link')].filter(e=>!e.dataset.flEdge)
        .filter(e=>!/invisible/.test(e.getAttribute('class'))).map(e=>e.dataset.id)""")
    check(mapped == [], 'every drawn arrow line is matched to an arrow (%s)' % mapped)
    two = p.evaluate("""()=>{const h=n=>[...document.querySelectorAll('#stage svg [data-fl-node]')].find(e=>e.dataset.flNode===n).getBBox().height;
        return [h('f'),h('g')]}""")
    check(two[0] - two[1] > 12, '<br> breaks the label onto two lines, one line taller (%s)' % two)

    p.locator('#stage [data-fl-node="a_1"]').click()
    L = lit(p)
    check(L['nodes'] == sorted(['a_1', 'b-2', 'c', 'd', 'f', 'g', 'h', 'i']), 'a_1 reaches b-2, c, d, f, g, h, i only (%s)' % L['nodes'])
    paths = p.locator('#pathList .fl-path').all_inner_texts()
    check(len(paths) == 7, 'seven paths from a_1 (%d: %s)' % (len(paths), paths[:3]))
    check(sum('loops back to d' in t for t in paths) == 3, 'three of them end on the self-loop at d')
    p.keyboard.press('Escape')

    p.locator('#stage [data-fl-node="G1"]').click(position={'x': 6, 'y': 6})   # the group's own corner, clear of x and y
    L = lit(p)
    check(L['nodes'] == ['G1', 'd'], 'the group G1 leads to d (%s)' % L['nodes'])
    p.keyboard.press('Escape')

    d = fills(p, 'd')
    check(d and all(f == 'rgb(255, 153, 255)' for f in d), 'a box with its own style keeps its fill (%s)' % d)
    s.clean()


# ------------------------------------------------------------------ fit, zoom, full screen
def fitting(browser, base):
    for vp in ((1280, 800), (390, 844)):
        s = Session(browser, base, viewport=vp)
        try:
            p = s.page
            s.open()
            draw(p, EXAMPLE)
            r = p.evaluate("""()=>{const st=document.querySelector('#stage').getBoundingClientRect();
                const g=document.querySelector('#stage svg g.root').getBoundingClientRect();
                return {st:[st.left,st.top,st.right,st.bottom,st.width,st.height],g:[g.left,g.top,g.right,g.bottom,g.width,g.height]}}""")
            st, g = r['st'], r['g']
            inside = g[0] >= st[0] - 1 and g[1] >= st[1] - 1 and g[2] <= st[2] + 1 and g[3] <= st[3] + 1
            check(inside, 'at %dx%d the whole drawing is inside the stage (%s in %s)' % (vp + (g[:4], st[:4])))
            fill = max(g[4] / st[4], g[5] / st[5])
            check(fill >= 0.9, 'and fills at least 90%% of one side (%.2f)' % fill)
            check(st[5] > 250, 'the stage keeps real height (%d px)' % st[5])
            s.clean()
        finally:
            s.close()

    s = Session(browser, base)
    try:
        p = s.page
        s.open()
        draw(p, EXAMPLE)
        v0 = view(p)
        box = p.locator('#stage').bounding_box()
        p.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
        p.mouse.wheel(0, -400)
        p.wait_for_timeout(100)
        v1 = view(p)
        check(v1[2] < v0[2] * 0.9, 'the wheel zooms in (viewBox width %.0f -> %.0f)' % (v0[2], v1[2]))
        p.locator('#fitBtn').click()
        check(abs(view(p)[2] - v0[2]) < 1, 'Fit returns to the fitted view')
        p.locator('#oneBtn').click()
        check(p.locator('#zoomLbl').inner_text().strip() == '100%', '1:1 shows 100%% (%r)' % p.locator('#zoomLbl').inner_text())
        p.locator('#zoomIn').click()
        check(p.locator('#zoomLbl').inner_text().strip() == '125%', '+ zooms to 125%% (%r)' % p.locator('#zoomLbl').inner_text())
        p.locator('#zoomOut').click()
        check(p.locator('#zoomLbl').inner_text().strip() == '100%', '- zooms back to 100%')
        p.locator('#stage').click(position={'x': 5, 'y': 5})
        p.keyboard.press('f')
        check(abs(view(p)[2] - v0[2]) < 1, 'F fits again')
        # hiding the editor gives the drawing more room, and it refits
        w0 = p.locator('#stage').bounding_box()['width']
        p.locator('#editorBtn').click()
        p.wait_for_timeout(200)
        w1 = p.locator('#stage').bounding_box()['width']
        check(w1 > w0 + 150, 'hiding the text gives the drawing the width (%d -> %d)' % (w0, w1))
        g = p.evaluate("()=>{const st=document.querySelector('#stage').getBoundingClientRect(),g=document.querySelector('#stage svg g.root').getBoundingClientRect();return Math.max(g.width/st.width,g.height/st.height)}")
        check(g >= 0.9, 'and the drawing refits (%.2f)' % g)
        p.locator('#editorBtn').click()
        p.locator('#fsBtn').click()
        p.wait_for_timeout(300)
        fs = p.evaluate("()=>document.fullscreenElement&&document.fullscreenElement.id")
        check(fs == 'viewer', 'Full screen covers the viewer (%r)' % fs)
        if fs:
            p.locator('#fsBtn').click()
            p.wait_for_timeout(300)
            check(p.evaluate("()=>!document.fullscreenElement"), 'and the button leaves full screen')
        s.clean()
    finally:
        s.close()


# ------------------------------------------------------------------ styling
def styling(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    start, check_, done, save = fills(p, 'Start'), fills(p, 'Check'), fills(p, 'Done'), fills(p, 'Save')
    check(start and all(f == 'rgb(220, 245, 231)' for f in start), 'Start is green (%s)' % start)
    check(check_ and all(f == 'rgb(255, 241, 214)' for f in check_), 'the decision Check is amber (%s)' % check_)
    check(done and all(f == 'rgb(252, 225, 225)' for f in done), 'Done is red (%s)' % done)
    check(save and all(f == 'rgb(236, 236, 255)' for f in save), 'Save keeps Mermaid\'s own colour (%s)' % save)
    style_menu(p)
    p.locator('#rolesChk').uncheck()
    start = fills(p, 'Start')
    check(start and all(f == 'rgb(236, 236, 255)' for f in start), 'Role colours off returns Start to Mermaid\'s colour (%s)' % start)
    p.locator('#rolesChk').check()
    p.keyboard.press('Escape')
    check(not p.locator('#stylePop').is_visible(), 'Esc closes the Style pop-up')

    p.locator('#stage [data-fl-node="Check"]').click()
    for sel, val in (('#themeSel', 'dark'), ('#curveSel', 'linear'), ('#lookSel', 'handDrawn'), ('#themeSel', 'forest')):
        n = renders(p)
        style_menu(p)
        p.locator(sel).select_option(val)
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
        got = {b['edge']: (b['from'], b['to'], b['num']) for b in badges(p)}
        check(got == EXAMPLE_NUMS, '%s=%s re-draws with the same numbers' % (sel, val))
        L = lit(p)
        check(L['nodes'] == ['Check', 'Done', 'Retry', 'Save'], '%s=%s keeps the selection (%s)' % (sel, val, L['nodes']))
    check(p.locator('#stage svg g.rough-node').count() == 5, 'the hand-drawn look is drawn')
    p.keyboard.press('Escape')
    p.locator('#stage [data-fl-node="Save"]').click()
    check(lit(p)['nodes'] == ['Done', 'Save'], 'a hand-drawn box can be clicked too')
    p.keyboard.press('Escape')

    style_menu(p)
    p.locator('#numsChk').uncheck()
    check(not any(b['shown'] for b in badges(p)), 'Numbers off hides the badges')
    p.locator('#numsChk').check()
    check(all(b['shown'] for b in badges(p)), 'Numbers on shows them')

    p.locator('#stage [data-fl-node="Check"]').click()
    check(not p.locator('#stylePop').is_visible(), 'a click elsewhere closes the Style pop-up')
    anim = p.evaluate("()=>getComputedStyle(document.querySelector('#stage svg path.flowchart-link.fl-lit')).animationName")
    check(anim == 'fl-flow', 'lit arrows animate (%r)' % anim)
    style_menu(p)
    p.locator('#animChk').uncheck()
    anim = p.evaluate("()=>getComputedStyle(document.querySelector('#stage svg path.flowchart-link.fl-lit')).animationName")
    check(anim == 'none', 'Flow animation off stops it (%r)' % anim)
    p.locator('#animChk').check()

    # settings and the page theme survive a reload
    p.locator('#pageThemeBtn').click()
    check(p.evaluate("()=>document.documentElement.getAttribute('data-theme')") == 'dark', 'the page switches to dark')
    p.reload()
    p.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
    check(p.evaluate("()=>document.documentElement.getAttribute('data-theme')") == 'dark', 'dark survives a reload')
    check(p.locator('#themeSel').input_value() == 'forest' and p.locator('#lookSel').input_value() == 'handDrawn',
          'the Mermaid theme and look survive a reload')
    check(p.locator('#src').input_value().strip() == EXAMPLE.strip(), 'the last diagram is still there')
    check(len(badges(p)) == 5, 'and drawn again')
    s.clean()


# ------------------------------------------------------------------ export
def exporting(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    p.locator('#stage [data-fl-node="Check"]').click()
    with p.expect_download() as d:
        p.locator('#svgBtn').click()
    dl = d.value
    check(dl.suggested_filename == 'flow-lens.svg', 'the SVG is named flow-lens.svg (%s)' % dl.suggested_filename)
    text = open(dl.path(), encoding='utf-8').read()
    try:
        root = ET.fromstring(text)
        ok = True
    except ET.ParseError as e:
        ok = False
        check(False, 'the SVG parses as XML (%s)' % e)
    if ok:
        check(root.tag.endswith('svg'), 'its root is <svg>')
        cls = [e.get('class') or '' for e in root.iter()]
        check(sum('fl-badge' in c.split() for c in cls) == 5, 'it carries the five number badges')
        check(not any('fl-hit' in c.split() for c in cls), 'and none of the invisible click areas')
        check(any('fl-lit' in c.split() for c in cls), 'and the highlight as shown')
        vb = [float(x) for x in re.split(r'[ ,]+', root.get('viewBox'))]
        check(vb[2] > 200 and vb[3] > 300, 'the whole drawing, not the zoomed view (%s)' % vb)
    with p.expect_download() as d:
        p.locator('#pngBtn').click()
    dl = d.value
    check(dl.suggested_filename == 'flow-lens.png', 'the PNG is named flow-lens.png (%s)' % dl.suggested_filename)
    data = open(dl.path(), 'rb').read()
    check(data[:8] == b'\x89PNG\r\n\x1a\n' and len(data) > 5000, 'the PNG is a real image (%d bytes)' % len(data))
    w = int.from_bytes(data[16:20], 'big')
    check(w > 400, 'drawn at twice the size (%d px wide)' % w)
    s.clean()


# ------------------------------------------------------------------ input
def inputs(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    n = renders(p)
    p.locator('#fileInput').set_input_files(files=[{'name': 'notes.md', 'mimeType': 'text/markdown', 'buffer': MD_TWO.encode()}])
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    check(p.locator('#mdPick').is_visible(), 'a .md with two diagrams shows the picker')
    opts = p.locator('#mdPick option').all_inner_texts()
    check(len(opts) == 2 and 'A --> B' in opts[0], 'with one entry per diagram (%s)' % opts)
    check(len(badges(p)) == 1, 'the first diagram is drawn (%d arrows)' % len(badges(p)))
    n = renders(p)
    p.locator('#mdPick').select_option(index=1)
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    check(len(badges(p)) == 3, 'picking the second draws it (%d arrows)' % len(badges(p)))

    n = renders(p)
    p.locator('#fileInput').set_input_files(files=[{'name': 'plain.md', 'mimeType': 'text/markdown', 'buffer': b'# nothing here\n'}])
    p.wait_for_timeout(300)
    check('No mermaid' in p.locator('#err').inner_text(), 'a .md with no diagram says so (%r)' % p.locator('#err').inner_text())
    check(len(badges(p)) == 3, 'and keeps the drawing')

    n = renders(p)
    p.locator('#fileInput').set_input_files(files=[{'name': 'flow.mmd', 'mimeType': 'text/plain', 'buffer': EXAMPLE.encode()}])
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    check(len(badges(p)) == 5 and not p.locator('#mdPick').is_visible(), 'a .mmd file draws as is, without the picker')

    draw(p, 'flowchart TD\n  A --> \n  B -->-- C')
    err = p.locator('#err').inner_text()
    check(p.locator('#err').is_visible() and len(err) > 10, 'a syntax error shows Mermaid\'s message (%r)' % err[:80])
    check(len(badges(p)) == 5, 'and the last good drawing stays')
    draw(p, EXAMPLE)
    check(not p.locator('#err').is_visible(), 'fixing it clears the message')

    draw(p, 'sequenceDiagram\n  Alice->>Bob: Hi\n  Bob-->>Alice: Hello')
    check(p.locator('#stage > svg').count() == 1 and len(badges(p)) == 0, 'other diagram types are drawn, without numbers')
    check('flowchart' in p.locator('#note').inner_text(), 'with a note that tracing is for flowcharts (%r)' % p.locator('#note').inner_text())
    p.locator('#stage > svg').click()
    check(not p.locator('#panel').is_visible(), 'and clicks do nothing there')

    n = renders(p)
    p.locator('#sampleSel').select_option(index=2)
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    check(len(badges(p)) >= 8, 'a sample loads and draws (%d arrows)' % len(badges(p)))
    check(p.locator('#note').is_hidden(), 'the note goes away for a flowchart')
    stray = p.evaluate("()=>[...document.body.children].filter(e=>/^d?mermaid/.test(e.id)).length")
    check(stray == 0, 'no leftovers from failed drawings in the page (%d)' % stray)
    s.clean()


# ------------------------------------------------------------------ a big diagram
def big(s):
    p = s.page
    s.open()
    t0 = time.time()
    draw(p, lattice())
    took = time.time() - t0
    bs = badges(p)
    check(len(bs) == 380, '200 boxes, 380 arrows, all numbered (%d) in %.1f s' % (len(bs), took))
    p.locator('#stage [data-fl-node="n0_0"]').click()
    ms = p.evaluate("()=>window.FlowLens.lastTraceMs")
    check(ms is not None and ms < 2000, 'tracing from the top answers in under 2 s (%s ms)' % ms)
    check(p.locator('#pathList .fl-path').count() == 500, 'the path list stops at 500 (%d)' % p.locator('#pathList .fl-path').count())
    check('first 500' in p.locator('#pathMore').inner_text(), 'and says so (%r)' % p.locator('#pathMore').inner_text())
    # layer l reaches min(l+1, 10) boxes: 1+2+...+10 over the first ten layers, then 10 in each of the other ten
    check(len(lit(p)['nodes']) == 155, 'every box it can reach is lit (%d of 155)' % len(lit(p)['nodes']))
    s.clean()


# ------------------------------------------------------------------ reduced motion, storage blocked, strip, file://
def motion(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    p.locator('#stage [data-fl-node="Check"]').click()
    anim = p.evaluate("()=>getComputedStyle(document.querySelector('#stage svg path.flowchart-link.fl-lit')).animationName")
    check(anim == 'none', 'with reduced motion the lit arrows do not move (%r)' % anim)
    s.clean()


def no_storage(s):
    p = s.page
    s.open()
    check(len(badges(p)) > 0, 'the page draws its sample with browser storage blocked')
    draw(p, EXAMPLE)
    check(len(badges(p)) == 5, 'and draws what you type')
    p.locator('#pageThemeBtn').click()
    style_menu(p)
    p.locator('#themeSel').select_option('neutral')
    p.wait_for_timeout(500)
    s.clean()


def strip(s):
    p = s.page
    s.open()
    check(p.locator('.appnav').count() == 1, 'the strip is on the page')
    check(p.locator('.appnav a[href="./"]').count() == 1, 'the strip leads back to Home')
    over = p.evaluate('()=>document.documentElement.scrollHeight-window.innerHeight')
    check(over <= 0, 'the page itself never scrolls; the drawing pans instead (%d px over)' % over)
    s.clean()


def from_disk(browser):
    s = Session(browser, None)
    try:
        url = 'file:///' + os.path.join(DOCS, PAGE).replace(os.sep, '/')
        s.open(url)
        check(len(badges(s.page)) > 0, 'opened straight from disk, with no internet, it draws the sample (%d arrows)' % len(badges(s.page)))
        s.page.locator('#stage [data-fl-node]').first.click()
        check(s.page.locator('#panel').is_visible(), 'and tracing works there')
        s.clean()
    finally:
        s.close()


def layouts(browser, base):
    for scheme in ('light', 'dark'):
        for w, h in ((390, 844), (768, 1000), (1280, 800)):
            s = Session(browser, base, viewport=(w, h), scheme=scheme)
            try:
                s.open()
                p = s.page
                draw(p, EXAMPLE)
                over = p.evaluate('()=>document.documentElement.scrollWidth-window.innerWidth')
                check(over <= 0, 'no sideways scroll at %d px, %s (%d px over)' % (w, scheme, over))
                st = p.locator('#stage').bounding_box()
                check(st['height'] > 250 and st['width'] > 250, 'the stage has room at %d px, %s (%dx%d)' % (w, scheme, st['width'], st['height']))
                if w >= 1280:
                    bh = p.locator('.bar').bounding_box()['height']
                    check(bh <= 52, 'the toolbar is one row at %d px (%d px tall)' % (w, bh))
                p.locator('#stage [data-fl-node="Check"]').click()
                pb = p.locator('#panel').bounding_box()
                check(pb and pb['x'] >= -1 and pb['x'] + pb['width'] <= w + 1, 'the panel fits the screen at %d px' % w)
                under = p.evaluate("""()=>{const z=document.querySelector('.zoombar').getBoundingClientRect();
                    return [...document.querySelectorAll('#stage svg g.node,#stage svg .fl-badge,#stage svg g.edgeLabel')].filter(e=>{
                      const r=e.getBoundingClientRect();return r.width>1&&r.left<z.right&&z.left<r.right&&r.top<z.bottom&&z.top<r.bottom;}).length}""")
                check(under == 0, 'with the panel open, nothing sits under the zoom bar at %d px (%d)' % (w, under))
                if SHOTS:
                    os.makedirs(SHOTS, exist_ok=True)
                    p.screenshot(path=os.path.join(SHOTS, 'flow-%s-%d.png' % (scheme, w)))
                s.clean()
            finally:
                s.close()


def main():
    run_section('source', source)
    run_section('home row', home_row)
    BLOCK = "Storage.prototype.getItem=function(){throw new Error('blocked')};Storage.prototype.setItem=function(){throw new Error('blocked')};"
    httpd, base = serve(DOCS)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome', headless=not HEADED)
            for name, fn, kw in (('numbering', numbering, {}), ('tracing', tracing, {}), ('awkward syntax', hard, {}),
                                 ('styling', styling, {}), ('export', exporting, {}), ('input', inputs, {}),
                                 ('big diagram', big, {}), ('reduced motion', motion, {'motion': 'reduce'}),
                                 ('storage blocked', no_storage, {'init': BLOCK}), ('strip', strip, {})):
                s = Session(browser, base, **kw)
                try:
                    run_section(name, fn, s)
                finally:
                    s.close()
            run_section('fit and zoom', fitting, browser, base)
            run_section('from disk', from_disk, browser)
            run_section('layouts', layouts, browser, base)
            browser.close()
    finally:
        httpd.shutdown()
    print('\n%d passed, %d failed' % (PASSES[0], len(FAILS)))
    for f in FAILS:
        print('  ', f)
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
