"""Event Log checker: planning, repeats, archiving, "Put on my calendar", and the "From Event Log" list on Home,
driven in headless Chrome on a fixed date (Friday 6 November 2026, 9 in the morning, Indian time).

  python tools/check-event-log.py               # docs/ (built) and site/ side by side, then Home (docs/ only)
  python tools/check-event-log.py --headed      # watch it
  python tools/check-event-log.py --only=home   # only the sections whose name contains "home"
  python tools/check-event-log.py --jobs=1      # one browser instead of several side by side
  EVENTLOG_SHOTS=<folder> python tools/check-event-log.py --only=layout   # also save screenshots

Nothing here can reach Google: every request that leaves the local server is aborted, and any host other than Google
Fonts is reported as a failure. "Signed in" sections talk to a pretend Drive held in memory. The Google Calendar link
is read, never opened.

The dates a calendar would make from each repeating entry are worked out here by python-dateutil, which shares no code
with the page, and compared with the page's own dates: a reminder may be early where months differ, never late and
never missing (pip install python-dateutil).

Exit code 0 means every check passed; each failure is printed with the section it came from.
"""
import datetime, functools, http.server, importlib.util, json, multiprocessing, os, random, re, socket, sys, threading, time, urllib.parse
from dateutil.rrule import rrulestr
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEADED = '--headed' in sys.argv
SHOTS = os.environ.get('EVENTLOG_SHOTS', '')
FAILS, PASSES = [], [0]
SECTION = ['']
DAY0 = datetime.date(2026, 11, 6)                       # a Friday
T0 = datetime.datetime(2026, 11, 6, 9, 0, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
MS = int(T0.timestamp() * 1000)
CACHE = {'docs/': 'eventlog.doc', 'site/': 'eventlog.local'}
HOME_CACHE = 'home.eventlog'

# the pretend Drive is Dumbbell Dojo's: the two pages use the same drive-sync.js
_spec = importlib.util.spec_from_file_location('dojo_checker', os.path.join(ROOT, 'tools', 'check-dumbbell-dojo.py'))
_dojo = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_dojo)
FakeDrive, TOKEN = _dojo.FakeDrive, _dojo.TOKEN


def check(cond, msg):
    if cond:
        PASSES[0] += 1
    else:
        FAILS.append('[%s] %s' % (SECTION[0], msg))
        print('  FAIL [%s] %s' % (SECTION[0], msg), flush=True)
    return cond


def serve(directory):
    s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', port), functools.partial(Quiet, directory=directory))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, 'http://127.0.0.1:%d/' % port


# ------------------------------------------------------------------ records, as the page stores them
def iso(n):
    return (DAY0 + datetime.timedelta(days=n)).isoformat()


def ty(id, name, **kw):
    return dict({'id': id, 'kind': 'type', 'name': name, 'code': name[:2].upper(), 'color': 1, 'archiveDays': None, 'plannable': True, 'order': 0, 'updatedAt': MS - 9e8}, **kw)


def ev(id, title, day, **kw):
    e = {'id': id, 'kind': 'event', 'typeId': 'tb', 'title': title, 'date': day if isinstance(day, str) else iso(day), 'time': '', 'state': 'planned', 'note': '', 'doneAt': None,
         'ruleId': '', 'rev': 0, 'seq': '', 'gen': False, 'touched': False, 'keep': False, 'archiveDays': None, 'icsSeq': 0, 'updatedAt': MS - 8e8}
    e.update(kw)
    return e


def ru(id, title, freq, **kw):
    r = {'id': id, 'kind': 'rule', 'typeId': 'tb', 'title': title, 'time': '', 'note': '', 'freq': freq, 'n': 1, 'wd': [], 'dom': 1, 'month': 0, 'day': 1, 'clamp': 'clamp',
         'start': iso(0), 'until': '', 'count': 0, 'rev': 1, 'paused': False, 'updatedAt': MS - 8e8}
    r.update(kw)
    return r


def occ(r, day, **kw):
    d = day if isinstance(day, str) else iso(day)
    return ev('o-%s-%d-%s' % (r['id'], r['rev'], d), r['title'], d, ruleId=r['id'], rev=r['rev'], seq=d, gen=True, time=r['time'], **kw)


def doc(*items):
    return {'v': 1, 'app': 'event-log', 'items': {i['id']: i for i in items}}


BILL = ty('tb', 'Bill')
LOG = ty('tl', 'Record', plannable=False, order=1)


class Session:
    """One fresh browser context on the fixed date; everything off the local server is aborted."""

    def __init__(self, browser, base, label, viewport=(1280, 900), scheme='light'):
        self.blocked, self.errors, self.drive, self.base, self.label = [], [], None, base, label
        self.width = viewport[0]
        self.ctx = browser.new_context(viewport={'width': viewport[0], 'height': viewport[1]}, color_scheme=scheme, timezone_id='Asia/Kolkata', locale='en-GB',
                                       accept_downloads=True, reduced_motion='reduce')
        self.ctx.route('**/*', self.route)
        self.page = self.new_page()

    def new_page(self, at=T0):
        p = self.ctx.new_page()
        p.set_default_timeout(6000)
        p.on('pageerror', lambda e: self.errors.append('pageerror: ' + str(e)))
        p.on('console', self.console)
        p.clock.install(time=at)
        return p

    def console(self, msg):
        if msg.type == 'error' and not re.search(r'Failed to load resource|net::ERR_|ServiceWorker|bad HTTP response code', msg.text):
            self.errors.append('console: ' + msg.text[:300])

    def route(self, route, req):
        u = urllib.parse.urlsplit(req.url)
        if (u.hostname or '') == '127.0.0.1' or u.scheme in ('data', 'blob'):
            return route.continue_()
        if self.drive and u.hostname == 'www.googleapis.com':
            return self.drive.handle(route, req)
        if not re.match(r'https://fonts\.(googleapis|gstatic)\.com/', req.url):
            self.blocked.append(req.url)
        return route.abort()

    def finish(self):
        for e in self.errors:
            check(False, 'browser error: ' + e)
        check(not self.blocked, 'no request to an unexpected host: %s' % self.blocked[:3])
        self.ctx.close()

    # ---- page helpers
    def seed(self, *items, key=None, dirty=True):
        """what this browser already holds, before the page first opens"""
        key = key or CACHE[self.label]
        val = doc(*items) if key == 'eventlog.local' else {'doc': doc(*items), 'dirty': dirty, 'fileId': '', 'folderId': '', 'remoteModified': ''}
        self.ctx.add_init_script("if(location.protocol==='http:')(function(){var k=%s;if(localStorage.getItem(k)===null)localStorage.setItem(k,%s);})()" % (json.dumps(key), json.dumps(json.dumps(val))))

    def open(self, hash='', page=None, at=None):
        p = page or self.page
        if at:
            p.clock.set_system_time(at)
        p.goto('about:blank')
        p.goto(self.base + 'event-log.html' + hash)
        p.locator('.tab[data-tab="today"]').wait_for()
        return p

    def home(self, page=None):
        p = page or self.page
        p.goto('about:blank')
        p.goto(self.base)
        p.locator('#todoForm').wait_for()
        return p

    def items(self, key=None, page=None):
        v = json.loads((page or self.page).evaluate('k=>localStorage.getItem(k)', key or CACHE[self.label]) or '{}')
        return (v.get('doc') or v).get('items', {})

    def one(self, title, key=None):
        got = [i for i in self.items(key).values() if i.get('title') == title and not i.get('deleted') and i.get('kind') == 'event']
        return got[0] if len(got) == 1 else {'found': len(got)}

    def row(self, title, page=None):
        p = page or self.page
        return p.locator('.panel:not([hidden]) .ev').filter(has=p.locator('.ttl', has_text=re.compile('^%s$' % re.escape(title))))

    def tab(self, name):
        self.page.locator('.tab[data-tab="%s"]' % name).click()

    def add(self, title, day, type=None, time=''):
        p = self.page
        if not p.evaluate("document.getElementById('addBox').open"):
            p.locator('#addBox > summary').click()
        p.locator('#evTitle').fill(title)
        p.locator('#evDate').fill(day if isinstance(day, str) else iso(day))
        p.locator('#evTime').fill(time)
        if type:
            p.locator('#evType').select_option(type)
        p.locator('#evAdd').click()

    def due(self, page=None):
        p = page or self.page
        return [' | '.join(x.split('\n')) for x in p.locator('#dueList li.todo .body').all_inner_texts()]


def link(url):
    """the Google Calendar link, taken apart"""
    u = urllib.parse.urlsplit(url or '')
    q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
    q['at'] = '%s://%s%s' % (u.scheme, u.netloc, u.path)
    return q


# ------------------------------------------------------------------ 1. dates and reminders, against python-dateutil
def random_rules(n):
    rnd, out = random.Random(27122026), []
    for i in range(n):
        freq = ('every', 'weekly', 'monthly', 'yearly')[i % 4]
        r = {'id': 'x%d' % i, 'kind': 'rule', 'title': 'Thing', 'freq': freq, 'n': rnd.choice([1, 1, 1, 2, 3, 5]), 'time': rnd.choice(['', '', '18:30']),
             'start': iso(rnd.randint(-900, 200)), 'wd': rnd.sample(range(7), rnd.choice([1, 1, 2, 3])), 'dom': rnd.choice([-1, 1, 2, 5, 15, 27, 28, 29, 30, 31]),
             'month': rnd.randint(0, 11), 'day': rnd.choice([1, 2, 5, 15, 28, 28]), 'clamp': rnd.choice(['clamp', 'skip']), 'until': '', 'count': 0, 'paused': False}
        if rnd.random() < .15:
            r['month'], r['day'] = 1, 29
        if rnd.random() < .12:
            r['month'], r['day'] = 2, 1
        if freq == 'every':
            r['n'] = rnd.choice([1, 7, 30, 90, 45])
        x = rnd.random()
        if x < .25:
            r['until'] = iso(rnd.randint(1, 900))
        elif x < .5:
            r['count'] = rnd.randint(1, 30)
        out.append(r)
    out.append(dict(out[0], id='long', n=1, start=iso(-10), until=iso(1500), count=0, freq='every'))       # more than a thousand dates left
    return out


ALLOWED = re.compile(r'^(FREQ=DAILY;INTERVAL=\d+|FREQ=WEEKLY;INTERVAL=\d+;BYDAY=(MO|TU|WE|TH|FR|SA|SU)(,(MO|TU|WE|TH|FR|SA|SU))*|FREQ=MONTHLY;INTERVAL=\d+;BYMONTHDAY=\d+|FREQ=YEARLY;INTERVAL=\d+)(;COUNT=\d+)?$')


def reminders(s):
    p = s.open()
    rules, now = random_rules(480), {'day': iso(0), 'time': '09:00'}
    got = p.evaluate("""([rules, now]) => rules.map(r => [0, 1, 3, 7].map(lead => {
        const m = EventCore.remind(r, {lead: lead, time: '10:00'}, now);
        return {m: m, dates: m.ok ? EventCore.nextDates(r, m.first, '2060-01-01', 60) : [], left: m.ok && (r.until || r.count) ? EventCore.nextDates(r, m.first, '2460-01-01', 5000).length : 0,
                any: EventCore.nextDates(r, now.day, '2060-01-01', 12)};
      }))""", [rules, now])
    bad, whys, n, exact = [], {}, 0, 0
    for r, leads in zip(rules, got):
        for lead, g in zip((0, 1, 3, 7), leads):
            m, tag = g['m'], '%s n=%s wd=%s dom=%s m/d=%s/%s %s start=%s until=%s count=%s lead=%s' % tuple([r[k] for k in ('freq', 'n', 'wd', 'dom', 'month', 'day', 'clamp', 'start', 'until', 'count')] + [lead])
            if not m['ok']:
                whys.setdefault(m['why'], []).append((r, lead, g))
                continue
            n += 1
            if m['rrule'] and not ALLOWED.match(m['rrule']):
                bad.append('%s: a form Google was not seen to understand: %s' % (tag, m['rrule'])); continue
            mday = re.search(r'BYMONTHDAY=(\d+)', m['rrule'])
            if mday and int(mday.group(1)) > 28 and r['clamp'] != 'skip':
                bad.append('%s: %s would leave out short months' % (tag, m['rrule'])); continue
            start = datetime.datetime.fromisoformat(m['date'] + 'T10:00:00')
            if m['date'] < now['day']:
                bad.append('%s: starts in the past (%s)' % (tag, m['date'])); continue
            for wk in ('MO', 'SU'):                  # a calendar may start its week on either day
                made = [start] if not m['rrule'] else list(rrulestr(m['rrule'] + (';WKST=%s' % wk if 'WEEKLY' in m['rrule'] else ''), dtstart=start)[:len(g['dates'])])
                if 'COUNT' in m['rrule'] and int(m['rrule'].rsplit('=', 1)[1]) != g['left'] or (g['left'] == 1) != (not m['rrule']):
                    bad.append('%s: %d dates left but %r' % (tag, g['left'], m['rrule'])); break
                if made[0] != start or len(made) != len(g['dates']):
                    bad.append('%s: %d reminders for %d dates, first %s (%s)' % (tag, len(made), len(g['dates']), made[0].date(), m['rrule'])); break
                early = [(datetime.date.fromisoformat(d) - x.date()).days - lead for d, x in zip(g['dates'], made)]
                if min(early) < 0 or max(early) > 3 or (m['exact'] and any(early)):
                    bad.append('%s: off by %s days (%s)' % (tag, sorted(set(early)), m['rrule'])); break
            exact += m['exact']
    check(not bad, 'every repeating entry reminds on time, for every date (%d wrong)\n      %s' % (len(bad), '\n      '.join(bad[:6])))
    check(n > 1200 and exact > 700, 'that compared a real number of entries (%d, %d of them exact)' % (n, exact))
    check(set(whys) <= {'over', 'pattern'}, 'the only reasons not to offer one are "nothing left" and "calendars cannot repeat this" (%s)' % sorted(whys))
    wrong = [(r, l) for r, l, g in whys.get('over', []) if any(d > iso(l + 4) for d in g['any'])]
    check(not wrong, '"nothing left" is only said when nothing is left (%s)' % wrong[:2])
    odd = [r for r, l, g in whys.get('pattern', []) if not ((r['freq'] == 'weekly' and r['n'] > 1 and len(r['wd']) > 1) or (r['clamp'] == 'skip' and (r['freq'] == 'monthly' and r['dom'] > 28 and l or r['freq'] == 'yearly' and r['day'] > 28)))]
    check(not odd, 'only a few unusual repeats cannot be handed over whole (%s)' % odd[:2])

    # one date on its own
    one = lambda e, lead, t='09:00', at='09:00': p.evaluate("([e,o,n])=>EventCore.remind(e,o,n)", [e, {'lead': lead, 'time': t}, {'day': iso(0), 'time': at}])
    m = one(ev('a', 'Advance tax', 9), 3)
    check(m['ok'] and (m['date'], m['time'], m['rrule']) == (iso(6), '09:00', '') and m['title'] == 'Advance tax (due 15 Nov)', 'three days before the 15th is the 12th, and the entry says when it is due (%s)' % m)
    m = one(ev('a', 'Dentist', 2, time='16:30'), 0, '16:30')
    check(m['ok'] and (m['date'], m['time'], m['title'], m['mins']) == (iso(2), '16:30', 'Dentist', 60), 'on the day itself it is simply the appointment, an hour long (%s)' % m)
    check(one(ev('a', 'x', 2), 3)['ok'] is False and one(ev('a', 'x', 0), 0)['ok'] is False, 'a reminder that would already have gone off is refused')
    check(one(ev('a', 'x', 0), 0, '18:00')['ok'] is True, 'later today is fine')
    span = p.evaluate("()=>EventCore.span({date:'2026-12-31',time:'23:50',mins:15})")
    check(span == ['20261231T235000', '20270101T000500'], 'an entry late on New Year\'s Eve ends in the new year (%s)' % span)
    q = link(p.evaluate("()=>EventCore.googleUrl({title:'Tax & rent + 50% #1',date:'2026-12-12',time:'09:00',mins:15,rrule:'FREQ=YEARLY;INTERVAL=1'},'Open: https://x.example/a.html#ev=1','Asia/Kolkata')"))
    check(q == {'at': 'https://calendar.google.com/calendar/render', 'action': 'TEMPLATE', 'text': 'Tax & rent + 50% #1', 'dates': '20261212T090000/20261212T091500', 'ctz': 'Asia/Kolkata',
                'details': 'Open: https://x.example/a.html#ev=1', 'recur': 'RRULE:FREQ=YEARLY;INTERVAL=1'}, 'the link carries every character through (%s)' % q)


def due_rules(s):
    p = s.open()
    ask = lambda *items: p.evaluate("""([m, t]) => { const c = EventCore.make({items: () => m, today: () => t}), d = c.due(7);
        return {list: d.list.map(x => [x.e.title, x.e.date, x.late, x.more]), next: d.next && [d.next.title, d.next.date], behind: c.behind(8)}; }""", [doc(*items)['items'], iso(0)])
    d = ask(BILL, ev('a', 'Late', -40), ev('b', 'Now', 0), ev('c', 'Soon', 7), ev('d', 'Far', 8), ev('e', 'Farther', 60), ev('f', 'Did it', 1, state='done', doneAt=MS), ev('g', 'Dropped', 1, state='cancelled', doneAt=MS))
    check(d['list'] == [['Late', iso(-40), True, 0], ['Now', iso(0), False, 0], ['Soon', iso(7), False, 0]], 'overdue however old, today, and seven days ahead; nothing already done or skipped (%s)' % d['list'])
    check(d['next'] == ['Far', iso(8)], 'and the first thing after that (%s)' % d['next'])
    daily = ru('r1', 'Stretch', 'every', start=iso(-10))
    d = ask(BILL, daily, *[occ(daily, n) for n in range(-10, 100)])
    check(d['list'] == [['Stretch', iso(-1), True, 9], ['Stretch', iso(0), False, 0]], 'a daily repeat gives two lines, not seventeen: its last missed date and its next one (%s)' % d['list'])
    check(d['next'] is None, 'and is not repeated as "next" (%s)' % d['next'])
    d = ask(BILL, daily, *[occ(daily, n, **({'state': 'done', 'doneAt': MS} if n == -2 else {})) for n in range(-10, 100)])
    check(d['list'][0] == ['Stretch', iso(-1), True, 0], 'missed dates before the last one done are not counted (%s)' % d['list'])
    d = ask(BILL, daily, *[occ(daily, n, **({'state': 'done', 'doneAt': MS} if n >= -1 and n < 1 else {})) for n in range(-10, 100)])
    check(d['list'] == [['Stretch', iso(1), False, 0]], 'done today: only the next one is left (%s)' % d['list'])
    weekly = ru('r2', 'Bins', 'weekly', wd=[1], start=iso(-4))
    d = ask(BILL, weekly, *[occ(weekly, n) for n in range(3, 180, 7)])
    check(d['list'] == [['Bins', iso(3), False, 0]] and d['next'] is None, 'a weekly repeat does not show a date half a year away as its next one (%s)' % d)
    yearly = ru('r3', 'Insurance', 'yearly', month=9, day=20, start=iso(-380))
    d = ask(BILL, yearly)
    check(d['next'] == ['Insurance', '2027-10-20'] and not d['list'] and not d['behind'], 'a yearly date too far ahead to be a record yet is still named (%s)' % d)
    old = ru('r4', 'Rent', 'monthly', dom=5, start='2026-08-05')
    d = ask(BILL, old, occ(old, '2026-09-05'), occ(old, '2026-11-05'))
    check(d['list'] == [['Rent', '2026-11-05', True, 0]], 'a missed date of a repeat drops off after the archive time, the newer one stays (%s)' % d['list'])
    check(ask(BILL, daily, *[occ(daily, n) for n in range(-10, 3)])['behind'] is True, 'and it knows when the coming days have no records yet')


# ------------------------------------------------------------------ 2. Event Log itself
def everyday(s):
    p = s.open()
    s.tab('types')
    p.locator('#typesBody .chips button', has_text='Bill').click()
    s.tab('today')
    s.add('Pay electricity bill', 2)
    s.add('Old one', -1)
    s.add('Now one', 0, time='18:00')
    check([x.split(' · ')[0] for x in p.locator('#todayBody .sect').all_inner_texts()] == ['OVERDUE', 'TODAY', 'NEXT 7 DAYS'], 'the three groups on Today (%s)' % p.locator('#todayBody .sect').all_inner_texts())
    s.row('Now one').locator('button', has_text='Done').click()
    check(s.one('Now one').get('state') == 'done' and s.one('Now one').get('doneAt'), 'Done is saved, with when')
    s.row('Now one').locator('button', has_text='Reopen').click()
    check(s.one('Now one').get('state') == 'planned' and s.one('Now one').get('doneAt') is None, 'Reopen takes it back')
    s.row('Old one').locator('button', has_text='To today').click()
    check(s.one('Old one').get('date') == iso(0), 'To today moves it')
    s.row('Pay electricity bill').locator('button', has_text='Move').click()
    s.row('Pay electricity bill').locator('input[type=date]').fill(iso(5))
    s.row('Pay electricity bill').locator('button', has_text='Go').click()
    check(s.one('Pay electricity bill').get('date') == iso(5), 'Move changes the date')
    s.row('Old one').locator('button', has_text='Delete').click()
    s.row('Old one').locator('button', has_text='Yes, delete').click()
    check(s.row('Old one').count() == 0 and s.one('Old one') == {'found': 0}, 'Delete removes it')
    s.tab('types')
    p.locator('.tcard button', has_text='Add repeat').click()
    p.locator('#rTitle').fill('Rent')
    p.locator('#rFreq [data-f=monthly]').click()
    p.locator('#rDom').fill('10')
    check('10 Nov 2026' in p.locator('#rPrev').inner_text(), 'the repeat previews its dates (%s)' % p.locator('#rPrev').inner_text())
    p.locator('#rSave').click()
    occs = sorted(i['date'] for i in s.items().values() if i.get('title') == 'Rent' and i['kind'] == 'event')
    check(occs == ['2026-11-10', '2026-12-10', '2027-01-10', '2027-02-10', '2027-03-10', '2027-04-10'], 'half a year of dates is made (%s)' % occs)
    check({i['updatedAt'] for i in s.items().values() if i.get('title') == 'Rent' and i['kind'] == 'event'} == {1}, 'a date the page makes is stamped older than anything you tick, so it can never undo a tick from another device')
    s.open(); s.tab('today')
    check(s.row('Rent').count() == 1 and s.row('Pay electricity bill').count() == 1, 'all there after a reload')


def log_only(s):
    s.seed(BILL, LOG)
    p = s.open()
    s.add('Water purifier service', 5, 'tl')
    e = s.one('Water purifier service')
    check(e.get('state') == 'planned' and e.get('doneAt') is None, 'a date still to come is planned, also with a "log only" type (%s)' % e)
    check(s.row('Water purifier service').locator('.pill').inner_text() == 'planned', '... and shows as planned on Today')
    p.locator('#evType').select_option('tl'); p.locator('#evDate').fill(iso(5))
    check('planned' in p.locator('#evHint').inner_text(), 'the form says so before you add it (%r)' % p.locator('#evHint').inner_text())
    p.locator('#evDate').fill(iso(0))
    check('done' in p.locator('#evHint').inner_text(), 'and says that today or earlier is saved as done (%r)' % p.locator('#evHint').inner_text())
    s.add('Wrote it down', 0, 'tl'); s.add('Wrote it down late', -3, 'tl')
    check(s.one('Wrote it down').get('state') == 'done' and s.one('Wrote it down late').get('state') == 'done', 'today and earlier are recorded as done, as before')
    p.locator('#evType').select_option('tb')
    check(p.locator('#evHint').inner_text() == '', 'an ordinary type needs no remark (%r)' % p.locator('#evHint').inner_text())
    s.tab('calendar')
    p.locator('#calGrid .cell:not(.out)', has=p.locator('.dnum', has_text=re.compile('^20$'))).click()
    p.locator('#dayAddBox > summary').click()
    p.locator('#dTitle').fill('From the calendar'); p.locator('#dType').select_option('tl'); p.locator('#dAdd').click()
    check(s.one('From the calendar').get('state') == 'planned', 'the same when adding from the Calendar tab')


def overdue_stays(s):
    r = ru('r1', 'Rent', 'monthly', dom=1, start='2026-07-01')
    s.seed(BILL, r, occ(r, '2026-08-01'), occ(r, '2026-11-01'), ev('a', 'Renew licence', -45), ev('b', 'Renew passport', -400),
           ev('c', 'Own limit', -20, archiveDays=7), ev('d', 'Long done', -45, state='done', doneAt=MS - 45 * 864e5))
    p = s.open()
    over = p.locator('#todayBody > div').first.locator('.ev .ttl').all_inner_texts()
    check(over == ['Renew passport', 'Renew licence', 'Rent'], 'a missed one-off stays under Overdue until it is ticked or skipped; an old date of a repeat does not (%s)' % over)
    check('1 Nov' in s.row('Rent').inner_text(), 'the repeat shows its latest missed date')
    s.row('Renew passport').locator('button', has_text='Skip').click()
    check(s.row('Renew passport').count() == 0, 'Skip clears it')
    s.tab('history')
    check(p.locator('.hist-row', has_text='Own limit').inner_text().count('archived') == 1, 'a limit set on the event itself still counts')
    p.locator('#gear').click()
    check('until you tick' in p.locator('#settings').inner_text(), 'Settings says so')


def calendar_one(s):
    s.seed(BILL, LOG, ev('a', 'Advance tax', 9, note='private note 4471'), ev('b', 'Dentist', 2, time='16:30'), ev('c', 'Missed thing', -2), ev('d', 'Did it', 0, state='done', doneAt=MS), ev('t', 'Today thing', 0))
    p = s.open()
    s.tab('timeline')
    check(s.row('Advance tax').locator('.calbtn').count() == 1 and s.row('Advance tax').locator('.calbtn').inner_text() == 'Put on my calendar', 'a planned date has the button')
    s.tab('today')
    check(s.row('Missed thing').locator('.calbtn').count() == 0 and s.row('Did it').locator('.calbtn').count() == 0, 'a missed or finished one does not')
    s.row('Dentist').locator('.calbtn').click()
    d = p.locator('#calDlg')
    check(d.is_visible() and 'Dentist' in d.inner_text(), 'it opens a small dialog')
    check(p.locator('#cdScope').is_hidden(), 'a one-off is not asked about repeating')
    q = link(p.locator('#cdGo').get_attribute('href'))
    check(q.get('text') == 'Dentist' and q.get('dates') == '20261108T163000/20261108T173000' and q.get('ctz') == 'Asia/Kolkata' and 'recur' not in q, 'on the day, at its own time (%s)' % q)
    check(p.locator('#cdGo').get_attribute('target') == '_blank' and p.locator('#cdGo').get_attribute('rel') == 'noopener', 'the link opens beside the app')
    check('Save' in d.inner_text(), 'it says that Save in Google Calendar is still needed')
    p.locator('#cdLead [data-l="1"]').click()
    q = link(p.locator('#cdGo').get_attribute('href'))
    check(q.get('dates') == '20261107T090000/20261107T091500' and q.get('text') == 'Dentist (due 8 Nov)', 'a day before: nine in the morning, and the title says when (%s)' % q)
    check('Sat 7 Nov 2026' in p.locator('#cdPrev').inner_text() and '09:00' in p.locator('#cdPrev').inner_text(), 'the preview says the same (%r)' % p.locator('#cdPrev').inner_text())
    p.locator('#cdLead [data-l="3"]').click()
    check(p.locator('#cdGo').is_hidden() and p.locator('#cdFile').is_hidden() and 'passed' in p.locator('#cdPrev').inner_text(), 'three days before is already gone, so there is nothing to open (%r)' % p.locator('#cdPrev').inner_text())
    p.locator('#cdLead [data-l="0"]').click()
    p.locator('#cdTime').fill('15:45')
    check(link(p.locator('#cdGo').get_attribute('href')).get('dates', '').startswith('20261108T154500/'), 'the time can be changed')
    p.locator('#cdX').click()
    check(not d.is_visible() and 'cal' not in s.one('Dentist'), 'closing it changes nothing')

    s.tab('timeline')
    s.row('Advance tax').locator('.calbtn').click()
    p.locator('#cdLead [data-l="3"]').click()
    href = p.locator('#cdGo').get_attribute('href')
    check('4471' not in urllib.parse.unquote(href), 'your note stays out of the link')
    check(('event-log.html#ev=a' in link(href).get('details', '')), 'the entry links back to the date, to tick it off (%s)' % link(href).get('details'))
    p.evaluate("document.getElementById('cdGo').addEventListener('click',e=>e.preventDefault())")     # read the click, never go there
    p.locator('#cdGo').click()
    d.wait_for(state='hidden')
    check('Save' in p.locator('#toast').inner_text(), 'afterwards it reminds you to press Save there (%r)' % p.locator('#toast').inner_text())
    c = s.one('Advance tax').get('cal') or {}
    check(c.get('on') == iso(6) and c.get('lead') == 3 and c.get('date') == iso(9), 'what was sent is remembered with the date (%s)' % c)
    t = s.row('Advance tax').inner_text()
    check('sent to calendar' in t and '3 days before' in t, 'and the row says so (%r)' % t)
    check(s.row('Advance tax').locator('.calbtn').inner_text() == 'Send again', 'the button now offers to send it again')
    s.row('Advance tax').locator('button', has_text='Move').click()
    s.row('Advance tax').locator('input[type=date]').fill(iso(12)); s.row('Advance tax').locator('button', has_text='Go').click()
    check('calendar has the old date' in s.row('Advance tax').inner_text() and s.row('Advance tax').locator('.calbtn').inner_text() == 'Put on my calendar', 'after a move it warns that the calendar has the old date (%r)' % s.row('Advance tax').inner_text())
    s.row('Advance tax').locator('button', has_text='Done').click()
    check('calendar' in p.locator('#toast').inner_text().lower(), 'Done says the calendar entry is still there to delete (%r)' % p.locator('#toast').inner_text())
    s.tab('today')
    s.row('Today thing').locator('.calbtn').click()
    check(link(p.locator('#cdGo').get_attribute('href')).get('dates', '').startswith('20261106T') and p.locator('#cdGo').is_visible(), 'something due today gets a time later today, not one that has passed (%s)' % p.locator('#cdTime').input_value())


def calendar_repeat(s):
    m = ru('r1', 'Rent', 'monthly', dom=5, count=6, start='2026-10-05')
    last = ru('r2', 'Meter reading', 'monthly', dom=-1, start='2026-10-01')
    odd = ru('r3', 'Odd weeks', 'weekly', n=2, wd=[0, 1], start=iso(-4))
    s.seed(BILL, m, last, odd)
    p = s.open()
    s.tab('timeline')
    s.page.locator('#tlRange [data-r=next90]').click()
    s.row('Rent').first.locator('.calbtn').click()
    check(p.locator('#cdScope').is_visible() and p.locator('#cdScope .on').get_attribute('data-s') == 'all', 'a repeat offers the whole repeat first')
    q = link(p.locator('#cdGo').get_attribute('href'))
    check(q.get('recur') == 'RRULE:FREQ=MONTHLY;INTERVAL=1;BYMONTHDAY=5;COUNT=4' and q.get('dates', '').startswith('20261205T090000/'), 'the four that are left, from the next one (%s)' % q)
    check('Every month on the 5th, 4 times' in p.locator('#cdPrev').inner_text(), 'in words too (%r)' % p.locator('#cdPrev').inner_text())
    p.locator('#cdScope [data-s=one]').click()
    q = link(p.locator('#cdGo').get_attribute('href'))
    check('recur' not in q and q.get('dates', '').startswith('20261205T'), 'or only this date (%s)' % q)
    p.locator('#cdScope [data-s=all]').click(); p.locator('#cdLead [data-l="7"]').click()
    check('BYMONTHDAY=26;COUNT=4' in link(p.locator('#cdGo').get_attribute('href')).get('recur', '') and 'month before' in p.locator('#cdPrev').inner_text(), 'a week before the 5th falls in the month before, and it says what that means (%r)' % p.locator('#cdPrev').inner_text())
    p.evaluate("document.getElementById('cdGo').addEventListener('click',e=>e.preventDefault())")
    p.locator('#cdGo').click(); p.locator('#calDlg').wait_for(state='hidden')
    check('sent to calendar' in s.row('Rent').nth(1).inner_text(), 'every date of the repeat now says so (%r)' % s.row('Rent').nth(1).inner_text())
    check('cal' not in [i for i in s.items().values() if i.get('title') == 'Rent' and i['kind'] == 'event'][0], 'it is remembered once, on the repeat')

    s.tab('types')
    rule = lambda t: p.locator('.tcard .rule', has_text=t)
    check('sent to calendar' in rule('Rent').inner_text(), 'the repeat itself says it too')
    rule('Rent').locator('button', has_text='Edit').click(); p.locator('#rTime').fill('08:00'); p.locator('#rSave').click()
    check('sent to calendar' not in rule('Rent').inner_text() and 'calendar has the old dates' in rule('Rent').inner_text(), 'changing the repeat warns that the calendar has the old one (%r)' % rule('Rent').inner_text())
    rule('Meter reading').locator('.calbtn').click()
    check(p.locator('#cdLead .on').get_attribute('data-l') == '7', 'the head start you used last is offered again')
    p.locator('#cdLead [data-l="0"]').click()
    q = link(p.locator('#cdGo').get_attribute('href'))
    check('BYMONTHDAY=28' in q.get('recur', '') and 'COUNT' not in q.get('recur', '') and 'never late' in p.locator('#cdPrev').inner_text(), 'the last day of the month becomes the 28th, and it says why (%s, %r)' % (q.get('recur'), p.locator('#cdPrev').inner_text()))
    p.keyboard.press('Escape')
    rule('Odd weeks').locator('.calbtn').click()
    check(p.locator('#cdGo').is_hidden() and 'one date at a time' in p.locator('#cdPrev').inner_text(), 'a repeat calendars get wrong is not handed over whole (%r)' % p.locator('#cdPrev').inner_text())
    p.locator('#cdScope [data-s=one]').click()
    check(p.locator('#cdGo').is_visible(), 'its dates still can be, one at a time')
    p.keyboard.press('Escape')
    rule('Rent').locator('button', has_text='Pause').click()
    check(rule('Rent').locator('.calbtn').count() == 0, 'a paused repeat has no calendar button')


def calendar_file(s):
    r = ru('r1', 'Rent; flat, 2nd', 'monthly', dom=5, start='2026-10-05')
    s.seed(BILL, r)
    p = s.open()
    s.tab('types')
    p.locator('.tcard .rule .calbtn').click()
    p.locator('#cdLead [data-l="1"]').click()
    with p.expect_download() as d:
        p.locator('#cdFile').click()
    raw = open(d.value.path(), 'rb').read().decode('utf-8')
    L = raw.split('\r\n')
    check(d.value.suggested_filename.endswith('.ics'), 'it is a calendar file (%s)' % d.value.suggested_filename)
    for want in ('BEGIN:VCALENDAR', 'DTSTART;TZID=Asia/Kolkata:20261204T090000', 'DTEND;TZID=Asia/Kolkata:20261204T091500', 'RRULE:FREQ=MONTHLY;INTERVAL=1;BYMONTHDAY=4',
                 'SUMMARY:Rent\\; flat\\, 2nd (due on the 5th)', 'BEGIN:VALARM', 'TRIGGER:PT0M', 'END:VCALENDAR'):
        check(want in L, 'the file has the line %s\n%s' % (want, raw if want == 'BEGIN:VCALENDAR' else ''))
    check('sent to calendar' in p.locator('.tcard .rule').inner_text(), 'and that counts as sent')


def offers(s):
    s.seed(BILL, LOG)
    p = s.open()
    s.add('Renew licence', 20)
    b = p.locator('#toast button')
    check(b.count() == 1 and b.inner_text() == 'Put on my calendar', 'right after adding a date still to come, the calendar is one tap away')
    b.click()
    check(p.locator('#calDlg').is_visible() and 'Renew licence' in p.locator('#calDlg').inner_text(), 'and that opens it for that date')
    p.keyboard.press('Escape')
    s.add('Past thing', -2)
    check(p.locator('#toast button').count() == 0, 'nothing is offered for a date gone by')
    p.clock.run_for(12000)
    check('on' not in (p.locator('#toast').get_attribute('class') or '').split(), 'the message goes away by itself')


def deep_links(s):
    s.seed(BILL, ev('a', 'Due soon', 3), ev('z', 'Far away', 100), ev('y', 'Long gone', -100, state='done', doneAt=MS - 90 * 864e5))
    p = s.open('#ev=a')
    check(s.row('Due soon').count() == 1 and 'hit' in s.row('Due soon').get_attribute('class'), 'a link to a date opens Today with that date marked')
    check('#' not in p.url, 'the address is clean again, so a reload does not jump (%s)' % p.url)
    p = s.open('#ev=z')
    check(p.locator('.tab[aria-selected=true]').get_attribute('data-tab') == 'calendar' and s.row('Far away').count() == 1, 'one that is not on Today opens on its day in the Calendar')
    p = s.open('#ev=y')
    check(s.row('Long gone').count() == 1, 'also when it is long gone')
    p = s.open('#ev=%E0%A4%A')
    check(p.locator('#p-today').is_visible(), 'a damaged link just opens Today')
    p = s.open('#ev=nothing')
    check(p.locator('#p-today').is_visible(), 'a date that no longer exists just opens Today')
    p = s.open('#add')
    check(p.locator('#evTitle').is_visible() and p.evaluate("document.activeElement.id") == 'evTitle', '#add opens the form, ready to type')


# ------------------------------------------------------------------ 3. Home
def home_empty(s):
    p = s.home()
    check(p.locator('#dueWrap').is_visible() and p.locator('#dueList li').count() == 0, 'with nothing planned there is no list')
    check('Event Log' in p.locator('#dueHint').inner_text() and p.locator('#dueHint a').get_attribute('href') == 'event-log.html#add', 'just one line on what would show here, and a link to add a date (%r)' % p.locator('#dueHint').inner_text())
    check(p.evaluate("Object.keys(localStorage).filter(k=>/event/.test(k))") == [], 'and nothing is saved for it')


def home_list(s):
    r = ru('r1', 'Stretch', 'every', start=iso(-3))
    s.seed(BILL, r, *[occ(r, n) for n in range(-3, 30)], ev('a', 'Renew licence', -45), ev('b', 'Pay electricity bill', 0, time='18:00'), ev('c', 'Dentist', 1), ev('d', 'Advance tax', 40))
    p = s.home()
    p.locator('#dueList li').first.wait_for()
    want = ['Renew licence | overdue · Tue 22 Sep', 'Stretch | overdue · yesterday, and 2 earlier · repeats', 'Pay electricity bill | today · 18:00', 'Stretch | today · repeats', 'Dentist | tomorrow']
    check(s.due() == want, 'overdue, today and the next seven days, in order\n      got  %s\n      want %s' % (s.due(), want))
    check('After that: Advance tax, Wed 16 Dec' in p.locator('#dueNext').inner_text(), 'and what comes after (%r)' % p.locator('#dueNext').inner_text())
    check('2 overdue' in p.locator('#dueCount').inner_text(), 'the heading counts what is overdue (%r)' % p.locator('#dueCount').inner_text())
    a = p.locator('#dueList li', has_text='Dentist').locator('a')
    check(a.get_attribute('href') == 'event-log.html#ev=c' and a.get_attribute('target') == '_blank' and a.get_attribute('rel') == 'noopener', 'a title opens that date in Event Log')
    before = p.evaluate("localStorage.getItem('eventlog.doc')")
    p.locator('#dueList li', has_text='Dentist').locator('input.tick').click()
    check(not any('Dentist' in x for x in s.due()), 'a tick takes it off the list')
    got = s.one('Dentist', HOME_CACHE)
    check(got.get('state') == 'done' and got.get('doneAt') and got.get('updatedAt', 0) > MS - 1000, 'it is saved as done, with when (%s)' % got)
    check('Dentist' in p.locator('#undoMsg').inner_text(), 'with an Undo (%r)' % p.locator('#undoMsg').inner_text())
    p.locator('#undoBtn').click()
    check('Dentist | tomorrow' in s.due() and s.one('Dentist', HOME_CACHE).get('state') == 'planned', 'Undo puts it back')
    check(p.evaluate("localStorage.getItem('eventlog.doc')") == before, 'Home never writes over Event Log\'s own copy')
    p.locator('#dueList li', has_text='and 2 earlier').locator('input.tick').click()
    check(sum('Stretch' in x for x in s.due()) == 1, 'ticking a repeat\'s last missed date clears the earlier ones from the list (%s)' % s.due())
    s.home()
    p.locator('#dueList li').first.wait_for()
    check(sum('Stretch' in x for x in s.due()) == 1, 'and it is still so after a reload')
    # to-dos and their Undo work as before, beside it
    p.locator('#todoText').fill('Call bank'); p.locator('#todoAddBtn').click()
    p.locator('#todoOpen li button.del').click(); p.locator('#undoBtn').click()
    check(p.locator('#todoOpen li .t').all_inner_texts() == ['Call bank'], 'a deleted to-do comes back with the same button')


def home_both_ways(s):
    s.seed(BILL, ev('a', 'Pay electricity bill', 0), ev('b', 'Dentist', 1))
    p = s.home()
    p.locator('#dueList li').first.wait_for()
    check(p.locator('#dueTrouble').is_hidden(), 'no remark about saving before anything is ticked')
    p.locator('#dueList li', has_text='Pay electricity bill').locator('input.tick').click()
    check('this device' in p.locator('#dueTrouble').inner_text(), 'signed out, it says the tick is on this device only (%r)' % p.locator('#dueTrouble').inner_text())
    s.open()
    check(s.row('Pay electricity bill').locator('.pill').inner_text() == 'done', 'ticked on Home, done in Event Log, without signing in')
    s.row('Dentist').locator('button', has_text='Done').click()
    s.home()
    p.wait_for_function("!document.querySelector('#dueList li')")
    check(p.locator('#dueList li').count() == 0, 'done in Event Log, gone from Home')
    # both open at once: each follows the other without a reload
    e = s.new_page(); s.open(page=e)
    e.locator('#addBox > summary').click(); e.locator('#evTitle').fill('New date'); e.locator('#evDate').fill(iso(2)); e.locator('#evAdd').click()
    p.locator('#dueList li', has_text='New date').wait_for()
    check(True, 'added in one tab, it appears on Home in the other')
    p.locator('#dueList li', has_text='New date').locator('input.tick').click()
    e.wait_for_function("[...document.querySelectorAll('#p-today .ev')].some(r=>/New date/.test(r.textContent)&&r.querySelector('.pill').textContent==='done')||![...document.querySelectorAll('#p-today .ev')].some(r=>/New date/.test(r.textContent))")
    check([i['state'] for i in s.items('eventlog.doc', e).values() if i.get('title') == 'New date'] == ['done'], 'ticked on Home, it is done in the open Event Log tab')


def home_drive(s):
    s.ctx.add_init_script(TOKEN)
    s.drive = FakeDrive(event_log=doc(BILL, ev('a', 'Pay electricity bill', 0), ev('b', 'Dentist', 1)))
    p = s.home()
    p.locator('#dueList li').first.wait_for()
    check(len(s.due()) == 2, 'signed in, the list comes from Drive (%s)' % s.due())
    p.clock.run_for(8000); p.wait_for_timeout(300)
    check(s.drive.writes == [], 'looking writes nothing (%s)' % s.drive.writes)
    p.locator('#dueList li', has_text='Dentist').locator('input.tick').click()
    p.clock.run_for(8000); p.wait_for_timeout(500)
    check(s.drive.doc('event-log.json')['items']['b']['state'] == 'done' and set(s.drive.writes) == {'event-log.json'}, 'a tick is saved to Event Log\'s own file (%s)' % s.drive.writes)
    s.open(); p.clock.run_for(4000); p.wait_for_timeout(400)
    n = len(s.drive.writes)
    s.add('Added there', 3); p.clock.run_for(8000); p.wait_for_timeout(500)
    m = len(s.drive.writes)
    check(m == n + 1 and 'Added there' in json.dumps(s.drive.doc('event-log.json')), 'Event Log saves as before, once (%d)' % (m - n))
    s.home()
    p.locator('#dueList li', has_text='Added there').wait_for()
    p.clock.run_for(8000); p.wait_for_timeout(500)
    check(len(s.drive.writes) == m, 'and Home picks it up without saving it again (%s)' % s.drive.writes[m:])


def home_drive_empty(s):
    s.ctx.add_init_script(TOKEN)
    s.drive = FakeDrive()
    p = s.home()
    p.clock.run_for(8000); p.wait_for_timeout(500)
    check(p.locator('#dueHint').is_visible(), 'someone who never used Event Log sees the one-line hint')
    check(s.drive.writes == [], 'and no file is made for it in Drive (%s)' % s.drive.writes)


def home_makes_dates(s):
    r = ru('r1', 'Rent', 'monthly', dom=8, start='2026-01-08')
    s.seed(BILL, r)                       # the repeat is known, but Event Log was not opened for so long that its dates ran out
    p = s.home()
    p.locator('#dueList li').first.wait_for()
    check(s.due() == ['Rent | Sun 8 Nov · repeats'], 'the coming date of a repeat is there anyway (%s)' % s.due())
    e = s.one('Rent', HOME_CACHE) if len([1 for i in s.items(HOME_CACHE).values() if i.get('title') == 'Rent' and i['kind'] == 'event']) == 1 else [i for i in s.items(HOME_CACHE).values() if i.get('title') == 'Rent' and i['kind'] == 'event'][0]
    check(e.get('updatedAt') == 1, 'made with the same old stamp, so it never undoes a tick from another device (%s)' % e)


def home_stale_copy(s):
    """An old copy of the file in this browser must not bring back what was deleted on another device."""
    s.ctx.add_init_script(TOKEN)
    s.drive = FakeDrive(event_log=doc(BILL, ev('a', 'Still there', 1)))
    old = {'doc': doc(BILL, ev('a', 'Still there', 1), ev('x', 'Deleted elsewhere', 1)), 'dirty': False, 'fileId': 'file1', 'folderId': 'folder0', 'remoteModified': '2026-01-01T00:00:00.000Z'}
    new = {'doc': doc(BILL, ev('a', 'Still there', 1)), 'dirty': False, 'fileId': 'file1', 'folderId': 'folder0', 'remoteModified': '2026-10-01T00:00:00.000Z'}
    s.ctx.add_init_script("if(location.protocol==='http:'&&!localStorage.getItem('eventlog.doc')){localStorage.setItem('eventlog.doc',%s);localStorage.setItem('home.eventlog',%s);}" % (json.dumps(json.dumps(old)), json.dumps(json.dumps(new))))
    p = s.home()
    p.locator('#dueList li').first.wait_for(); p.clock.run_for(8000); p.wait_for_timeout(400)
    check(s.due() == ['Still there | tomorrow'], 'Home does not take it from Event Log\'s older copy (%s)' % s.due())
    check(s.drive.writes == [], 'and writes nothing (%s)' % s.drive.writes)


def home_installed(s):
    s.ctx.add_init_script('window.APPNAV_TEST_INSTALLED=true')
    s.seed(BILL, ev('a', 'Dentist', 1))
    p = s.home()
    p.locator('#dueList li a').click()
    p.wait_for_url('**/event-log.html*')
    check(len(s.ctx.pages) == 1 and 'hit' in s.row('Dentist').get_attribute('class'), 'in the installed app a title opens in the same window, on that date')


def layout(s):
    r = ru('r1', 'A repeat with quite a long name that has to wrap', 'monthly', dom=-1, start='2026-10-31')
    s.seed(BILL, LOG, r, ev('a', 'A fairly long name that should wrap on a phone rather than push the page sideways', 2, time='10:15'), ev('b', 'Renew licence', -45),
           ev('c', 'Advance tax', 6, cal={'on': iso(3), 'at': '09:00', 'lead': 3, 'date': iso(6), 'key': iso(6) + '|'}))
    p, w = s.page, s.width
    wide = lambda what: check(p.evaluate('document.documentElement.scrollWidth') <= w, 'no sideways scrolling at %d px: %s (%d)' % (w, what, p.evaluate('document.documentElement.scrollWidth')))
    shot = lambda name: SHOTS and p.screenshot(path=os.path.join(SHOTS, '%s-%s-%d-%s.png' % (s.label.strip('/'), name, w, s.scheme)), full_page=name in ('today', 'home', 'types'))
    s.open(); wide('Today'); shot('today')
    s.add('Another date', 12); wide('after adding'); shot('toast')
    box = p.locator('#toast').bounding_box()
    check(box['x'] >= 0 and box['x'] + box['width'] <= w, 'the message with its button fits (%s)' % box)
    s.tab('types'); wide('Types'); shot('types')
    p.locator('.tcard .rule .calbtn').click()
    p.locator('#calDlg').wait_for(); wide('the dialog'); shot('dialog')
    d = p.locator('#calDlg').bounding_box()
    check(d['x'] >= 0 and d['x'] + d['width'] <= w and d['y'] >= 0, 'the dialog fits the screen (%s)' % d)
    head = p.evaluate("(()=>{var d=document.querySelector('#calDlg').getBoundingClientRect(),h=document.querySelector('#calDlg .dlgh').getBoundingClientRect(),t=document.querySelector('#calDlg .dlgh span').getBoundingClientRect(),b=document.querySelector('#cdWhat').getBoundingClientRect();return [h.left-d.left,d.right-h.right,h.top-d.top,t.left-b.left].map(Math.round)})()")
    check(max(map(abs, head)) <= 2, 'the title bar fills the width and lines up with the text (%s)' % head)
    p.set_viewport_size({'width': w, 'height': 664}); shot('short')              # what an iPhone's browser leaves of the screen
    for sel in ('#cdHow', '#cdGo', '#cdFile', '#cdX'):
        b = p.locator(sel).bounding_box()
        check(b['y'] >= 0 and b['y'] + b['height'] <= 664, '%s is in view without scrolling, also on a short screen (%s)' % (sel, b))
    p.set_viewport_size({'width': w, 'height': 844})
    check('on' not in (p.locator('#toast').get_attribute('class') or '').split(), 'no older message shows behind it')
    small = p.evaluate("[...document.querySelectorAll('#calDlg button,#calDlg a,#calDlg input')].filter(e=>e.offsetParent&&e.getBoundingClientRect().height<30).map(e=>e.id||e.textContent)")
    check(small == [], 'everything in it is big enough to tap (%s)' % small)
    if s.label == 'docs/':
        s.home(); p.locator('#dueList li').first.wait_for(); wide('Home'); shot('home')
        tap = p.evaluate("Math.min(...[...document.querySelectorAll('#dueList input.tick')].map(e=>Math.min(e.getBoundingClientRect().width,e.getBoundingClientRect().height)))")
        check(tap >= 32, 'the ticks on Home are at least 32 px (%s)' % tap)


BOTH = ('docs/', 'site/')
SECTIONS = [  # name, what, halves, viewport, colour scheme
    ('reminders against dateutil', reminders, ('docs/',), None, 'light'),
    ('what is due', due_rules, ('docs/',), None, 'light'),
    ('everyday use', everyday, BOTH, None, 'light'),
    ('log only', log_only, BOTH, None, 'light'),
    ('overdue stays', overdue_stays, BOTH, None, 'light'),
    ('calendar: one date', calendar_one, BOTH, None, 'light'),
    ('calendar: a repeat', calendar_repeat, BOTH, None, 'light'),
    ('calendar: the file', calendar_file, BOTH, None, 'light'),
    ('calendar: offered after adding', offers, BOTH, None, 'light'),
    ('deep links', deep_links, BOTH, None, 'light'),
    ('home: nothing planned', home_empty, ('docs/',), None, 'light'),
    ('home: the list', home_list, ('docs/',), None, 'light'),
    ('home: both ways', home_both_ways, ('docs/',), None, 'light'),
    ('home: with Drive', home_drive, ('docs/',), None, 'light'),
    ('home: Drive without Event Log', home_drive_empty, ('docs/',), None, 'light'),
    ('home: dates that ran out', home_makes_dates, ('docs/',), None, 'light'),
    ('home: an old copy', home_stale_copy, ('docs/',), None, 'light'),
    ('home: installed', home_installed, ('docs/',), None, 'light'),
] + [('layout %d %s' % (w, c), layout, BOTH, (w, 844), c) for w in (390, 1280) for c in ('light', 'dark')]

BROWSER = []


def start_worker():
    BROWSER.append(sync_playwright().start().chromium.launch(channel='chrome', headless=not HEADED))


def run_job(job):
    """One section of one half, in a fresh context. Returns its own counts, so nothing is lost or counted twice."""
    label, name = job
    fn, vp, scheme = next((f, v, c) for n, f, _, v, c in SECTIONS if n == name)
    PASSES[0], FAILS[:], SECTION[0], t = 0, [], '%s %s' % (label, name), time.time()
    httpd, base = serve(os.path.join(ROOT, label.strip('/')) if label == 'docs/' else ROOT)
    s = Session(BROWSER[0], base + ('' if label == 'docs/' else 'site/'), label, viewport=vp or (1280, 900), scheme=scheme)
    s.scheme = scheme
    try:
        fn(s)
    except Exception as e:
        check(False, 'crashed: %s: %s' % (type(e).__name__, ' / '.join(str(e).splitlines()[:3])[:400]))
    finally:
        s.finish()
        httpd.shutdown()
    return job, PASSES[0], list(FAILS), time.time() - t


def main():
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
    arg = lambda name, fb=None: next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--%s=' % name)), fb)
    only = [a.split('=', 1)[1].lower() for a in sys.argv if a.startswith('--only=')]
    jobs = [(h, x[0]) for x in SECTIONS if not only or any(o in x[0].lower() for o in only) for h in x[2]]
    passed, fails, seen, times, t0 = 0, [], set(), [], time.time()
    with multiprocessing.Pool(1 if HEADED else min(int(arg('jobs', '6')), max(1, len(jobs))), start_worker) as pool:
        for job, ok, bad, secs in pool.imap_unordered(run_job, jobs, chunksize=1):
            passed += ok; fails += bad; seen.add(job); times.append((secs, '%s %s' % job))
    fails += ['%s %s never ran' % j for j in jobs if j not in seen]
    if not jobs:
        fails.append('no section has that name')
    print('slowest: ' + ', '.join('%s %.0f s' % (nm, sc) for sc, nm in sorted(times, reverse=True)[:3]))
    print('\n%d checks passed, %d failed, %d sections, %.0f s' % (passed, len(fails), len(seen), time.time() - t0))
    for x in fails:
        print('  ' + x)
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
