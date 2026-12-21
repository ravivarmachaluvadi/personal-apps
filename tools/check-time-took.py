"""Time Took checker: drives the page in headless Chrome, as a phone and a laptop sharing one fake Google Drive.

  python -I tools/check-time-took.py            # docs/time-took.html (built), then site/time-took.html
  python -I tools/check-time-took.py --headed   # watch it
  python -I tools/check-time-took.py --only=timer,legs

Nothing here can reach the real Google Drive: sign-in and Drive are the fakes from check-drop-tray.py (imported,
not copied), and every other outside request is aborted. Time stands still until the checker moves it
(Playwright's fake clock, as in check-spine-bell.py): a long wait is a jump, which fires each due timer once,
like a phone that slept through it. Headless Chrome plays no sound, so "it rang" is checked as "oscillators
were started", and the screen-awake lock is a stub that counts what the page asks for.

Exit code 0 means every check passed; each failure is printed with the section it came from.
"""
import datetime, importlib.util, json, math, os, re, sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('check_drop_tray', os.path.join(ROOT, 'tools', 'check-drop-tray.py'))
dt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dt)
dt.PAGE, dt.DOC = 'time-took.html', 'time-took.json'
check, run_section, wait_until, nap, ratio = dt.check, dt.run_section, dt.wait_until, dt.nap, dt.ratio

HEADED = '--headed' in sys.argv
T0 = datetime.datetime(2026, 12, 20, 7, 0, 0)   # a Sunday morning, so nothing below crosses midnight
TODAY = '2026-12-20'
MIN = 60000
UNDO_MS = 6000
TONES_PER_CHIME = 8   # four notes, two oscillators each

# counts tones and vibrations (headless Chrome plays nothing) and stubs the screen-awake lock
INIT = """(()=>{window.__tones=0;window.__buzz=0;window.__srcs=0;var C=window.AudioContext||window.webkitAudioContext;
  if(C){var o=C.prototype.createOscillator;C.prototype.createOscillator=function(){window.__tones++;return o.apply(this,arguments);};
    var bs=C.prototype.createBufferSource;C.prototype.createBufferSource=function(){window.__srcs++;return bs.apply(this,arguments);};}
  Object.defineProperty(navigator,'vibrate',{value:function(){window.__buzz++;return true;},configurable:true});
  window.__wl={requests:0,active:0};
  Object.defineProperty(navigator,'wakeLock',{configurable:true,value:{request:function(){window.__wl.requests++;window.__wl.active++;
    var l={released:false,release:function(){if(!l.released){l.released=true;window.__wl.active--;}return Promise.resolve();},addEventListener:function(){}};
    return Promise.resolve(l);}}});})()"""
# Safari's audio session (iPhone): present only where a test asks for it
AUDIO_SESSION = "Object.defineProperty(navigator,'audioSession',{configurable:true,value:{type:'auto'}});"
# iPhone's sound put to sleep: the context reports "suspended" until window.__block is cleared (a tap that worked)
AUDIO_ASLEEP = """(()=>{window.__block=true;var P=(window.BaseAudioContext||window.AudioContext).prototype,d=Object.getOwnPropertyDescriptor(P,'state');
  Object.defineProperty(P,'state',{configurable:true,get:function(){return window.__block?'suspended':d.get.call(this);}});})()"""


def ms(d):
    return int(d.timestamp() * 1000)


def js_round(x):
    return int(math.floor(x + 0.5))


def median(xs):
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def ring_min(typ):
    """the page's sum: the ring goes off at the usual time, rounded to the minute"""
    return max(1, js_round(typ))


def fmt_min(m):
    m = js_round(m)
    if m < 1:
        return '<1 min'
    if m < 60:
        return '%d min' % m
    return '%d h %d min' % (m // 60, m % 60) if m % 60 else '%d h' % (m // 60)


class S(dt.Session):
    """One device. paused=True puts it on a fake clock that stands at T0 until the checker moves it."""

    def __init__(self, browser, base, fake, viewport=(1280, 900), paused=True, audio_session=False, asleep=False):
        dt.Session.__init__(self, browser, base, fake, viewport=viewport)
        self.ctx.add_init_script(INIT)
        if audio_session:
            self.ctx.add_init_script(AUDIO_SESSION)
        if asleep:
            self.ctx.add_init_script(AUDIO_ASLEEP)
        if paused:
            self.page.clock.install(time=T0 - datetime.timedelta(seconds=5))
            self.page.clock.pause_at(T0)

    def open(self):
        self.page.goto(self.base + dt.PAGE)
        self.page.locator('#starts').wait_for(state='attached')

    def reload(self):
        self.page.reload()
        self.page.locator('#starts').wait_for(state='attached')

    def jump(self, n):
        """moves the clock forward n ms, firing each due timer at most once"""
        self.page.clock.fast_forward(n)

    def run(self, n):
        """plays every timer in the next n ms"""
        self.page.clock.run_for(n)

    def now(self):
        return self.page.evaluate('Date.now()')

    def hash(self):
        return self.page.evaluate('location.hash')

    def go(self, h=''):
        self.page.evaluate('(h)=>{location.hash=h;}', h)
        nap(100)

    def tones(self):
        return self.page.evaluate('window.__tones')

    def wl(self):
        return self.page.evaluate('window.__wl')

    def audio(self):
        return self.page.evaluate('window.TimeTook.audio()')

    def items(self, kind=None, deleted=False):
        its = self.page.evaluate('window.TimeTook.items()')
        return [i for i in its.values() if i and (deleted or not i.get('deleted')) and (kind is None or i.get('kind') == kind)]

    def act_named(self, name):
        got = [a for a in self.items('activity') if a.get('name') == name]
        return got[0] if got else None

    def runs_of(self, name):
        a = self.act_named(name)
        return [r for r in self.items('run') if a and r.get('activityId') == a['id']]

    def starts(self):
        return self.page.eval_on_selector_all('#starts button.start', """els=>els.map(e=>({id:e.dataset.id,
            name:(e.querySelector('.sname')||{}).textContent||'',sub:(e.querySelector('.ssub')||{}).textContent||''}))""")

    def start(self, name):
        p = self.page
        before = len(self.cards())
        p.locator('#starts button.start', has=p.locator('.sname', has_text=name)).first.click()
        wait_until(lambda: len(self.cards()) > before, 3)
        nap(60)
        got = [c for c in self.cards() if c['name'] == name]
        return got[-1]['id'] if got else None

    def cards(self):
        return self.page.eval_on_selector_all('#running .run', """els=>els.map(e=>({id:e.dataset.id,
            name:(e.querySelector('.rname')||{}).textContent||'',elapsed:(e.querySelector('.elapsed')||{}).textContent||'',
            since:(e.querySelector('.since')||{}).textContent||'',left:(e.querySelector('.cd:not([hidden]) .left')||{}).textContent||'',
            ringOn:!!(e.querySelector('.ringOn')||{}).checked,ringMin:(e.querySelector('.ringMin')||{}).value||'',
            basis:(e.querySelector('.ringBasis')||{}).textContent||'',ringState:(e.querySelector('.ringState')||{}).textContent||'',
            legnow:(e.querySelector('.legnow')||{}).textContent||'',legLabel:(e.querySelector('.leglabel')||{}).value||'',
            legHead:(e.querySelector('.nexthead')||{}).textContent||'',
            pred:[...e.querySelectorAll('.nextlegs .leg.pred')].map(b=>({mode:b.dataset.mode,label:b.dataset.label||''})),
            rows:[...e.querySelectorAll('.frow')].map(r=>({k:r.querySelector('.fk').value,v:r.querySelector('.fv').value,
              chips:[...r.querySelectorAll('.vchip')].map(c=>c.dataset.v)}))}))""")

    def card(self, rid):
        return [c for c in self.cards() if c['id'] == rid][0]

    def card_loc(self, rid):
        return self.page.locator('#running .run[data-id="%s"]' % rid)

    def more(self, root):
        """opens a running card's fold ('Started 7:00 am · details'), as a person would, if it is closed"""
        d = root.locator('details.more')
        if d.count() and not d.first.evaluate('d=>d.open'):
            d.first.locator('summary').click()
            nap(40)

    def click_in(self, rid, sel):
        if 'earlier' in sel or 'startAt' in sel:
            self.more(self.card_loc(rid))
        self.card_loc(rid).locator(sel).first.click()
        nap(60)

    @staticmethod
    def _set_field(root, key, value):
        """types into the value box of the row whose key is key (a new row if there is none), then leaves it"""
        S.more(None, root)
        rows = root.locator('.frow')
        for i in range(rows.count()):
            r = rows.nth(i)
            if r.locator('.fk').input_value() == key:
                r.locator('.fv').fill(value)
                r.locator('.fv').dispatch_event('change')
                return
        root.locator('[data-act="addf"]').first.click()
        r = root.locator('.frow').last
        r.locator('.fk').fill(key)
        r.locator('.fk').dispatch_event('change')
        r = root.locator('.frow').last
        r.locator('.fv').fill(value)
        r.locator('.fv').dispatch_event('change')

    def set_field(self, rid, key, value):
        self._set_field(self.card_loc(rid), key, value)
        nap(60)

    def form_set_field(self, key, value):
        self._set_field(self.page.locator('#fFields'), key, value)
        nap(60)

    def chip(self, root, key, v):
        self.more(root)
        rows = root.locator('.frow')
        for i in range(rows.count()):
            r = rows.nth(i)
            if r.locator('.fk').input_value() == key:
                r.locator('.vchip[data-v="%s"]' % v).click()
                nap(60)
                return True
        return False

    def form_rows(self):
        return self.page.eval_on_selector_all('#fFields .frow', """els=>els.map(r=>({k:r.querySelector('.fk').value,v:r.querySelector('.fv').value,
            chips:[...r.querySelectorAll('.vchip')].map(c=>c.dataset.v)}))""")

    def form_legs(self):
        return self.page.eval_on_selector_all('#fLegs .lrow', """els=>els.map(r=>({mode:r.querySelector('.lmode').value,
            label:r.querySelector('.llabel').value,mins:r.querySelector('.lmins').value}))""")

    def ring_bar(self):
        return self.page.evaluate("(()=>{var b=document.querySelector('#ringBar');return b&&!b.hidden?b.textContent:'';})()")

    def open_settings(self):
        if not self.page.evaluate("document.querySelector('#settings').open"):
            self.page.locator('#settings summary').click()

    def import_backup(self, data):
        self.open_settings()
        self.page.set_input_files('#importFile', files=[{'name': 'b.json', 'mimeType': 'application/json', 'buffer': data}])
        wait_until(lambda: len(self.items('run')) > 0, 4)
        nap(80)

    def tab(self, which):
        self.page.locator({'now': '#tabNow', 'log': '#tabLog', 'insights': '#tabIns'}[which]).click()
        nap(80)

    def view(self):
        return self.page.evaluate("""(()=>{for(const v of ['nowView','logView','insView','formView']){const e=document.getElementById(v);if(e&&!e.hidden)return v;}return '';})()""")

    def toast(self):
        return self.page.evaluate("(function(){var t=document.querySelector('#toast');return t&&!t.hidden?t.textContent:'';})()")

    def fits(self, what, w):
        nap(120)
        sw = self.page.evaluate('document.documentElement.scrollWidth')
        check(sw <= w, '%s fits %d px without sideways scroll (%d)' % (what, w, sw))


# ------------------------------------------------------------------ a known history, as a backup file
def leg_runs(start, legs):
    """legs = [(mode, label, minutes)], timed live: each leg carries the moment it began"""
    t, out = start, []
    for mode, label, m in legs:
        out.append({'mode': mode, 'label': label, 'at': t})
        t += m * MIN
    return out, t


def sample_items():
    made = ms(datetime.datetime(2026, 12, 1, 9, 0))
    it = {
        'a_milk': {'id': 'a_milk', 'kind': 'activity', 'name': 'Warm milk', 'trip': False, 'keys': ['Quantity', 'Stove'],
                   'endKeys': ['Outcome'], 'createdAt': made, 'updatedAt': made},
        'a_com': {'id': 'a_com', 'kind': 'activity', 'name': 'Home → Office', 'trip': True, 'keys': [], 'endKeys': [],
                  'createdAt': made, 'updatedAt': made},
    }
    milk = [('r1', 10, 7, 'small', 26, 'boiled over'), ('r2', 11, 7, 'small', 28, ''), ('r3', 12, 7, 'small', 24, ''),
            ('r4', 13, 21, 'big', 18, ''), ('r5', 14, 21, 'big', 20, '')]
    for rid, day, hour, stove, m, outcome in milk:
        s = ms(datetime.datetime(2026, 12, day, hour, 0))
        f = [{'k': 'Quantity', 'v': '1 L'}, {'k': 'Stove', 'v': stove}]
        if outcome:
            f.append({'k': 'Outcome', 'v': outcome})
        it[rid] = {'id': rid, 'kind': 'run', 'activityId': 'a_milk', 'start': s, 'end': s + m * MIN, 'mins': None,
                   'day': '2026-12-%02d' % day, 'fields': f, 'legs': [], 'note': '', 'createdAt': s, 'updatedAt': s + m * MIN}
    trips = [('c1', 10, [('walk', '', 8), ('wait', '', 6), ('bus', '500D', 32), ('walk', '', 5)]),
             ('c2', 11, [('walk', '', 7), ('wait', '', 10), ('bus', '500D', 30), ('walk', '', 6)]),
             ('c3', 12, [('walk', '', 8), ('wait', '', 4), ('bus', '500D', 34), ('walk', '', 5)])]
    for rid, day, legs in trips:
        s = ms(datetime.datetime(2026, 12, day, 8, 30))
        lg, end = leg_runs(s, legs)
        it[rid] = {'id': rid, 'kind': 'run', 'activityId': 'a_com', 'start': s, 'end': end, 'mins': None,
                   'day': '2026-12-%02d' % day, 'fields': [], 'legs': lg, 'note': '', 'createdAt': s, 'updatedAt': end}
    # typed in afterwards, minutes only: the total is the sum of its legs
    it['c4'] = {'id': 'c4', 'kind': 'run', 'activityId': 'a_com', 'start': None, 'end': None, 'mins': None, 'day': '2026-12-13',
                'fields': [], 'legs': [{'mode': 'walk', 'label': '', 'mins': 10}, {'mode': 'metro', 'label': 'Purple', 'mins': 25},
                                       {'mode': 'walk', 'label': '', 'mins': 9}], 'note': '', 'createdAt': made, 'updatedAt': made}
    return it


def sample_backup():
    return json.dumps({'format': 'time-took', 'v': 1, 'items': sample_items()}).encode()


MILK = {'r1': 26, 'r2': 28, 'r3': 24, 'r4': 18, 'r5': 20}
COM = {'c1': 51, 'c2': 53, 'c3': 51, 'c4': 44}


# ------------------------------------------------------------------ start, stop, ring, several at once
def timer(browser, base):
    s = S(browser, base, dt.FakeDrive())
    p = s.page
    try:
        def flow():
            s.open()
            check(p.locator('#examples').is_visible(), 'an empty page offers the two examples')
            check(not s.cards(), 'nothing is running')
            p.locator('.example[data-ex="milk"]').click()
            p.locator('.example[data-ex="commute"]').click()
            nap(80)
            names = [x['name'] for x in s.starts()]
            check(sorted(names) == ['Home → Office', 'Warm milk'], 'the examples make two activities: %s' % names)
            check(not p.locator('#examples').is_visible(), 'and the examples go away')
            m = s.act_named('Warm milk')
            c = s.act_named('Home → Office')
            check(m and m['keys'] == ['Quantity', 'Stove', 'Vessel'] and m['endKeys'] == ['Outcome'] and not m['trip'],
                  'Warm milk asks for Quantity, Stove, Vessel at the start and Outcome at the end: %s' % m)
            check(c and c['trip'], 'Home → Office has legs')
            check(m and m.get('keep') is None and not m.get('usual'), 'Warm milk starts with no usual time and the default Log choice')
            s.tab('insights')
            p.locator('#insPick .chip[data-id="%s"]' % m['id']).click()
            check(not p.locator('#aKeep').is_checked(), 'by default milk keeps no runs in the Log')
            p.locator('#aKeep').check()
            p.locator('#aSave').click()
            nap(60)
            check(s.act_named('Warm milk').get('keep') is True, 'switched on in Insights')
            p.locator('#insPick .chip[data-id="%s"]' % c['id']).click()
            check(p.locator('#aKeep').is_checked(), 'a trip keeps its runs by default')
            s.tab('now')

            rid = s.start('Warm milk')
            check(bool(rid), 'tapping Warm milk starts a timer at once')
            k = s.card(rid)
            check('7:00 am' in k['since'], 'it started at 7:00 am: %r' % k['since'])
            check([r['k'] for r in k['rows']] == ['Quantity', 'Stove', 'Vessel'] and not any(r['v'] for r in k['rows']),
                  'the start details are there to fill in, empty the first time: %s' % k['rows'])
            check(not k['ringOn'] and not k['ringMin'], 'no ring is offered without a past run (%s, %r)' % (k['ringOn'], k['ringMin']))
            check('first' in k['basis'].lower(), 'it says this is the first time: %r' % k['basis'])
            s.set_field(rid, 'Quantity', '1 L')
            s.set_field(rid, 'Stove', 'small')
            r = [x for x in s.items('run') if x['id'] == rid][0]
            check(r['fields'] == [{'k': 'Quantity', 'v': '1 L'}, {'k': 'Stove', 'v': 'small'}], 'the details are saved as typed: %s' % r['fields'])
            check(r['end'] is None and r['start'] == ms(T0), 'the run is open, from 7:00 am (%s)' % r['start'])

            s.jump(3 * MIN)
            check(s.card(rid)['elapsed'] == '3:00', 'three minutes later it shows 3:00: %r' % s.card(rid)['elapsed'])
            s.click_in(rid, '[data-act="earlier"][data-min="1"]')
            k = s.card(rid)
            check(k['elapsed'] == '4:00' and '6:59 am' in k['since'], 'Started earlier −1 moves the start back a minute: %r %r' % (k['elapsed'], k['since']))
            s.jump(22 * MIN)
            check(s.card(rid)['elapsed'] == '26:00', 'at 26 minutes it shows 26:00: %r' % s.card(rid)['elapsed'])
            s.click_in(rid, '[data-act="stop"]')
            check(s.hash() == '#fin=' + rid, 'Stop opens the finish form: %r' % s.hash())
            check('26 min' in p.locator('#formTitle').text_content(), 'which says it took 26 min: %r' % p.locator('#formTitle').text_content())
            rows = s.form_rows()
            check([x['k'] for x in rows] == ['Quantity', 'Stove', 'Vessel', 'Outcome'], 'it asks for the Outcome too: %s' % rows)
            r = [x for x in s.items('run') if x['id'] == rid][0]
            check(r['end'] - r['start'] == 26 * MIN, 'the stop is saved at once, 26 min after the start (%s)' % ((r['end'] or 0) - r['start']))
            s.form_set_field('Outcome', 'boiled over')
            p.locator('#fNote').fill('Left it on the small burner')
            p.locator('#fSave').click()
            nap(80)
            check(s.view() == 'nowView', 'Save goes back to Now')
            r = [x for x in s.items('run') if x['id'] == rid][0]
            check({'k': 'Outcome', 'v': 'boiled over'} in r['fields'] and r['note'] == 'Left it on the small burner', 'the outcome and note are saved: %s' % r)
            sub = [x for x in s.starts() if x['name'] == 'Warm milk'][0]['sub']
            check('26 min' in sub, 'the Warm milk button says it usually takes 26 min: %r' % sub)

            # the second time: last time's start details, and a ring a little before the usual time
            rid2 = s.start('Warm milk')
            k = s.card(rid2)
            vals = {x['k']: x['v'] for x in k['rows']}
            check(vals.get('Quantity') == '1 L' and vals.get('Stove') == 'small', 'last time\'s details are filled in: %s' % vals)
            check('Outcome' not in vals, 'but not last time\'s outcome')
            check(k['ringOn'] and k['ringMin'] == str(ring_min(26)), 'a ring at %d min is offered and on: %s %r' % (ring_min(26), k['ringOn'], k['ringMin']))
            check('26 min' in k['basis'] and '1 run' in k['basis'] and 'Stove = small' in k['basis'], 'it says what that is based on: %r' % k['basis'])
            check(s.wl()['active'] == 1, 'the screen is kept awake while a ring is set: %s' % s.wl())
            check(p.evaluate('window.__srcs') >= 2 and s.audio()['keepAlive'], 'the start tap unlocks the sound and keeps it awake: %s, %s' % (p.evaluate('window.__srcs'), s.audio()))
            n = s.tones()
            s.click_in(rid2, '[data-act="testsound"]')
            check(s.tones() - n == TONES_PER_CHIME and 'Playing the ring' in s.toast(), 'Test plays the ring once: %d tones, %r' % (s.tones() - n, s.toast()))

            rid3 = s.start('Home → Office')
            check(len(s.cards()) == 2, 'two timers run at once')
            check(not s.card(rid3)['ringOn'], 'a trip gets no ring by default')

            t0 = s.tones()
            s.jump(ring_min(26) * MIN)
            bar = s.ring_bar()
            check('Warm milk' in bar and '26 min' in bar, 'at %d min it rings: %r' % (ring_min(26), bar))
            check(s.tones() - t0 == TONES_PER_CHIME, 'one chime so far (%d tones)' % (s.tones() - t0))
            s.run(3000)
            check(s.tones() - t0 == 2 * TONES_PER_CHIME, 'and again 3 s later (%d tones)' % (s.tones() - t0))
            p.locator('#ringStop').click()
            nap(60)
            check(not s.ring_bar(), 'a tap stops the ringing')
            n = s.tones()
            s.run(6000)
            check(s.tones() == n, 'and it stays quiet')
            r = [x for x in s.items('run') if x['id'] == rid2][0]
            check(bool(r.get('rungAt')), 'the run remembers it rang, so another device will not')
            check('Rang' in s.card(rid2)['ringState'], 'the card says it rang: %r' % s.card(rid2)['ringState'])
            check(s.wl()['active'] == 0, 'with no ring left to wait for, the screen may sleep again: %s' % s.wl())
            check(not s.audio()['keepAlive'], 'and the sound is no longer kept awake')
            check('No sound?' not in p.locator('#ringText').text_content(), 'awake sound: the bar never says it is blocked')

            s.click_in(rid2, '[data-act="stop"]')
            p.locator('#fCancel').click()
            nap(80)
            check(s.view() == 'nowView' and rid2 not in [x['id'] for x in s.cards()], 'Later leaves the run finished and goes back to Now')
            sub = [x for x in s.starts() if x['name'] == 'Warm milk'][0]['sub']
            exp = fmt_min(median([26, ring_min(26) + 0.15]))
            check(exp in sub, 'two runs, usually %s: %r' % (exp, sub))

            s.click_in(rid3, '[data-act="discard"]')
            check(rid3 not in [x['id'] for x in s.cards()], 'Discard takes the trip off at once')
            check('Undo' in s.toast(), 'with an Undo: %r' % s.toast())
            p.locator('#toastAct').click()
            nap(60)
            check(rid3 in [x['id'] for x in s.cards()], 'Undo brings it back')
            s.click_in(rid3, '[data-act="discard"]')
            s.run(UNDO_MS + 500)
            gone = [x for x in s.items('run', deleted=True) if x['id'] == rid3]
            check(gone and gone[0].get('deleted'), 'and after the Undo time it is deleted for good (%s)' % gone)

            rid4 = s.start('Warm milk')
            s.jump(2 * MIN)
            s.reload()
            k = [x for x in s.cards() if x['id'] == rid4]
            check(k and k[0]['elapsed'] == '2:00', 'a running timer survives a reload: %s' % k)
            check(len(s.runs_of('Warm milk')) == 3, 'everything else is still there after a reload')
        run_section('timer', flow)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ the ring follows the details; coming back late
def late(browser, base):
    s = S(browser, base, dt.FakeDrive())
    p = s.page
    try:
        def flow():
            s.open()
            check(not p.locator('#silentRow').is_visible(), 'Ring on silent is hidden where the browser has no audio session')
            s.import_backup(sample_backup())
            rid = s.start('Warm milk')
            k = s.card(rid)
            vals = {x['k']: x['v'] for x in k['rows']}
            check(vals == {'Quantity': '1 L', 'Stove': 'big'}, 'the last run\'s details are filled in: %s' % vals)
            typ = median([18, 20])
            check(k['ringMin'] == str(ring_min(typ)) and '2 runs' in k['basis'] and 'Stove = big' in k['basis'],
                  'big stove: ring at %d, based on 2 runs: %r %r' % (ring_min(typ), k['ringMin'], k['basis']))
            stove = [x for x in k['rows'] if x['k'] == 'Stove'][0]
            check(stove['chips'] == ['small'], 'the Stove row offers the other value it has had: %s' % stove['chips'])
            s.chip(s.card_loc(rid), 'Stove', 'small')
            k = s.card(rid)
            check(k['ringMin'] == str(ring_min(26)) and '3 runs' in k['basis'], 'small stove: the ring moves to %d: %r %r' % (ring_min(26), k['ringMin'], k['basis']))
            loc = s.card_loc(rid).locator('.ringMin')
            loc.fill('10')
            loc.dispatch_event('change')
            nap(60)
            s.chip(s.card_loc(rid), 'Stove', 'big')
            check(s.card(rid)['ringMin'] == '10', 'a ring time typed by hand stays when the details change: %r' % s.card(rid)['ringMin'])
            t0 = s.tones()
            s.jump(30 * MIN)
            check(s.tones() == t0 and not s.ring_bar(), 'coming back 20 min after the ring time: no ring')
            check('passed' in s.card(rid)['ringState'].lower(), 'the card says the ring time passed: %r' % s.card(rid)['ringState'])
            s.click_in(rid, '[data-act="discard"]')
            s.run(UNDO_MS + 500)

            rid = s.start('Warm milk')
            check(s.card(rid)['ringMin'] == str(ring_min(median([18, 20]))), 'a discarded run teaches nothing: %r' % s.card(rid)['ringMin'])
            s.jump((ring_min(median([18, 20])) + 1) * MIN)
            check(s.tones() > t0 and s.ring_bar(), 'coming back 1 min after the ring time: it still rings')
            check('19 min, its usual time. It is 20 min now.' in s.ring_bar(), 'and says the ring time and how late it is: %r' % s.ring_bar())
            p.locator('#ringStop').click()
            s.click_in(rid, '[data-act="discard"]')
            s.run(UNDO_MS + 500)

            # a running timer with its ring switched off neither rings nor keeps the screen on
            rid = s.start('Warm milk')
            s.card_loc(rid).locator('.ringOn').uncheck()
            nap(60)
            check(s.wl()['active'] == 0, 'ring off: the screen may sleep')
            t0 = s.tones()
            s.jump(25 * MIN)
            check(s.tones() == t0 and not s.ring_bar(), 'ring off: nothing rings')
            a = s.act_named('Warm milk')
            check(a.get('ring') is False, 'and Warm milk remembers the ring was switched off: %s' % a.get('ring'))
            s.click_in(rid, '[data-act="discard"]')
            s.run(UNDO_MS + 500)
            rid = s.start('Warm milk')
            check(not s.card(rid)['ringOn'], 'so the next run starts with it off')
        run_section('ring', flow)
        s.report()
    finally:
        s.close()

    s = S(browser, base, dt.FakeDrive(), audio_session=True)
    p = s.page
    try:
        def flow2():
            s.open()
            s.open_settings()
            check(p.locator('#silentRow').is_visible(), 'Ring on silent shows where there is an audio session (iPhone Safari)')
            check(p.locator('#silentRing').is_checked(), 'and is on by default')
            s.import_backup(sample_backup())
            s.start('Warm milk')
            check(p.evaluate('navigator.audioSession.type') == 'playback', 'starting a timer with a ring asks for the playback session')
            p.locator('#silentRing').uncheck()
            nap(60)
            check(p.evaluate('navigator.audioSession.type') == 'auto', 'switching it off gives the session back')
            check(s.ls('timetook.silentRing') == 'off', 'kept on this device')
        run_section('ring on silent', flow2)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ a fixed usual time, and runs kept or not
def usual(browser, base):
    s = S(browser, base, dt.FakeDrive())
    p = s.page
    try:
        def flow():
            s.open()
            p.locator('#newBtn').click()
            check(not p.locator('#nKeep').is_checked(), 'a new activity keeps no runs by default')
            p.locator('#nTrip').check()
            check(p.locator('#nKeep').is_checked(), 'ticking "has parts" ticks keeping runs too')
            p.locator('#nTrip').uncheck()
            check(not p.locator('#nKeep').is_checked(), 'and unticking it unticks it')
            p.locator('#nName').fill('Boil eggs')
            p.locator('#nUsual').fill('12')
            p.locator('#nStart').click()
            nap(80)
            a = s.act_named('Boil eggs')
            check(a and a.get('usual') == 12 and not a.get('keep'), 'saved with a usual time of 12 min, keeping no runs: %s' % a)
            k = s.cards()[0] if s.cards() else {}
            rid = k.get('id')
            check(k.get('ringOn') and k.get('ringMin') == '12', 'the ring is pre-filled with the usual time and on: %s %r' % (k.get('ringOn'), k.get('ringMin')))
            check('usual time: 12 min' in k.get('basis', '').lower(), 'and says so: %r' % k.get('basis'))
            mk = s.card_loc(rid).locator('.mkUsual')
            check(not mk.is_visible(), 'no "make it the usual" while the ring is the usual')
            sub = [x for x in s.starts() if x['name'] == 'Boil eggs'][0]['sub']
            check('usual 12 min' in sub, 'the start button shows the usual time: %r' % sub)
            loc = s.card_loc(rid).locator('.ringMin')
            loc.fill('14')
            loc.dispatch_event('change')
            nap(60)
            check(mk.is_visible() and '14 min' in mk.text_content(), 'a changed ring offers to become the usual: %r' % (mk.text_content() if mk.count() else ''))
            mk.click()
            nap(60)
            check(s.act_named('Boil eggs').get('usual') == 14, 'one tap makes 14 min the usual')
            check(not s.card_loc(rid).locator('.mkUsual').is_visible(), 'and the offer goes')
            s.jump(14 * MIN)
            check('Boil eggs' in s.ring_bar(), 'it rings exactly at the usual time, 14 min')
            p.locator('#ringStop').click()
            s.click_in(rid, '[data-act="stop"]')
            check(s.view() == 'nowView' and not s.hash().startswith('#fin'), 'Stop on an activity that keeps no runs stays on Now: %r' % s.hash())
            check('Not kept' in s.toast() and 'Keep it' in s.toast(), 'and says it was not kept, with Keep it: %r' % s.toast())
            check(not [r for r in s.runs_of('Boil eggs')], 'nothing is saved')
            s.run(UNDO_MS + 500)
            s.tab('log')
            check(p.locator('#logList li.lrun').count() == 0 and p.locator('#logEmpty').is_visible(), 'the Log stays empty')
            s.tab('now')

            rid = s.start('Boil eggs')
            check(s.card(rid)['ringMin'] == '14', 'the next start rings at the new usual time with no runs at all')
            s.jump(3 * MIN)
            s.click_in(rid, '[data-act="stop"]')
            p.locator('#toastAct').click()
            nap(80)
            check(s.hash() == '#fin=' + rid, 'Keep it saves this one and asks how it went: %r' % s.hash())
            p.locator('#fSave').click()
            nap(80)
            r = s.runs_of('Boil eggs')
            check(len(r) == 1 and r[0]['end'] - r[0]['start'] == 3 * MIN, 'that run is in the Log: %s' % r)

            s.tab('insights')
            p.locator('#insPick .chip[data-id="%s"]' % a['id']).click()
            check(p.locator('#aUsual').input_value() == '14', 'Insights shows the usual time: %r' % p.locator('#aUsual').input_value())
            p.locator('#aUsual').fill('10')
            p.locator('#aKeep').check()
            p.locator('#aSave').click()
            nap(60)
            a2 = s.act_named('Boil eggs')
            check(a2.get('usual') == 10 and a2.get('keep') is True, 'and changes it, and the Log switch: %s' % a2)
            s.tab('now')
            rid = s.start('Boil eggs')
            check(s.card(rid)['ringMin'] == '10', 'ring at the changed usual time: %r' % s.card(rid)['ringMin'])
            s.jump(2 * MIN)
            s.click_in(rid, '[data-act="stop"]')
            check(s.hash() == '#fin=' + rid, 'now that it keeps runs, Stop asks how it went')
            p.locator('#fCancel').click()
            nap(60)

            # a fixed usual time wins over past runs
            s.import_backup(sample_backup())
            s.tab('insights')
            p.locator('#insPick .chip[data-id="a_milk"]').click()
            check(p.locator('#aUsual').input_value() == '', 'milk learnt from its runs has no fixed time')
            p.locator('#aUsual').fill('26')
            p.locator('#aSave').click()
            nap(60)
            s.tab('now')
            rid = s.start('Warm milk')
            k = s.card(rid)
            check(k['ringMin'] == '26' and 'usual time: 26 min' in k['basis'].lower(), 'big stove learnt 19, but the fixed 26 wins: %r %r' % (k['ringMin'], k['basis']))
            s.click_in(rid, '[data-act="discard"]')
            p.locator('#pastBtn').click()
            nap(60)
            p.select_option('#fAct', 'a_milk')
            check(p.locator('#fMins').input_value() == '26', 'Already happened is pre-filled with the usual time: %r' % p.locator('#fMins').input_value())
            p.select_option('#fAct', a['id'])
            check(p.locator('#fMins').input_value() == '10', 'and follows the activity chosen: %r' % p.locator('#fMins').input_value())
        run_section('usual time', flow)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ after using it as a person would (21 Dec 2026)
PHONE_UA = {'iphone': 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1',
            'android': 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36'}


def phone(kind):
    """pretends to be that phone, and records the links the page opens instead of leaving it"""
    return ("Object.defineProperty(Navigator.prototype,'userAgent',{configurable:true,get:function(){return %s;}});"
            "window.__opened=[];window.__ttOpen=function(u){window.__opened.push(u);};" % json.dumps(PHONE_UA[kind]))


def polish(browser, base):
    s = S(browser, base, dt.FakeDrive(), viewport=(390, 844))
    p = s.page
    try:
        def flow():
            s.open()
            check(p.locator('#newBtn').count() == 1, 'Now is there')
            p.locator('#newBtn').click()
            check(p.locator('#nUsual').get_attribute('placeholder') == 'optional', 'the usual-time box shows no made-up number: %r' % p.locator('#nUsual').get_attribute('placeholder'))
            p.locator('#nName').fill('Boil eggs')
            p.locator('#nUsual').fill('12')
            p.locator('#nStart').click()
            nap(80)
            rid = s.cards()[0]['id']

            # 1. a second tap on a running activity goes to its timer
            p.locator('#starts .start', has=p.locator('.sname', has_text='Boil eggs')).click()
            nap(80)
            check(len(s.cards()) == 1, 'tapping a running activity does not start a second timer (%d)' % len(s.cards()))
            check(p.evaluate("document.activeElement&&document.activeElement.closest('.run')&&document.activeElement.closest('.run').dataset.id") == rid,
                  'it goes to the running timer instead')

            # 2. countdown to the usual time
            k = s.card(rid)
            check(k['left'] == '12:00 left', 'a countdown to the usual time: %r' % k['left'])
            s.jump(5 * MIN)
            k = s.card(rid)
            w = p.evaluate("(()=>{var c=document.querySelector('#running .run .cd');return c.querySelector('.pfill').getBoundingClientRect().width/c.querySelector('.pbar').getBoundingClientRect().width;})()")
            check(k['left'] == '7:00 left' and abs(w - 5 / 12.0) < 0.02, 'five minutes in: 7:00 left, the bar %.0f%% full (%r)' % (w * 100, k['left']))

            # 3. the card is short: the details and the start time fold away
            check(not p.locator('#running .run details.more').first.evaluate('d=>d.open'), 'the start time and details start folded')
            check(not s.card_loc(rid).locator('[data-act="earlier"]').first.is_visible(), 'so Started earlier is out of the way')
            p.locator('#newBtn').click()
            p.locator('#nName').fill('Warm milk')
            p.locator('#nUsual').fill('26')
            p.locator('#nStart').click()
            nap(80)
            p.evaluate('window.scrollTo(0,0)')
            tops = p.eval_on_selector_all('#running .run [data-act="stop"]', 'els=>els.map(e=>Math.round(e.getBoundingClientRect().bottom))')
            check(len(tops) == 2 and max(tops) <= 844, 'two timers: both Stop buttons on a phone screen without scrolling: %s' % tops)
            mid = [c for c in s.cards() if c['name'] == 'Warm milk'][0]['id']
            s.set_field(mid, 'Stove', 'small')
            check('small' in s.card_loc(mid).locator('details.more summary').text_content(), 'the fold shows the details in one line: %r' % s.card_loc(mid).locator('details.more summary').text_content())
            s.click_in(mid, '[data-act="discard"]')

            # 4. it rings at the usual time, and says so plainly
            s.jump(7 * MIN)
            bar = s.ring_bar()
            check('12 min, its usual time' in bar, 'the ring says plainly it is the usual time: %r' % bar)
            p.locator('#ringStop').click()
            s.jump(2 * MIN)
            k = s.card(rid)
            check(k['left'] == '2:00 over' and s.card_loc(rid).locator('.cd.over').count() == 1, 'after the usual time it counts over: %r' % k['left'])
            s.click_in(rid, '[data-act="stop"]')
            s.run(UNDO_MS + 500)

            # 5. Insights: an empty usual time says so, not a grey number
            s.tab('insights')
            check(p.locator('#aUsual').get_attribute('placeholder') == 'not set', 'an unset usual time reads "not set"')
            s.tab('now')

            # 6. the Log shows the last 30 days, older on request
            items = sample_items()
            old = dict(items['r1'])
            old.update({'id': 'rold', 'start': ms(datetime.datetime(2026, 10, 1, 7, 0)), 'end': ms(datetime.datetime(2026, 10, 1, 7, 30)), 'day': '2026-10-01'})
            items['rold'] = old
            s.import_backup(json.dumps({'format': 'time-took', 'v': 1, 'items': items}).encode())
            s.tab('log')
            ids = p.eval_on_selector_all('#logList li.lrun', 'els=>els.map(e=>e.dataset.id)')
            check('rold' not in ids and 'r5' in ids, 'a run from October is not drawn at first')
            more = p.locator('#logMore')
            check(more.is_visible() and '(1)' in more.text_content(), 'Show older says how many: %r' % (more.text_content() if more.count() else ''))
            more.click()
            nap(60)
            check('rold' in p.eval_on_selector_all('#logList li.lrun', 'els=>els.map(e=>e.dataset.id)'), 'and shows it when asked')
            check(not p.locator('#logMore').is_visible(), 'then the button goes')
            check(not p.locator('#running .run [data-act="phonetimer"]').count() or not p.locator('#running .run [data-act="phonetimer"]').first.is_visible(),
                  'on a computer there is no Phone timer button')
        run_section('polish', flow)
        s.report()
    finally:
        s.close()

    for kind in ('iphone', 'android'):
        s = S(browser, base, dt.FakeDrive(), viewport=(390, 844))
        s.ctx.add_init_script(phone(kind))
        p = s.page
        try:
            def flow2():
                s.open()
                p.locator('#newBtn').click()
                p.locator('#nName').fill('Boil eggs')
                p.locator('#nUsual').fill('12')
                p.locator('#nStart').click()
                nap(80)
                rid = s.cards()[0]['id']
                b = s.card_loc(rid).locator('[data-act="phonetimer"]')
                check(b.is_visible(), '%s: a Phone timer button by the ring' % kind)
                b.click()
                nap(60)
                if kind == 'iphone':
                    check(p.locator('#scHelp').is_visible() and 'Start Timer' in p.locator('#scHelp').text_content(), 'iPhone: the first tap explains the one-time Shortcut')
                    check(p.evaluate('window.__opened') == [], 'and opens nothing yet')
                    p.locator('#scDone').click()
                    nap(60)
                    got = p.evaluate('window.__opened')
                    check(got == ['shortcuts://run-shortcut?name=Time%20Took%20timer&input=text&text=720'], 'then runs the Shortcut with the 720 s to the ring: %s' % got)
                    check(s.ls('timetook.shortcut') == 'ok' and not p.locator('#scHelp').is_visible(), 'remembered on this phone')
                    s.jump(2 * MIN)
                    b.click()
                    nap(60)
                    got = p.evaluate('window.__opened')
                    check(len(got) == 2 and got[1].endswith('text=600'), 'the next tap goes straight there, with the time now left: %s' % got[-1:])
                else:
                    got = p.evaluate('window.__opened')
                    check(len(got) == 1 and got[0].startswith('intent:#Intent;action=android.intent.action.SET_TIMER;i.android.intent.extra.alarm.LENGTH=720;')
                          and 'MESSAGE=Boil%20eggs' in got[0], 'Android: the Clock app gets a 720 s timer named Boil eggs: %s' % got)
                check('Clock' in s.toast(), 'it says the Clock app will ring: %r' % s.toast())
            run_section('phone timer %s' % kind, flow2)
            s.report()
        finally:
            s.close()


# ------------------------------------------------------------------ the sound asleep when it rings (iPhone)
def asleep(browser, base):
    s = S(browser, base, dt.FakeDrive(), asleep=True)
    p = s.page
    try:
        def flow():
            s.open()
            s.import_backup(sample_backup())
            rid = s.start('Warm milk')
            note = s.card_loc(rid).locator('.ringNote').text_content()
            check('tap anywhere' in note.lower(), 'with the sound asleep, the card asks for a tap: %r' % note)
            t0 = s.tones()
            s.jump(ring_min(median([18, 20])) * MIN)
            bar = s.ring_bar()
            check('Tap here to hear it' in bar, 'it rings with the sound asleep: the bar says to tap: %r' % bar)
            p.evaluate('window.__block=false')
            n = s.tones()
            p.locator('#ringText').click()
            check(s.tones() - n == TONES_PER_CHIME, 'a tap on the bar plays the ring at once (%d tones)' % (s.tones() - n))
            check(s.ring_bar() and 'Tap here' not in s.ring_bar(), 'and keeps ringing, no longer asking: %r' % s.ring_bar())
            s.run(3000)
            check(s.tones() - n == 2 * TONES_PER_CHIME, 'the next chime follows 3 s later')
            p.locator('#ringStop').click()
            s.open_settings()
            n = s.tones()
            p.locator('#testSound').click()
            check(s.tones() - n == TONES_PER_CHIME, 'Settings has the same Test')
        run_section('sound asleep', flow)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ trip legs
def legs(browser, base):
    s = S(browser, base, dt.FakeDrive(), viewport=(390, 844))
    p = s.page
    try:
        def flow():
            s.open()
            p.locator('.example[data-ex="commute"]').click()
            rid = s.start('Home → Office')
            k = s.card(rid)
            check('first' in k['legHead'].lower() and not k['legnow'], 'the first trip asks what the first leg is: %r' % k['legHead'])
            s.fits('a running trip', 390)

            def leg(mode):
                s.card_loc(rid).locator('.nextlegs .leg[data-mode="%s"]' % mode).first.click()
                nap(60)
            leg('walk')
            check('Walk' in s.card(rid)['legnow'], 'now walking: %r' % s.card(rid)['legnow'])
            s.jump(7 * MIN)
            leg('wait')
            s.jump(5 * MIN)
            leg('bus')
            lab = s.card_loc(rid).locator('.leglabel')
            lab.fill('500D')
            lab.dispatch_event('change')
            nap(60)
            s.jump(30 * MIN)
            leg('metro')
            check('Metro' in s.card(rid)['legnow'], 'a mistaken Metro: %r' % s.card(rid)['legnow'])
            s.click_in(rid, '[data-act="undoleg"]')
            k = s.card(rid)
            check('Bus' in k['legnow'] and k['legLabel'] == '500D', 'Undo last leg goes back to Bus 500D: %r %r' % (k['legnow'], k['legLabel']))
            s.jump(10 * MIN)
            leg('walk')
            s.jump(6 * MIN)
            s.click_in(rid, '[data-act="stop"]')
            lg = s.form_legs()
            check([x['mode'] for x in lg] == ['walk', 'wait', 'bus', 'walk'], 'four legs: %s' % lg)
            check([x['label'] for x in lg] == ['', '', '500D', ''], 'the bus keeps its number: %s' % lg)
            check([x['mins'] for x in lg] == ['7', '5', '40', '6'], 'each leg\'s minutes: %s' % [x['mins'] for x in lg])
            check('58 min' in p.locator('#fTook').text_content(), 'in all 58 min: %r' % p.locator('#fTook').text_content())
            s.fits('the finish form with legs', 390)
            p.locator('#fSave').click()
            nap(80)
            r = [x for x in s.items('run') if x['id'] == rid][0]
            check(len(r['legs']) == 4 and all(isinstance(x.get('at'), (int, float)) for x in r['legs']) and r['end'] - r['start'] == 58 * MIN,
                  'saved as four timed legs: %s' % r['legs'])

            rid = s.start('Home → Office')
            k = s.card(rid)
            check('Walk' in k['legnow'], 'the next trip starts on the usual first leg: %r' % k['legnow'])
            check(k['pred'] == [{'mode': 'wait', 'label': ''}], 'and offers Wait next: %s' % k['pred'])
            check(not k['ringOn'] and k['ringMin'] == str(ring_min(58)), 'a ring is offered off for a trip: %s %r' % (k['ringOn'], k['ringMin']))
            s.jump(8 * MIN)
            s.card_loc(rid).locator('.nextlegs .leg.pred').click()
            nap(60)
            k = s.card(rid)
            check(k['pred'] == [{'mode': 'bus', 'label': '500D'}], 'then Bus 500D: %s' % k['pred'])
            s.jump(4 * MIN)
            s.card_loc(rid).locator('.nextlegs .leg.pred').click()
            nap(60)
            k = s.card(rid)
            check('Bus' in k['legnow'] and k['legLabel'] == '500D', 'one tap gives the bus and its number: %r %r' % (k['legnow'], k['legLabel']))
            s.fits('a predicted trip', 390)
            hs = p.eval_on_selector_all('#running .run .nextlegs .leg, #running .run [data-act="stop"], #starts .start',
                                        'els=>els.map(e=>e.getBoundingClientRect().height)')
            check(hs and min(hs) >= 44, 'the buttons used on the move are at least 44 px tall: %s' % hs)
        run_section('legs', flow)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ typing in something that already happened
def past(browser, base):
    s = S(browser, base, dt.FakeDrive())
    p = s.page
    try:
        def flow():
            s.open()
            p.locator('.example[data-ex="milk"]').click()
            p.locator('#pastBtn').click()
            nap(80)
            check(s.hash() == '#add' and s.view() == 'formView', 'Already happened opens the form')
            check(p.locator('#fDate').input_value() == TODAY, 'dated today: %r' % p.locator('#fDate').input_value())
            check(not p.locator('#fLegsWrap').is_visible(), 'no legs for milk')
            a = s.act_named('Warm milk')
            p.select_option('#fAct', a['id'])
            p.locator('#fSave').click()
            nap(60)
            check('how long' in (p.locator('#fMsg').text_content() or '').lower(), 'with no time it asks how long: %r' % p.locator('#fMsg').text_content())
            check(not s.items('run'), 'and saves nothing')
            p.locator('#fMins').fill('26')
            s.form_set_field('Quantity', '1 L')
            s.form_set_field('Stove', 'small')
            p.locator('#fSave').click()
            nap(80)
            r = s.runs_of('Warm milk')
            check(len(r) == 1 and r[0]['mins'] == 26 and r[0]['start'] is None and r[0]['day'] == TODAY, 'saved as 26 minutes today: %s' % r)

            def add(start=None, end=None, mins=None, stove=None):
                p.locator('#pastBtn').click()
                nap(60)
                p.select_option('#fAct', a['id'])
                if start:
                    p.locator('#fStart').fill(start)
                if end:
                    p.locator('#fEnd').fill(end)
                if mins:
                    p.locator('#fMins').fill(mins)
                if stove:
                    s.form_set_field('Stove', stove)
                p.locator('#fSave').click()
                nap(80)
            add(start='06:10', end='06:28', stove='big')
            r = [x for x in s.runs_of('Warm milk') if x.get('start')]
            check(len(r) == 1 and r[0]['end'] - r[0]['start'] == 18 * MIN and r[0]['start'] == ms(datetime.datetime(2026, 12, 20, 6, 10)),
                  'start and end times give 18 min from 6:10 am: %s' % r)
            add(start='05:00', mins='22', stove='small')
            r = [x for x in s.runs_of('Warm milk') if x.get('start') == ms(datetime.datetime(2026, 12, 20, 5, 0))]
            check(r and r[0]['end'] - r[0]['start'] == 22 * MIN, 'a start time and minutes give the end: %s' % r)

            p.locator('#pastBtn').click()
            nap(60)
            p.select_option('#fAct', a['id'])
            st = [x for x in s.form_rows() if x['k'] == 'Stove']
            check(st and st[0]['chips'] == ['small', 'big'], 'the Stove row offers small (twice) before big (once): %s' % st)
            s.chip(p.locator('#fFields'), 'Stove', 'big')
            check([x['v'] for x in s.form_rows() if x['k'] == 'Stove'] == ['big'], 'a tap on a chip fills the value')
            p.locator('#fCancel').click()
            nap(60)

            p.locator('#pastBtn').click()
            nap(60)
            p.select_option('#fAct', '__new')
            p.locator('#fNewName').fill('Cook rice')
            p.locator('#fMins').fill('15')
            p.locator('#fSave').click()
            nap(80)
            r = s.runs_of('Cook rice')
            check(len(r) == 1 and r[0]['mins'] == 15, 'a new activity can be typed in the form: %s' % r)

            s.go('')
            p.locator('#newBtn').click()
            p.locator('#nName').fill('Office → Home')
            p.locator('#nTrip').check()
            p.locator('#nAdd').click()
            nap(80)
            o = s.act_named('Office → Home')
            check(o and o['trip'], 'a new trip from Now, without starting it: %s' % o)
            check(not s.cards(), 'Just add starts nothing')
            p.locator('#pastBtn').click()
            nap(60)
            p.select_option('#fAct', o['id'])
            check(p.locator('#fLegsWrap').is_visible(), 'a trip shows the legs')
            p.locator('#fAddLeg').click()
            p.locator('#fAddLeg').click()
            rows = p.locator('#fLegs .lrow')
            rows.nth(0).locator('.lmode').select_option('walk')
            rows.nth(0).locator('.lmins').fill('8')
            rows.nth(1).locator('.lmode').select_option('bus')
            rows.nth(1).locator('.llabel').fill('500D')
            rows.nth(1).locator('.lmins').fill('30')
            nap(60)
            check('38 min' in p.locator('#fTook').text_content(), 'the legs add up to 38 min: %r' % p.locator('#fTook').text_content())
            p.locator('#fSave').click()
            nap(80)
            r = s.runs_of('Office → Home')
            check(len(r) == 1 and r[0]['mins'] is None and [x.get('mins') for x in r[0]['legs']] == [8, 30], 'saved as two legs of minutes: %s' % r)
            s.tab('log')
            row = p.locator('#logList li.lrun', has=p.locator('.lname', has_text='Office → Home'))
            check('38 min' in row.locator('.ldur').text_content(), 'the Log shows 38 min: %r' % row.locator('.ldur').text_content())
        run_section('already happened', flow)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ insights and the log, on a known history
def insights_and_log(browser, base):
    s = S(browser, base, dt.FakeDrive())
    p = s.page
    try:
        def flow():
            s.open()
            s.import_backup(sample_backup())
            s.tab('insights')
            p.locator('#insPick .chip[data-id="a_milk"]').click()
            nap(60)

            def tile(k):
                return p.locator('#insBody .tile[data-k="%s"] b' % k).text_content()
            v = list(MILK.values())
            check(tile('n') == '5', 'Warm milk: 5 runs (%r)' % tile('n'))
            check(tile('typ') == fmt_min(median(v)), 'usually %s (%r)' % (fmt_min(median(v)), tile('typ')))
            check(tile('min') == fmt_min(min(v)) and tile('max') == fmt_min(max(v)), 'fastest %s, slowest %s (%r, %r)' % (fmt_min(min(v)), fmt_min(max(v)), tile('min'), tile('max')))
            last = p.eval_on_selector_all('#insLast li .d', 'els=>els.map(e=>e.textContent)')
            check(last == [fmt_min(MILK[k]) for k in ('r5', 'r4', 'r3', 'r2', 'r1')], 'the last runs, newest first: %s' % last)

            def cmp(by):
                p.select_option('#cmpBy', by)
                nap(60)
                return p.eval_on_selector_all('#cmpRows .cmp', """els=>els.map(e=>[e.dataset.v,(e.querySelector('.ct')||{}).textContent,(e.querySelector('.cn')||{}).textContent])""")
            got = cmp('k:stove')
            check(got == [['big', fmt_min(19), '2 runs'], ['small', fmt_min(26), '3 runs']], 'by Stove: big 19 min (2), small 26 min (3): %s' % got)
            got = cmp('hour')
            check(got == [['h21', fmt_min(19), '2 runs'], ['h7', fmt_min(26), '3 runs']], 'by start hour: 9 pm 19 min, 7 am 26 min: %s' % got)
            opts = p.eval_on_selector_all('#cmpBy option', 'els=>els.map(e=>e.value)')
            check('route' not in opts and 'k:outcome' in opts, 'milk compares by its keys and the hour, not by route: %s' % opts)

            p.locator('#insPick .chip[data-id="a_com"]').click()
            nap(60)
            v = list(COM.values())
            check(tile('n') == '4' and tile('typ') == fmt_min(median(v)) and tile('min') == fmt_min(44) and tile('max') == fmt_min(53),
                  'the commute: 4 runs, usually %s, 44 to 53 (%s %s %s %s)' % (fmt_min(median(v)), tile('n'), tile('typ'), tile('min'), tile('max')))
            got = p.eval_on_selector_all('#cmpRows .cmp', """els=>els.map(e=>[e.dataset.v,(e.querySelector('.ct')||{}).textContent,(e.querySelector('.cn')||{}).textContent])""")
            check(p.locator('#cmpBy').input_value() == 'route', 'a trip compares by route first')
            check(got == [['Walk → Metro Purple → Walk', fmt_min(44), '1 run'], ['Walk → Wait → Bus 500D → Walk', fmt_min(51), '3 runs']],
                  'by route: %s' % got)
            ls = p.eval_on_selector_all('#legStats .lstat', """els=>els.map(e=>[(e.querySelector('.lsn')||{}).textContent,(e.querySelector('.lst')||{}).textContent])""")
            check(ls == [['Walk', fmt_min(8)], ['Wait', fmt_min(6)], ['Bus 500D', fmt_min(32)], ['Walk', fmt_min(5)]], 'each leg of the usual route: %s' % ls)
            check('Bus 500D' in p.locator('#slowLeg').text_content(), 'the slowest leg is the bus: %r' % p.locator('#slowLeg').text_content())
            check(fmt_min(6) in p.locator('#waitTotal').text_content(), 'waiting usually %s: %r' % (fmt_min(6), p.locator('#waitTotal').text_content()))

            p.locator('#insPick .chip[data-id="a_milk"]').click()
            nap(60)
            p.locator('#aName').fill('Warm milk (1 L)')
            p.locator('#aSave').click()
            nap(60)
            check(s.act_named('Warm milk (1 L)') is not None, 'an activity can be renamed')

            s.tab('log')
            seps = p.eval_on_selector_all('#logList li.sep', 'els=>els.map(e=>e.textContent)')
            check(len(seps) == 5 and '14 Dec' in seps[0] and '10 Dec' in seps[-1], 'the Log groups by day, newest first: %s' % seps)
            rows = p.eval_on_selector_all('#logList li.lrun', 'els=>els.map(e=>e.dataset.id)')
            check(rows == ['r5', 'r4', 'c4', 'c3', 'r3', 'c2', 'r2', 'c1', 'r1'], 'newest first within a day too: %s' % rows)
            seg = p.eval_on_selector_all('#logList li.lrun[data-id="c1"] .legbar .seg', 'els=>els.map(e=>[e.dataset.mode,e.getBoundingClientRect().width])')
            check([x[0] for x in seg] == ['walk', 'wait', 'bus', 'walk'], 'a trip shows its legs as a bar: %s' % seg)
            if len(seg) == 4:
                total = sum(x[1] for x in seg)
                check(abs(seg[2][1] / total - 32 / 51.0) < 0.03, 'the bus takes %d%% of the bar (%.0f%%)' % (32 * 100 / 51, seg[2][1] * 100 / total))
            txt = p.locator('#logList li.lrun[data-id="c1"] .legtxt').text_content()
            check(txt == '🚶 8 · 🧍 6 · 🚌 500D 32 · 🚶 5', 'under the bar, each leg in words: %r' % txt)
            chips = p.eval_on_selector_all('#logList li.lrun[data-id="r1"] .kv', 'els=>els.map(e=>e.textContent)')
            check(any('boiled over' in c for c in chips) and any('small' in c for c in chips), 'a run shows its details: %s' % chips)
            p.locator('#logFilter .chip[data-id="a_com"]').click()
            nap(60)
            check(p.eval_on_selector_all('#logList li.lrun', 'els=>els.length') == 4, 'the commute filter shows its 4 runs')
            p.locator('#logFilter .chip[data-id=""]').click()
            nap(60)

            p.locator('#logList li.lrun[data-id="c1"]').click()
            nap(80)
            check(s.hash() == '#run=c1', 'a tap opens the run to edit: %r' % s.hash())
            check([x['mins'] for x in s.form_legs()] == ['8', '6', '32', '5'], 'with its legs: %s' % s.form_legs())
            p.locator('#fNote').fill('Rain')
            p.locator('.lrow .llabel').nth(1).fill('at the stop')
            p.locator('#fSave').click()
            nap(80)
            r = [x for x in s.items('run') if x['id'] == 'c1'][0]
            check(r['note'] == 'Rain' and r['legs'][1]['label'] == 'at the stop' and r['legs'][1].get('at') == sample_items()['c1']['legs'][1]['at'],
                  'the note and a leg label are saved, the leg keeps its time: %s' % r['legs'][1])
            check(r['end'] == sample_items()['c1']['end'], 'and the run its end')

            p.locator('#logList li.lrun[data-id="r1"]').click()
            nap(80)
            p.locator('#fDelete').click()
            p.locator('.ask [data-act="yes"]').click()
            nap(80)
            check('r1' not in p.eval_on_selector_all('#logList li.lrun', 'els=>els.map(e=>e.dataset.id)'), 'Delete takes the run off the Log')
            p.locator('#toastAct').click()
            nap(80)
            check('r1' in p.eval_on_selector_all('#logList li.lrun', 'els=>els.map(e=>e.dataset.id)'), 'Undo brings it back')
            p.locator('#logList li.lrun[data-id="r1"]').click()
            nap(80)
            p.locator('#fDelete').click()
            p.locator('.ask [data-act="yes"]').click()
            s.run(UNDO_MS + 500)
            r = [x for x in s.items('run', deleted=True) if x['id'] == 'r1']
            check(r and r[0].get('deleted'), 'and after the Undo time it is gone for good')
        run_section('insights and log', flow)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ a phone and a laptop on one Drive (real time)
def two_devices(browser, base):
    fake = dt.FakeDrive()
    ph = S(browser, base, fake, viewport=(390, 844), paused=False)
    lap = None
    try:
        def flow():
            nonlocal lap
            p = ph.page
            ph.open()
            ph.sign_in()
            p.locator('#newBtn').click()
            p.locator('#nName').fill('Warm milk')
            p.locator('#nKeep').check()
            p.locator('#nAdd').click()
            nap(80)
            rid = ph.start('Warm milk')
            ph.set_field(rid, 'Stove', 'small')

            def drive_run():
                d = fake.doc() or {}
                return (d.get('items') or {}).get(rid)
            check(wait_until(lambda: (drive_run() or {}).get('fields') == [{'k': 'Stove', 'v': 'small'}], 8), 'the running timer reaches Drive: %s' % drive_run())
            r = drive_run() or {}
            check(r.get('end') is None, 'still running there')

            lap = S(browser, base, fake, paused=False)
            q = lap.page
            lap.open()
            lap.sign_in()
            check(wait_until(lambda: [x for x in lap.cards() if x['id'] == rid], 8), 'the laptop shows the timer the phone started')
            k = [x for x in lap.cards() if x['id'] == rid]
            if k:
                check(k[0]['since'] == ph.card(rid)['since'], 'from the same moment: %r vs %r' % (k[0]['since'], ph.card(rid)['since']))
                check([x for x in k[0]['rows'] if x['k'] == 'Stove'][0]['v'] == 'small', 'with the phone\'s details')
            lap.click_in(rid, '[data-act="stop"]')
            q.locator('#fSave').click()
            check(wait_until(lambda: (drive_run() or {}).get('end'), 8), 'the laptop\'s stop reaches Drive')
            ph.focus()
            check(wait_until(lambda: not [x for x in ph.cards() if x['id'] == rid], 8), 'the phone no longer shows it running')
            ph.tab('log')
            check(wait_until(lambda: p.locator('#logList li.lrun[data-id="%s"]' % rid).count() == 1, 4), 'and its Log has it')
            check(not fake.deletes, 'nothing was ever deleted in Drive')
        run_section('phone and laptop', flow)
        ph.report()
        if lap:
            lap.report()
    finally:
        ph.close()
        if lap:
            lap.close()


# ------------------------------------------------------------------ layout and contrast
HEX_OF = """()=>{var cv=document.createElement('canvas');cv.width=cv.height=1;var x=cv.getContext('2d',{willReadFrequently:true});
  function hex(c){x.clearRect(0,0,1,1);x.fillStyle='#000';x.fillStyle=c;x.fillRect(0,0,1,1);var d=x.getImageData(0,0,1,1).data;return '#'+[d[0],d[1],d[2]].map(v=>v.toString(16).padStart(2,'0')).join('');}
  function bg(e){while(e){var c=getComputedStyle(e).backgroundColor;if(c&&c!=='rgba(0, 0, 0, 0)'&&c!=='transparent')return c;e=e.parentElement;}return getComputedStyle(document.body).backgroundColor;}
  var out=[];document.querySelectorAll('.sname,.ssub,.rname,.elapsed,.since,.left,.msum,.ringBasis,.ringState,.legnow,.nexthead,.leg,.vchip,.kv,.lname,.ldur,.ltime,.lnote,.legtxt,.tile,.tile b,.cmp,.ct,.cn,.lsn,.lst,.hint,.foot,.tab,.chip,.sep,.empty,#fTook,#slowLeg,#waitTotal').forEach(function(e){
    if(!e.offsetParent)return;out.push([e.className||e.id||e.tagName,hex(getComputedStyle(e).color),hex(bg(e))]);});return out;}"""


def contrast(p, scheme, where):
    for cls, fg, bg in p.evaluate(HEX_OF):
        r = ratio(fg, bg)
        check(r >= 4.5, '%s: %s text is %.2f:1 in %s (needs 4.5)' % (where, cls, r, scheme))


def layout(browser, base):
    data = sample_backup()
    for scheme in ('light', 'dark'):
        for w, hgt in ((390, 844), (1280, 900)):
            s = S(browser, base, dt.FakeDrive(), viewport=(w, hgt))
            p = s.page
            try:
                def one():
                    p.emulate_media(color_scheme=scheme)
                    s.open()
                    s.fits('an empty page', w)
                    contrast(p, scheme, 'empty')
                    s.import_backup(data)
                    s.start('Warm milk')
                    s.start('Home → Office')
                    s.jump(3 * MIN)
                    s.fits('Now with two timers', w)
                    contrast(p, scheme, 'now')
                    s.tab('log')
                    s.fits('the Log', w)
                    contrast(p, scheme, 'log')
                    s.tab('insights')
                    p.locator('#insPick .chip[data-id="a_com"]').click()
                    nap(60)
                    s.fits('Insights', w)
                    contrast(p, scheme, 'insights')
                    s.go('#run=c1')
                    s.fits('the edit form', w)
                    contrast(p, scheme, 'form')
                    v = p.evaluate("""(()=>{var cs=getComputedStyle(document.documentElement);var o={};
                        ['--bg','--surface','--surface-2','--text','--muted','--faint','--accent','--accent-ink','--danger'].forEach(k=>o[k]=cs.getPropertyValue(k).trim());return o;})()""")
                    for fg in ('--text', '--muted', '--faint', '--accent', '--danger'):
                        for bg in ('--bg', '--surface', '--surface-2'):
                            r = ratio(v[fg], v[bg])
                            check(r >= 4.5, '%s on %s is %.2f:1 in %s (needs 4.5)' % (fg, bg, r, scheme))
                    check(ratio(v['--accent-ink'], v['--accent']) >= 4.5, 'button text on the accent reads in %s' % scheme)
                run_section('layout %s %dpx' % (scheme, w), one)
                s.report()
            finally:
                s.close()


# ------------------------------------------------------------------ the source page, no Drive at all
def source_page(browser):
    httpd, base = dt.serve(os.path.join(ROOT, 'site'))
    s = S(browser, base, None)
    p = s.page
    try:
        def local():
            s.open()
            check('only in this browser' in (p.locator('#foot').text_content() or ''), 'the source page says it saves only in this browser')
            p.locator('.example[data-ex="milk"]').click()
            rid = s.start('Warm milk')
            s.jump(5 * MIN)
            s.reload()
            k = [x for x in s.cards() if x['id'] == rid]
            check(k and k[0]['elapsed'] == '5:00', 'a running timer is still there after a reload: %s' % k)
        run_section('site/: browser-only copy', local)
        s.report()
    finally:
        s.close()
        httpd.shutdown()


def main():
    docs = os.path.join(ROOT, 'docs')
    if not os.path.exists(os.path.join(docs, dt.PAGE)):
        print('docs/%s does not exist yet; run tools/build-site.py' % dt.PAGE)
        sys.exit(1)
    httpd, base = dt.serve(docs)
    only = []
    for a in sys.argv:
        if a.startswith('--only='):
            only += a[7:].split(',')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=not HEADED)
        for label, flow in (('timer', timer), ('ring', late), ('usual', usual), ('polish', polish), ('asleep', asleep), ('legs', legs), ('past', past), ('insights', insights_and_log),
                            ('devices', two_devices), ('layout', layout)):
            if only and label not in only:
                continue
            print('==', label)
            flow(browser, base)
        if not only or 'site' in only:
            print('== site/')
            source_page(browser)
        browser.close()
    httpd.shutdown()
    print('\n%d checks passed, %d failed' % (dt.PASSES[0], len(dt.FAILS)))
    for x in dt.FAILS:
        print('  ' + x)
    sys.exit(1 if dt.FAILS else 0)


if __name__ == '__main__':
    main()
