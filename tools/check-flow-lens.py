"""Flow Lens checker: drives docs/flow-lens.html in headless Chrome.

  python -I tools/check-flow-lens.py            # docs/flow-lens.html
  python -I tools/check-flow-lens.py --headed   # watch it
  FLOW_SHOTS=<folder> python -I tools/check-flow-lens.py   # also save screenshots of each layout
  python -I tools/check-flow-lens.py --only=standalone      # one section (repeat --only for more)
  python -I tools/check-flow-lens.py --only=embed           # the embed mode Review Buddy (an IntelliJ plugin) uses

The page draws Mermaid flowcharts with the vendored Mermaid (docs/vendor), numbers every arrow as written, and
lights up everything downstream of a clicked box or arrow, with the separate paths listed (or upstream, both ways, or
just the clicked thing), and Ctrl+click picks arrows one at a time. A sequence diagram is numbered, walked message by
message, and shows one participant's messages on a click. It signs in to nothing and
stores only its own settings and the last diagram. Every request that leaves the local server is aborted, and any
host other than Google Fonts is reported as a failure, so a pass also proves it works with no internet. One section
opens the built file straight from disk (file://), the way it is used offline on the laptop.

Exit code 0 means every check passed; each failure is printed with the section it came from.
"""
import functools, http.server, json, os, pathlib, re, shutil, socket, subprocess, sys, tempfile, threading, time, urllib.parse
import xml.etree.ElementTree as ET
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding='utf-8', errors='replace')  # the Windows console is cp1252; page text has arrows
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, 'docs')
PAGE = 'flow-lens.html'
MERMAID = 'vendor/mermaid@12.4.1/mermaid.min.js'
HEADED = '--headed' in sys.argv
ONLY = [a.split('=', 1)[1] for a in sys.argv if a.startswith('--only=')]
SHOTS = os.environ.get('FLOW_SHOTS', '')
FAILS, PASSES = [], [0]
SECTION = ['']

EXAMPLE = """flowchart TD
  Start([Start]) --> Check{Valid?}
  Check -->|yes| Save[Save it]
  Check -->|no| Retry[Retry<br>again]
  Save --> Done((Done))
  Retry --> Check"""
# arrow id -> (from, to, number: here the order written and level by level agree)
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

# a branch, a second start, a group and a class: for showing only part of a drawing
FOCUS_SRC = """flowchart TD
  A[Start here] --> B{Choose}
  B -->|left| C[Left work]
  B -->|right| D[Right work]
  C --> E((Done))
  D --> E
  X[Other start] --> Y[Other step]
  Y --> E
  subgraph G1 [Group one]
    C
    D
  end
  classDef hot fill:#ffdddd
  class D hot"""
# the numbers of its arrows: as written in the text, and level by level from the two start boxes A and X
TEXT_NUMS = {'L_A_B_0': 1, 'L_B_C_0': 2, 'L_B_D_0': 3, 'L_C_E_0': 4, 'L_D_E_0': 5, 'L_X_Y_0': 6, 'L_Y_E_0': 7}
WALK_NUMS = {'L_A_B_0': 1, 'L_X_Y_0': 2, 'L_B_C_0': 3, 'L_B_D_0': 4, 'L_Y_E_0': 5, 'L_C_E_0': 6, 'L_D_E_0': 7}

# a diagram that numbers every arrow itself, the way one drawn from code does; 5 is used twice
OWN_ALL = """flowchart TD
  A[Phone] -- "1 send" --> S1[Server one]
  S1 -- "2 write copies" --> M[(Mailbox)]
  S1 -- "3 one tick" --> A
  S1 -- "4 hand off" --> S2[Server two]
  S2 -- "5 push" --> B1[Phone two]
  S2 -- "5 push" --> B2[Laptop]
  B1 -- "6 ack" --> S2
  S2 -- "7 delete copy" --> M
  S2 -- "8 two ticks" --> A"""
# one that numbers only its main path
OWN_SOME = """flowchart TD
  A[App] -->|"1. password"| B[Login]
  B -->|"2. token"| A
  A -->|"3. request"| C[Gateway]
  C --> D[Check]
  D -->|ok| E[Limit]
  E -->|"4. forward"| F[Orders]"""
# a sequence: a message to itself, an activation, a note, and an alt with two branches
SEQ = """sequenceDiagram
  actor U as User
  participant W as Web app
  participant O as Orders
  participant D as Database
  U->>W: Place order
  W->>W: check the basket
  W->>+O: POST /orders
  Note over O,D: one transaction
  O->>D: INSERT order
  alt in stock
    D-->>O: ok
    O-->>W: 201 Created
  else sold out
    O-->>-W: 409 Conflict
  end
  W-->>U: Show the result"""
# too wide for a phone, and its last message is on the other side from the two before it
FAST = """sequenceDiagram
  participant C as Customer
  participant G as gateway
  participant S as service discovery
  participant O as orders
  C->>G: POST /checkout
  G->>S: where is orders?
  S-->>G: 10.2.4.7, 10.2.4.9, 10.2.5.1
  G->>O: POST /orders (traceparent forwarded)
  O-->>G: 201 {id, status: PENDING}
  G-->>C: 201"""
# the rest of the syntax: autonumber, a group box, a created and destroyed participant, every arrow kind, par, loop,
# critical, break, rect, <br> in a name, and a message with no text
SEQ_RICH = """sequenceDiagram
  autonumber
  actor M as Meera
  participant G as Gate<br>way
  box Aqua Inner
  participant O as Orders
  end
  M->>+G: POST /orders<br>key
  G->>G: check ok
  rect rgb(230, 240, 255)
  G-)O: forward
  O--xM: lost
  end
  G-->>-M: reply
  loop every minute
    create participant W as Worker
    O->>W: wake
    destroy W
    W-->>O: done
  end
  par one
    M->O: a
  and two
    M-->G: b
  end
  critical save
    G<<->>O: both
  option slow
    M-xG: c
  end
  break gone
    M--)G: d
  end
  M->>G: """
OWN_BOXES = """flowchart TD
  A["1. Shop<br>search"] --> B["2. Book"]
  B -->|paid| C["3. Price"]
  C --> D["4. Ticket"]"""

# every box shape, every kind of arrow, labels with quotes, <br> and markdown, nested groups, classes, styles and a
# linkStyle, under front matter: one chain, so tracing from A covers all of it
RICH = """---
config:
  flowchart:
    curve: linear
---
flowchart LR
  %% a comment
  A[Square] --> B(Round)
  B --> C([Stadium])
  C --> D[[Sub]]
  D --> E[(Cyl)]
  E --> F((Circle))
  F --> G(((Double)))
  G --> H>Odd]
  H --> I{Diamond}
  I --> J{{Hex}}
  J --> K[/LeanR/]
  K --> L[\\LeanL\\]
  L --> M[/Trap\\]
  M --> N[\\InvTrap/]
  N --> O@{ shape: cyl, label: "New cyl" }
  O --> P@{ shape: doc, label: "Doc shape" }
  P -.-> Q["He said #quot;hi#quot;<br>line two"]
  Q ==> R["`**bold** md`"]
  R --o S
  S --x T
  T <--> U
  U o--o V
  V ---> W
  W -->|"edge | label"| X
  X -- text --> Y
  Y --- Z
  Z -.- AA
  AA === AB
  AB ~~~ AC
  subgraph G1 [Group one]
    direction TB
    B
    C
    subgraph G2 [Inner]
      D
    end
  end
  classDef hot fill:#fdd,stroke:#900
  class I,J hot
  style K fill:#dfd
  linkStyle 2 stroke:#f00,stroke-width:3px
"""

MD_TWO = """# Notes

Some text.

```mermaid
flowchart TD
  A --> B
```

## Second flow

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
    if ONLY and name not in ONLY:
        return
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


def zoom_shown(p):
    """What the zoom bar says, e.g. '125%'."""
    return p.locator('#zoomLbl').input_value().strip()


def zoom_real(p):
    """The zoom of the drawing itself, in percent: the stage's width on screen over the width it shows."""
    return p.evaluate("()=>document.querySelector('#stage').getBoundingClientRect().width/document.querySelector('#stage svg').viewBox.baseVal.width*100")


def middle(p):
    v = view(p)
    return v[0] + v[2] / 2, v[1] + v[3] / 2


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
    logo_matches(src, 'the page')


def svg_shape(svg):
    """A logo's drawing with the attributes that differ between the header and the tab icon taken out."""
    svg = re.sub(r'\s(xmlns|id|class|aria-hidden|aria-label|role|focusable)="[^"]*"', '', svg)
    return re.sub(r'\s+', ' ', svg).replace('> <', '><').strip()


def logo_matches(src, where):
    """The tab icon is the Flow Lens logo, written into the page, and the same drawing as the logo in the header."""
    icon = re.search(r'<link rel="icon" href="data:image/svg\+xml,([^"]+)">', src)
    head = re.search(r'<div class="brand">(<svg[\s\S]*?</svg>)', src)
    check(icon is not None, '%s: the tab icon is an SVG written into the page, not the site\'s icon file' % where)
    check(head is not None and 'id="flLogo"' in head.group(1), '%s: the header shows the Flow Lens logo' % where)
    if icon and head:
        tab = urllib.parse.unquote(icon.group(1))
        check('xmlns="http://www.w3.org/2000/svg"' in tab, '%s: the tab icon is a standalone SVG' % where)
        check(svg_shape(tab) == svg_shape(head.group(1)), '%s: the tab icon and the header logo are the same drawing' % where)
    check('icons/icon-192.png' not in src, '%s: the Personal Apps icon is not used' % where)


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
    check(got == EXAMPLE_NUMS, 'as written: Start-Check 1, yes 2, no 3, Save-Done 4, Retry-Check 5 (%s)' % got)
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


# ------------------------------------------------------------------ numbers a diagram already has
def arrow_nums(p):
    """The number of each arrow in the side pane's list ('' where it shows none)."""
    if not p.locator('#overBox').is_visible():
        p.locator('#panelBtn').click()
    return [re.sub(r'[^0-9A-Za-z.]', '', x) for x in p.locator('#arrowList .num').all_inner_texts()]


def shown(p):
    return [b['shown'] for b in badges(p)]


def nums_on(p):
    return p.locator('#numsBtn').get_attribute('aria-pressed') == 'true'


def in_view(p, xy):
    st = p.locator('#stage').bounding_box()
    return st['x'] <= xy[0] <= st['x'] + st['width'] and st['y'] <= xy[1] <= st['y'] + st['height']


def own_numbers(s):
    s.ctx.grant_permissions(['clipboard-read', 'clipboard-write'], origin=s.base.rstrip('/'))
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    check(p.locator('#numsBtn').is_visible() and nums_on(p), 'the Numbers button is on the zoom bar, and on')
    p.locator('#numsBtn').click()
    check(not any(shown(p)) and not nums_on(p), 'it hides the numbers')
    check(arrow_nums(p) == ['1', '2', '3', '4', '5'], 'the side pane still lists the arrows by number (%s)' % arrow_nums(p))
    # numbers off: an arrow can still be found, brought into view and ringed
    press(p, 'f')
    press(p, '/')
    p.locator('#findInput').fill('3')
    p.keyboard.press('Enter')
    check(p.locator('#selTitle').inner_text().startswith('Arrow 3'), 'with numbers off, Find still takes a number (%r)' % p.locator('#selTitle').inner_text())
    check(in_view(p, edge_point(p, 'L_Check_Retry_0', 0.5)), 'and brings that arrow into view')
    ring = p.evaluate("()=>[...document.querySelectorAll('#stage svg .fl-sel')].filter(e=>e.getBoundingClientRect().width>1).map(e=>e.dataset.flEdge)")
    check(ring == ['L_Check_Retry_0'], "its label is ringed, as its number is hidden (%s)" % ring)
    p.keyboard.press('Escape')
    s.open()
    draw(p, EXAMPLE)
    check(not any(shown(p)) and not nums_on(p), 'off is remembered after a reload')
    press(p, 'n')
    check(all(shown(p)) and nums_on(p), 'N turns them on again')

    # every arrow numbered by the diagram
    draw(p, OWN_ALL)
    check(len(badges(p)) == 9 and not any(shown(p)) and not nums_on(p), "a diagram with its own numbers gets none of Flow Lens's (%s)" % shown(p))
    check(arrow_nums(p) == ['1', '2', '3', '4', '5', '5', '6', '7', '8'], "the side pane lists the diagram's own numbers (%s)" % arrow_nums(p))
    row = p.locator('#arrowList li').nth(6).inner_text()
    check('Phone two' in row and 'ack' in row and '6 ack' not in row, 'a row does not say the number twice (%r)' % row)
    check('own numbers' in p.locator('#status').inner_text(), 'the status line says so (%r)' % p.locator('#status').inner_text())
    check(p.locator('#ownNote').is_visible() and 'own' in p.locator('#ownNote').inner_text(), 'and so does the side pane')
    check('own' in (p.locator('#numsBtn').get_attribute('title') or ''), 'and the button (%r)' % p.locator('#numsBtn').get_attribute('title'))
    node_click(p, 'B1')
    p.locator('#dirJust').click()
    text = clip_after(p, p.locator('#copyPaths'))
    check('Phone two → [6: ack] → Server two' in text, 'a copied arrow has its own number, once (%r)' % text)
    p.locator('#dirAfter').click()
    p.locator('#pathList .fl-walk').first.click()
    settled(p)
    check(p.locator('#walkText').inner_text() == 'Arrow 6: Phone two → Server two (ack)', 'walking names it by its own number (%r)' % p.locator('#walkText').inner_text())
    ring = p.evaluate("()=>[...document.querySelectorAll('#stage svg g.edgeLabel.fl-sel')].map(e=>e.dataset.flEdge)")
    check(ring == ['L_B1_S2_0'], 'and rings its label (%s)' % ring)
    p.keyboard.press('Escape'); p.keyboard.press('Escape')
    press(p, '/')
    p.locator('#findInput').fill('5')
    res = [r for r in p.locator('#findList [role=option]').all_inner_texts() if 'Arrow' in r]
    check(len(res) == 2 and all('Arrow 5' in r and 'push' in r for r in res), 'Find 5 gives both arrows the diagram calls 5 (%s)' % res)
    p.keyboard.press('Escape')

    # the button puts Flow Lens's numbers on top, for this diagram only
    p.locator('#numsBtn').click()
    check(all(shown(p)) and nums_on(p), "the button shows Flow Lens's numbers as well")
    check(arrow_nums(p) == [str(i) for i in range(1, 10)], 'and the side pane follows (%s)' % arrow_nums(p))
    check('own numbers' not in p.locator('#status').inner_text(), 'the status line no longer says it uses the own ones')
    draw(p, OWN_ALL.replace('Laptop', 'Tablet'))
    check(all(shown(p)), 'an edit keeps that')
    node_click(p, 'B1')
    p.locator('#dirJust').click()   # After goes round the loop and covers everything, so there would be no part to show
    click_and_redraw(p, '#focusBtn')
    check(all(shown(p)), 'so does showing only a part')
    press(p, 'n')
    check(not any(shown(p)), 'N goes back to the own numbers')
    p.locator('#focusAll').click()
    p.wait_for_timeout(200)
    press(p, 'n')
    check(all(shown(p)), '(on again)')
    n = renders(p)
    p.locator('#fileInput').set_input_files(files=[{'name': 'two.mmd', 'mimeType': 'text/plain', 'buffer': OWN_SOME.encode()}])
    redrawn(p, n)
    check(len(badges(p)) == 6 and not any(shown(p)), 'opening another numbered diagram starts with its own numbers again')
    press(p, 'n')
    p.locator('#src').click()
    p.evaluate("t=>navigator.clipboard.writeText(t)", OWN_ALL)
    n = renders(p)
    p.keyboard.press('Control+a'); p.keyboard.press('Control+v')
    redrawn(p, n)
    check(len(badges(p)) == 9 and not any(shown(p)), 'and so does pasting one over the whole text (%s)' % shown(p))
    draw(p, EXAMPLE)
    check(all(shown(p)) and nums_on(p), 'a diagram without numbers still gets them')

    # only the main path numbered: the other arrows get no number and are named by their boxes
    draw(p, OWN_SOME)
    check(not any(shown(p)), 'a partly numbered diagram gets no second set either')
    check(arrow_nums(p) == ['1', '2', '3', '', '', '4'], 'the arrows it left unnumbered stay so (%s)' % arrow_nums(p))
    node_click(p, 'A')
    p.locator('#dirAfter').click()
    text = clip_after(p, p.locator('#pathList .fl-copy').nth(1))
    check(text == 'App → [3: request] → Gateway → Check → [ok] → Limit → [4: forward] → Orders', 'a path reads cleanly with and without numbers (%r)' % text)
    p.keyboard.press('Escape')
    x, y = edge_point(p, 'L_C_D_0', 0.5)
    p.mouse.click(x, y)
    check(p.locator('#selTitle').inner_text() == 'Gateway → Check', 'an unnumbered arrow is named by its boxes (%r)' % p.locator('#selTitle').inner_text())
    click_and_redraw(p, '#focusBtn')
    check(not any(shown(p)) and 'Gateway → Check' in p.locator('#focusText').inner_text(), 'a part of it keeps to the own numbers (%r)' % p.locator('#focusText').inner_text())
    press(p, 'n')
    check('arrow 4' in p.locator('#focusText').inner_text(), "and its title follows the button (%r)" % p.locator('#focusText').inner_text())
    press(p, 'n')
    with p.expect_download() as d:
        p.locator('#svgBtn').click()
    svg = open(d.value.path(), encoding='utf-8').read()
    check('fl-nonums' in svg.split('>')[0] or 'fl-nonums' in svg[:3000], 'the SVG download hides them too')
    click_and_redraw(p, '#focusAll')

    # numbered boxes: the arrows between them need no second set
    draw(p, OWN_BOXES)
    check(len(badges(p)) == 3 and not any(shown(p)), 'numbered boxes: no numbers on the arrows')
    node_click(p, 'A')
    text = clip_after(p, p.locator('#pathList .fl-copy').first)
    check(text == '1. Shop search → 2. Book → [paid] → 3. Price → 4. Ticket', 'a path reads by the boxes (%r)' % text)
    p.keyboard.press('Escape')
    draw(p, 'pie\n  "a" : 3\n  "b" : 5')
    check(p.locator('#numsBtn').is_disabled(), 'other diagram types have no numbers to show')
    s.clean()


def chain(labels):
    return 'flowchart TD\n' + '\n'.join('  b%d -->|"%s"| b%d' % (i, t, i + 1) for i, t in enumerate(labels))


def boxes(labels):
    return 'flowchart TD\n' + '\n'.join('  b%d["%s"] --> b%d["%s"]' % (i, labels[i], i + 1, labels[i + 1]) for i in range(len(labels) - 1))


# what counts as the diagram's own numbers, and what only looks like it
OWN_YES = [('1. 2. 3.', chain(['1. a', '2. b', '3. c']), ['1', '2', '3']),
           ('1) 2)', chain(['1) a', '2) b']), ['1', '2']),
           ('(1) (2)', chain(['(1) a', '(2) b']), ['1', '2']),
           ('1: 2:', chain(['1: a', '2: b']), ['1', '2']),
           ('1.x 2.x', chain(['1.save', '2.load']), ['1', '2']),
           ('1 - 2 -', chain(['1 - a', '2 - b']), ['1', '2']),
           ('Step 1', chain(['Step 1: a', 'step 2: b']), ['1', '2']),
           ('from 0', chain(['0. a', '1. b', '2. c']), ['0', '1', '2']),
           ('circled', chain(['\u2460 a', '\u2461 b']), ['1', '2']),
           ('keycaps', chain(['1\ufe0f\u20e3 a', '2\ufe0f\u20e3 b']), ['1', '2']),
           ('F01 codes', chain(['F01 a', 'F02 b', 'F03: c']), ['F01', 'F02', 'F03']),
           ('3a 3b', chain(['1. a', '2. b', '3a. c', '3b. d']), ['1', '2', '3a', '3b']),
           ('1.1 1.2', chain(['1.1 a', '1.2 b', '2.1 c']), ['1.1', '1.2', '2.1']),
           ('bare', chain(['1 a', '2 b', '3 c']), ['1', '2', '3']),
           ('numbers alone', chain(['1', '2', '3']), ['1', '2', '3']),
           ('1. 2. beside HTTP codes', chain(['1. POST', '2. save', '201 Created', '409 Conflict']), ['1', '2', '', '']),
           ('1 2 3 beside HTTP codes', chain(['1 POST', '2 save', '3 reply', '201 Created']), ['1', '2', '3', '']),
           ('1. 2. beside a count', chain(['1. POST', '2. save', '5 retries']), ['1', '2', '']),
           ('one skipped', chain(['1. a', '2. b', '4. c']), ['1', '2', '4']),
           ('written out of order', chain(['2. b', '1. a', '3. c']), ['1', '2', '3']),
           ('boxes 1. 2. 3.', boxes(['1. a', '2. b', '3. c']), ['', '']),
           ('most boxes, bare', boxes(['1 a', '2 b', '3 c', 'end']), ['', '', ''])]
OWN_NO = [('HTTP codes', chain(['200', '304', '404'])), ('HTTP codes with text', chain(['200: OK', '201: Created'])),
          ('0 and 1', chain(['0', '1', '2 plus'])), ('counts', chain(['2 retries', '3 retries', '4 retries'])),
          ('waits', chain(['1s', '2s', '4s'])), ('ratios', chain(['1:1', '1:2'])), ('how many', chain(['0..1', '1..*'])),
          ('percent', chain(['1%', '2%', '3%'])), ('one number only', chain(['1. a', 'b'])), ('yes and no', chain(['yes', 'no'])),
          ('zones 1a 1b 1c', boxes(['1a', '1b', '1c'])), ('boxes P0 to P3', boxes(['P0', 'P1', 'P2', 'P3'])), ('boxes n1 to n4', boxes(['n1', 'n2', 'n3', 'n4'])),
          ('boxes v1 to v3', boxes(['v1 a', 'v2 b', 'v3 c'])), ('a few numbered boxes', boxes(['1. a', '2. b', '3. c', 'd', 'e', 'f', 'g']))]


def own_or_not(s):
    p = s.page
    s.open()
    for name, src, want in OWN_YES:
        draw(p, src)
        got = arrow_nums(p)
        check(not any(shown(p)) and got == want, 'own numbers: %s (%s, badges %s)' % (name, got, any(shown(p))))
    for name, src in OWN_NO:
        draw(p, src)
        got = arrow_nums(p)
        check(all(shown(p)) and got == [str(i + 1) for i in range(len(got))], 'not numbering: %s (%s)' % (name, got))
    s.clean()


# ------------------------------------------------------------------ the order of Flow Lens's own numbers
def number_order(s):
    p = s.page
    s.open()
    draw(p, FOCUS_SRC)
    check(badge_nums(p) == TEXT_NUMS, 'the arrows are numbered as written in the text (%s)' % badge_nums(p))
    arrow_nums(p)
    check('written' in p.locator('#arrowHead').inner_text(), 'and the list says so (%r)' % p.locator('#arrowHead').inner_text())
    style_menu(p)
    n = renders(p)
    p.locator('#orderSel').select_option('walk')
    redrawn(p, n)
    check(badge_nums(p) == WALK_NUMS, 'Style can number them level by level instead (%s)' % badge_nums(p))
    p.keyboard.press('Escape')
    check('level' in p.locator('#arrowHead').inner_text().lower() and arrow_nums(p) == [str(i) for i in range(1, 8)], 'the list follows (%r)' % p.locator('#arrowHead').inner_text())
    s.open()
    draw(p, FOCUS_SRC)
    check(badge_nums(p) == WALK_NUMS, 'and it is remembered')
    node_click(p, 'C')
    click_and_redraw(p, '#focusBtn')
    check(badge_nums(p) == {'L_C_E_0': 6}, 'a part keeps the numbers of the whole (%s)' % badge_nums(p))
    click_and_redraw(p, '#focusAll')
    style_menu(p)
    n = renders(p)
    p.locator('#orderSel').select_option('text')
    redrawn(p, n)
    p.keyboard.press('Escape')
    # a big drawing opens where the flow starts, not at the arrow written first
    draw(p, 'flowchart TD\n  n10_0 --> n11_0\n' + lattice().split('\n', 1)[1])
    check({b['edge']: b['num'] for b in badges(p)}['L_n10_0_n11_0_0'] == 1, 'arrow 1 is the first one written, halfway down')
    check(on_stage(p, 'n0_0'), 'but a big drawing still opens at the box the flow starts from')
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
    check(a1 == [1, 3, 5], "a_1's arrows are numbered as written: 1, then 3 (a_1 & c --> d), then 5 (%s)" % a1)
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
        check(zoom_shown(p) == '100%', '1:1 shows 100%% (%r)' % zoom_shown(p))
        p.locator('#zoomIn').click()
        check(zoom_shown(p) == '125%', '+ zooms to 125%% (%r)' % zoom_shown(p))
        p.locator('#zoomOut').click()
        check(zoom_shown(p) == '100%', '- zooms back to 100%')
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


def type_zoom(p, text, end='Enter'):
    p.locator('#zoomLbl').click()
    p.keyboard.type(text)
    if end:
        p.keyboard.press(end)


def typed_zoom(p, where):
    """The percentage in the zoom bar is a field: a number typed there is the zoom, around the middle of the view."""
    p.keyboard.press('Escape')
    p.locator('#oneBtn').click()
    p.locator('#zoomIn').click()
    check(zoom_shown(p) == '125%', '%s: the field shows the zoom (%r)' % (where, zoom_shown(p)))
    box = p.locator('#stage').bounding_box()
    p.mouse.move(box['x'] + 60, box['y'] + 90)
    p.mouse.wheel(0, 100)   # off the middle, and no round number
    p.wait_for_timeout(60)

    def near(a, b, px=1.0):
        """within a pixel on screen, of two points in the drawing"""
        k = zoom_real(p) / 100
        return abs(a[0] - b[0]) * k <= px and abs(a[1] - b[1]) * k <= px

    for text, want in (('75', 75), ('75%', 75), (' 140 % ', 140), ('62.5', 62.5), ('44,4', 44.4), ('+90', 90)):
        m = middle(p)
        type_zoom(p, text)
        check(abs(zoom_real(p) - want) < 0.3, '%s: %r and Enter zooms to %s%% (%.2f)' % (where, text, want, zoom_real(p)))
        check(zoom_shown(p) == '%d%%' % (want + 0.5), '%s: and the field says so (%r)' % (where, zoom_shown(p)))
        check(near(middle(p), m), '%s: the middle of the view stays (%s, was %s)' % (where, middle(p), m))
        check(p.evaluate("()=>document.activeElement.id") != 'zoomLbl', '%s: and Enter leaves the field' % where)

    for text, want in (('1', 2), ('0', 2), ('-40', 2), ('801', 800), ('99999', 800)):
        type_zoom(p, text)
        check(zoom_shown(p) == '%d%%' % want and abs(zoom_real(p) - want) < want / 100, '%s: %s takes the nearest limit, %d%% (%r, %.2f)' % (where, text, want, zoom_shown(p), zoom_real(p)))

    type_zoom(p, '110')
    v = view(p)
    for text in ('abc', '', '%', '12x', '1e3', '5 5', '--5', '1,000'):
        p.locator('#zoomLbl').click()
        p.keyboard.press('Delete')   # clicking selected all of it
        p.keyboard.type(text)
        check(p.locator('#zoomLbl').input_value() == text, '%s: the field was selected, so typing replaces it (%r)' % (where, p.locator('#zoomLbl').input_value()))
        p.keyboard.press('Enter')
        check(zoom_shown(p) == '110%' and view(p) == v, '%s: %r is no number: the old value is back (%r)' % (where, text, zoom_shown(p)))

    p.evaluate("()=>window.FlowLens.select(document.querySelector('#stage svg [data-fl-node]').getAttribute('data-fl-node'))")
    settled(p)
    v, lit_before = view(p), lit(p)
    type_zoom(p, '300', 'Escape')
    check(zoom_shown(p) == '110%' and view(p) == v, '%s: Esc brings the old value back (%r)' % (where, zoom_shown(p)))
    check(p.evaluate("()=>document.activeElement.id") != 'zoomLbl' and lit_before['nodes'] and lit(p) == lit_before, '%s: and only leaves the field: what was lit stays (%s)' % (where, lit(p)))
    p.evaluate('()=>window.FlowLens.select(null)')

    settled(p)
    v, m = view(p), middle(p)
    type_zoom(p, '55', None)
    check(view(p) == v, '%s: nothing moves while typing' % where)
    p.keyboard.press('Tab')
    check(abs(zoom_real(p) - 55) < 0.3 and near(middle(p), m), '%s: leaving the field applies it (%.2f)' % (where, zoom_real(p)))
    type_zoom(p, '65', None)
    p.locator('#stage').click(position={'x': 5, 'y': 60})
    check(abs(zoom_real(p) - 65) < 0.3, '%s: also with a click on the drawing (%.2f)' % (where, zoom_real(p)))

    # the value shown is rounded: going through the field without typing must not move the drawing
    p.mouse.move(box['x'] + 60, box['y'] + 90)
    p.mouse.wheel(0, 37)
    p.wait_for_timeout(60)
    v = view(p)
    p.locator('#zoomOut').focus()
    p.keyboard.press('Tab')
    check(p.evaluate("()=>document.activeElement.id") == 'zoomLbl', '%s: Tab reaches the field' % where)
    p.keyboard.press('Tab')
    p.locator('#zoomLbl').click()
    p.keyboard.press('Enter')
    check(view(p) == v, '%s: passing through it changes nothing (%s, was %s)' % (where, view(p), v))

    # the page's own keys belong to the field while typing
    nums, map_on = p.locator('#numsBtn').get_attribute('aria-pressed'), p.locator('#mapBtn').get_attribute('aria-pressed')
    p.locator('#zoomLbl').click()
    for k in 'fF0+-=_nNmM/[]':
        p.keyboard.press(k)
    check(view(p) == v and not p.locator('#find').is_visible() and p.locator('#numsBtn').get_attribute('aria-pressed') == nums
          and p.locator('#mapBtn').get_attribute('aria-pressed') == map_on, '%s: F, 0, +, -, N, M and / do nothing while typing' % where)
    check(p.locator('#zoomLbl').input_value() == 'fF0+-=_nNmM/[]', '%s: they are just typed (%r)' % (where, p.locator('#zoomLbl').input_value()))
    p.keyboard.press('Escape')
    p.keyboard.press('0')
    check(zoom_shown(p) == '100%', '%s: and they work again after it (%r)' % (where, zoom_shown(p)))

    # a zoom from elsewhere while something is typed: the text stays, and what is typed counts when the field is left
    p.locator('#zoomLbl').click()
    p.keyboard.type('80')
    p.mouse.move(box['x'] + 60, box['y'] + 90)
    p.mouse.wheel(0, -200)
    p.wait_for_timeout(60)
    check(p.locator('#zoomLbl').input_value() == '80' and zoom_real(p) > 101, '%s: the wheel doesn\'t overwrite what is being typed (%r)' % (where, p.locator('#zoomLbl').input_value()))
    p.keyboard.press('Enter')
    check(zoom_shown(p) == '80%' and abs(zoom_real(p) - 80) < 0.3, '%s: and Enter still applies it (%r)' % (where, zoom_shown(p)))
    p.keyboard.press('f')


def typing_zoom(browser, base):
    for vp in ((1280, 800), (390, 844)):
        s = Session(browser, base, viewport=vp)
        try:
            p = s.page
            s.open()
            if vp[0] > 600:
                draw(p, EXAMPLE)
                typed_zoom(p, 'page')
                draw(p, '')
                old = zoom_shown(p)
                type_zoom(p, '50')
                check(old != '50%' and zoom_shown(p) == old, 'with no diagram the old value comes back (%r, was %r)' % (zoom_shown(p), old))
            else:
                draw(p, EXAMPLE)
                type_zoom(p, '90')
                check(zoom_shown(p) == '90%', 'on a phone too (%r)' % zoom_shown(p))
                check(p.evaluate('()=>document.documentElement.scrollWidth-window.innerWidth') <= 0, 'and the bar still fits the phone')
            field = p.locator('#zoomLbl')
            check(field.get_attribute('aria-label') and field.get_attribute('title'), 'the field says what it is')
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
    check(save and len(set(save)) == 1 and save[0] not in start + check_ + done, 'Save keeps Mermaid\'s own colour (%s)' % save)
    style_menu(p)
    p.locator('#rolesChk').uncheck()
    start = fills(p, 'Start')
    check(start and all(f == save[0] for f in start), 'Role colours off gives Start Mermaid\'s own colour, as Save has (%s)' % start)
    p.locator('#rolesChk').check()
    p.keyboard.press('Escape')
    check(not p.locator('#stylePop').is_visible(), 'Esc closes the Style pop-up')

    p.locator('#stage [data-fl-node="Check"]').click()
    for sel, val in (('#themeSel', 'dark'), ('#layoutSel', 'dagre'), ('#curveSel', 'linear'), ('#lookSel', 'handDrawn'), ('#themeSel', 'forest')):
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
    check(p.locator('#numsChk').count() == 0, 'the switch for numbers is not hidden away in Style: it is on the zoom bar')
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
    check(p.locator('#themeSel').input_value() == 'forest' and p.locator('#lookSel').input_value() == 'handDrawn'
          and p.locator('#layoutSel').input_value() == 'dagre', 'the Mermaid theme, look and layout survive a reload')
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
    check(p.locator('#lib').is_visible(), 'a .md with two diagrams lists them')
    items = p.locator('#libList .ld').all_inner_texts()
    check(len(items) == 2 and 'Notes' in items[0] and 'A --> B' in items[0], 'one entry per diagram, named after the heading above it (%s)' % items)
    check(len(items) == 2 and 'Second flow' in items[1], 'the second has its own heading (%s)' % items[1:])
    check(len(badges(p)) == 1, 'the first diagram is drawn (%d arrows)' % len(badges(p)))
    n = renders(p)
    p.locator('#libList .ld').nth(1).click()
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    check(len(badges(p)) == 3, 'picking the second draws it (%d arrows)' % len(badges(p)))
    check(p.locator('#libList .ld').nth(1).get_attribute('aria-current') == 'true', 'and marks it as the one shown')

    n = renders(p)
    p.locator('#fileInput').set_input_files(files=[{'name': 'plain.md', 'mimeType': 'text/markdown', 'buffer': b'# nothing here\n'}])
    p.wait_for_timeout(300)
    check('No mermaid' in p.locator('#err').inner_text(), 'a .md with no diagram says so (%r)' % p.locator('#err').inner_text())
    check(len(badges(p)) == 3, 'and keeps the drawing')

    n = renders(p)
    p.locator('#fileInput').set_input_files(files=[{'name': 'flow.mmd', 'mimeType': 'text/plain', 'buffer': EXAMPLE.encode()}])
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    check(len(badges(p)) == 5 and not p.locator('#lib').is_visible(), 'a .mmd file draws as is, without the list')

    draw(p, 'flowchart TD\n  A --> \n  B -->-- C')
    err = p.locator('#err').inner_text()
    check(p.locator('#err').is_visible() and len(err) > 10, 'a syntax error shows Mermaid\'s message (%r)' % err[:80])
    check(len(badges(p)) == 5, 'and the last good drawing stays')
    draw(p, EXAMPLE)
    check(not p.locator('#err').is_visible(), 'fixing it clears the message')

    draw(p, 'classDiagram\n  Alice <|-- Bob\n  Bob --> Carol')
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


# ------------------------------------------------------------------ a folder of documents
def make_folder():
    """A small docs folder: two files with diagrams, and places that must be skipped."""
    root = os.path.join(tempfile.mkdtemp(), 'lib')
    files = {
        'guide.md': '# Guide\n\n## Request flow\n\n```mermaid\nflowchart TD\n  A --> B\n  B --> C\n```\n\n'
                    '## Retry loop\n\nText.\n\n```mermaid\nflowchart LR\n  R1 --> R2\n  R2 --> R1\n```\n',
        'sub/deep.mmd': EXAMPLE,
        'sub/readme.md': '# Nothing to draw here\n',
        'notes.txt': '```mermaid\nflowchart TD\n  T --> U\n```\n',
        'node_modules/pkg/x.md': '```mermaid\nflowchart TD\n  N --> M\n```\n',
        '.git/y.md': '```mermaid\nflowchart TD\n  G --> H\n```\n',
    }
    for rel, text in files.items():
        path = os.path.join(root, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'w', encoding='utf-8').write(text)
    return root


def real_drop(p, path):
    """Drop a file or folder from disk the way a person does, through Chrome's own drag-and-drop input."""
    cdp = p.context.new_cdp_session(p)
    data = {'items': [], 'files': [path], 'dragOperationsMask': 1}
    for t in ('dragEnter', 'dragOver', 'drop'):
        cdp.send('Input.dispatchDragEvent', {'type': t, 'x': 800, 'y': 400, 'data': data})
    cdp.detach()


def shown_items(p):
    return p.evaluate("()=>[...document.querySelectorAll('#libList .ld')].filter(e=>e.offsetParent!==null).map(e=>e.innerText)")


def step(p, sel):
    n = renders(p)
    p.locator(sel).click()
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)


def folder(s):
    p = s.page
    s.open()
    root = make_folder()
    try:
        n = renders(p)
        p.locator('#folderInput').set_input_files(root)
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
        check(p.locator('#lib').is_visible(), 'opening a folder lists its diagrams')
        title = p.locator('#libTitle').inner_text()
        check('lib' in title and '2 files' in title and '3 diagrams' in title, 'it counts 2 files and 3 diagrams (%r)' % title)
        names = p.locator('#libList .lf-name').all_inner_texts()
        check(names == ['guide.md', 'sub/deep.mmd'], 'files with diagrams only, by path inside the folder (%s)' % names)
        items = shown_items(p)
        check(len(items) == 3 and 'Request flow' in items[0] and 'Retry loop' in items[1] and 'deep.mmd' in items[2],
              'each diagram is named after its heading, a .mmd after its file (%s)' % items)
        check(len(badges(p)) == 2, 'the first diagram is drawn straight away (%d arrows)' % len(badges(p)))
        check(p.locator('#libPrev').is_disabled(), 'there is nothing before the first')
        step(p, '#libNext')
        check(len(badges(p)) == 2 and p.locator('#libList .ld').nth(1).get_attribute('aria-current') == 'true', 'Next shows the Retry loop')
        step(p, '#libNext')
        check(len(badges(p)) == 5, 'and then the .mmd file (%d arrows)' % len(badges(p)))
        check(p.locator('#libNext').is_disabled(), 'there is nothing after the last')
        p.locator('#stage').click(position={'x': 5, 'y': 5})
        n = renders(p)
        p.keyboard.press('[')
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
        check(p.locator('#libList .ld').nth(1).get_attribute('aria-current') == 'true', '[ steps back one')
        p.locator('#libSearch').fill('loop')
        check(len(shown_items(p)) == 1 and 'Retry loop' in shown_items(p)[0], 'the filter finds a diagram by its heading (%s)' % shown_items(p))
        p.locator('#libSearch').fill('deep')
        check(len(shown_items(p)) == 1 and 'deep.mmd' in shown_items(p)[0], 'and by its file name (%s)' % shown_items(p))
        p.locator('#libSearch').fill('R2 -->')
        check(len(shown_items(p)) == 1, 'and by its text (%s)' % shown_items(p))
        p.locator('#libSearch').fill('')
        check(len(shown_items(p)) == 3, 'clearing the filter shows all three')
        p.locator('#libClose').click()
        check(not p.locator('#lib').is_visible(), 'the list can be closed')

        n = renders(p)
        real_drop(p, root)
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
        title = p.locator('#libTitle').inner_text()
        check(p.locator('#lib').is_visible() and '2 files' in title and '3 diagrams' in title,
              'dropping the folder itself on the page lists the same 3 diagrams (%r)' % title)
    finally:
        shutil.rmtree(os.path.dirname(root), ignore_errors=True)

    # several files dropped at once make a list too; one file just draws
    DROP = """([files])=>{const dt=new DataTransfer();files.forEach(f=>dt.items.add(new File([f[1]],f[0])));
        const st=document.getElementById('stage');
        st.dispatchEvent(new DragEvent('dragenter',{dataTransfer:dt,bubbles:true,cancelable:true}));
        const shown=!document.getElementById('drop').hidden;
        st.dispatchEvent(new DragEvent('drop',{dataTransfer:dt,bubbles:true,cancelable:true}));
        return shown;}"""
    n = renders(p)
    shown = p.evaluate(DROP, [[['one.md', MD_TWO], ['two.mmd', EXAMPLE]]])
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    check(shown, 'dragging files over the page shows where to drop them')
    check(p.locator('#drop').is_hidden(), 'and the hint goes once they land')
    check(p.locator('#lib').is_visible() and len(shown_items(p)) == 3, 'two dropped files list their 3 diagrams (%s)' % shown_items(p))
    n = renders(p)
    p.evaluate(DROP, [[['solo.mmd', EXAMPLE]]])
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    check(len(badges(p)) == 5 and not p.locator('#lib').is_visible(), 'one dropped .mmd just draws')
    s.clean()


# ------------------------------------------------------------------ tracing backwards
def colour(p, edge_id):
    return p.evaluate("""id=>getComputedStyle([...document.querySelectorAll('#stage svg path.flowchart-link')].find(e=>e.dataset.flEdge===id)).stroke""", edge_id)


def upstream(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    p.locator('#stage [data-fl-node="Retry"]').click()
    check(p.locator('#dirAfter').get_attribute('aria-pressed') == 'true', 'After is the default')
    p.locator('#dirBefore').click()
    L = lit(p)
    check(L['nodes'] == ['Check', 'Retry', 'Start'], 'Before lights what leads into Retry: Start and Check (%s)' % L['nodes'])
    check(nums_of(p, L['edges']) == [1, 3, 5], 'over arrows 1, 3 and 5 (%s)' % nums_of(p, L['edges']))
    ups = p.evaluate("()=>new Set([...document.querySelectorAll('#stage svg path.flowchart-link.fl-up')].map(e=>e.dataset.flEdge)).size")
    check(ups == 3, 'all three are drawn as the way in (%d)' % ups)
    check(colour(p, 'L_Start_Check_0') == 'rgb(42, 120, 214)', 'the way in is blue (%s)' % colour(p, 'L_Start_Check_0'))
    stats = p.locator('#selStats').inner_text()
    check('3 boxes' in stats and '3 arrows' in stats and '1 start box' in stats and '2 paths' in stats,
          'the counts read 3 boxes, 3 arrows, 1 start box, 2 paths (%r)' % stats)
    check('into' in p.locator('#selKind').inner_text().lower(), 'the panel says it is showing the way into the box (%r)' % p.locator('#selKind').inner_text())
    paths = p.locator('#pathList .fl-path').all_inner_texts()
    check(len(paths) == 2, 'two ways into Retry (%s)' % paths)
    fwd = [t for t in paths if 'Start' in t]
    check(fwd and fwd[0].find('Start') < fwd[0].find('Valid?') < fwd[0].rfind('Retry again'),
          'a path reads forwards, from Start to Retry (%s)' % fwd)
    check(any('↻' in t and 'Start' not in t for t in paths), 'the other comes round the loop (%s)' % paths)
    i = [n for n, t in enumerate(paths) if 'Start' in t][0]
    p.locator('#pathList .fl-path').nth(i).click()
    check(nums_of(p, lit(p)['edges']) == [1, 3], 'picking it lights arrows 1 and 3 only (%s)' % nums_of(p, lit(p)['edges']))

    p.locator('#stage .fl-badge[data-fl-edge="L_Start_Check_0"]').click()
    L = lit(p)
    check(L['nodes'] == ['Check', 'Start'] and nums_of(p, L['edges']) == [1], 'Before on arrow 1: just Start and the arrow (%s)' % L)
    p.locator('#stage [data-fl-node="Start"]').click()
    check('nothing leads' in p.locator('#pathList').inner_text(), 'a start box says nothing leads into it (%r)' % p.locator('#pathList').inner_text()[:80])

    p.locator('#dirBoth').click()
    p.locator('#stage [data-fl-node="Check"]').click()
    L = lit(p)
    check(L['nodes'] == ['Check', 'Done', 'Retry', 'Save', 'Start'], 'Both lights the way in and the way on (%s)' % L['nodes'])
    up = p.evaluate("""()=>[...document.querySelectorAll('#stage svg path.flowchart-link')].filter(e=>e.classList.contains('fl-up')).map(e=>e.dataset.flEdge)""")
    check('L_Start_Check_0' in up and 'L_Check_Save_0' not in up, 'arrow 1 is drawn as the way in, arrow 2 as the way on (%s)' % up)
    heads = p.locator('#pathList .ph').all_inner_texts()
    check(heads == ['Leads here', 'Goes on from here'], 'the path list has both parts (%s)' % heads)
    check(p.locator('#pathList .fl-path').count() == 4, 'two paths each way (%d)' % p.locator('#pathList .fl-path').count())

    p.reload()
    p.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
    p.locator('#stage [data-fl-node="Check"]').click()
    check(p.locator('#dirBoth').get_attribute('aria-pressed') == 'true', 'the choice survives a reload')
    p.keyboard.press('Escape')
    check(lit(p)['nodes'] == [], 'Esc clears it')
    s.clean()


# ------------------------------------------------------------------ one arrow at a time
def up_edges(p):
    return sorted(p.evaluate("""()=>[...new Set([...document.querySelectorAll('#stage svg path.flowchart-link.fl-up')].map(e=>e.dataset.flEdge))]"""))


def ringed(p):
    """The arrows whose number badge is ringed (the picked or selected ones)."""
    return sorted(p.evaluate("""()=>[...document.querySelectorAll('#stage svg .fl-badge.fl-sel')].map(e=>e.dataset.flEdge)"""))


def mod_click(p, xy, key='Control'):
    p.keyboard.down(key)
    p.mouse.click(xy[0], xy[1])
    p.keyboard.up(key)


def badge_xy(p, edge_id):
    b = p.locator('#stage .fl-badge[data-fl-edge="%s"]' % edge_id).bounding_box()
    return (b['x'] + b['width'] / 2, b['y'] + b['height'] / 2)


def just_this(s):
    """Just this: a click lights only what was clicked: an arrow and its two boxes, or a box and its own arrows."""
    s.ctx.grant_permissions(['clipboard-read', 'clipboard-write'], origin=s.base.rstrip('/'))
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    x, y = edge_point(p, 'L_Check_Retry_0', 0.55)
    p.mouse.click(x, y)
    check(nums_of(p, lit(p)['edges']) == [2, 3, 4, 5], 'After still lights everything after arrow 3 (%s)' % nums_of(p, lit(p)['edges']))
    check(p.locator('#dirJust').is_visible() and p.locator('#dirJust').inner_text().strip() == 'Just this',
          'the panel offers a fourth choice, Just this')
    p.locator('#dirJust').click()
    L = lit(p)
    check(L['edges'] == ['L_Check_Retry_0'] and L['nodes'] == ['Check', 'Retry'] and L['dim'],
          'Just this lights arrow 3 and its two boxes only (%s)' % L)
    check(p.locator('#dirJust').get_attribute('aria-pressed') == 'true' and p.locator('#dirAfter').get_attribute('aria-pressed') == 'false',
          'and shows as the choice')
    check('just this arrow' in p.locator('#selKind').inner_text().lower(), 'the panel says it is just this arrow (%r)' % p.locator('#selKind').inner_text())
    rows = p.locator('#pathList .fl-path').all_inner_texts()
    check(len(rows) == 1 and 'Arrow 3' in rows[0] and 'Retry again' in rows[0], 'one row, the arrow itself (%s)' % rows)
    stats = p.locator('#selStats').inner_text()
    check('2 boxes' in stats and '1 arrow' in stats and 'path' not in stats, 'the counts read 2 boxes, 1 arrow (%r)' % stats)
    check(ringed(p) == ['L_Check_Retry_0'], 'its number is ringed (%s)' % ringed(p))

    p.locator('#stage .fl-badge[data-fl-edge="L_Save_Done_0"]').click()
    L = lit(p)
    check(L['edges'] == ['L_Save_Done_0'] and L['nodes'] == ['Done', 'Save'], 'the choice stays: badge 4 lights just arrow 4 (%s)' % L)

    node_click(p, 'Check')
    L = lit(p)
    check(L['nodes'] == ['Check', 'Retry', 'Save', 'Start'], 'on a box: the box and the boxes one arrow away (%s)' % L['nodes'])
    check(nums_of(p, L['edges']) == [1, 2, 3, 5], 'over its own arrows 1, 2, 3 and 5, nothing further (%s)' % nums_of(p, L['edges']))
    check(nums_of(p, up_edges(p)) == [1, 5], 'the arrows in (1 and 5) are blue, as in Before (%s)' % nums_of(p, up_edges(p)))
    check(p.locator('#pathList .ph').all_inner_texts() == ['Leads here', 'Goes on from here'], 'the rows are split into in and out (%s)' % p.locator('#pathList .ph').all_inner_texts())
    check(p.locator('#pathList .fl-path').count() == 4, 'one row per arrow (%d)' % p.locator('#pathList .fl-path').count())
    stats = p.locator('#selStats').inner_text()
    check('2 arrows in' in stats and '2 arrows out' in stats, 'the counts say how many go in and out (%r)' % stats)
    check(p.locator('#lgBefore').is_visible() and p.locator('#lgAfter').is_visible(), 'the legend explains both colours')
    lines = clip_after(p, p.locator('#copyPaths')).split('\n')
    check(lines[0] == 'Arrows in and out of box "Valid?"', 'Copy all says what it is (%r)' % lines[:1])
    check('Leads here:' in lines and 'Goes on from here:' in lines and '1. Start → [1] → Valid?' in lines,
          'and lists the arrows in, then out (%s)' % lines)

    node_click(p, 'Start')
    check('nothing leads' in p.locator('#pathList').inner_text() and lit(p)['edges'] == ['L_Start_Check_0'],
          'a start box says nothing leads into it, and lights its one arrow (%s)' % lit(p)['edges'])

    # show only that part
    p.locator('#stage .fl-badge[data-fl-edge="L_Check_Retry_0"]').click()
    check('2 boxes' in p.locator('#focusBtn').inner_text(), 'it offers to show only those 2 boxes (%r)' % p.locator('#focusBtn').inner_text())
    click_and_redraw(p, '#focusBtn')
    check(drawn_boxes(p) == ['Check', 'Retry'] and badge_nums(p) == {'L_Check_Retry_0': 3}, 'Show only draws the one arrow, still number 3 (%s)' % badge_nums(p))
    check('arrow 3' in p.locator('#focusText').inner_text().lower(), 'the bar names it (%r)' % p.locator('#focusText').inner_text())
    click_and_redraw(p, '#focusAll')

    p.reload()
    p.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
    node_click(p, 'Save')
    check(p.locator('#dirJust').get_attribute('aria-pressed') == 'true' and nums_of(p, lit(p)['edges']) == [2, 4],
          'the choice survives a reload (%s)' % nums_of(p, lit(p)['edges']))
    p.locator('#dirAfter').click()
    check(nums_of(p, lit(p)['edges']) == [4], 'After goes back to everything after (%s)' % nums_of(p, lit(p)['edges']))
    s.clean()


def picking(s):
    """Ctrl+click (or Shift+click) picks arrows one at a time; only the picked ones are lit, listed and copied."""
    s.ctx.grant_permissions(['clipboard-read', 'clipboard-write'], origin=s.base.rstrip('/'))
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    mod_click(p, badge_xy(p, 'L_Start_Check_0'))
    L = lit(p)
    check(L['edges'] == ['L_Start_Check_0'] and L['nodes'] == ['Check', 'Start'] and L['dim'], 'Ctrl+click on badge 1 picks just arrow 1 (%s)' % L)
    check(p.locator('#selKind').inner_text().lower() == 'picked arrows', 'the panel says these are picked arrows (%r)' % p.locator('#selKind').inner_text())
    check(p.locator('#dirSeg').is_hidden(), 'picked arrows have no direction, so Before/After/Both/Just this are hidden')
    mod_click(p, edge_point(p, 'L_Save_Done_0', 0.5))
    check(nums_of(p, lit(p)['edges']) == [1, 4] and lit(p)['nodes'] == ['Check', 'Done', 'Save', 'Start'],
          'Ctrl+click on the line of arrow 4 adds it, and nothing after it (%s)' % lit(p))
    check(ringed(p) == ['L_Save_Done_0', 'L_Start_Check_0'], 'both picked numbers are ringed (%s)' % ringed(p))
    mod_click(p, edge_point(p, 'L_Check_Retry_0', 0.55))
    rows = p.locator('#pathList .fl-path').all_inner_texts()
    check([r.split('\n')[0] for r in rows] == ['Arrow 1', 'Arrow 4', 'Arrow 3'], 'the list keeps the order they were picked in (%s)' % rows)
    check(p.locator('#selTitle').inner_text() == 'Arrows 1, 4, 3', 'the title names them (%r)' % p.locator('#selTitle').inner_text())
    check('Ctrl+click' in p.locator('#selSub').inner_text(), 'and says how to add or drop one (%r)' % p.locator('#selSub').inner_text())
    stats = p.locator('#selStats').inner_text()
    check('5 boxes' in stats and '3 arrows' in stats, 'the counts read 5 boxes, 3 arrows (%r)' % stats)
    check(p.locator('#pathList .fl-walk').count() == 0 and p.locator('#pathList .fl-drop').count() == 3,
          'each row has a drop button instead of walk (%d)' % p.locator('#pathList .fl-drop').count())
    p.locator('#panelHide').click()
    check(p.locator('#railCount').inner_text() == '3', 'the folded pane\'s strip counts the picked arrows (%r)' % p.locator('#railCount').inner_text())
    p.locator('#panelRail').click()

    mod_click(p, badge_xy(p, 'L_Save_Done_0'))
    check(nums_of(p, lit(p)['edges']) == [1, 3], 'Ctrl+click on a picked arrow drops it (%s)' % nums_of(p, lit(p)['edges']))
    nb = p.locator('#stage [data-fl-node="Save"]').bounding_box()
    mod_click(p, (nb['x'] + nb['width'] / 2, nb['y'] + nb['height'] / 2))
    box = p.locator('#stage').bounding_box()
    mod_click(p, (box['x'] + 8, box['y'] + box['height'] - 8))
    check(nums_of(p, lit(p)['edges']) == [1, 3], 'Ctrl+click on a box or on empty space changes nothing (%s)' % nums_of(p, lit(p)['edges']))
    p.locator('#stage').focus()
    p.keyboard.press('ArrowRight')
    check(p.locator('#walkBar').is_hidden(), 'there is no walk through picked arrows')

    lines = clip_after(p, p.locator('#copyPaths')).split('\n')
    check(lines == ['2 picked arrows', '1. Start → [1] → Valid?', '2. Valid? → [3: no] → Retry again'],
          'Copy all lists the picked arrows, in order (%s)' % lines)
    p.locator('#pathList .fl-path').nth(1).click()
    check(nums_of(p, lit(p)['edges']) == [3], 'a row shows that arrow alone (%s)' % nums_of(p, lit(p)['edges']))
    p.locator('#allPaths').click()
    p.locator('#pathList .fl-drop').first.click()
    check(nums_of(p, lit(p)['edges']) == [3] and p.locator('#selTitle').inner_text().startswith('Arrow 3'),
          'the drop button takes arrow 1 out (%s, %r)' % (nums_of(p, lit(p)['edges']), p.locator('#selTitle').inner_text()))

    # a plain click starts afresh; Ctrl+click after it adds to that arrow
    p.locator('#stage .fl-badge[data-fl-edge="L_Check_Save_0"]').click()
    check(nums_of(p, lit(p)['edges']) == [2, 4] and p.locator('#dirSeg').is_visible(), 'a plain click traces as before (%s)' % nums_of(p, lit(p)['edges']))
    mod_click(p, badge_xy(p, 'L_Retry_Check_0'), 'Shift')
    check(nums_of(p, lit(p)['edges']) == [2, 5], 'Shift+click adds to the clicked arrow: arrows 2 and 5 (%s)' % nums_of(p, lit(p)['edges']))
    draw(p, EXAMPLE.replace('Save[Save it]', 'Save[Keep it]'))
    check(nums_of(p, lit(p)['edges']) == [2, 5], 'an edit keeps what is picked (%s)' % nums_of(p, lit(p)['edges']))
    check('2 boxes' not in p.locator('#focusBtn').inner_text() and '3 boxes' in p.locator('#focusBtn').inner_text(),
          'Show only offers the picked arrows\' boxes (%r)' % p.locator('#focusBtn').inner_text())
    click_and_redraw(p, '#focusBtn')
    check(drawn_boxes(p) == ['Check', 'Retry', 'Save'] and sorted(badge_nums(p).values()) == [2, 5],
          'Show only draws the picked arrows, numbers kept (%s)' % badge_nums(p))
    check('2 picked arrows' in p.locator('#focusText').inner_text(), 'the bar says so (%r)' % p.locator('#focusText').inner_text())
    click_and_redraw(p, '#focusAll')
    check(nums_of(p, lit(p)['edges']) == [2, 5], 'Show everything keeps them picked (%s)' % nums_of(p, lit(p)['edges']))
    p.keyboard.press('Escape')
    check(not lit(p)['dim'] and lit(p)['edges'] == [], 'Esc clears the picked arrows')

    # from the list of arrows, with nothing traced
    p.locator('#panelBtn').click()
    p.locator('#arrowList button').nth(2).click(modifiers=['Control'])
    check(nums_of(p, lit(p)['edges']) == [3] and p.locator('#selKind').inner_text().lower() == 'picked arrows',
          'Ctrl+click in the panel\'s arrow list picks too (%s)' % nums_of(p, lit(p)['edges']))
    s.clean()


# ------------------------------------------------------------------ find a box
def centre_offset(p, node):
    """How far a box's centre is from the stage's centre, in screen pixels."""
    return p.evaluate("""n=>{const g=[...document.querySelectorAll('#stage svg [data-fl-node]')].find(e=>e.dataset.flNode===n).getBoundingClientRect(),
        st=document.getElementById('stage').getBoundingClientRect();
        return [Math.round(g.left+g.width/2-(st.left+st.width/2)),Math.round(g.top+g.height/2-(st.top+st.height/2))];}""", node)


def finding(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    check(p.locator('#find').is_hidden(), 'the find box starts closed')
    p.locator('#stage').click(position={'x': 5, 'y': 5})
    p.keyboard.press('/')
    check(p.locator('#find').is_visible() and p.evaluate("()=>document.activeElement.id") == 'findInput', '/ opens it, ready to type')
    p.locator('#findInput').fill('retry')
    res = p.locator('#findList [role=option]').all_inner_texts()
    check(len(res) == 1 and 'Retry again' in res[0], 'typing finds a box by its text (%s)' % res)
    p.keyboard.press('Enter')
    check(p.locator('#find').is_hidden(), 'Enter picks it and closes the box')
    check(p.locator('#selTitle').inner_text() == 'Retry again' and 'Retry' in lit(p)['nodes'], 'the box is selected and traced')
    off = centre_offset(p, 'Retry')
    check(abs(off[0]) <= 30 and abs(off[1]) <= 30, 'and brought to the middle of the view (%s px off)' % off)

    p.locator('#findBtn').click()
    check(p.locator('#find').is_visible(), 'the magnifier in the zoom bar opens it too')
    p.locator('#findInput').fill('5')
    res = p.locator('#findList [role=option]').all_inner_texts()
    check(any('Arrow 5' in r for r in res), 'a number finds that arrow (%s)' % res)
    i = [k for k, r in enumerate(res) if 'Arrow 5' in r][0]
    p.locator('#findList [role=option]').nth(i).click()
    check(p.locator('#selTitle').inner_text().startswith('Arrow 5'), 'clicking it selects the arrow (%r)' % p.locator('#selTitle').inner_text())

    p.keyboard.press('/')
    p.locator('#findInput').fill('a')
    opts = p.locator('#findList [role=option]')
    check(opts.count() >= 2, 'a short query lists several boxes (%d)' % opts.count())
    p.keyboard.press('ArrowDown')
    check(opts.nth(1).get_attribute('aria-selected') == 'true', 'the down arrow moves to the next one')
    second = opts.nth(1).inner_text()
    p.keyboard.press('Enter')
    check(p.locator('#selTitle').inner_text() in second, 'and Enter picks that one (%r in %r)' % (p.locator('#selTitle').inner_text(), second))
    p.keyboard.press('/')
    p.locator('#findInput').fill('zzz')
    check(p.locator('#findNone').is_visible(), 'nothing found says so')
    p.keyboard.press('Escape')
    check(p.locator('#find').is_hidden() and p.evaluate("()=>document.activeElement.id") == 'stage', 'Esc closes it and goes back to the drawing')

    draw(p, lattice())
    p.locator('#stage').click(position={'x': 5, 'y': 5})
    p.keyboard.press('f')
    s0 = view(p)[2]
    p.keyboard.press('/')
    p.locator('#findInput').fill('n12_7')
    p.keyboard.press('Enter')
    check(view(p)[2] < s0 / 2, 'on a big diagram it zooms in to the box (view %d wide, was %d)' % (view(p)[2], s0))
    off = centre_offset(p, 'n12_7')
    check(abs(off[0]) <= 30 and abs(off[1]) <= 30, 'with the box in the middle (%s px off)' % off)
    draw(p, 'pie\n  "a" : 3\n  "b" : 5')
    check(p.locator('#findBtn').is_disabled(), 'there is nothing to find in other diagram types')
    s.clean()


# ------------------------------------------------------------------ copy a path as text
def clip_after(p, loc):
    """Click a copy button and read what reached the clipboard (it is written a moment after the click)."""
    p.evaluate("()=>navigator.clipboard.writeText('')")
    loc.click()
    for _ in range(30):
        text = p.evaluate('()=>navigator.clipboard.readText()')
        if text:
            return text.replace('\r\n', '\n')   # the Windows clipboard keeps line breaks as CRLF
        p.wait_for_timeout(100)
    return ''


def copying(s):
    s.ctx.grant_permissions(['clipboard-read', 'clipboard-write'], origin=s.base.rstrip('/'))
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    p.locator('#stage [data-fl-node="Check"]').click()
    text = clip_after(p, p.locator('#pathList .fl-copy').first)
    check(text == 'Valid? → [2: yes] → Save it → [4] → Done', 'a path copies as plain text (%r)' % text)
    check('Copied' in (p.locator('#pathList .fl-copy').first.get_attribute('aria-label') or ''), 'and the button says it was copied')
    text = clip_after(p, p.locator('#pathList .fl-copy').nth(1))
    check(text == 'Valid? → [3: no] → Retry again → [5] → ↻ loops back to Valid?', 'a loop copies with its loop (%r)' % text)
    lines = clip_after(p, p.locator('#copyPaths')).split('\n')
    check(len(lines) == 3 and 'Valid?' in lines[0] and '2 paths' in lines[0], 'Copy all starts with what it is (%r)' % lines[:1])
    check(lines[1:] == ['1. Valid? → [2: yes] → Save it → [4] → Done', '2. Valid? → [3: no] → Retry again → [5] → ↻ loops back to Valid?'],
          'then one numbered line per path (%s)' % lines[1:])
    p.locator('#dirBoth').click()
    text = clip_after(p, p.locator('#copyPaths'))
    check('Leads here' in text and 'Goes on from here' in text and text.count('\n') >= 6, 'Both copies both parts (%r)' % text[:120])
    s.clean()


# ------------------------------------------------------------------ live files and reopening
# The pickers are Chrome's own dialogs, which a test cannot click. Instead a real file or folder is dropped through
# Chrome's drag input, its handle (the same kind the pickers return) is kept back from the page, and the pickers are
# replaced to return it. Everything after that, reading, watching and storing the handle, is the page's own code.
PICK_STUB = """window.__stash=false;window.__pick=null;
window.addEventListener('drop',e=>{if(!window.__stash)return;e.stopImmediatePropagation();e.preventDefault();window.__stash=false;
  window.__pick=Promise.all([...e.dataTransfer.items].map(i=>i.getAsFileSystemHandle()));
  const d=document.getElementById('drop');if(d)d.hidden=true;},true);
window.showDirectoryPicker=async()=>(await window.__pick)[0];
window.showOpenFilePicker=async()=>await window.__pick;"""


def stash(p, path):
    p.evaluate('()=>{window.__stash=true;window.__pick=null}')
    real_drop(p, path)
    p.wait_for_function('()=>!!window.__pick', timeout=10000)


def pick(p, button, path):
    stash(p, path)
    n = renders(p)
    p.locator(button).click()
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)


def rewrite(path, old, new):
    text = open(path, encoding='utf-8').read()
    assert old in text, (path, old)
    open(path, 'w', encoding='utf-8').write(text.replace(old, new, 1))


def live(s):
    p = s.page
    s.open()
    root = make_folder()
    guide, deep = os.path.join(root, 'guide.md'), os.path.join(root, 'sub', 'deep.mmd')
    try:
        pick(p, '#folderBtn', root)
        check('3 diagrams' in p.locator('#libTitle').inner_text(), 'Folder (through the picker) lists the folder (%r)' % p.locator('#libTitle').inner_text())
        check(p.locator('#live').is_visible() and p.locator('#live').get_attribute('data-state') == 'on', 'a diagram from a file is marked Live')
        p.locator('#zoomIn').click()
        zl = zoom_shown(p)
        p.locator('#stage [data-fl-node="B"]').click()
        n = renders(p)
        rewrite(guide, '  B --> C\n', '  B --> C\n  C --> D\n')
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=10000)
        check(len(badges(p)) == 3 and 'C --> D' in p.locator('#src').input_value(), 'saving the file redraws it by itself (%d arrows)' % len(badges(p)))
        check(zoom_shown(p) == zl, 'the zoom stays as it was (%s, was %s)' % (zoom_shown(p), zl))
        check(p.locator('#selTitle').inner_text() == 'B' and 'D' in lit(p)['nodes'], 'the selection stays, and now reaches the new box')
        check('updated' in (p.locator('#live').get_attribute('title') or ''), 'Live says when it last updated (%r)' % p.locator('#live').get_attribute('title'))

        n = renders(p)
        p.locator('#src').fill(p.locator('#src').input_value() + '\n  D --> E')
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=10000)
        rewrite(guide, '  C --> D\n', '  C --> D\n  D --> F\n')
        p.wait_for_function("()=>document.getElementById('live').dataset.state==='held'", timeout=10000)
        check('D --> E' in p.locator('#src').input_value() and 'D --> F' not in p.locator('#src').input_value(),
              'a save on disk never overwrites edits made here')
        n = renders(p)
        p.locator('#live').click()
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=10000)
        src = p.locator('#src').input_value()
        check('D --> F' in src and 'D --> E' not in src and p.locator('#live').get_attribute('data-state') == 'on',
              'clicking Live takes the file as saved and goes live again')

        rewrite(guide, '## Retry loop', '## Third flow\n\n```mermaid\nflowchart TD\n  T1 --> T2\n```\n\n## Retry loop')
        p.wait_for_function("()=>document.querySelectorAll('#libList .ld').length===4", timeout=10000)
        check(p.locator('#libList .ld').nth(1).inner_text().startswith('Third flow'), 'a diagram added to the file joins the list')
        check(p.locator('#libList .ld').first.get_attribute('aria-current') == 'true', 'and the one shown stays the one shown')

        n = renders(p)
        p.locator('#libList .ld').nth(2).click()
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=10000)
        p.reload()
        p.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
        check(p.locator('#lib').is_hidden() and p.locator('#reopenBtn').is_visible() and 'lib' in p.locator('#reopenBtn').inner_text(),
              'after a reload a Reopen button names the folder (%r)' % p.locator('#reopenBtn').inner_text())
        n = renders(p)
        p.locator('#reopenBtn').click()
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=30000)
        check(p.locator('#lib').is_visible() and '4 diagrams' in p.locator('#libTitle').inner_text(), 'one click lists the folder again, as it is now')
        check(p.locator('#libList .ld').nth(2).get_attribute('aria-current') == 'true' and 'Retry loop' in p.locator('#libAt').inner_text(),
              'at the diagram that was shown (%r)' % p.locator('#libAt').inner_text())
        check(p.locator('#reopenBtn').is_hidden() and p.locator('#live').get_attribute('data-state') == 'on', 'live again, and the button goes')

        p.locator('#libClose').click()
        p.reload()
        p.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
        check(p.locator('#reopenBtn').is_hidden(), 'closing the list forgets it')

        pick(p, '#openBtn', deep)
        check(len(badges(p)) == 5 and p.locator('#lib').is_hidden() and p.locator('#live').get_attribute('data-state') == 'on',
              'one file through Open draws, with no list, and is live')
        n = renders(p)
        with open(deep, 'a', encoding='utf-8') as f:
            f.write('\n  Done --> Archive')
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=10000)
        check(len(badges(p)) == 6, 'and redraws when saved (%d arrows)' % len(badges(p)))
        p.reload()
        p.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
        check('deep.mmd' in p.locator('#reopenBtn').inner_text(), 'Reopen names the file (%r)' % p.locator('#reopenBtn').inner_text())
        n = renders(p)
        p.locator('#reopenBtn').click()
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=30000)
        check(len(badges(p)) == 6 and p.locator('#live').get_attribute('data-state') == 'on', 'and reopens it, live')

        os.remove(deep)
        p.wait_for_function("()=>document.getElementById('live').dataset.state==='gone'", timeout=10000)
        check(len(badges(p)) == 6, 'a file that goes away is reported, and the drawing stays')
    finally:
        shutil.rmtree(os.path.dirname(root), ignore_errors=True)
    s.clean()


# ------------------------------------------------------------------ Mermaid 12, drawn as the Live Editor draws
def mconf(p):
    return p.evaluate("()=>{const c=mermaid.mermaidAPI.getConfig();return {layout:c.layout,look:c.look,theme:c.theme}}")


def live_look(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    c = mconf(p)
    check(c == {'layout': 'elk', 'look': 'neo', 'theme': 'redux-color'}, 'it draws as the Live Editor does: ELK, neo, redux-color (%s)' % c)
    check(p.evaluate('()=>mermaid.mermaidAPI.getConfig().htmlLabels') is True, 'labels are HTML, as in the Live Editor')
    draw(p, 'flowchart TD\n  A[ExternalEndTransactionEventMessageHandler] --> B[ConfigCache refreshed on a cron]')
    one = p.evaluate("""()=>{const g=[...document.querySelectorAll('#stage svg [data-fl-node]')].find(e=>e.dataset.flNode==='A');
        const fo=g.querySelector('foreignObject');if(!fo)return null;
        const w=document.createTreeWalker(fo,NodeFilter.SHOW_TEXT);let n,tops=new Set();
        while((n=w.nextNode())){if(!n.textContent.trim())continue;const r=document.createRange();r.selectNodeContents(n);
          [...r.getClientRects()].forEach(q=>tops.add(Math.round(q.top)));}
        return tops.size;}""")
    check(one == 1, 'a long name stays whole, on one line, as the Live Editor keeps it (%s lines)' % one)
    draw(p, EXAMPLE)
    style_menu(p)
    check(p.locator('#curveSel').is_disabled() and p.locator('#curveNote').is_visible(), 'the arrow style is off under ELK, which says why')
    p.keyboard.press('Escape')

    p.locator('#stage [data-fl-node="Check"]').click()
    da = p.evaluate("()=>getComputedStyle(document.querySelector('#stage svg path.flowchart-link.fl-lit')).strokeDasharray")
    check(da == '10px, 6px', "a traced arrow moves with Flow Lens's dashes, over the dash Mermaid 12 writes on each arrow (%r)" % da)
    p.keyboard.press('Escape')

    draw(p, 'flowchart TD\n  A --> B\n  B --> B\n  B --> C')
    got = sorted((b['from'], b['to'], b['num']) for b in badges(p))
    check(got == [('A', 'B', 1), ('B', 'B', 2), ('B', 'C', 3)], 'a box with an arrow back to itself is numbered under ELK (%s)' % got)
    loop = [b for b in badges(p) if b['from'] == 'B' and b['to'] == 'B'][0]
    check(p.locator('#stage path.flowchart-link[data-fl-edge="%s"]' % loop['edge']).count() >= 1, 'and its badge is on its own path')

    draw(p, EXAMPLE)
    n = renders(p)
    style_menu(p)
    p.locator('#layoutSel').select_option('dagre')
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    check(mconf(p)['layout'] == 'dagre' and p.locator('#curveSel').is_enabled() and p.locator('#curveNote').is_hidden(),
          'Dagre, the older layout, is one choice away, and then the arrow style works')
    d0 = p.evaluate("()=>document.querySelector('#stage svg path.flowchart-link').getAttribute('d')")
    n = renders(p)
    p.locator('#curveSel').select_option('linear')
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    check(p.evaluate("()=>document.querySelector('#stage svg path.flowchart-link').getAttribute('d')") != d0, 'Straight arrows are drawn differently')
    for sel, val in (('#lookSel', 'classic'), ('#themeSel', 'forest')):
        n = renders(p)
        p.locator(sel).select_option(val)
        p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    n = renders(p)
    p.locator('#liveLookBtn').click()
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
    c = mconf(p)
    check(c == {'layout': 'elk', 'look': 'neo', 'theme': 'redux-color'} and p.locator('#themeSel').input_value() == 'auto'
          and p.locator('#lookSel').input_value() == 'neo' and p.locator('#layoutSel').input_value() == 'elk',
          'the Live Editor look button puts all three back (%s)' % c)
    start, save = fills(p, 'Start'), fills(p, 'Save')
    check(not p.locator('#rolesChk').is_checked() and start and save and all(f == save[0] for f in start),
          'and turns role colours off, since the Live Editor has none (%s, %s)' % (start, save))
    check(len(badges(p)) == 5, 'and the numbers are still there')

    # a browser that kept the old defaults moves to the new look; a look chosen on purpose stays
    for saved, look in (({'mtheme': 'auto', 'curve': 'basis', 'look': 'classic', 'nums': True}, 'neo'),
                        ({'mtheme': 'auto', 'curve': 'basis', 'look': 'handDrawn', 'nums': True}, 'handDrawn')):
        p.evaluate("v=>localStorage.setItem('flowlens.settings', JSON.stringify(v))", saved)
        p.reload()
        p.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
        c = mconf(p)
        check(c['look'] == look and c['layout'] == 'elk', 'settings saved before the change, look %s: now %s (%s)' % (saved['look'], look, c))
    s.clean()


def live_look_dark(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    c = mconf(p)
    check(c['theme'] == 'redux-dark-color', 'on a dark page Auto picks the Live Editor\'s dark theme (%s)' % c)
    rect = p.evaluate("()=>getComputedStyle(document.querySelector('#stage svg .fl-badge rect')).fill")
    check(rect == 'rgb(203, 213, 225)', 'and the number badges use their dark colours (%s)' % rect)
    s.clean()


# ------------------------------------------------------------------ hiding and showing the two side panes
def stage_w(p):
    return p.evaluate("()=>Math.round(document.getElementById('stage').getBoundingClientRect().width)")


def panes(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    check(p.locator('#edRail').is_hidden(), 'with the text shown there is no left strip')
    w0 = stage_w(p)
    p.locator('#editorHide').click()
    check(p.locator('#editor').is_hidden() and p.locator('#edRail').is_visible(), 'the hide button on the text pane folds it into a strip')
    check(p.evaluate("()=>document.activeElement.id") == 'edRail', 'and puts the focus on that strip')
    check(stage_w(p) > w0 + 200, 'the drawing gets the room (%d px, was %d)' % (stage_w(p), w0))
    p.reload()
    p.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
    check(p.locator('#editor').is_hidden() and p.locator('#edRail').is_visible(), 'it stays folded after a reload')
    p.locator('#edRail').click()
    check(p.locator('#editor').is_visible() and p.locator('#edRail').is_hidden(), 'clicking the strip brings the text back')
    check(p.locator('#editorBtn').get_attribute('aria-pressed') == 'true', 'and the Text button agrees')

    check(p.locator('#panel').is_hidden() and p.locator('#panelRail').is_visible(), 'nothing traced: the right side is a strip')
    check(p.locator('#railCount').is_hidden(), 'with no count on it')
    p.locator('#stage [data-fl-node="Check"]').click()
    check(p.locator('#panel').is_visible() and p.locator('#panelRail').is_hidden(), 'a click on a box opens the pane, as before')
    p.locator('#panelHide').click()
    check(p.locator('#panel').is_hidden() and p.locator('#panelRail').is_visible(), 'its hide button folds it into the strip')
    check(lit(p)['nodes'] == ['Check', 'Done', 'Retry', 'Save'], 'and the trace stays lit')
    check(p.locator('#railCount').inner_text() == '2', 'the strip shows how many paths (%r)' % p.locator('#railCount').inner_text())
    p.locator('#stage [data-fl-node="Save"]').click()
    check(p.locator('#panel').is_hidden() and p.locator('#railCount').inner_text() == '1', 'a new click keeps it folded, and the count follows')
    p.keyboard.press('Escape')
    check(p.locator('#railCount').is_hidden(), 'Esc clears the trace and the count')
    p.reload()
    p.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
    p.locator('#stage [data-fl-node="Check"]').click()
    check(p.locator('#panel').is_hidden() and p.locator('#panelRail').is_visible(), 'folded stays folded after a reload')
    p.locator('#panelRail').click()
    check(p.locator('#panel').is_visible() and p.locator('#selTitle').inner_text() == 'Valid?', 'the strip opens it again, on the trace')
    check(p.locator('#panelBtn').get_attribute('aria-pressed') == 'true', 'the Steps button shows it open')
    p.locator('#panelBtn').click()
    check(p.locator('#panel').is_hidden() and p.locator('#panelBtn').get_attribute('aria-pressed') == 'false', 'and the Steps button folds it too')
    p.keyboard.press('Escape')
    p.locator('#panelBtn').click()
    check(p.locator('#panel').is_visible() and p.locator('#arrowList li').count() == 5, 'with nothing traced, it opens on the list of arrows')
    p.locator('#panelClose').click()
    check(p.locator('#panel').is_hidden() and p.locator('#panelRail').is_visible(), 'the close button closes it to the strip')
    p.locator('#stage [data-fl-node="Check"]').click()
    check(p.locator('#panel').is_visible(), 'and a click opens it again: closing is not folding')
    p.keyboard.press('Escape')

    draw(p, 'pie\n  "a" : 3\n  "b" : 5')
    check(p.locator('#panelRail').is_hidden(), 'no strip for a diagram with nothing to trace')
    p.set_viewport_size({'width': 390, 'height': 844})
    draw(p, EXAMPLE)
    check(p.locator('#edRail').is_hidden() and p.locator('#panelRail').is_hidden(), 'a phone has no strips: the Text and Steps buttons do it')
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


# ------------------------------------------------------------------ other diagram types
OTHER_TYPES = [
    ('mindmap', "mindmap\n  root((Plan))\n    Goals\n      Ship it\n    Risks\n      Time"),
    ('class', "classDiagram\n  class Order {\n    +id: int\n    +total()\n  }\n  Order --> Item"),
    ('sequence', "sequenceDiagram\n  A->>B: ask\n  B-->>A: answer"),
    ('er', "erDiagram\n  ORDER ||--o{ ITEM : has"),
    ('state', "stateDiagram-v2\n  [*] --> Idle\n  Idle --> Busy\n  Busy --> [*]"),
    ('gantt', "gantt\n  dateFormat YYYY-MM-DD\n  section Build\n  Write :a1, 2026-01-01, 3d\n  Test :after a1, 2d"),
    ('pie', 'pie\n  "Done" : 3\n  "Left" : 1'),
    ('journey', "journey\n  title A day\n  section Morning\n    Wake up: 3: Me"),
    ('timeline', "timeline\n  title Plan\n  2025 : Start\n  2026 : Ship"),
    ('git', "gitGraph\n  commit\n  branch dev\n  commit\n  checkout main\n  merge dev"),
    ('quadrant', "quadrantChart\n  x-axis Low effort --> High effort\n  y-axis Low value --> High value\n  Item A: [0.3, 0.6]"),
    ('xy', "xychart-beta\n  x-axis [a, b, c]\n  bar [1, 3, 2]"),
    ('sankey', "sankey-beta\nA,B,10\nA,C,5"),
    ('kanban', "kanban\n  todo[To do]\n    t1[Write tests]\n  done[Done]\n    t2[Ship]"),
    ('block', "block-beta\n  columns 3\n  a b c"),
    ('packet', 'packet-beta\n  0-15: "Source port"\n  16-31: "Target port"'),
    ('requirement', "requirementDiagram\n  requirement r1 {\n    id: 1\n    text: the text\n    risk: high\n    verifymethod: test\n  }"),
    ('c4', 'C4Context\n  Person(user, "User")\n  System(app, "App")\n  Rel(user, app, "Uses")'),
    ('architecture', "architecture-beta\n  group api(cloud)[API]\n  service db(database)[Database] in api\n  service server(server)[Server] in api\n  db:L -- R:server"),
]


def other_types(s):
    """Flow Lens numbers only flowcharts, but every type Mermaid knows must still draw. The layout choice (ELK or Dagre)
    is a flowchart setting: given to every type it broke mindmaps."""
    p = s.page
    s.open()
    for name, src in OTHER_TYPES:
        draw(p, src)
        err = p.locator('#err').inner_text() if p.locator('#err').is_visible() else ''
        area = p.evaluate("()=>{const v=document.querySelector('#stage > svg');if(!v)return 0;const b=v.getBBox();return Math.round(b.width*b.height)}")
        check(not err and area > 0, '%s draws (%s)' % (name, err.splitlines()[0][:90] if err else 'area %d' % area))
    draw(p, "zenuml\n  title Demo\n  Alice->John: Hello")
    check('separate ZenUML add-on' in p.locator('#err').inner_text(), 'ZenUML says it needs an add-on, not that it is no diagram (%r)' % p.locator('#err').inner_text())
    draw(p, EXAMPLE)
    check(mconf(p)['layout'] == 'elk' and len(badges(p)) == 5, 'and a flowchart after them is still laid out by ELK (%s)' % mconf(p))
    style_menu(p)
    p.locator('#layoutSel').select_option('dagre')
    p.keyboard.press('Escape')
    draw(p, OTHER_TYPES[0][1])
    check(p.locator('#err').is_hidden(), 'with Dagre picked, a mindmap still draws')
    draw(p, EXAMPLE)
    check(mconf(p)['layout'] == 'dagre', 'and a flowchart uses Dagre (%s)' % mconf(p))
    style_menu(p)
    p.locator('#layoutSel').select_option('elk')
    p.keyboard.press('Escape')
    s.clean()


# ------------------------------------------------------------------ sequence diagrams
def cut_off(p):
    """Words of the drawing that are (partly) off the stage, and how many there are in all."""
    return p.evaluate("""()=>{const v=document.querySelector('#stage > svg'),s=document.querySelector('#stage').getBoundingClientRect();let cut=[],n=0;
        v.querySelectorAll('text,foreignObject').forEach(e=>{const q=e.getBoundingClientRect();if(!q.width||!e.textContent.replace(/[\\u200b\\s]/g,''))return;
          n++;if(q.left<s.left-1||q.right>s.right+1||q.top<s.top-1||q.bottom>s.bottom+1)cut.push(e.textContent.trim().slice(0,20));});return [cut,n];}""")


WHOLE_TYPES = [('sequence', SEQ), ('state', 'stateDiagram-v2\n  [*] --> On\n  On --> Off: press\n  Off --> [*]'), ('class', 'classDiagram\n  A <|-- B\n  A : +x()\n  B --> C'),
               ('entity', 'erDiagram\n  A ||--o{ B : has\n  B ||--|{ C : has'), ('gantt', 'gantt\n  title Plan\n  dateFormat YYYY-MM-DD\n  section S\n  one :a, 2026-01-01, 5d\n  two :b, after a, 5d'),
               ('mindmap', 'mindmap\n  root\n    a\n    b\n      c'), ('timeline', 'timeline\n  title T\n  2020 : a\n  2021 : b\n  2022 : c'), ('pie', 'pie title P\n  "a" : 3\n  "b" : 5'),
               ('quadrant', 'quadrantChart\n  title Q\n  x-axis Low --> High\n  y-axis Low --> High\n  P: [0.3, 0.6]'), ('git', 'gitGraph\n  commit\n  branch x\n  commit\n  checkout main\n  merge x'),
               ('journey', 'journey\n  title T\n  section S\n    a: 5: Me\n    b: 3: Me'), ('xy chart', 'xychart-beta\n  title X\n  x-axis [a, b]\n  bar [1, 2]'),
               ('C4', 'C4Context\n  title C\n  Person(a, "A", "x")\n  System(b, "B", "y")\n  Rel(a, b, "uses")')]


def opens_whole(s):
    """Until 17 Dec 2026 a sequence diagram was fitted to its first box only: it opened at 250 % on one participant,
    and its SVG and PNG downloads were cut to that box."""
    p = s.page
    s.open()
    for name, src in WHOLE_TYPES:
        draw(p, src)
        cut, n = cut_off(p)
        check(n > 0 and not cut, '%s opens whole (%d of %d words off the screen: %s)' % (name, len(cut), n, cut[:4]))
    draw(p, SEQ)
    with p.expect_download() as d:
        p.locator('#svgBtn').click()
    root = ET.fromstring(open(d.value.path(), encoding='utf-8').read())
    vb = [float(x) for x in re.split(r'[ ,]+', root.get('viewBox'))]
    left = [e.get('class') for e in root.iter() if 'fl-hit' in (e.get('class') or '')]
    check(left == [], 'the invisible click strips are left out of it (%s)' % left[:3])
    check(vb[2] > 700 and vb[3] > 500, 'the SVG download of a sequence is the whole drawing (%s)' % vb)
    with p.expect_download() as d:
        p.locator('#pngBtn').click()
    data = open(d.value.path(), 'rb').read()
    check(int.from_bytes(data[16:20], 'big') > 1400 and int.from_bytes(data[20:24], 'big') > 1000, 'and so is the PNG (%d x %d)' % (int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big')))
    s.clean()


def seq_lit(p):
    return p.evaluate("""()=>{const v=document.querySelector('#stage > svg'),u=a=>[...new Set(a)];
        return {who:u([...v.querySelectorAll('[data-et="participant"].fl-lit')].map(e=>e.dataset.id)).sort(),
          msgs:[...v.querySelectorAll('[data-et="message"].fl-lit')].map(e=>+e.dataset.flNum),
          blue:[...v.querySelectorAll('[data-et="message"].fl-lit.fl-up')].map(e=>+e.dataset.flNum),
          notes:v.querySelectorAll('[data-et="note"].fl-lit').length, dim:v.classList.contains('fl-dim')};}""")


def msg_point(p, num, what='line'):
    """Screen point on message N's line (a third of the way along) or in the middle of its text."""
    return p.evaluate("""([n,w])=>{const l=[...document.querySelectorAll('#stage > svg [data-et="message"]')].find(e=>+e.dataset.flNum===n);
        if(w==='text'){const r=l.previousElementSibling.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2];}
        const q=l.getPointAtLength(l.getTotalLength()*.35).matrixTransform(l.getScreenCTM());return [q.x,q.y];}""", [num, what])


def rows(p):
    return [' '.join(x.split()) for x in p.locator('#arrowList li').all_inner_texts()]


def sequences(s):
    s.ctx.grant_permissions(['clipboard-read', 'clipboard-write'], origin=s.base.rstrip('/'))
    p = s.page
    s.open()
    draw(p, SEQ)
    check(p.locator('#note').is_hidden(), 'a sequence is no longer "shown as drawn"')
    check('4 participants' in p.locator('#status').inner_text() and '8 messages' in p.locator('#status').inner_text(), 'the status counts it (%r)' % p.locator('#status').inner_text())

    # numbers: down the page, at the sender's line
    bs = badges(p)
    check([b['num'] for b in bs] == list(range(1, 9)) and all(b['shown'] for b in bs), 'its messages are numbered 1 to 8 (%s)' % [b['num'] for b in bs])
    check([(b['from'], b['to']) for b in bs][:4] == [('U', 'W'), ('W', 'W'), ('W', 'O'), ('O', 'D')], 'in time order')
    at = p.evaluate("""()=>{const x=n=>{const r=document.querySelector('#stage > svg [data-et="life-line"][data-id="'+n+'"]').getBoundingClientRect();return r.x+r.width/2};
        return [...document.querySelectorAll('#stage > svg .fl-badge')].map(b=>{const r=b.querySelector('rect').getBoundingClientRect();return Math.round(Math.abs(r.x+r.width/2-x(b.dataset.flFrom)))})}""")
    check(max(at) <= 6, "each number sits on its sender's line (%s px off)" % at)
    p.locator('#numsBtn').click()
    check(not any(shown(p)) and not nums_on(p), 'the Numbers button hides them')
    press(p, 'n')
    check(all(shown(p)), 'and N brings them back')

    # a participant: its own messages only
    node_click(p, 'O')
    L = seq_lit(p)
    check(L['who'] == ['D', 'O', 'W'] and L['msgs'] == [3, 4, 5, 6, 7] and L['dim'], 'a click on Orders lights its messages and who they go to (%s)' % L)
    check(L['blue'] == [3, 5], 'what it receives is blue (%s)' % L['blue'])
    check(L['notes'] == 1, 'with the note that goes with them')
    check(p.locator('#selTitle').inner_text() == 'Orders' and '2 messages in' in p.locator('#selStats').inner_text() and '3 messages out' in p.locator('#selStats').inner_text(),
          'the side pane counts them (%r)' % p.locator('#selStats').inner_text())
    r = rows(p)
    check(len(r) == 5 and r[0].startswith('3 Web app → Orders') and 'POST /orders' in r[0], 'and lists them in order (%s)' % r)
    check('alt: in stock' in r[3] and 'else: sold out' in r[4], 'each says which branch it is in (%s)' % r[3:])
    check(not p.locator('#dirSeg').is_visible() and not p.locator('#focusBtn').is_visible(), 'Before, After and Show only are not offered: a sequence is one line in time')
    text = clip_after(p, p.locator('#seqCopy'))
    check(text.split('\n')[:2] == ['Messages of "Orders" · 5 messages', '3. Web app → Orders: POST /orders'] and text.endswith('7. Orders → Web app: 409 Conflict [else: sold out]'), 'Copy all copies them as text (%r)' % text)
    p.keyboard.press('Escape')
    check(not seq_lit(p)['dim'], 'Esc clears it')
    q = p.locator('#stage > svg .actor-bottom[name="D"]').first.bounding_box()
    p.mouse.click(q['x'] + q['width'] / 2, q['y'] + q['height'] / 2)
    check(seq_lit(p)['msgs'] == [4, 5], 'the box at the bottom does the same (%s)' % seq_lit(p)['msgs'])
    # level with message 3, on the User line itself
    b = msg_point(p, 3)
    x = p.evaluate("()=>{const r=document.querySelector('#stage > svg [data-et=\"life-line\"][data-id=\"U\"]').getBoundingClientRect();return r.x+r.width/2}")
    p.mouse.click(x, b[1])
    check(seq_lit(p)['msgs'] == [1, 8], 'and so does the line between them (%s)' % seq_lit(p)['msgs'])

    # a message, by its line and by its text
    p.mouse.click(*msg_point(p, 4))
    L = seq_lit(p)
    check(L['msgs'] == [4] and L['who'] == ['D', 'O'], 'a click on a message lights it and its two ends (%s)' % L)
    check(p.locator('#selTitle').inner_text() == 'Message 4 · Orders → Database', 'the side pane names it (%r)' % p.locator('#selTitle').inner_text())
    cur = p.locator('#arrowList button[aria-current="true"]')
    check(len(rows(p)) == 8 and cur.count() == 1 and cur.inner_text().startswith('4'), 'and marks it in the list of all messages')
    p.mouse.click(*msg_point(p, 7, 'text'))
    check(seq_lit(p)['msgs'] == [7], "a click on a message's text works too (%s)" % seq_lit(p)['msgs'])
    dash = p.evaluate("()=>getComputedStyle(document.querySelector('#stage > svg [data-et=\"message\"].fl-lit')).strokeDasharray")
    check(re.findall(r'\d+', dash) == ['3', '3'], 'a reply stays dashed as drawn when lit (%r)' % dash)
    p.mouse.click(*msg_point(p, 2, 'text'))
    check(seq_lit(p)['msgs'] == [2], 'even where the text crosses a participant\'s line (%s)' % seq_lit(p)['msgs'])
    q = p.locator('#stage > svg rect[class^="activation"]').bounding_box()
    p.mouse.click(q['x'] + q['width'] / 2, q['y'] + q['height'] * .42)
    check(p.locator('#selTitle').inner_text() == 'Orders', "a click on an activation bar picks its participant (%r)" % p.locator('#selTitle').inner_text())
    p.locator('#arrowList button').nth(0).click()
    check(seq_lit(p)['msgs'] == [3], 'a row in the list picks its message')
    p.keyboard.press('Escape')

    # walking it, message by message
    press(p, 'ArrowRight')
    settled(p)
    step, text = p.locator('#walkStep'), p.locator('#walkText')
    check(step.inner_text() == 'Step 1 of 8' and text.inner_text() == 'Message 1: User → Web app (Place order)', 'Right starts at the first message (%r, %r)' % (step.inner_text(), text.inner_text()))
    check(seq_lit(p)['msgs'] == [1] and seq_lit(p)['who'] == ['U', 'W'], 'only that message is lit (%s)' % seq_lit(p))
    for _ in range(4):
        p.keyboard.press('ArrowRight')
    check(step.inner_text() == 'Step 5 of 8' and 'alt: in stock' in text.inner_text() and seq_lit(p)['msgs'] == [5], 'Right goes on, and says which branch it is in (%r)' % text.inner_text())
    past = p.evaluate("()=>[...document.querySelectorAll('#stage > svg [data-et=\"message\"].fl-past')].map(e=>+e.dataset.flNum)")
    check(past == [1, 2, 3, 4], 'the messages already seen stay a little clearer than those to come (%s)' % past)
    check(p.locator('#arrowList button[aria-current="true"]').inner_text().startswith('5'), 'the list follows')
    p.keyboard.press('ArrowLeft')
    check(step.inner_text() == 'Step 4 of 8', 'Left goes back')
    for _ in range(9):
        p.keyboard.press('ArrowRight')
    check(step.inner_text() == 'Step 8 of 8' and p.locator('#walkNext').is_disabled(), 'it stops at the last message')
    p.keyboard.press('Escape')
    check(p.locator('#walkBar').is_hidden() and seq_lit(p)['msgs'] == [8], 'Esc stops and leaves that message picked')
    p.mouse.click(*msg_point(p, 3))
    p.keyboard.press('ArrowRight')
    check(step.inner_text() == 'Step 4 of 8', 'from a picked message, Right goes to the next one (%r)' % step.inner_text())
    p.keyboard.press('Escape'); p.keyboard.press('Escape')
    node_click(p, 'O')
    check('5' in p.locator('#seqWalk').inner_text(), "the side pane offers to walk a participant's messages (%r)" % p.locator('#seqWalk').inner_text())
    p.locator('#seqWalk').click()
    check(step.inner_text() == 'Step 1 of 5' and text.inner_text().startswith('Message 3:'), 'and walks only those (%r, %r)' % (step.inner_text(), text.inner_text()))
    p.keyboard.press('Escape'); p.keyboard.press('Escape')

    # find
    press(p, '/')
    p.locator('#findInput').fill('6')
    res = p.locator('#findList [role=option]').all_inner_texts()
    check(len(res) == 1 and 'Message 6' in res[0] and '201 Created' in res[0], 'Find takes a number (%s)' % res)
    p.locator('#findInput').fill('order')
    res = p.locator('#findList [role=option]').all_inner_texts()
    check('Participant' in res[0] and 'Orders' in res[0] and any('Place order' in r for r in res), 'or words, of a participant or a message (%s)' % res)
    p.keyboard.press('Enter')
    check(p.locator('#selTitle').inner_text() == 'Orders', 'Enter picks it')
    # an edit keeps what is picked; a flowchart after it is a flowchart again
    draw(p, SEQ.replace('Orders', 'Order service'))
    check(p.locator('#selTitle').inner_text() == 'Order service' and seq_lit(p)['msgs'] == [3, 4, 5, 6, 7], 'an edit keeps it picked')
    p.keyboard.press('Escape')
    draw(p, EXAMPLE)
    node_click(p, 'Check')
    check(p.locator('#pathList .fl-path').count() == 2 and p.locator('#dirSeg').is_visible() and not p.locator('#seqWalk').is_visible(), 'a flowchart after it traces as before')
    p.locator('#focusBtn').click()
    p.wait_for_timeout(400)
    draw(p, SEQ)
    check(len(badges(p)) == 8 and p.locator('#focusBar').is_hidden(), 'and a sequence after a part of a flowchart is whole')
    s.clean()


def sequence_syntax(s):
    p = s.page
    s.open()
    draw(p, SEQ_RICH)
    seen = p.evaluate("""()=>[...document.querySelectorAll('#stage > svg [data-et="message"]')].map(e=>[+e.dataset.flNum,e.dataset.from,e.dataset.to])""")
    check([x[0] for x in seen] == list(range(1, 14)), 'every kind of message is known, 13 of 13 (%s)' % seen)
    check(not any(shown(p)), "with autonumber on, Flow Lens adds no numbers of its own")
    auto = "()=>[...document.querySelectorAll('#stage > svg .sequenceNumber')].map(e=>getComputedStyle(e).display!=='none')"
    check(p.evaluate(auto) == [True] * 13 and nums_on(p), 'the 13 the diagram asked for are shown')
    check(arrow_nums(p) == [str(i) for i in range(1, 14)], 'and used in the side pane')
    r = rows(p)
    check('Gate way' in r[0] and 'POST /orders key' in r[0], 'a <br> in a name or a message reads as a space (%r)' % r[0])
    check('loop: every minute' in r[5] and 'and: two' in r[8] and 'critical: save' in r[9] and 'option: slow' in r[10] and 'break: gone' in r[11] and ':' not in r[12].replace('→', ''),
          'every kind of block is named (%s)' % r[5:])
    p.locator('#numsBtn').click()
    check(p.evaluate(auto) == [False] * 13, 'the Numbers button hides those too')
    p.locator('#numsBtn').click()
    p.locator('#stage > svg [data-et="participant"][data-id="W"]').click()
    check(seq_lit(p)['msgs'] == [6, 7], 'a participant created on the way can be picked (%s)' % seq_lit(p)['msgs'])
    p.keyboard.press('Escape')
    p.locator('#stage > svg .sequenceNumber').nth(2).click()
    check(seq_lit(p)['msgs'] == [3], 'a click on a number the diagram drew picks its message (%s)' % seq_lit(p)['msgs'])
    p.keyboard.press('Escape')
    draw(p, SEQ_RICH.replace('  autonumber\n', ''))
    over = p.evaluate("""()=>{const r=e=>e.getBoundingClientRect(),v=document.querySelector('#stage > svg'),w=[...v.querySelectorAll('text.actor')].map(r),hit=[];
        v.querySelectorAll('.fl-badge').forEach(b=>{const q=r(b.querySelector('rect'));if(w.some(t=>t.width&&q.left<t.right&&q.right>t.left&&q.top<t.bottom&&q.bottom>t.top))hit.push(b.dataset.flEdge)});return hit}""")
    check(len(badges(p)) == 13 and over == [], "without it Flow Lens's 13 numbers cover no participant's name (%s)" % over)
    draw(p, SEQ_RICH.replace('autonumber', 'autonumber 10 5'))
    check(arrow_nums(p)[:3] == ['10', '15', '20'], 'numbering from 10 in fives is used as drawn (%s)' % arrow_nums(p)[:3])
    press(p, '/')
    p.locator('#findInput').fill('15')
    res = p.locator('#findList [role=option]').all_inner_texts()
    check(len(res) == 1 and 'check ok' in res[0], 'and Find takes it (%s)' % res)
    p.keyboard.press('Escape')
    draw(p, SEQ.replace('Place order', '1. Place order').replace('check the basket', '2. check the basket').replace('POST', '3. POST'))
    check(not any(shown(p)) and arrow_nums(p)[:4] == ['1', '2', '3', ''], 'messages numbered by hand keep those numbers (%s)' % arrow_nums(p))
    press(p, 'n')
    check(all(shown(p)), "and the button shows Flow Lens's")
    draw(p, 'sequenceDiagram\n  participant A\n  participant B')
    press(p, 'ArrowRight')
    check(p.locator('#walkBar').is_hidden(), 'a sequence with no messages has nothing to walk, and nothing breaks')
    draw(p, SEQ)
    p.locator('#pageThemeBtn').click()
    p.wait_for_timeout(600)
    node_click(p, 'O')
    check(seq_lit(p)['msgs'] == [3, 4, 5, 6, 7], 'it works on a dark page too')
    s.clean()


def sequence_phone(browser, base):
    s = Session(browser, base, viewport=(390, 844))
    try:
        p = s.page
        s.open()
        long = SEQ + ''.join('\n  W->>O: ask %d\n  O-->>W: answer %d' % (i, i) for i in range(12))
        draw(p, long)
        px = p.evaluate("()=>{const t=document.querySelector('#stage > svg text.messageText');return +(parseFloat(getComputedStyle(t).fontSize)*t.getScreenCTM().a/document.querySelector('#stage > svg').ownerDocument.defaultView.visualViewport.scale).toFixed(1)}")
        check(10 <= px <= 14, 'on a phone a sequence opens at a readable size (%s px)' % px)
        check(on_stage(p, 'U'), 'at its first participant')
        check(p.locator('#heads').is_hidden(), "the names are the drawing's own while they are on the screen")
        three = long.replace('  participant D as Database\n', '').replace('Note over O,D', 'Note over O').replace('O->>D', 'O->>O').replace('D-->>O', 'O-->>O')
        draw(p, three)
        o = p.evaluate("()=>{const s=document.querySelector('#stage').getBoundingClientRect(),q=[...document.querySelectorAll('#stage > svg [data-et=\"participant\"]')].map(e=>e.getBoundingClientRect());return [Math.min(...q.map(r=>r.left))-s.left,s.right-Math.max(...q.map(r=>r.right))].map(Math.round)}")
        check(min(o) >= 0, 'when its whole width is readable, every participant is on the screen (%s px to spare)' % o)
        draw(p, long)
        press(p, 'ArrowRight')
        for _ in range(19):
            p.keyboard.press('ArrowRight')
        settled(p)
        q = msg_point(p, 20)
        check(in_view(p, q), 'walking brings each message into view (%s)' % q)
        names = p.locator('#heads span').all()
        vis = [n.inner_text() for n in names if n.is_visible()]
        check(p.locator('#heads').is_visible() and 'Web app' in vis, 'and the names stay at the top once they have scrolled away (%s)' % vis)
        over = p.evaluate("()=>{const x=document.querySelector('#stage > svg [data-et=\"life-line\"][data-id=\"W\"]').getBoundingClientRect(),h=[...document.querySelectorAll('#heads span')].find(e=>e.textContent==='Web app').getBoundingClientRect();return Math.round(Math.abs(x.x+x.width/2-h.x-h.width/2))}")
        check(over <= 2, 'each over its own line (%d px off)' % over)
        p.keyboard.press('Escape'); p.keyboard.press('Escape')
        draw(p, FAST)
        press(p, 'ArrowRight')
        for _ in range(5):
            p.keyboard.press('ArrowRight')
        settled(p)
        q = msg_point(p, 6)
        check(p.locator('#walkStep').inner_text() == 'Step 6 of 6' and in_view(p, q), 'stepping faster than the view slides still ends on the message (%s)' % q)
        wide = p.evaluate('()=>document.documentElement.scrollWidth-window.innerWidth')
        check(wide <= 0, 'no sideways scroll (%d)' % wide)
        s.clean()
    finally:
        s.close()


# ------------------------------------------------------------------ show only part, walk a path, big drawings
def drawn_boxes(p):
    """The ids of the boxes in the drawing (not the group frames)."""
    return sorted(p.evaluate("""()=>[...new Set([...document.querySelectorAll('#stage svg [data-fl-node]')]
        .filter(e=>!e.classList.contains('cluster')).map(e=>e.dataset.flNode))]"""))


def drawn_groups(p):
    return sorted(p.evaluate("""()=>[...document.querySelectorAll('#stage svg g.cluster[data-fl-node]')].map(e=>e.dataset.flNode)"""))


def node_click(p, node):
    p.locator('#stage svg [data-fl-node="%s"]' % node).first.click()


def redrawn(p, n, timeout=90000):
    p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=timeout)


def click_and_redraw(p, sel):
    n = renders(p)
    p.locator(sel).click()
    redrawn(p, n)


def text_px(p):
    """How tall the label text is on screen: its font size times the zoom."""
    return p.evaluate("""()=>{const svg=document.querySelector('#stage svg'),v=svg.getAttribute('viewBox').split(/[ ,]+/).map(Number);
        const s=svg.getBoundingClientRect().width/v[2];
        const l=svg.querySelector('[data-fl-node] .label foreignObject div, [data-fl-node] .label foreignObject span, [data-fl-node] text');
        return +(parseFloat(getComputedStyle(l).fontSize)*s).toFixed(2);}""")


def on_stage(p, node):
    """Is the whole box inside the visible stage? (A sequence draws each participant at the bottom too: the top one.)"""
    return p.evaluate("""n=>{const all=[...document.querySelectorAll('#stage svg [data-fl-node]')].filter(e=>e.dataset.flNode===n),
        g=(all.find(e=>e.dataset.et==='participant')||all[0]).getBoundingClientRect(),
        st=document.getElementById('stage').getBoundingClientRect();
        return g.left>=st.left-1&&g.right<=st.right+1&&g.top>=st.top-1&&g.bottom<=st.bottom+1;}""", node)


def settled(p):
    p.wait_for_function("()=>!window.FlowLens.gliding", timeout=10000)


def pair_offset(p, a, b):
    """How far the middle of two boxes together is from the middle of the stage, in screen pixels."""
    return p.evaluate("""([a,b])=>{const r=n=>[...document.querySelectorAll('#stage svg [data-fl-node]')].find(e=>e.dataset.flNode===n).getBoundingClientRect();
        const A=r(a),B=r(b),st=document.getElementById('stage').getBoundingClientRect();
        const x=(Math.min(A.left,B.left)+Math.max(A.right,B.right))/2,y=(Math.min(A.top,B.top)+Math.max(A.bottom,B.bottom))/2;
        return [Math.round(x-(st.left+st.width/2)),Math.round(y-(st.top+st.height/2))];}""", [a, b])


def press(p, key):
    p.locator('#stage').focus()
    p.keyboard.press(key)


def badge_nums(p):
    return {b['edge']: b['num'] for b in badges(p)}


ROUND_TRIP = """async ([a,b])=>{
  const pa=await mermaid.mermaidAPI.getDiagramFromText(a), pb=await mermaid.mermaidAPI.getDiagramFromText(b);
  const un=t=>String(t??'').replace(/\\ufb02\\u00b0\\u00b0(\\d+)\\u00b6\\u00df/g,'#$1;').replace(/\\ufb02\\u00b0(\\w+)\\u00b6\\u00df/g,'#$1;');
  const vs=db=>new Map([...db.getVertices().values()].map(v=>[v.id,v]));
  const A=vs(pa.db), B=vs(pb.db), bad=[], J=JSON.stringify;
  for (const [id,v] of B) { const o=A.get(id); if (!o) { bad.push('extra box '+id); continue; }
    if ((o.type||'')!==(v.type||'')) bad.push(id+' shape '+o.type+' -> '+v.type);
    if (un(o.text)!==un(v.text)) bad.push(id+' text '+o.text+' -> '+v.text);
    if ((o.labelType==='markdown')!==(v.labelType==='markdown')) bad.push(id+' markdown');
    if (J(o.styles)!==J(v.styles)) bad.push(id+' styles '+J(o.styles)+' -> '+J(v.styles));
    if (J(o.classes)!==J(v.classes)) bad.push(id+' classes '+J(o.classes)+' -> '+J(v.classes)); }
  const ea=new Map(pa.db.getEdges().map(e=>[e.id,e])), nf=x=>(x||[]).filter(y=>y!=='fill:none');
  for (const e of pb.db.getEdges()) { const o=ea.get(e.id); if (!o) { bad.push('extra arrow '+e.id); continue; }
    for (const k of ['start','end','type','stroke','length']) if (o[k]!==e[k]) bad.push(e.id+' '+k+' '+o[k]+' -> '+e[k]);
    if (un(o.text)!==un(e.text)) bad.push(e.id+' text '+o.text+' -> '+e.text);
    if (J(nf(o.style))!==J(nf(e.style))) bad.push(e.id+' style '+J(o.style)+' -> '+J(e.style));
    if ((o.interpolate||null)!==(e.interpolate||null)) bad.push(e.id+' interpolate'); }
  const ga=new Map(pa.db.getSubGraphs().map(g=>[g.id,g])), gb=pb.db.getSubGraphs();
  for (const g of gb) { const o=ga.get(g.id); if (!o) { bad.push('extra group '+g.id); continue; }
    if (un(o.title)!==un(g.title)||(o.dir||null)!==(g.dir||null)) bad.push(g.id+' title or direction');
    const keep=o.nodes.filter(n=>B.has(n)||gb.some(x=>x.id===n)).sort();
    if (J(keep)!==J([...g.nodes].sort())) bad.push(g.id+' members '+keep+' -> '+g.nodes); }
  return {bad, boxes:B.size, arrows:pb.db.getEdges().length, groups:gb.length, dir:[pa.db.getDirection(), pb.db.getDirection()]};
}"""


def focusing(s):
    p = s.page
    s.open()
    draw(p, FOCUS_SRC)
    full = badge_nums(p)
    check(drawn_boxes(p) == ['A', 'B', 'C', 'D', 'E', 'X', 'Y'], 'the whole drawing has 7 boxes (%s)' % drawn_boxes(p))
    node_click(p, 'C')
    check(p.locator('#focusBtn').is_visible() and '2 boxes' in p.locator('#focusBtn').inner_text(),
          'tracing a box offers to show only those boxes (%r)' % p.locator('#focusBtn').inner_text())
    click_and_redraw(p, '#focusBtn')
    check(drawn_boxes(p) == ['C', 'E'], 'Show only draws just the traced boxes (%s)' % drawn_boxes(p))
    check(drawn_groups(p) == ['G1'], 'with the group the box sits in (%s)' % drawn_groups(p))
    nums = badge_nums(p)
    check(nums == {k: v for k, v in full.items() if k in nums} and list(nums) == ['L_C_E_0'],
          'the arrow keeps its number from the whole drawing (%s, was %s)' % (nums, full.get('L_C_E_0')))
    bar = p.locator('#focusBar')
    check(bar.is_visible() and '2 of 7 boxes' in bar.inner_text() and 'Left work' in bar.inner_text(),
          'a bar says it is only part, and of what (%r)' % (bar.inner_text() if bar.is_visible() else 'hidden'))
    check(p.locator('#src').input_value() == FOCUS_SRC, 'the text itself is not changed')
    check('2 of 7' in p.locator('#status').inner_text(), 'nor is the status quiet about it (%r)' % p.locator('#status').inner_text())
    check(lit(p)['nodes'] == ['C', 'E'], 'what was traced is still lit (%s)' % lit(p)['nodes'])
    click_and_redraw(p, '#focusAll')
    check(drawn_boxes(p) == ['A', 'B', 'C', 'D', 'E', 'X', 'Y'] and p.locator('#focusBar').is_hidden(), 'Show everything brings the whole drawing back')
    check(lit(p)['nodes'] == ['C', 'E'], 'still traced from the same box (%s)' % lit(p)['nodes'])

    # one path only, with the box's own class colour kept
    node_click(p, 'B')
    p.locator('#pathList .fl-path').nth(1).click()
    check('path 2' in p.locator('#focusBtn').inner_text().lower(), 'with a path picked it offers that path (%r)' % p.locator('#focusBtn').inner_text())
    click_and_redraw(p, '#focusBtn')
    check(drawn_boxes(p) == ['B', 'D', 'E'], 'only path 2 is drawn (%s)' % drawn_boxes(p))
    check(any(f == 'rgb(255, 221, 221)' for f in fills(p, 'D')), "the box keeps its class colour (%s)" % fills(p, 'D'))
    nums = badge_nums(p)
    check(all(full[k] == v for k, v in nums.items()) and len(nums) == 2, 'both arrows keep their numbers (%s)' % nums)
    # a part of the part, then back one step with Esc
    node_click(p, 'D')
    click_and_redraw(p, '#focusBtn')
    check(drawn_boxes(p) == ['D', 'E'] and p.locator('#focusBack').is_visible(), 'a part of a part can be shown too, with Back (%s)' % drawn_boxes(p))
    p.keyboard.press('Escape')
    n = renders(p)
    p.keyboard.press('Escape')
    redrawn(p, n)
    check(drawn_boxes(p) == ['B', 'D', 'E'], 'Esc clears the trace, then goes back one step (%s)' % drawn_boxes(p))
    click_and_redraw(p, '#focusAll')

    # an edit keeps the part, and the part follows the text
    node_click(p, 'C')
    click_and_redraw(p, '#focusBtn')
    draw(p, FOCUS_SRC.replace('C[Left work]', 'C[Left job]'))
    check(drawn_boxes(p) == ['C', 'E'] and 'Left job' in p.locator('#stage > svg').text_content(), 'an edit redraws the same part with the new text')
    draw(p, FOCUS_SRC.replace('C[Left work]', 'C[Left job]') + '\n  E --> F[After done]')
    check(drawn_boxes(p) == ['C', 'E', 'F'], 'a box added after it joins the part (%s)' % drawn_boxes(p))
    draw(p, FOCUS_SRC.replace('  B -->|left| C[Left work]\n', '').replace('  C --> E((Done))\n', '').replace('    C\n', ''))
    check(p.locator('#focusBar').is_hidden() and len(drawn_boxes(p)) == 6, 'when the traced box is gone, the whole drawing comes back (%s)' % drawn_boxes(p))
    check('whole drawing' in p.locator('#note').inner_text(), 'and a note says why (%r)' % p.locator('#note').inner_text())

    # a sample is another diagram: the part goes
    draw(p, FOCUS_SRC)
    node_click(p, 'C')
    click_and_redraw(p, '#focusBtn')
    n = renders(p)
    p.locator('#sampleSel').select_option(index=1)
    redrawn(p, n)
    check(p.locator('#focusBar').is_hidden(), 'opening another diagram shows all of it')

    # every shape, arrow kind, label, group and style survives being redrawn on its own
    draw(p, RICH)
    press(p, 'f')
    node_click(p, 'Q')
    check(p.locator('#selTitle').inner_text() == 'He said "hi" line two', 'a #quot; in a label reads as a quote mark (%r)' % p.locator('#selTitle').inner_text())
    node_click(p, 'A')
    click_and_redraw(p, '#focusBtn')
    src = p.evaluate("()=>window.FlowLens.focusSource")
    check(bool(src) and 'curve: linear' in src, 'the part keeps the front matter (%r)' % (src or '')[:60])
    r = p.evaluate(ROUND_TRIP, [RICH, src or 'flowchart TD'])
    check(r['bad'] == [], 'shapes, labels, arrows, groups and styles all come through (%s)' % r['bad'][:6])
    check(r['boxes'] == 28 and r['arrows'] == 27 and r['groups'] == 2 and r['dir'] == ['LR', 'LR'],
          'all 28 boxes (not the one behind the invisible link), 27 arrows, 2 groups, left to right (%s)' % {k: r[k] for k in ('boxes', 'arrows', 'groups', 'dir')})
    check(len(drawn_boxes(p)) == 28 and p.locator('#err').is_hidden(), 'and it draws (%d boxes)' % len(drawn_boxes(p)))
    s.clean()


def walking(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    node_click(p, 'Check')
    check(p.locator('#pathList .fl-walk').count() == 2, 'each path has a walk button (%d)' % p.locator('#pathList .fl-walk').count())
    p.locator('#pathList .fl-walk').first.click()
    settled(p)
    bar = p.locator('#walkBar')
    check(bar.is_visible() and p.locator('#walkStep').inner_text() == 'Step 1 of 2', 'walking starts at step 1 (%r)' % (p.locator('#walkStep').inner_text() if bar.is_visible() else 'hidden'))
    check('Arrow 2' in p.locator('#walkText').inner_text() and 'Save' in p.locator('#walkText').inner_text(), 'and names the arrow (%r)' % p.locator('#walkText').inner_text())
    check(lit(p)['edges'] == ['L_Check_Save_0'] and lit(p)['nodes'] == ['Check', 'Save'], 'only the first step is lit (%s)' % lit(p))
    cur = p.evaluate("()=>[...document.querySelectorAll('#stage svg .fl-sel')].map(e=>e.dataset.flEdge||e.dataset.flNode).sort()")
    check(cur == ['L_Check_Save_0', 'Save'], 'the current arrow and where it lands are ringed (%s)' % cur)
    nxt = p.evaluate("()=>[...document.querySelectorAll('#stage svg .fl-next')].map(e=>e.dataset.flEdge||e.dataset.flNode)")
    check('L_Save_Done_0' in nxt and 'Done' in nxt, 'the steps still to come show faintly (%s)' % nxt)
    off = pair_offset(p, 'Check', 'Save')
    check(abs(off[0]) <= 30 and abs(off[1]) <= 30, 'the view moves to the step (%s px off the middle)' % off)
    p.keyboard.press('ArrowRight')
    settled(p)
    check(p.locator('#walkStep').inner_text() == 'Step 2 of 2' and lit(p)['edges'] == ['L_Check_Save_0', 'L_Save_Done_0'], 'Right goes on a step (%s)' % lit(p)['edges'])
    off = pair_offset(p, 'Save', 'Done')
    check(abs(off[0]) <= 30 and abs(off[1]) <= 30, 'and the view follows (%s px off)' % off)
    p.keyboard.press('ArrowRight')
    check(p.locator('#walkStep').inner_text() == 'Step 2 of 2' and p.locator('#walkNext').is_disabled(), 'the last step stays the last')
    p.locator('#walkPrev').click()
    check(p.locator('#walkStep').inner_text() == 'Step 1 of 2', 'Back goes back a step')
    p.locator('#src').click()
    p.keyboard.press('ArrowRight')
    check(p.locator('#walkStep').inner_text() == 'Step 1 of 2', 'arrow keys in the text move the caret, not the walk')
    p.locator('#stage').focus()
    p.keyboard.press('Escape')
    check(bar.is_hidden() and lit(p)['edges'] == ['L_Check_Save_0', 'L_Save_Done_0'], 'Esc stops walking and keeps the path (%s)' % lit(p)['edges'])
    p.keyboard.press('Escape')
    check(not lit(p)['dim'], 'a second Esc clears it')

    # Right starts a walk on what is traced; the loop path says where it loops
    node_click(p, 'Check')
    p.keyboard.press('ArrowRight')
    check(bar.is_visible() and p.locator('#walkStep').inner_text() == 'Step 1 of 2', 'Right starts walking the first path')
    p.locator('#pathList .fl-walk').nth(1).click()
    p.keyboard.press('ArrowRight')
    check('loops back' in p.locator('#walkText').inner_text(), 'the last step of a loop says so (%r)' % p.locator('#walkText').inner_text())
    node_click(p, 'Start')
    check(bar.is_hidden(), 'picking another box stops the walk')
    # backwards: a path into a box walks in reading order, in blue
    p.locator('#dirBefore').click()
    node_click(p, 'Save')
    p.locator('#pathList .fl-walk').first.click()
    check(lit(p)['edges'] == ['L_Start_Check_0'], 'a path into a box walks from its start (%s)' % lit(p)['edges'])
    up = p.evaluate("()=>document.querySelector('#stage svg path.flowchart-link.fl-lit').classList.contains('fl-up')")
    check(up, 'in the colour of what leads here')
    p.locator('#dirAfter').click()
    check(p.locator('#walkBar').is_hidden(), 'changing the direction stops the walk')
    p.keyboard.press('Escape')

    # on a big drawing each step comes into view, readable: both boxes when they fit, else where the step lands
    draw(p, lattice())
    press(p, 'f')
    node_click(p, 'n0_0')
    p.locator('#pathList .fl-walk').first.click()
    for _ in range(4):
        p.keyboard.press('ArrowRight')
    settled(p)
    step = p.evaluate("()=>{const b=document.querySelector('#stage svg .fl-badge.fl-sel');return [b.dataset.flFrom,b.dataset.flTo]}")
    check(on_stage(p, step[1]), 'the box step 5 lands on is on screen (%s)' % step)
    check(text_px(p) >= 10, 'and readable (%s px; the grid is under 3 px whole)' % text_px(p))
    both = on_stage(p, step[0])
    check(both or text_px(p) < 14, 'both boxes when they fit at actual size, else a readable size (both: %s, %s px)' % (both, text_px(p)))
    s.clean()


def readable(s):
    p = s.page
    s.open()
    draw(p, EXAMPLE)
    check(text_px(p) > 12 and p.locator('#minimap').is_hidden(), 'a small diagram still opens whole, with no map (%s px)' % text_px(p))
    check(p.locator('#mapBtn').get_attribute('aria-pressed') == 'true', 'the map is on by default')
    ink = p.evaluate("()=>[getComputedStyle(document.getElementById('mapBtn')).color,getComputedStyle(document.querySelector('.zoombar')).backgroundColor]")
    check(ink[0] != ink[1] and ink[0] != 'rgb(255, 255, 255)', 'and its button can be seen on the zoom bar (%s on %s)' % tuple(ink))
    draw(p, lattice())
    check(10 <= text_px(p) <= 12, 'a big one opens at a readable size (%s px; whole it is under 3)' % text_px(p))
    check(on_stage(p, 'n0_0'), 'at the box the flow starts from')
    check(p.locator('#minimap').is_visible(), 'with a map of the whole drawing')
    press(p, 'f')
    check(text_px(p) < 6 and p.locator('#minimap').is_hidden(), 'F still fits all of it, and the map goes (%s px)' % text_px(p))
    press(p, '0')
    check(p.locator('#minimap').is_visible(), 'zoomed in, the map is back')
    # the map moves the view: the view's frame lands where you click, and dragging follows
    mm = p.locator('#minimap').bounding_box()
    vb = view(p)
    p.mouse.click(mm['x'] + mm['width'] * 0.8, mm['y'] + mm['height'] * 0.85)
    fr = p.locator('#mmView').bounding_box()
    cx, cy = fr['x'] + fr['width'] / 2, fr['y'] + fr['height'] / 2
    check(abs(cx - (mm['x'] + mm['width'] * 0.8)) <= 4 and abs(cy - (mm['y'] + mm['height'] * 0.85)) <= 4,
          "a click centres the view's frame there (%d, %d)" % (cx - mm['x'], cy - mm['y']))
    check(view(p)[:2] != vb[:2], 'and moves the drawing')
    p.mouse.move(mm['x'] + mm['width'] * 0.3, mm['y'] + mm['height'] * 0.3)
    p.mouse.down()
    p.mouse.move(mm['x'] + mm['width'] * 0.5, mm['y'] + mm['height'] * 0.4, steps=4)
    p.mouse.up()
    fr = p.locator('#mmView').bounding_box()
    check(abs(fr['x'] + fr['width'] / 2 - (mm['x'] + mm['width'] * 0.5)) <= 4, 'dragging on the map follows the pointer')
    # it shows what is traced, and a click on it keeps the trace
    press(p, 'f')
    node_click(p, 'n0_0')
    press(p, '0')
    n_lit = p.locator('#mmSvg .mm-n.lit').count()
    check(n_lit == len(lit(p)['nodes']) == 155, 'the map lights the same boxes (%d)' % n_lit)
    p.mouse.click(mm['x'] + 10, mm['y'] + 10)
    check(len(lit(p)['nodes']) == 155, 'a click on the map does not clear the trace')
    # off, and it stays off
    p.locator('#mapBtn').click()
    check(p.locator('#minimap').is_hidden() and p.locator('#mapBtn').get_attribute('aria-pressed') == 'false', 'the map button hides it')
    s.open()
    draw(p, lattice())
    check(p.locator('#minimap').is_hidden(), 'and it stays hidden after a reload')
    p.locator('#stage').click(position={'x': 5, 'y': 5})
    press(p, 'm')
    check(p.locator('#minimap').is_visible(), 'M shows it again')
    # the setting: big drawings can open whole instead
    style_menu(p)
    p.locator('#readableChk').uncheck()
    p.keyboard.press('Escape')
    draw(p, lattice())
    check(text_px(p) < 6, 'with "readable size" off a big drawing opens whole (%s px)' % text_px(p))
    style_menu(p)
    p.locator('#readableChk').check()
    p.keyboard.press('Escape')
    s.clean()


def readable_phone(browser, base):
    s = Session(browser, base, viewport=(390, 844))
    try:
        p = s.page
        s.open()
        draw(p, lattice())
        mm, zb, st = p.locator('#minimap').bounding_box(), p.locator('.zoombar').bounding_box(), p.locator('#stage').bounding_box()
        check(mm is not None, 'on a phone the map shows too')
        if mm:
            apart = mm['y'] + mm['height'] <= zb['y'] or mm['x'] + mm['width'] <= zb['x']
            inside = mm['x'] >= st['x'] and mm['y'] >= st['y'] and mm['x'] + mm['width'] <= st['x'] + st['width'] and mm['y'] + mm['height'] <= st['y'] + st['height']
            check(apart and inside, 'clear of the zoom bar and inside the drawing (%s, %s)' % (mm, zb))
            check(mm['width'] <= 130, 'and small (%d px wide)' % mm['width'])
        for w in (260, 300, 330, 331):   # Review Buddy's tool window can be narrower than any phone
            p.set_viewport_size({'width': w, 'height': 600})
            zb = p.locator('.zoombar').bounding_box()
            check(zb['x'] >= 0 and zb['x'] + zb['width'] <= w, 'at %d px the whole zoom bar shows (%s)' % (w, zb))
        s.clean()
    finally:
        s.close()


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
        root = make_folder()
        try:
            n = renders(s.page)
            s.page.locator('#folderInput').set_input_files(root)
            s.page.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
            check('3 diagrams' in s.page.locator('#libTitle').inner_text(), 'the Folder button works from disk too (%r)' % s.page.locator('#libTitle').inner_text())
            s.page.locator('#libClose').click()
            n = renders(s.page)
            real_drop(s.page, root)
            s.page.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=30000)
            check('3 diagrams' in s.page.locator('#libTitle').inner_text() and s.page.locator('#live').get_attribute('data-state') == 'on',
                  'dropping a folder works from disk too, read through its handle, and is live (%r)' % s.page.locator('#libTitle').inner_text())
        finally:
            shutil.rmtree(os.path.dirname(root), ignore_errors=True)
        s.clean()
    finally:
        s.close()
    # a browser without handles for dropped items falls back to folder entries, which Chrome refuses from disk
    s = Session(browser, None, init='delete DataTransferItem.prototype.getAsFileSystemHandle;')
    try:
        s.open('file:///' + os.path.join(DOCS, PAGE).replace(os.sep, '/'))
        root = make_folder()
        try:
            real_drop(s.page, root)
            s.page.wait_for_function("()=>!document.getElementById('err').hidden", timeout=30000)
            err = s.page.locator('#err').inner_text()
            check('Folder button' in err and not s.page.locator('#lib').is_visible(),
                  'without handles, a folder dropped from disk cannot be read, and the page says to use Folder (%r)' % err)
        finally:
            shutil.rmtree(os.path.dirname(root), ignore_errors=True)
        s.clean()
    finally:
        s.close()


# ------------------------------------------------------------------ the standalone file
def standalone(browser):
    """tools/standalone-flow-lens.py writes Flow Lens as one file with nothing of this site in it, to keep and open
    anywhere. Opened from a folder of its own, it must work with every request refused, fonts included."""
    tmp = tempfile.mkdtemp()
    out = os.path.join(tmp, 'only this', 'Flow Lens.html')   # spaces in the path, as on a real disk
    try:
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'tools', 'standalone-flow-lens.py'), out],
                           capture_output=True, text=True)
        check(r.returncode == 0 and os.path.isfile(out), 'the maker writes one file (%s)' % (r.stdout + r.stderr).strip()[-200:])
        if not os.path.isfile(out):
            return
        check(os.listdir(os.path.dirname(out)) == ['Flow Lens.html'], 'and nothing beside it')
        html = open(out, encoding='utf-8').read()
        page = re.sub(r'<script id="mermaid-lib">[\s\S]*?</script>', '', html)
        check(len(html) - len(page) > 3000000, 'Mermaid is written into the file (%d characters)' % (len(html) - len(page)))
        check('MIT License' in html, 'with its licence')
        trace = re.findall(r'personal[- _]?apps|app-?nav|drive-?sync|github\.io|icons/', page, re.I)
        check(not trace, 'nothing of Personal Apps in it: no strip, no Drive code, no site link or icon (%s)' % trace[:3])
        links = re.findall(r'<(?:script|link|img|iframe)\b[^>]*\b(?:src|href)="(?!data:)[^"]*"', page)
        check(not links, 'it loads no script, stylesheet, font or icon from outside itself (%s)' % links[:3])
        logo_matches(page, 'the standalone file')
        check('data-rcv-mounted="true"' in page, 'it still opts out of the code-view extension')

        url = pathlib.Path(out).as_uri()
        outside, errors = [], []
        ctx = browser.new_context(viewport={'width': 1280, 'height': 800}, accept_downloads=True)

        def route(rt, req):
            if req.url.startswith(('file:', 'data:', 'blob:')):
                return rt.continue_()
            outside.append(req.url)
            return rt.abort()
        ctx.route('**/*', route)
        p = ctx.new_page()
        p.on('pageerror', lambda e: errors.append(str(e)[:200]))
        p.on('console', lambda m: errors.append(m.text[:200]) if m.type == 'error' else None)
        p.goto(url)
        p.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
        check(len(badges(p)) > 0, 'opened from its own folder it draws the sample (%d arrows)' % len(badges(p)))
        bare = p.evaluate("""()=>({links:document.querySelectorAll('a[href]').length,
            strip:!!document.querySelector('[id^="appnav"],[class*="appnav"]'), first:document.body.firstElementChild.id})""")
        check(bare == {'links': 0, 'strip': False, 'first': 'app'}, 'no strip and no links on the page (%s)' % bare)
        draw(p, EXAMPLE)
        p.locator('#stage [data-fl-node="Check"]').click()
        p.locator('#dirBoth').click()
        check(len(lit(p)['nodes']) == 5, 'tracing works, both ways')
        root = make_folder()
        try:
            n = renders(p)
            p.locator('#folderInput').set_input_files(root)
            p.wait_for_function("n=>+document.documentElement.dataset.flRenders>n", arg=n, timeout=60000)
            check('3 diagrams' in p.locator('#libTitle').inner_text(), 'the Folder button works (%r)' % p.locator('#libTitle').inner_text())
        finally:
            shutil.rmtree(os.path.dirname(root), ignore_errors=True)
        with p.expect_download() as dl:
            p.locator('#pngBtn').click()
        check(os.path.getsize(dl.value.path()) > 1000, 'PNG export works')
        check(outside == [], 'it asked for nothing outside the file, not even fonts (%s)' % outside[:3])
        check(errors == [], 'no page errors (%s)' % errors[:3])
        ctx.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ embed mode (Review Buddy, an IntelliJ plugin)
# What Review Buddy hands Flow Lens for its demo branch: the snapshots in its MermaidGeneratorTest, copied as they are.
# The boxes carry their own change colours (classDef), which must win over Flow Lens's role colours.
RB_FLOW = """flowchart TD
  ep(["POST /orders"])
  n1["OrderController.create<br>Signature changed"]
  n2["OrderService.placeOrder<br>Signature changed"]
  n3["OrderService.calculateTotal<br>Modified"]
  n4["OrderService.applyDiscount<br>Added"]
  n5["DiscountPolicy.apply<br>Added"]
  n6["OrderRepository.save<br>outside this project"]
  ep --> n1
  n1 --> n2
  n2 --> n3
  n2 --> n4
  n4 --> n5
  n2 --> n6
  classDef added fill:#DCF3E2,stroke:#2E9E4F,color:#12361E
  classDef modified fill:#FFEFD1,stroke:#C98500,color:#3D2A00
  classDef signature fill:#FCE1DE,stroke:#CF4338,color:#3F0F0B
  classDef outside fill:#ECEFF3,stroke:#8A93A0,color:#454D59,stroke-dasharray:4 3
  class n4,n5 added
  class n3 modified
  class n1,n2 signature
  class n6 outside"""
RB_SEQ = """sequenceDiagram
  autonumber
  actor c as Client
  participant p1 as OrderController
  participant p2 as OrderService
  participant p3 as DiscountPolicy
  participant p4 as OrderRepository
  rect rgba(207, 67, 56, 0.16)
    c->>p1: POST /orders → create · Signature changed
  end
  rect rgba(207, 67, 56, 0.16)
    p1->>p2: placeOrder · Signature changed
  end
  rect rgba(201, 133, 0, 0.18)
    p2->>p2: calculateTotal · Modified
  end
  rect rgba(46, 158, 79, 0.16)
    p2->>p2: applyDiscount · Added
  end
  rect rgba(46, 158, 79, 0.16)
    p2->>p3: apply · Added
  end
  p2->>p4: save · outside this project"""
EMBED_HIDDEN = ('#editor', '#editorBtn', '#sampleSel', '#openBtn', '#folderBtn', '#reopenBtn', '#pageThemeBtn', '#edRail', '.appnav')
EMBED_KEPT = ('#styleMenu', '#panelBtn', '#svgBtn', '#pngBtn', '#findBtn', '#mapBtn', '#numsBtn')


def fl_load(p, src, keep=False):
    """Hand Flow Lens a diagram the way the plugin does, and wait until it is drawn."""
    n = renders(p)
    p.evaluate('([s,k])=>{window.FlowLens.load(s,{keepView:k});}', [src, keep])
    redrawn(p, n)


def seq_ids(p):
    """The messages of a drawn sequence, in the order written: their Flow Lens ids."""
    return p.evaluate("""()=>{const out=[];document.querySelectorAll('#stage svg .fl-msg[data-fl-edge]').forEach(e=>{
        if(!out.includes(e.dataset.flEdge))out.push(e.dataset.flEdge);});return out;}""")


def pinch(p, steps, x, y):
    """Two fingers on a Mac's trackpad, as the plugin hands them in: factors, one after the other, around one point."""
    p.evaluate("([s,x,y])=>{for(const f of s)window.FlowLens.pinch(f,x,y);}", [steps, x, y])
    p.evaluate("()=>new Promise(d=>requestAnimationFrame(()=>requestAnimationFrame(d)))")


def at_point(p, x, y):
    """What part of the drawing is under a point of the window."""
    return p.evaluate("""([x,y])=>{const r=document.querySelector('#stage').getBoundingClientRect(),v=document.querySelector('#stage svg').viewBox.baseVal;
        return [v.x+(x-r.left)/r.width*v.width, v.y+(y-r.top)/r.height*v.height];}""", [x, y])


def pinched(p, where):
    """The IDE hands in a pinch as many small factors; the same two fingers send wheel steps as well."""
    p.locator('#stage').focus()
    p.keyboard.press('f')
    settled(p)
    b = p.locator('#stage').bounding_box()
    x, y = b['x'] + b['width'] * 0.3, b['y'] + b['height'] * 0.4   # not the middle
    z, under = zoom_real(p), at_point(p, x, y)
    pinch(p, [1.1, 1.05, 1.2], x, y)
    want, got = z * 1.1 * 1.05 * 1.2, zoom_real(p)
    check(abs(got - want) < want * 0.01, '%s: a pinch zooms by all its steps together (%.1f%% -> %.1f%%, expected %.1f%%)' % (where, z, got, want))
    now = at_point(p, x, y)
    check(abs(now[0] - under[0]) < 1.5 and abs(now[1] - under[1]) < 1.5, '%s: around the fingers, not the middle (%s -> %s)' % (where, under, now))
    check(zoom_shown(p) == '%d%%' % round(got), '%s: and the zoom bar says so (%s, really %.1f%%)' % (where, zoom_shown(p), got))
    before = zoom_real(p)
    p.evaluate("""([x,y])=>{window.FlowLens.pinch(1.0001,x,y);document.querySelector('#stage').dispatchEvent(
        new WheelEvent('wheel',{deltaY:-300,clientX:x,clientY:y,bubbles:true,cancelable:true}));}""", [x, y])
    pinch(p, [], x, y)
    check(abs(zoom_real(p) - before) < before * 0.01, '%s: the wheel steps of the same fingers don\'t zoom on top (%.1f%% -> %.1f%%)' % (where, before, zoom_real(p)))
    p.wait_for_timeout(400)
    p.mouse.move(x, y)
    p.mouse.wheel(0, -300)
    settled(p)
    check(zoom_real(p) > before * 1.2, '%s: after the pinch the wheel zooms again (%.1f%% -> %.1f%%)' % (where, before, zoom_real(p)))
    pinch(p, [1.5] * 40, x, y)
    check(abs(zoom_real(p) - 800) < 1, '%s: a pinch stops at 800%% (%.1f%%)' % (where, zoom_real(p)))
    pinch(p, [0.5], x, y)
    check(abs(zoom_real(p) - 400) < 1, '%s: and turning round counts at once, not after what was too much (%.1f%%)' % (where, zoom_real(p)))
    pinch(p, [0.5] * 40, x, y)
    check(abs(zoom_real(p) - 2) < 0.1, '%s: inwards it stops at 2%% (%.2f%%)' % (where, zoom_real(p)))
    pinch(p, [50], x, y)
    before = view(p)
    pinch(p, [0, -1, float('nan')], x, y)
    p.evaluate("()=>{window.FlowLens.pinch(Infinity,5,5);window.FlowLens.pinch();}")
    pinch(p, [], x, y)
    check(view(p) == before, '%s: a factor that is no zoom changes nothing (%s -> %s)' % (where, before, view(p)))


def embedded(p, where):
    """The checks shared by the served page and the standalone file the plugin carries."""
    hidden = [sel for sel in EMBED_HIDDEN if p.locator(sel).count() and any(p.locator(sel).nth(i).is_visible() for i in range(p.locator(sel).count()))]
    check(hidden == [], '%s: no text pane, samples, files, page theme button or site strip (%s still shows)' % (where, hidden))
    kept = [sel for sel in EMBED_KEPT if not p.locator(sel).is_visible()]
    check(kept == [], '%s: style, steps, SVG/PNG, find, map and numbers stay (%s missing)' % (where, kept))
    check(badges(p) == [] and p.locator('#empty').is_visible() and 'Paste' not in p.locator('#empty').inner_text(),
          '%s: it opens empty, not with a sample or the last diagram, and asks for no pasting (%r)' % (where, p.locator('#empty').inner_text()))
    check(p.evaluate("()=>document.documentElement.getAttribute('data-theme')") == 'dark', '%s: &theme=dark from the plugin wins over the device' % where)

    fl_load(p, RB_FLOW)
    check(drawn_boxes(p) == ['ep', 'n1', 'n2', 'n3', 'n4', 'n5', 'n6'], '%s: FlowLens.load draws the plugin\'s flowchart (%s)' % (where, drawn_boxes(p)))
    check(len(badges(p)) == 6, '%s: with its 6 arrows numbered (%d)' % (where, len(badges(p))))
    own = {n: fills(p, n) for n in ('n1', 'n3', 'n4', 'n6')}
    want = {'n1': 'rgb(252, 225, 222)', 'n3': 'rgb(255, 239, 209)', 'n4': 'rgb(220, 243, 226)', 'n6': 'rgb(236, 239, 243)'}
    check(all(want[n] in own[n] for n in want), '%s: the change colours stay, not role colours (%s)' % (where, own))
    check(p.evaluate("()=>localStorage.getItem('flowlens.src')") is None, '%s: the plugin\'s diagram is not saved as the page\'s last one' % where)

    check(p.evaluate("()=>window.FlowLens.select('n4')") is True, '%s: select() says it found the box' % where)
    check('n4' in lit(p)['nodes'] and p.locator('#stage svg [data-fl-node="n4"].fl-sel').count() > 0, '%s: and lights it (%s)' % (where, lit(p)))
    check(not p.locator('#panel').is_visible(), '%s: without opening the Steps pane over the drawing' % where)
    check(p.evaluate("()=>window.FlowLens.select('nope')") is False, '%s: an unknown box is refused' % where)
    p.evaluate('()=>window.FlowLens.select(null)')
    check(lit(p)['nodes'] == [], '%s: select(null) clears it' % where)

    p.evaluate('()=>{window.opened=[];window.FlowLens.onOpen(x=>window.opened.push(x));}')
    p.locator('#stage svg [data-fl-node="n4"]').first.dblclick()
    check(p.evaluate('()=>window.opened') == [{'kind': 'node', 'id': 'n4'}], '%s: a double-click on a box tells the plugin which (%s)' % (where, p.evaluate('()=>window.opened')))
    x, y = edge_point(p, 'L_n2_n4_0')
    p.mouse.dblclick(x, y)
    check(p.evaluate('()=>window.opened.slice(1)') == [{'kind': 'edge', 'id': 'L_n2_n4_0', 'from': 'n2', 'to': 'n4'}],
          '%s: and on an arrow, with its two ends (%s)' % (where, p.evaluate('()=>window.opened.slice(1)')))
    check(not p.locator('#panel').is_visible(), '%s: a click lights the paths but leaves the Steps pane shut, so the drawing stays put' % where)
    p.locator('#panelBtn').click()
    check(p.locator('#panel').is_visible(), '%s: the Steps button opens it' % where)
    p.locator('#stage svg [data-fl-node="n3"]').first.dblclick()
    check(p.evaluate('()=>window.opened.slice(2)') == [{'kind': 'node', 'id': 'n3'}] and p.locator('#panel').is_visible(),
          '%s: and with it open a double-click still reaches the plugin (%s)' % (where, p.evaluate('()=>window.opened.slice(2)')))
    p.locator('#panelBtn').click()
    p.evaluate('()=>window.FlowLens.onOpen(()=>{throw new Error("plugin failed")})')
    p.locator('#stage svg [data-fl-node="n5"]').first.dblclick()
    check(p.locator('#stage svg [data-fl-node="n5"]').count() > 0, '%s: a failing plugin callback doesn\'t break the page' % where)

    p.evaluate('()=>window.FlowLens.select(null)')
    p.evaluate('()=>{window.walked=[];window.FlowLens.onWalk(x=>window.walked.push(x));}')
    node_click(p, 'ep')
    p.keyboard.press('ArrowRight')
    p.keyboard.press('ArrowRight')
    w = p.evaluate('()=>window.walked')
    check(len(w) == 2 and w[0]['kind'] == 'edge' and w[0]['id'] == 'L_ep_n1_0' and (w[0]['from'], w[0]['to'], w[0]['step']) == ('ep', 'n1', 1)
          and (w[1]['to'], w[1]['step']) == ('n2', 2) and w[0]['of'] >= 3, '%s: each step of a walk tells the plugin where it is (%s)' % (where, w))
    p.keyboard.press('Escape')
    p.keyboard.press('Escape')

    p.keyboard.press('+')
    p.keyboard.press('+')
    settled(p)
    before = view(p)
    fl_load(p, RB_FLOW.replace('Added"]', 'Added "]'), keep=True)
    check(view(p) == before, '%s: a redraw of the same flow keeps the view (%s, %s)' % (where, before, view(p)))
    fl_load(p, RB_FLOW)
    settled(p)
    check(view(p) != before, '%s: a new diagram is fitted again' % where)

    fl_load(p, RB_SEQ)
    ids = seq_ids(p)
    check(len(ids) == 6, '%s: the plugin\'s sequence draws its 6 messages (%s)' % (where, ids))
    if len(ids) == 6:
        p.evaluate('()=>{window.opened=[];window.FlowLens.onOpen(x=>window.opened.push(x));}')
        p.locator('#stage svg .fl-msg[data-fl-edge="%s"]' % ids[4]).first.dblclick()
        check(p.evaluate('()=>window.opened') == [{'kind': 'message', 'index': 5, 'from': 'p2', 'to': 'p3'}],
              '%s: a double-click on message 5 says message 5, as written in the text (%s)' % (where, p.evaluate('()=>window.opened')))
        check(p.evaluate('()=>window.FlowLens.select({message:5})') is True, '%s: select({message:5}) finds it' % where)
        p.evaluate('()=>{window.walked=[];}')
        p.keyboard.press('ArrowRight')
        w = p.evaluate('()=>window.walked')
        check(len(w) == 1 and (w[0]['kind'], w[0]['index'], w[0]['from'], w[0]['to'], w[0]['step']) == ('message', 6, 'p2', 'p4', 6),
              '%s: walking on from it reports message 6 (%s)' % (where, w))
        check(p.evaluate('()=>window.FlowLens.select({message:9})') is False, '%s: a message that isn\'t there is refused' % where)

    fl_load(p, RB_FLOW)
    settled(p)
    typed_zoom(p, where)
    fl_load(p, RB_FLOW)
    settled(p)
    pinched(p, where)

    p.evaluate("()=>window.FlowLens.theme('light')")
    check(p.evaluate("()=>document.documentElement.getAttribute('data-theme')") == 'light', '%s: theme() follows the IDE\'s theme' % where)
    check(p.evaluate("()=>localStorage.getItem('flowlens.theme')") is None, '%s: without saving it as the page\'s own choice' % where)
    fl_load(p, '')
    check(p.locator('#empty').is_visible() and badges(p) == [], '%s: an empty diagram clears the drawing' % where)
    pinch(p, [1.2], 50, 50)   # nothing to zoom: s.clean() reports an error of the page


def embed(browser, base):
    """?embed=1 is how Review Buddy shows Flow Lens inside IntelliJ: the plugin hands it each diagram through
    window.FlowLens, and hears about double-clicks and walk steps so it can open the code. The public page is unchanged."""
    s = Session(browser, base, viewport=(640, 720))   # about a tool window's size
    try:
        s.page.goto(s.base + PAGE + '?embed=1&theme=dark')
        s.page.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
        embedded(s.page, 'served')
        over = s.page.evaluate('()=>document.documentElement.scrollWidth-window.innerWidth')
        check(over <= 0, 'no sideways scroll at 640 px (%d px over)' % over)
        s.clean()
    finally:
        s.close()

    # without ?embed=1 nothing of it shows, and the plugin's fallback (a normal browser) can hand a diagram in
    s = Session(browser, base, init='window.FLOW_LENS_SOURCE = %s;' % json.dumps(RB_FLOW))
    try:
        s.open()
        p = s.page
        check(p.locator('#editor').is_visible() and p.locator('#sampleSel').is_visible(), 'the normal page still has its text and samples')
        check(drawn_boxes(p) == ['ep', 'n1', 'n2', 'n3', 'n4', 'n5', 'n6'] and p.locator('#src').input_value() == RB_FLOW,
              'window.FLOW_LENS_SOURCE opens that diagram, text and all (%s)' % drawn_boxes(p))
        s.clean()
    finally:
        s.close()

    # the standalone file is what the plugin carries: the same, opened from disk
    tmp = tempfile.mkdtemp()
    out = os.path.join(tmp, 'web', 'flow-lens.html')
    try:
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'tools', 'standalone-flow-lens.py'), out], capture_output=True, text=True)
        if not check(r.returncode == 0, 'the standalone file is written (%s)' % (r.stdout + r.stderr).strip()[-200:]):
            return
        s = Session(browser, None, viewport=(640, 720))
        try:
            s.page.goto(pathlib.Path(out).as_uri() + '?embed=1&theme=dark')
            s.page.wait_for_function("()=>+document.documentElement.dataset.flRenders>0", timeout=60000)
            embedded(s.page, 'standalone')
            check(s.blocked == [], 'standalone: it asked for nothing outside the file (%s)' % s.blocked[:3])
            check(s.errors == [], 'standalone: no page errors (%s)' % s.errors[:3])
        finally:
            s.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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
                lg = p.locator('#flLogo').bounding_box()
                check(lg and lg['width'] >= 24 and lg['height'] >= 24 and lg['y'] >= 0,
                      'the logo shows in the header at %d px, %s (%s)' % (w, scheme, lg and int(lg['width'])))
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
    BLOCK = ("Storage.prototype.getItem=function(){throw new Error('blocked')};Storage.prototype.setItem=function(){throw new Error('blocked')};"
             "IDBFactory.prototype.open=function(){throw new Error('blocked')};")
    httpd, base = serve(DOCS)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome', headless=not HEADED)
            for name, fn, kw in (('numbering', numbering, {}), ('own numbers', own_numbers, {}), ('own or not', own_or_not, {}), ('number order', number_order, {}),
                                 ('tracing', tracing, {}), ('awkward syntax', hard, {}),
                                 ('styling', styling, {}), ('export', exporting, {}), ('input', inputs, {}),
                                 ('folder', folder, {}), ('tracing backwards', upstream, {}),
                                 ('just this', just_this, {}), ('picking arrows', picking, {}),
                                 ('find', finding, {}), ('copy', copying, {}), ('live files', live, {'init': PICK_STUB}),
                                 ('live editor look', live_look, {}), ('live editor look, dark', live_look_dark, {'scheme': 'dark'}),
                                 ('panes', panes, {}),
                                 ('other diagram types', other_types, {}), ('opens whole', opens_whole, {}),
                                 ('sequence', sequences, {}), ('sequence syntax', sequence_syntax, {}),
                                 ('show only part', focusing, {}), ('walk a path', walking, {}), ('big drawings', readable, {}),
                                 ('big diagram', big, {}), ('reduced motion', motion, {'motion': 'reduce'}),
                                 ('storage blocked', no_storage, {'init': BLOCK}), ('strip', strip, {})):
                s = Session(browser, base, **kw)
                try:
                    run_section(name, fn, s)
                finally:
                    s.close()
            run_section('fit and zoom', fitting, browser, base)
            run_section('typed zoom', typing_zoom, browser, base)
            run_section('big drawings on a phone', readable_phone, browser, base)
            run_section('sequence on a phone', sequence_phone, browser, base)
            run_section('from disk', from_disk, browser)
            run_section('standalone', standalone, browser)
            run_section('embed', embed, browser, base)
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
