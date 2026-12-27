"""Health Record checker: drives the page in headless Chrome, as a phone and a laptop sharing one fake Google Drive.

  python -I tools/check-health-record.py            # docs/health-record.html (built), then site/health-record.html
  python -I tools/check-health-record.py --headed   # watch it
  python -I tools/check-health-record.py --only=read,report,edit,again,devices,doctor,layout,site
  HEALTH_SHOTS=<folder> ... --only=layout           # also save screenshots

Nothing here can reach the real Google Drive: sign-in and Drive are the fakes from check-drop-tray.py (imported, not
copied), and every other outside request is aborted. The clock says 20 December 2026. Every name, value and range below
is made up. Exit code 0 means every check passed; each failure is printed with the section it came from.
"""
import datetime, importlib.util, json, os, re, sys, tempfile

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('check_drop_tray', os.path.join(ROOT, 'tools', 'check-drop-tray.py'))
dt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dt)
dt.PAGE, dt.DOC = 'health-record.html', 'health-record.json'
check, run_section, wait_until, nap, ratio = dt.check, dt.run_section, dt.wait_until, dt.nap, dt.ratio

HEADED = '--headed' in sys.argv
SHOTS = os.environ.get('HEALTH_SHOTS', '')
NOW = datetime.datetime(2026, 12, 20, 9, 0, 0)
TODAY = '2026-12-20'
MS = int(NOW.timestamp() * 1000)


def R(t, v, u='', lo=None, hi=None):
    return {'t': t, 'v': v, 'u': u, 'lo': lo, 'hi': hi}


def T(i, name, every=0, **k):
    return dict({'id': i, 'kind': 'test', 'name': name, 'aka': [], 'every': every, 'on': '', 'onLast': '', 'updatedAt': 1000}, **k)


def P(i, date, *res, **k):
    return dict({'id': i, 'kind': 'report', 'date': date, 'lab': 'City Lab', 'note': '', 'files': [], 'results': list(res), 'createdAt': 1000, 'updatedAt': 1000}, **k)


SAMPLE = [T('t1', 'Haemoglobin'), T('t2', 'Uric acid'), T('t3', 'Ferritin'), T('t4', 'Urine sugar'),
          P('p1', '2025-06-10', R('t1', '14.9', 'g/dL', 13, 17), R('t2', '6.1', 'mg/dL', 3.5, 7.2), R('t3', '20', 'ng/mL', 30, 400)),
          P('p2', '2025-12-12', R('t1', '14.1', 'g/dL', 13, 17), R('t2', '7.0', 'mg/dL', 3.5, 7.2), lab='Other Lab'),
          P('p3', '2026-06-15', R('t1', '12.4', 'g/dL', 12.5, 16.5), R('t2', '7.9', 'mg/dL', 3.5, 7.2), R('t3', '45', 'ng/mL', 30, 400), R('t4', 'Negative'))]


class S(dt.Session):
    def __init__(self, browser, base, fake, viewport=(1280, 900), seed=None, log=None, at=NOW):
        dt.Session.__init__(self, browser, base, fake, viewport=viewport, clock=at)
        self.seed('health.doc', 'health-record', seed)
        self.seed('health.eventlog', 'event-log', log)

    def seed(self, key, app, items):
        if items is not None:
            d = {'doc': {'v': 1, 'app': app, 'items': {i['id']: i for i in items}}, 'dirty': True, 'fileId': '', 'folderId': '', 'remoteModified': ''}
            self.ctx.add_init_script('try{if(!localStorage.getItem(%s))localStorage.setItem(%s,%s);}catch(e){}' % (json.dumps(key), json.dumps(key), json.dumps(json.dumps(d))))

    def open(self, h=''):
        self.page.goto(self.base + dt.PAGE + h)
        self.page.wait_for_function('!!window.HealthRecord')

    def go(self, h):
        self.page.evaluate('(h)=>{location.hash=h;}', h)
        nap(60)

    def hash(self):
        return self.page.evaluate('location.hash')

    def items(self, kind=None, deleted=False):
        return [i for i in self.page.evaluate('HealthRecord.items()').values() if i and (deleted or not i.get('deleted')) and (kind is None or i.get('kind') == kind)]

    def test(self, name):
        return next((t for t in self.items('test') if t['name'] == name), None)

    def log(self, deleted=False):
        """Event Log's events as this page has them, by date"""
        its = self.page.evaluate("JSON.parse(localStorage.getItem('health.eventlog')||'{}').doc") or {'items': {}}
        return sorted([i for i in its['items'].values() if i['id'].startswith('e-hr-') and (deleted or not i.get('deleted'))], key=lambda e: e['id'])

    def elsewhere(self, eid, **k):
        """changes an event the way Event Log does: in its own copy, which this page then picks up"""
        self.page.evaluate("""([id,k])=>{var e=JSON.parse(localStorage.getItem('health.eventlog')).doc.items[id];Object.assign(e,k,{updatedAt:Date.now()+1});
            localStorage.setItem('eventlog.doc',JSON.stringify({doc:{v:1,app:'event-log',items:{[id]:e}},dirty:true}));}""", [eid, k])
        self.page.reload()
        self.page.wait_for_function('!!window.HealthRecord')
        nap(60)

    def rows(self):
        return self.page.eval_on_selector_all('#fRows .res', "l=>l.map(e=>[...e.querySelectorAll('input')].map(i=>i.value))")

    def type_row(self, n, name=None, v=None, u=None, lo=None, hi=None):
        r = self.page.locator('#fRows .res').nth(n)
        for c, x in (('cn', name), ('cv', v), ('cu', u), ('cl', lo), ('ch', hi)):
            if x is not None:
                r.locator('.%s input' % c).fill(x)
                if c == 'cn':
                    r.locator('.cn input').dispatch_event('change')

    def save(self):
        self.page.locator('#fSave').click()
        nap(80)

    def msg(self):
        return self.page.locator('#fMsg').inner_text()

    def toast(self):
        return self.page.locator('#toast').inner_text() if self.page.locator('#toast').is_visible() else ''

    def latest(self):
        return self.page.eval_on_selector_all('#latestList a.row', "l=>l.map(a=>a.innerText.replace(/\\s+/g,' ').trim())")

    def report(self):
        check(not self.errors, 'no page errors: %s' % self.errors[:3])


def with_page(browser, base, name, fn, fake=None, **k):
    s = S(browser, base, fake or dt.FakeDrive(), **k)
    try:
        def one():
            s.open()
            fn(s, s.page)
        run_section(name, one)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ reading text and numbers
LINES = [  # what a lab writes, and what must come out: name, value, unit, low, high
    ('Haemoglobin 14.2 g/dL 13.0 - 17.0', ('Haemoglobin', '14.2', 'g/dL', 13, 17)),
    ('HAEMOGLOBIN  :  14.2   g/dL   (13.0-17.0)', ('HAEMOGLOBIN', '14.2', 'g/dL', 13, 17)),
    ('Uric acid 7.9 H mg/dL 3.5 – 7.2', ('Uric acid', '7.9', 'mg/dL', 3.5, 7.2)),
    ('Uric acid 7.9* mg/dL 3.5 to 7.2', ('Uric acid', '7.9', 'mg/dL', 3.5, 7.2)),
    ('Total cholesterol 182 mg/dL < 200', ('Total cholesterol', '182', 'mg/dL', None, 200)),
    ('HDL cholesterol 48 mg/dL > 40', ('HDL cholesterol', '48', 'mg/dL', 40, None)),
    ('Triglycerides 140 mg/dL Up to 150', ('Triglycerides', '140', 'mg/dL', None, 150)),
    ('HbA1c 5.4 % 4.0 - 5.6', ('HbA1c', '5.4', '%', 4, 5.6)),
    ('Vitamin B12 310 pg/mL 187 - 833', ('Vitamin B12', '310', 'pg/mL', 187, 833)),
    ('Vitamin D (25-OH) 28.4 ng/mL 30 - 100', ('Vitamin D (25-OH)', '28.4', 'ng/mL', 30, 100)),
    ('25-OH Vitamin D 28.4 ng/mL 30 - 100', ('25-OH Vitamin D', '28.4', 'ng/mL', 30, 100)),
    ('CA 125 12.3 U/mL 0 - 35', ('CA 125', '12.3', 'U/mL', 0, 35)),
    ('CRP <0.5 mg/L 0 - 5', ('CRP', '<0.5', 'mg/L', 0, 5)),
    ('CRP < 0.5 mg/L 0 - 5', ('CRP', '<0.5', 'mg/L', 0, 5)),
    ('Platelet count 2,50,000 /µL 1,50,000 - 4,10,000', ('Platelet count', '2,50,000', '/µL', 150000, 410000)),
    ('Iron 85 65 - 175 µg/dL', ('Iron', '85', 'µg/dL', 65, 175)),
    ('Albumin/Globulin ratio 1.4 1.1 - 2.2', ('Albumin/Globulin ratio', '1.4', '', 1.1, 2.2)),
    ('Sodium\t139\tmmol/L\t136 - 145', ('Sodium', '139', 'mmol/L', 136, 145)),
    ('Ferritin 45 ng/mL', ('Ferritin', '45', 'ng/mL', None, None)),
    ('ESR 12 mm/hr 0 - 15', ('ESR', '12', 'mm/hr', 0, 15)),
]
NOISE = ['12 - 15', 'Page 1 of 3', 'Age 40 Years / Male', 'Patient ID 4471 10-20', 'Collected 12/12/2026 08:10', 'Phone 080 1234 5678', 'Reference range 4 - 10', 'Method: photometry',
         'Interpretation of results', 'Sample type Serum', 'Printed on 12-Dec-2026', 'Total 5 pages', 'Registration no 123 100 - 200']


def read(browser, base):
    def numbers(s, p):
        for line, want in LINES:
            got = p.evaluate('(t)=>HealthRecord.parse(t).map(x=>[x.name,x.v,x.u,x.lo,x.hi])', line)
            check(got == [list(want)], 'read %r as %s (%s)' % (line, want, got))
        for line in NOISE:
            got = p.evaluate('(t)=>HealthRecord.parse(t).map(x=>[x.name,x.v,x.u,x.lo,x.hi])', line)
            check(got == [], 'left alone: %r (%s)' % (line, got))
        # a PDF that gives one cell per line, and a whole table with a heading and noise around it
        cells = 'Test Name\nResult\nUnit\nReference\nHaemoglobin\n14.2\ng/dL\n13.0 - 17.0\nUric acid\n7.9\nH\nmg/dL\n3.5 - 7.2\nPage 1 of 2'
        got = p.evaluate('(t)=>HealthRecord.parse(t).map(x=>[x.name,x.v,x.u,x.lo,x.hi])', cells)
        check(got == [['Haemoglobin', '14.2', 'g/dL', 13, 17], ['Uric acid', '7.9', 'mg/dL', 3.5, 7.2]], 'one cell per line is put together again (%s)' % got)
        got = p.evaluate('(t)=>HealthRecord.parse(t).map(x=>x.name)', '\n'.join([x for x, _ in LINES] + NOISE))
        check(got == [w[0] for _, w in LINES], 'all the lines at once give the same tests, and none from the noise (%s)' % got)
        # dates: the day of the sample, day first, never one still to come
        for text, want in (('Collected on: 12/11/2026 08:10\nReported: 14/11/2026', '2026-11-12'), ('Reported 14-Nov-2026', '2026-11-14'),
                           ('Sample drawn 3 Oct 2026', '2026-10-03'), ('Date 31/02/2026', ''), ('Report date 01/01/2030', ''), ('Haemoglobin 14.2', '')):
            got = p.evaluate('(t)=>HealthRecord.date(t)', text)
            check(got == want, 'the date in %r is %r (%r)' % (text, want, got))
        for v, want in (('14.2', ['', 14.2]), ('<0.01', ['<', .01]), ('≥ 90', ['>', 90]), ('1,20,000', ['', 120000]), ('120,000', ['', 120000]), ('3,2', None), ('Negative', None), ('120/80', None), ('', None), ('.5', ['', .5])):
            got = p.evaluate('(v)=>{var n=HealthRecord.num(v);return n&&[n.op,n.n];}', v)
            check(got == want, 'the number in %r is %s (%s)' % (v, want, got))
        for v, lo, hi, want in (('5', 4, 6, 'in'), ('4', 4, 6, 'in'), ('6', 4, 6, 'in'), ('3.9', 4, 6, 'low'), ('6.1', 4, 6, 'high'), ('5', None, 6, 'in'), ('7', None, 6, 'high'), ('3', 4, None, 'low'),
                                ('9', 4, None, 'in'), ('5', None, None, 'none'), ('Negative', 4, 6, 'none'), ('<0.01', .4, 4, 'low'), ('<5', 4, 6, 'none'), ('<0.5', None, 5, 'in'), ('>90', 60, None, 'in'),
                                ('>100', 4, 60, 'high'), ('>5', 4, 6, 'none'), ('0', 0, 5, 'in')):
            got = p.evaluate('([v,lo,hi])=>HealthRecord.state({v:v,lo:lo,hi:hi})', [v, lo, hi])
            check(got == want, '%s against %s to %s is "%s" (%s)' % (v, lo, hi, want, got))
    with_page(browser, base, 'numbers, ranges and pasted lines', numbers)

    def paste(s, p):
        check(p.locator('#latestEmpty').is_visible() and p.locator('#dueCard').is_hidden(), 'an empty record says what to do')
        p.locator('#pasteBtn').click()
        nap(60)
        check(p.locator('#pasteBox').is_visible(), 'Paste results opens the form with the box ready')
        p.locator('#pasteBox').fill('hello')
        p.locator('#pasteGo').click()
        check('No results found' in s.toast() and p.locator('#pasteBox').input_value() == 'hello', 'text without results says so and stays (%r)' % s.toast())
        p.locator('#pasteBox').fill('Collected 12/11/2026\nHaemoglobin 14.2 g/dL 13.0 - 17.0\nUric acid 7.9 H mg/dL 3.5 - 7.2\nPage 1 of 1')
        p.locator('#pasteGo').click()
        check(s.rows() == [['Haemoglobin', '14.2', 'g/dL', '13', '17'], ['Uric acid', '7.9', 'mg/dL', '3.5', '7.2']], 'each line becomes a row to check (%s)' % s.rows())
        check(p.locator('#fDate').input_value() == '2026-11-12', 'the date of the sample is filled in')
        check('Uric acid 7.9 H mg/dL 3.5 - 7.2' in p.locator('#fRows').inner_text(), 'the original line is under each row')
        check(s.items('report') == [], 'nothing is saved before you say so')
        s.type_row(0, v='14.3')
        s.save()
        r = s.items('report')
        check(len(r) == 1 and [x['v'] for x in r[0]['results']] == ['14.3', '7.9'] and 'src' not in json.dumps(r), 'saved as corrected, without the pasted text (%s)' % r)
        check('1 outside range' in s.toast(), 'the message counts what is outside (%r)' % s.toast())
        # next time the names it knows are used, however the lab writes them
        s.go('#paste')
        p.locator('#pasteBox').fill('HAEMOGLOBIN: 13.9 g/dL 13.0 - 17.0')
        p.locator('#pasteGo').click()
        check(s.rows()[0][0] == 'Haemoglobin', 'a known test keeps its own name (%s)' % s.rows())
        s.save()
        check(len(s.items('test')) == 2 and len(s.items('report')) == 2, 'no second Haemoglobin')
    with_page(browser, base, 'paste a report', paste)


# ------------------------------------------------------------------ adding and looking
def report(browser, base):
    def add(s, p):
        p.locator('#addBtn').click()
        nap(60)
        check(p.locator('#fDate').input_value() == TODAY and p.locator('#fSame').is_hidden() and p.locator('#fDelete').is_hidden(), 'a new report starts today')
        s.save()
        check('at least one result' in s.msg(), 'an empty report is not saved (%r)' % s.msg())
        s.type_row(0, 'Haemoglobin', '14.2', 'g/dL', '17', '13')
        s.save()
        check('from high to low' in s.msg(), 'a range the wrong way round is refused (%r)' % s.msg())
        s.type_row(0, lo='abc', hi='17')
        s.save()
        check('must be a number' in s.msg(), 'a range that is not a number is refused (%r)' % s.msg())
        s.type_row(0, v='14,2', lo='13')
        s.save()
        check('14.2' in s.msg() and 'point' in s.msg(), 'a decimal comma is pointed out (%r)' % s.msg())
        s.type_row(0, v='14.2')
        p.locator('#fRows .res .ch input').press('Enter')
        check(len(s.rows()) == 2 and s.items('report') == [], 'Enter moves to a new line, it does not save')
        s.type_row(1, 'haemoglobin ', '9')
        s.save()
        check('there twice' in s.msg(), 'the same test twice is refused (%r)' % s.msg())
        s.type_row(1, 'Uric acid', '7.9', 'mg/dL', '3.5', '7.2')
        p.locator('#fMore').click()
        s.type_row(2, v='5')
        s.save()
        check('name' in s.msg(), 'a value without a name is refused (%r)' % s.msg())
        s.type_row(2, 'Ferritin', '<5', 'ng/mL', '30', '')
        p.locator('#fDate').fill('2026-12-21')
        s.save()
        check('still to come' in s.msg(), 'a date in the future is refused (%r)' % s.msg())
        p.locator('#fDate').fill('2026-12-19')
        p.locator('#fLab').fill('City Lab')
        s.save()
        r = s.items('report')
        check(len(r) == 1 and r[0]['date'] == '2026-12-19' and r[0]['lab'] == 'City Lab' and [(x['v'], x['u'], x['lo'], x['hi']) for x in r[0]['results']] ==
              [('14.2', 'g/dL', 13, 17), ('7.9', 'mg/dL', 3.5, 7.2), ('<5', 'ng/mL', 30, None)], 'saved exactly as typed (%s)' % r)
        got = s.latest()
        check(len(got) == 3 and '14.2' in got[1] and 'In range' in got[1] and 'Above its range' in got[2] and 'Below its range' in got[0], 'Latest says in words where each one stands (%s)' % got)
        p.reload()
        check(len(s.latest()) == 3, 'still there after a reload')
        # the same tests again: units and ranges come along, values do not
        p.locator('#addBtn').click()
        nap(60)
        p.locator('#fSame').click()
        check([x[:1] + x[1:3] for x in s.rows()] == [['Haemoglobin', '', 'g/dL'], ['Uric acid', '', 'mg/dL'], ['Ferritin', '', 'ng/mL']], 'Same tests lists them without values (%s)' % s.rows())
        check(p.locator('#fLab').input_value() == 'City Lab', 'and the lab')
        s.type_row(0, v='13.8')
        s.save()
        check(len(s.items('report')) == 2 and len(max(s.items('report'), key=lambda x: x['date'])['results']) == 1, 'lines left empty are not saved')
        s.go('#add')
        s.type_row(0, 'uric  ACID')
        check(s.rows()[0][2:] == ['mg/dL', '3.5', '7.2'], 'naming a known test brings its unit and range (%s)' % s.rows())
    with_page(browser, base, 'add a report', add)

    def look(s, p):
        got = s.latest()
        check(len(got) == 4 and 'Below its range' in got[1] and 'before: 14.1 on 12 Dec 2025' in got[1] and '15 Jun 2026' in got[1], 'latest, with the one before (%s)' % got)
        check('range' not in got[3].lower() and 'Negative' in got[3], 'a word result is shown, not judged (%s)' % got[3])
        p.locator('#latestFilter .chip').nth(1).click()
        check([x.split(' ')[0] for x in s.latest()] == ['Haemoglobin', 'Uric'], 'the filter keeps what is outside (%s)' % s.latest())
        p.locator('#latestFilter .chip').nth(0).click()
        p.locator('#latestList a.row').nth(1).click()
        nap(60)
        check(p.locator('#tName').inner_text() == 'Haemoglobin' and p.locator('#tVal').inner_text() == '12.4', 'a tap opens the test')
        check(p.locator('#tState').inner_text().endswith('Below its range') and '12.5 – 16.5' in p.locator('#tWhen').inner_text(), 'with its state and range')
        c = p.evaluate("()=>({dots:document.querySelectorAll('#tChart .dot').length,out:document.querySelectorAll('#tChart .dot.out').length,band:document.querySelectorAll('#tChart .band').length})")
        check(c == {'dots': 3, 'out': 1, 'band': 1}, 'the chart has three points, one marked, and the range shaded (%s)' % c)
        rows = p.eval_on_selector_all('#tRows tr', "l=>l.map(r=>r.innerText.replace(/\\s+/g,' ').trim())")
        check(len(rows) == 3 and '15 Jun 2026' in rows[0] and '12.4 g/dL' in rows[0] and '13 – 17' in rows[2] and 'Other Lab' in rows[1], 'the table has every result with its own range (%s)' % rows)
        check('another range' in p.locator('#tNote').inner_text(), 'and says the range has changed')
        b = p.locator('#tChart svg').bounding_box()
        p.mouse.move(b['x'] + 60, b['y'] + 100)
        check('14.9 g/dL' in p.locator('#tChart .tip').inner_text() and '10 Jun 2025' in p.locator('#tChart .tip').inner_text(), 'pointing at the chart shows the nearest result')
        p.mouse.move(5, 5)
        p.locator('#tChart svg').focus()
        p.keyboard.press('ArrowRight')
        p.keyboard.press('ArrowLeft')
        check('14.1 g/dL' in p.locator('#tChart .tip').inner_text(), 'the arrow keys walk along it (%s)' % p.locator('#tChart .tip').inner_text())
        p.locator('#tRows a').first.click()
        nap(60)
        check(s.hash() == '#p=p3' and p.locator('#fTitle').inner_text() == 'Report of 15 Jun 2026', 'a date opens its report')
        p.locator('#fCancel').click()
        nap(120)
        check(s.hash() == '#t=t1', 'Cancel goes back to the test (%s)' % s.hash())
        p.locator('#tBack').click()
        nap(120)
        check(s.hash() == '' and p.locator('#latestView').is_visible(), 'and back to the list')
        s.open('#t=t4')
        check(p.locator('#tChart svg').count() == 0 and p.locator('#tRows tr').count() == 1, 'words have no chart, only the table')
        p.locator('#tRows a').first.click()
        nap(60)
        p.go_back()
        nap(120)
        p.locator('#tBack').click()
        nap(120)
        check('health-record' in p.url and p.locator('#latestView').is_visible(), 'the Back button never leaves the page (%s)' % p.url)
        p.locator('#tabReports').click()
        rep = p.eval_on_selector_all('#reportsList a.row', "l=>l.map(a=>a.innerText.replace(/\\s+/g,' ').trim())")
        check(len(rep) == 3 and rep[0].startswith('15 Jun 2026') and '4 tests' in rep[0] and '2 outside range' in rep[0], 'Reports, newest first (%s)' % rep)
    with_page(browser, base, 'look at results', look, seed=SAMPLE)

    def units(s, p):
        s.go('#t=t1')
        check(p.locator('#tChart .dot').count() == 2 and '1 result in another unit is in the table only' in p.locator('#tNote').inner_text(), 'another unit is never drawn on the same scale (%s)' % p.locator('#tNote').inner_text())
        check(p.locator('#tRows tr').count() == 3, 'but it is in the table')
        s.go('')
        check('before: 141 g/L' in s.latest()[0], 'and named in the list (%s)' % s.latest())
    with_page(browser, base, 'two units', units, seed=[T('t1', 'Haemoglobin'), P('a', '2026-01-10', R('t1', '14.0', 'G/DL', 13, 17)), P('b', '2026-05-10', R('t1', '141', 'g/L', 130, 170)), P('c', '2026-09-10', R('t1', '14.4', 'g/dL', 13, 17))])


def edit(browser, base):
    def change(s, p):
        s.go('#p=p3')
        check(s.rows()[0] == ['Haemoglobin', '12.4', 'g/dL', '12.5', '16.5'] and p.locator('#fDelete').is_visible(), 'a saved report opens for changes (%s)' % s.rows())
        s.type_row(0, v='13.4')
        check('not saved' in p.evaluate('APPNAV_GUARD()'), 'the strip at the top asks before losing them')
        p.locator('#tabLatest').click()
        check('without saving' in p.locator('#fAsk').inner_text() and p.locator('#formView').is_visible(), 'and so do the tabs')
        p.locator('#fAsk button', has_text='No').click()
        p.locator('#fRows .res').nth(3).locator('.rm').click()
        s.save()
        r = next(x for x in s.items('report') if x['id'] == 'p3')
        check([x['v'] for x in r['results']] == ['13.4', '7.9', '45'] and r['createdAt'] == 1000, 'the same report, changed (%s)' % r['results'])
        s.go('#p=p3')
        p.locator('#fDelete').click()
        p.locator('#fAsk button', has_text='Yes').click()
        nap(120)
        check(len(s.items('report')) == 2 and p.locator('#toastAct').is_visible(), 'deleted, with Undo')
        p.locator('#toastAct').click()
        check(len(s.items('report')) == 3, 'Undo brings it back')
    with_page(browser, base, 'change and delete a report', change, seed=SAMPLE)

    def names(s, p):
        s.go('#t=t3')
        p.locator('#tRename').fill('Ferritin (iron store)')
        p.locator('#tSave').click()
        t = s.test('Ferritin (iron store)')
        check(t and t['id'] == 't3' and t['aka'] == ['Ferritin'], 'a new name, and the old one remembered (%s)' % t)
        s.go('#paste')
        p.locator('#pasteBox').fill('FERRITIN 50 ng/mL 30 - 400')
        p.locator('#pasteGo').click()
        check(s.rows()[0][0] == 'Ferritin (iron store)', 'a paste with the old name still finds it (%s)' % s.rows())
        p.locator('#fCancel').click()
        # two names for one test
        s.go('#t=t5')
        p.locator('#tRename').fill('uric acid')
        p.locator('#tSave').click()
        check('already a test called Uric acid' in p.locator('#tAsk').inner_text(), 'joining two tests is asked first')
        p.locator('#tAsk button', has_text='Yes').click()
        nap(80)
        check(s.test('Uric acid, serum') is None and p.locator('#tRows tr').count() == 4 and 'Uric acid, serum' in s.test('Uric acid')['aka'], 'now one test with all its results')
        p.locator('#toastAct').click()
        check(s.test('Uric acid, serum') is not None and next(x for x in s.items('report') if x['id'] == 'p4')['results'][0]['t'] == 't5', 'Undo takes them apart again')
        s.go('#t=t1')
        p.locator('#tRename').fill('Uric acid')
        p.locator('#tSave').click()
        check('stay apart' in s.toast() and s.test('Haemoglobin') is not None, 'two tests of one report are never joined (%r)' % s.toast())
        p.locator('#tDelete').click()
        check('3 results' in p.locator('#tAsk').inner_text(), 'deleting a test says how much goes')
        p.locator('#tAsk button', has_text='Yes').click()
        nap(120)
        check(s.test('Haemoglobin') is None and len(s.items('report')) == 4 and all(x['t'] != 't1' for r in s.items('report') for x in r['results']), 'its results go, the reports stay')
        p.locator('#toastAct').click()
        check(s.test('Haemoglobin') is not None and sum(x['t'] == 't1' for r in s.items('report') for x in r['results']) == 3, 'Undo brings all of it back')
    with_page(browser, base, 'names', names, seed=SAMPLE + [T('t5', 'Uric acid, serum'), P('p4', '2026-02-01', R('t5', '6.6', 'mg/dL', 3.5, 7.2))])

    def draft(s, p):
        s.go('#add')
        s.type_row(0, 'Haemoglobin', '14.2')
        check(p.evaluate('APPNAV_GUARD()') == '', 'a new report is kept as a draft, so leaving is not asked about')
        p.reload()
        check(s.rows()[0][:2] == ['Haemoglobin', '14.2'] and 'not saved' in p.locator('#fHint').inner_text(), 'the phone dropped the page: what you typed is still there')
        p.locator('#fCancel').click()
        nap(120)
        check(p.locator('#toastAct').is_visible() and s.items('report') == [], 'Cancel does not save')
        p.locator('#toastAct').click()
        nap(120)
        check(s.rows()[0][:2] == ['Haemoglobin', '14.2'], 'but it can be brought back')
        s.save()
        s.go('#add')
        check(s.rows()[0][:2] == ['', ''], 'after saving, the next one starts empty')
    with_page(browser, base, 'a half-typed report', draft)


# ------------------------------------------------------------------ test again, and Event Log
def again(browser, base):
    def plan(s, p):
        p.locator('#addBtn').click()
        nap(60)
        s.type_row(0, 'Haemoglobin', '14.2', 'g/dL', '13', '17')
        p.locator('#fMore').click()
        s.type_row(1, 'Uric acid', '6', 'mg/dL')
        p.locator('#fDate').fill('2026-08-31')
        p.locator('#fAgain').select_option('6')
        s.save()
        due = p.locator('#dueList').inner_text()
        check('Haemoglobin and Uric acid' in due and '28 Feb 2027' in due and 'in 2 months' in due, 'six months from 31 August is the last of February (%r)' % due)
        e = s.log()
        check(len(e) == 1 and e[0]['date'] == '2027-02-28' and e[0]['state'] == 'planned' and e[0]['title'] == 'Test again: Haemoglobin and Uric acid', 'one planned date in Event Log, not one per test (%s)' % e)
        ty = p.evaluate("Object.values(JSON.parse(localStorage.getItem('health.eventlog')).doc.items).filter(x=>x.kind==='type')")
        check(len(ty) == 1 and ty[0]['name'] == 'Health' and ty[0]['plannable'] and e[0]['typeId'] == ty[0]['id'], 'under a type called Health (%s)' % ty)
        # one test on its own day
        s.go('#t=' + s.test('Uric acid')['id'])
        p.locator('#tEvery').select_option('3')
        check('30 Nov 2026' in p.locator('#tDue').inner_text() and 'already passed' in p.locator('#tDue').inner_text(), 'it says the date before saving (%r)' % p.locator('#tDue').inner_text())
        p.locator('#tSave').click()
        check([(x['date'], x['title']) for x in s.log()] == [('2026-11-30', 'Test again: Uric acid'), ('2027-02-28', 'Test again: Haemoglobin')], 'now two dates, each with its own test (%s)' % s.log())
        s.go('')
        check('was due 20 days ago' in p.locator('#dueList').inner_text(), 'a late one says so (%r)' % p.locator('#dueList').inner_text())
        # the new result ticks it off, once the date has been there for a day; before that you are still putting things in
        s.go('#add')
        s.type_row(0, 'Uric acid', '6.1')
        p.locator('#fDate').fill('2026-12-18')
        s.save()
        check([(x['date'], x['state']) for x in s.log()] == [('2027-02-28', 'planned'), ('2027-03-18', 'planned')], 'a date made today and overtaken today leaves no trace (%s)' % s.log())
        s.go('#reports')
        p.locator('#reportsList a.row').first.click()
        p.locator('#fDelete').click()
        p.locator('#fAsk button', has_text='Yes').click()
        nap(120)
        check([x['date'] for x in s.log()] == ['2026-11-30', '2027-02-28'], 'and comes back when that report goes (%s)' % s.log())
        s.elsewhere('e-hr-2026-11-30', hrMade='2026-11-01')
        s.go('#add')
        s.type_row(0, 'Uric acid', '6.2')
        s.save()
        e = s.log()
        check([(x['date'], x['state']) for x in e] == [('2026-11-30', 'done'), ('2027-02-28', 'planned'), ('2027-03-20', 'planned')], 'the new result marks it done and plans the next (%s)' % [(x['date'], x['state']) for x in e])
        # a date of your own holds, also when the last result is from today
        s.go('#t=' + s.test('Uric acid')['id'])
        p.locator('#tEvery').select_option('on')
        p.locator('#tOn').fill('2027-01-10')
        p.locator('#tSave').click()
        check([x['date'] for x in s.log() if x['state'] == 'planned'] == ['2027-01-10', '2027-02-28'], 'a date you choose replaces the counted one (%s)' % [x['date'] for x in s.log()])
        s.open('#t=' + s.test('Uric acid')['id'])
        check(p.locator('#tEvery').input_value() == 'on' and p.locator('#tOn').input_value() == '2027-01-10', 'and is still chosen after a reload')
        p.locator('#tEvery').select_option('0')
        p.locator('#tSave').click()
        check([x['date'] for x in s.log() if x['state'] == 'planned'] == ['2027-02-28'], '"Not planned" takes the date away')
        p.locator('#settings summary').click()
        p.locator('#setLog').uncheck()
        check([x['date'] for x in s.log() if x['state'] == 'planned'] == [], 'switched off in Settings, Event Log is left clean')
        p.locator('#setLog').check()
        check([x['date'] for x in s.log() if x['state'] == 'planned'] == ['2027-02-28'], 'and back on')
    with_page(browser, base, 'test again', plan)

    AGAIN = [T('t1', 'Haemoglobin', 6), P('p1', '2026-07-01', R('t1', '14.2', 'g/dL', 13, 17))]

    def hands_off(s, p):
        ids = [x['id'] for x in s.log()]
        check(ids == ['e-hr-2027-01-01'] and s.log()[0]['typeId'] == 'mine', 'your own type called health is used (%s)' % s.log())

        s.elsewhere('e-hr-2027-01-01', title='Blood test, ask about iron', date='2027-01-04')
        s.go('#t=t1')
        check(s.log()[0]['title'] == 'Blood test, ask about iron' and s.log()[0]['date'] == '2027-01-04', 'an event you renamed and moved in Event Log stays as you made it (%s)' % s.log())
        s.elsewhere('e-hr-2027-01-01', state='cancelled')
        check(len(s.log()) == 1 and s.log()[0]['state'] == 'cancelled', 'a skipped one stays skipped')
        s.elsewhere('e-hr-2027-01-01', deleted=True)
        check(s.log() == [], 'a deleted one is not made again')
    with_page(browser, base, 'what you did in Event Log is respected', hands_off, seed=AGAIN,
              log=[{'id': 'mine', 'kind': 'type', 'name': 'health', 'code': 'HL', 'color': 4, 'archiveDays': None, 'plannable': True, 'order': 1, 'updatedAt': 1}])

    # Event Log and Home, in the same browser, signed out
    s = S(browser, base, dt.FakeDrive(), seed=[T('t1', 'Haemoglobin', 6), P('p1', '2026-06-24', R('t1', '14.2', 'g/dL', 13, 17))])
    try:
        def three():
            s.open()
            check([x['date'] for x in s.log()] == ['2026-12-24'], 'due on 24 December (%s)' % s.log())
            home, log = s.ctx.new_page(), s.ctx.new_page()
            for q, f in ((home, 'index.html'), (log, 'event-log.html')):
                q.clock.install(time=NOW)
                q.goto(s.base + f)
            home.locator('#dueList li').wait_for(timeout=5000)
            check('Test again: Haemoglobin' in home.locator('#dueList').inner_text(), 'Home shows it when it is near, without signing in')
            nap(300)
            check('Test again: Haemoglobin' in log.locator('body').inner_text(), 'and Event Log has it')
            s.page.bring_to_front()
            s.go('#add')
            s.type_row(0, 'Haemoglobin', '14.0')
            s.save()
            ok = wait_until(lambda: home.locator('#dueList li').count() == 0, 5)
            check(ok, 'the new result takes it off Home at once')
            home.close(); log.close()
        run_section('Home and Event Log show the date', three)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ Drive: two devices, files
def devices(browser, base):
    fake = dt.FakeDrive()
    a, b = S(browser, base, fake, viewport=(390, 844)), S(browser, base, fake)
    try:
        def both():
            a.open()
            check('Not signed in' in a.page.locator('#authNote').inner_text(), 'signed out, it says where things are kept')
            a.go('#add')
            check(a.page.locator('#fAttach').is_disabled() and 'Sign in' in a.page.locator('#fFileHint').inner_text(), 'files need the sign-in, results do not')
            a.type_row(0, 'Haemoglobin', '14.2', 'g/dL', '13', '17')
            a.page.locator('#fAgain').select_option('6')
            a.save()
            a.sign_in()
            check(wait_until(lambda: (fake.doc() or {}).get('items')), 'what was typed signed out reaches Drive after the sign-in')
            check(wait_until(lambda: fake.live('event-log.json')), 'and so does the date, in Event Log\'s own file')
            b.open()
            b.sign_in()
            check(wait_until(lambda: len(b.latest()) == 1), 'the laptop shows the phone\'s result')
            ev = lambda: [x for x in json.loads(fake.live('event-log.json')[0]['content'])['items'].values() if x['id'].startswith('e-hr-')]
            check(len(ev()) == 1, 'and does not add the date a second time (%s)' % ev())
            # a file with the report, added on the laptop
            b.go('#p=' + b.items('report')[0]['id'])
            b.page.locator('#fFile').set_input_files([{'name': 'report.pdf', 'mimeType': 'application/pdf', 'buffer': b'%PDF-1.4 made up'}])
            check('sent when you save' in b.page.locator('#fFiles').inner_text(), 'a chosen file waits for Save')
            check('not saved' in b.page.evaluate('APPNAV_GUARD()'), 'and is not lost silently')
            b.save()
            check(wait_until(lambda: b.items('report')[0]['files']), 'the report knows its file')
            f = fake.live(TODAY + ' report.pdf')
            check(len(f) == 1 and f[0]['content'] == b'%PDF-1.4 made up' and fake.files[f[0]['parents'][0]]['name'] == 'Health Record', 'it is in Personal Apps/Health Record, whole, with its date')
            check(len(fake.live('Health Record')) == 1, 'one folder')
            b.go('#p=' + b.items('report')[0]['id'])
            link = b.page.locator('#fFiles a')
            check(f[0]['id'] in (link.get_attribute('href') or '') and link.get_attribute('rel') == 'noopener', 'with a link to open it in Drive')
            b.page.locator('#fFiles button').click()
            b.save()
            check(wait_until(lambda: b.items('report')[0]['files'] == []) and not f[0]['trashed'], 'removing it here leaves the file in Drive')
            wait_until(lambda: b.signed() and not json.loads(fake.live('health-record.json')[0]['content'])['items'][b.items('report')[0]['id']]['files'])
            check(fake.deletes == [], 'nothing is ever deleted in Drive (%s)' % fake.deletes)
            # an upload that fails says so, and the results are kept
            fake.flags['multipart'] = 'fail'
            b.go('#p=' + b.items('report')[0]['id'])
            b.page.locator('#fFile').set_input_files([{'name': 'photo.jpg', 'mimeType': 'image/jpeg', 'buffer': b'x'}])
            b.ctx.route('**/upload/drive/v3/files?uploadType=multipart&fields=id%2Cname*', lambda r: r.abort())
            b.save()
            check(wait_until(lambda: 'could not be sent' in b.toast(), 12), 'a file that could not be sent is said (%r)' % b.toast())
            check(len(b.items('report')) == 1, 'and the results are safe')
        run_section('a phone and a laptop', both)
        a.report()
        b.report()
    finally:
        a.close()
        b.close()


    empty = dt.FakeDrive()
    c = S(browser, base, empty)
    try:
        def looking():
            c.open()
            c.sign_in()
            nap(1800)
            check(not empty.live('event-log.json'), 'only looking makes no Event Log file in Drive')
        run_section('signed in with nothing in it', looking)
        c.report()
    finally:
        c.close()


# ------------------------------------------------------------------ for a doctor, backups
def doctor(browser, base):
    def page(s, p):
        p.locator('#tabDoctor').click()
        t = p.locator('#docTable').inner_text()
        t = re.sub(r'\s+', ' ', t)
        check('12.4 g/dL' in t and '14.1 12 Dec 2025' in t and '14.9 10 Jun 2025' in t and '12.5 – 16.5' in t, 'latest, the ones before and the range (%s)' % t)
        p.locator('#copyBtn').click()
        nap(100)
        c = s.clip_text()
        check('Haemoglobin: 12.4 g/dL on 15 Jun 2026 (range 12.5 – 16.5, below). Before: 14.1 (12 Dec 2025), 14.9 (10 Jun 2025)' in c and 'Urine sugar: Negative on 15 Jun 2026' in c, 'copied as plain lines (%r)' % c)
        p.locator('#onlyOut').check()
        check(p.locator('#docBody tr').count() == 2, 'or only what is outside its range')
        p.locator('#onlyOut').uncheck()
        p.emulate_media(media='print', color_scheme='dark')
        v = p.evaluate("()=>({strip:getComputedStyle(document.querySelector('nav.appnav')).display,tabs:getComputedStyle(document.querySelector('.tabs')).display,table:getComputedStyle(document.querySelector('#docTable')).display,ink:getComputedStyle(document.querySelector('#docTable td')).color,paper:getComputedStyle(document.body).backgroundColor})")
        check(v == {'strip': 'none', 'tabs': 'none', 'table': 'table', 'ink': 'rgb(0, 0, 0)', 'paper': 'rgb(255, 255, 255)'}, 'printed: only the table, black on white, also from the dark theme (%s)' % v)
        p.emulate_media(media='screen')
        # a backup, into an empty browser
        p.locator('#settings summary').click()
        with p.expect_download() as d:
            p.locator('#exportBtn').click()
        path = os.path.join(tempfile.mkdtemp(), 'b.json')
        d.value.save_as(path)
        j = json.load(open(path, encoding='utf-8'))
        check(j['format'] == 'health-record' and len(j['items']) == len(SAMPLE), 'the backup has everything (%d)' % len(j['items']))
        s2 = S(browser, base, dt.FakeDrive())
        try:
            s2.open()
            s2.page.locator('#importFile').set_input_files(path)
            check(wait_until(lambda: len(s2.latest()) == 4), 'and an empty browser takes it in')
            s2.page.locator('#importFile').set_input_files(path)
            check(wait_until(lambda: 'Nothing new' in s2.toast()), 'a second time adds nothing (%r)' % s2.toast())
            s2.page.locator('#importFile').set_input_files([{'name': 'x.json', 'mimeType': 'application/json', 'buffer': b'{"format":"time-took","items":{}}'}])
            check(wait_until(lambda: 'not a Health Record backup' in s2.toast()), 'another app\'s backup is refused (%r)' % s2.toast())
            s2.report()
        finally:
            s2.close()
    with_page(browser, base, 'for a doctor, and backups', page, seed=SAMPLE)


# ------------------------------------------------------------------ layout and contrast
CONTRAST = """()=>{var cv=document.createElement('canvas');cv.width=cv.height=1;var x=cv.getContext('2d',{willReadFrequently:true});
  function hex(c){x.clearRect(0,0,1,1);x.fillStyle=c;x.fillRect(0,0,1,1);var d=x.getImageData(0,0,1,1).data;return '#'+[d[0],d[1],d[2]].map(v=>v.toString(16).padStart(2,'0')).join('');}
  function bg(e){while(e){var c=getComputedStyle(e).backgroundColor;if(c&&c!=='rgba(0, 0, 0, 0)'&&c!=='transparent')return c;e=e.parentElement;}return '#fff';}
  return [...document.querySelectorAll('#app *')].filter(e=>e.getClientRects().length&&[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())&&!e.closest('[disabled]'))
    .map(e=>[(e.id?'#'+e.id:e.className&&e.className.baseVal===undefined?e.tagName+'.'+e.className:e.tagName)+' '+e.textContent.trim().slice(0,24),hex(e.namespaceURI.indexOf('svg')>0?getComputedStyle(e).fill:getComputedStyle(e).color),hex(bg(e))]);}"""


def layout(browser, base):
    long = 'A test with a very long name that a laboratory really does print in full'
    data = SAMPLE + [T('t9', long, 6), P('p9', '2026-06-01', R('t9', '>1234567.89', 'mL/min/1.73m²', 90, None), lab='A laboratory with a long name, branch two, first floor')]
    for scheme in ('light', 'dark'):
        for w, hgt in ((390, 844), (1280, 900)):
            s = S(browser, base, dt.FakeDrive(), viewport=(w, hgt), seed=data)
            p = s.page

            def look(name, h, shot=True):
                s.go(h)
                nap(60)
                sw = p.evaluate('document.documentElement.scrollWidth')
                check(sw <= w, '%s: no sideways scrolling (%d of %d)' % (name, sw, w))
                over = p.evaluate("()=>[...document.querySelectorAll('#app *')].filter(e=>e.getClientRects().length&&!e.closest('svg')&&(e.getBoundingClientRect().right>innerWidth+1||e.getBoundingClientRect().left<-1)).slice(0,3).map(e=>e.tagName+'.'+e.className)")
                check(over == [], '%s: nothing sticks out (%s)' % (name, over))
                tall = p.evaluate("()=>[...document.querySelectorAll('#app th,#app td .n,#app .day')].filter(e=>e.getClientRects().length&&e.getClientRects().length+(e.tagName==='TH'&&e.clientHeight>40?1:0)>1&&!/1234567/.test(e.textContent)).map(e=>e.textContent)")
                check(tall == [], '%s: no heading, value or date is broken over lines (%s)' % (name, tall[:4]))
                small = p.evaluate("()=>[...document.querySelectorAll('#app .btn,#app .chip,#app .tab,#app input,#app select,#app summary')].filter(e=>e.getClientRects().length&&e.type!=='checkbox').map(e=>[e.id||e.className,Math.round(e.getBoundingClientRect().height)]).filter(x=>x[1]<32)")
                check(small == [], '%s: everything is big enough to tap (%s)' % (name, small))
                bad = [(n, round(ratio(f, b), 2)) for n, f, b in p.evaluate(CONTRAST) if ratio(f, b) < 4.5]
                check(bad == [], '%s: text reads on its background (%s)' % (name, bad[:3]))
                if SHOTS and shot:
                    p.screenshot(path=os.path.join(SHOTS, 'health-%s-%s-%d.png' % (name, scheme, w)), full_page=True)

            def one():
                p.emulate_media(color_scheme=scheme)
                s.open()
                look('latest', '')
                x = p.evaluate("()=>[...document.querySelectorAll('#latestList .spark')].filter(e=>e.getClientRects().length).map(e=>Math.round(e.getBoundingClientRect().left))")
                check(len(set(x)) <= 1, 'the small trend lines stand in one column (%s)' % x)
                look('test', '#t=t1')
                look('long', '#t=t9', False)
                look('reports', '#reports')
                look('doctor', '#doctor')
                look('form', '#p=p3')
                s.go('#paste')
                p.locator('#pasteBox').fill('Haemoglobin 14.2 g/dL 13.0 - 17.0\nUric acid 7.9 H mg/dL 3.5 - 7.2')
                p.locator('#pasteGo').click()
                look('paste', '#paste')
                p.locator('#guide summary').click()
                p.locator('#settings summary').click()
                look('open', '#paste', False)
                p.locator('#themeBtn').click()
                check(p.evaluate("getComputedStyle(document.documentElement).colorScheme") == ('dark' if scheme == 'light' else 'light'), 'the theme button switches')
            try:
                run_section('layout %s %dpx' % (scheme, w), one)
                s.report()
            finally:
                s.close()


def site(browser, base):
    httpd, src = dt.serve(ROOT)
    s = S(browser, src + 'site/', None)
    try:
        def local():
            s.open()
            check('only in this browser' in s.page.locator('#foot').inner_text(), 'the source page says it saves only in this browser')
            s.go('#add')
            s.type_row(0, 'Haemoglobin', '14.2', 'g/dL', '13', '17')
            s.save()
            s.page.reload()
            check(len(s.latest()) == 1, 'and it does')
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
    only = [x for a in sys.argv if a.startswith('--only=') for x in a[7:].split(',')]
    httpd, base = dt.serve(docs)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=not HEADED)
        for fn in (read, report, edit, again, devices, doctor, layout, site):
            if not only or fn.__name__ in only:
                print('==', fn.__name__)
                fn(browser, base)
        browser.close()
    httpd.shutdown()
    print('\n%d checks passed, %d failed' % (dt.PASSES[0], len(dt.FAILS)))
    for x in dt.FAILS:
        print('  ' + x)
    sys.exit(1 if dt.FAILS else 0)


if __name__ == '__main__':
    main()
