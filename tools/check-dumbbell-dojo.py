"""Dumbbell Dojo checker: the Home / Gym switch, per-place day edits, cardio cards, the warm-up and cool-down cards,
the 3D figures and the rest bell's sound on an iPhone (Ring on silent),
driven in headless Chrome, signed out, on a fixed date (Wednesday 16 Dec 2026, so Monday is in the past).

  python tools/check-dumbbell-dojo.py              # docs/dumbbell-dojo.html (built), then site/dumbbell-dojo.html
  python tools/check-dumbbell-dojo.py --headed     # watch it
  python tools/check-dumbbell-dojo.py --sheet DIR  # also write a contact sheet of every gym and warm-up 3D figure
  python tools/check-dumbbell-dojo.py --only=sets  # only the sections whose name contains "sets"
  python tools/check-dumbbell-dojo.py --jobs=1     # one browser instead of several side by side

Nothing here can reach Google: the page is never signed in and every request that leaves the local server is
aborted; any host other than Google Fonts is reported as a failure. docs/ keeps its data in the Drive store's
local cache (localStorage 'dd.doc'); site/ keeps the older one-key-per-thing localStorage. stored() reads either.

Exit code 0 means every check passed; each failure is printed with the section it came from.
"""
import base64, datetime, functools, http.server, json, multiprocessing, os, re, socket, sys, threading, time, urllib.parse
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEADED = '--headed' in sys.argv
SHEET = sys.argv[sys.argv.index('--sheet') + 1] if '--sheet' in sys.argv else None
PAGE = 'dumbbell-dojo.html'
FAILS, PASSES = [], [0]
SECTION = ['']
T0 = datetime.datetime(2026, 12, 16, 9, 0, 0)  # a Wednesday morning: weekday index 2
MON, WED, SUN = 0, 2, 6

# the gym exercises this change adds; their ids are stored in Drive, so the list is also a never-rename list
GYM_IDS = ['bbbench', 'dbbench', 'inclinedb', 'latpull', 'cablerow', 'csrow', 'facepull', 'pullthrough',
           'seatedpress', 'cablelateral', 'bbcurl', 'pushdown', 'legext', 'legcurl', 'hipthrust', 'pallof']
CARDIO_IDS = ['inclinewalk', 'bike', 'elliptical']
# the bodyweight moves the warm-up and cool-down cards added; same rule, never rename them
WARM_IDS = ['march', 'easywalk', 'armcircles', 'wallscap', 'bladesqueeze', 'hiphinge', 'bwsquat']
GYM_LEGS_WARM = ['elliptical', 'catcow', 'hipflexor', 'bwbridge', 'bwsquat', 'light']
GYM_LEGS_COOL = ['easywalk', 'figure4', 'hamstring', 'hipflexor']
GYM_LISTS = {
    'push': ['chestpress', 'inclinedb', 'mshoulder', 'cablelateral', 'pecdeck', 'pushdown', 'flatwalk'],
    'pull': ['latpull', 'machrow', 'pullthrough', 'revpec', 'bbcurl', 'hammer', 'flatwalk'],
    'legs': ['legpress', 'legcurl', 'legext', 'hipthrust', 'pallof', 'sideplank', 'flatwalk'],
}
# the Daily full body tab: version A and B, at the gym and at home without a bench. 16 December 2026 is a B day.
DAILY = {
    'gym': {'dailyA': ['legpress', 'chestpress', 'latpull', 'legcurl', 'mshoulder', 'curlm', 'pallof', 'sideplank', 'flatwalk'],
            'dailyB': ['hipthrust', 'machrow', 'pecdeck', 'legext', 'revpec', 'pushdown', 'wmcgill', 'birddog', 'recumbent']},
    'home': {'dailyA': ['goblet', 'floorpress', 'onearmrow', 'bridgewalk', 'seatedlateral', 'seatedcurl', 'dbdeadbug', 'sideplank', 'flatwalk'],
             'dailyB': ['bridge', 'onearmrow', 'squeeze', 'boxsquat', 'pronew', 'skullcrusher', 'wmcgill', 'birddog', 'flatwalk']}}
HOME_LEGS = ['goblet', 'bridgewalk', 'boxsquat', 'bridge', 'dbdeadbug', 'sideplank', 'flatwalk']
# December 2026: the machines, the seated and floor versions for home, and the ones shown only as "not for now"
MACHINE_IDS = ['chestpress', 'pecdeck', 'machrow', 'revpec', 'straightarm', 'assistpull', 'mshoulder', 'legpress',
               'hipabd', 'hipadd', 'calfm', 'cablekick', 'cablecurl', 'curlm', 'antihold', 'recumbent']
NEW_HOME_IDS = ['dbdeadbug', 'suitcasehold', 'suitcasecarry', 'wmcgill', 'boxsquat', 'seatedcurl', 'seatedlateral',
                'clamshell', 'sidelegraise', 'bridgewalk', 'wallsit', 'pronew', 'flatwalk']
AVOID_IDS = ['torsorot', 'abcrunch', 'stairclimb', 'jog', 'backext']


def check(cond, msg):
    if cond:
        PASSES[0] += 1
    else:
        FAILS.append('[%s] %s' % (SECTION[0], msg))
        print('  FAIL', msg)
    return cond


def run_section(name, fn, *a):
    SECTION[0] = name
    print('-', name, flush=True)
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


STORED_JS = """()=>{
  const raw=typeof STORE==='undefined'? null : localStorage.getItem('dd.doc');   // a seeded section fills both forms
  if(raw){ const items=(JSON.parse(raw).doc||{}).items||{}; const o={}; for(const k in items){ const it=items[k]; if(it&&!it.deleted) o[k]=it.v; } return o; }
  const g=k=>{ try{ return JSON.parse(localStorage.getItem(k)); }catch(e){ return null; } }; const o={};
  ['body','kit','links'].forEach(k=>{ if(g('dd-'+k)!=null) o[k]=g('dd-'+k); }); if(g('dd-place')!=null) o.place=g('dd-place'); if(g('dd-mode')!=null) o.mode=g('dd-mode');
  const cu=g('dd-customex')||{}; for(const k in cu) o['customex:'+k]=cu[k];
  [['sets','sets:'],['cfg','cfg:'],['days','days:'],['check','check:'],['log','log:'],['note','note:']].forEach(([k,p])=>{ const m=g('dd-'+k)||{}; for(const x in m) o[p+x]=m[x]; });
  const cp=g('dd-complete')||{}; for(const k in cp) o['complete:'+k]=cp[k];
  const pr=g('dd-progress')||{}; for(const k in pr) o['progress:'+k]=pr[k];
  return o; }"""


class FakeDrive:
    """Google Drive's REST calls that drive-sync.js makes, answered in memory. `writes` names every file that was written, created or trashed."""

    def __init__(self, **docs):
        self.files, self.writes, self.reads, self.n = {'folder0': {'name': 'Personal Apps', 'folder': True}}, [], [], 0
        for name, doc in docs.items():
            self.put(name.replace('_', '-') + '.json', doc)

    def stamp(self):
        self.n += 1
        return '2026-12-16T00:00:%02d.%03dZ' % (self.n // 1000, self.n % 1000)

    def put(self, name, doc):
        fid = next((i for i, f in self.files.items() if f['name'] == name), 'file%d' % len(self.files))
        self.files[fid] = {'name': name, 'folder': False, 'content': json.dumps(doc), 'modified': self.stamp()}
        return fid

    def doc(self, name):
        f = next((f for f in self.files.values() if f['name'] == name), None)
        return json.loads(f['content']) if f else None

    def handle(self, route, req):
        u = urllib.parse.urlsplit(req.url); q = urllib.parse.parse_qs(u.query); m = req.method
        cors = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'Authorization, Content-Type', 'Access-Control-Allow-Methods': 'GET, POST, PATCH'}
        ok = lambda o: route.fulfill(status=200, content_type='application/json', headers=cors, body=o if isinstance(o, str) else json.dumps(o))
        if m == 'OPTIONS':
            return route.fulfill(status=204, headers=cors)
        if req.headers.get('authorization') != 'Bearer fake-token':
            return route.fulfill(status=401, headers=cors, body='no')
        fid = u.path.rsplit('/', 1)[1]
        if fid == 'files' and m == 'GET':
            query = q['q'][0]; name = re.search(r"name='([^']*)'", query).group(1); folder = 'google-apps.folder' in query
            return ok({'files': [{'id': i, 'name': f['name'], 'modifiedTime': f.get('modified', '')} for i, f in self.files.items() if f['name'] == name and f['folder'] == folder]})
        if fid == 'files' and m == 'POST':
            if '/upload/' not in u.path:
                self.writes.append('a folder'); return ok({'id': 'folder1'})
            b = req.headers['content-type'].split('boundary=', 1)[1]
            meta, data = (json.loads(p.split('\r\n\r\n', 1)[1].strip()) for p in [p for p in req.post_data.split('--' + b) if p.strip() and p.strip() != '--'][:2])
            i = self.put(meta['name'], data); self.writes.append(meta['name'])
            return ok({'id': i, 'modifiedTime': self.files[i]['modified']})
        f = self.files.get(fid)
        if not f:
            return route.fulfill(status=404, headers=cors, body='not found')
        if m == 'PATCH':
            self.writes.append(f['name'])
            if '/upload/' in u.path:
                f['content'], f['modified'] = req.post_data, self.stamp()
            return ok({'id': fid, 'modifiedTime': f['modified']})
        if q.get('alt') == ['media']:
            self.reads.append(f['name'])
            return ok(f['content'])
        return ok({'id': fid, 'modifiedTime': f['modified'], 'trashed': False})


TOKEN = "try{ localStorage.setItem('drivesync.token', JSON.stringify({token:'fake-token', exp:4e12, email:'test@example.com'})); }catch(e){}"


class Session:
    """One fresh browser context (empty localStorage) on a fixed date; everything off the local server is aborted."""

    def __init__(self, browser, base, label, viewport=(1280, 800), reduced=False):
        self.blocked, self.errors, self.drive = [], [], None
        self.label = label
        self.v = '#view-today'          # or '#view-full', the Daily full body tab
        self.ctx = browser.new_context(viewport={'width': viewport[0], 'height': viewport[1]},
                                       reduced_motion='reduce' if reduced else 'no-preference')
        self.ctx.route('**/*', self.route)
        self.page = self.ctx.new_page()
        self.page.set_default_timeout(8000)
        self.page.on('pageerror', lambda e: self.errors.append('pageerror: ' + str(e)))
        self.page.on('console', self.console)
        self.page.clock.install(time=T0)
        # most sections work on every card at once; the "one at a time" folding has its own section
        self.page.add_init_script("if(localStorage.getItem('dd-cards')===null) localStorage.setItem('dd-cards','\"all\"')")
        self.base = base

    def console(self, msg):
        if msg.type == 'error' and not re.search(r'Failed to load resource|net::ERR_|ServiceWorker|bad HTTP response code', msg.text):
            self.errors.append('console: ' + msg.text[:300])

    def route(self, route, req):
        u = urllib.parse.urlsplit(req.url)
        if (u.hostname or '') in ('127.0.0.1', 'localhost') or u.scheme in ('data', 'blob'):
            return route.continue_()
        if self.drive and u.hostname == 'www.googleapis.com':
            return self.drive.handle(route, req)
        if not re.match(r'https://fonts\.(googleapis|gstatic)\.com/', req.url):
            self.blocked.append(req.url)
        return route.abort()

    def finish(self):
        SECTION[0] += ': browser'
        for e in self.errors:
            check(False, 'browser error: ' + e)
        check(not self.blocked, 'no request to an unexpected host: %s' % self.blocked[:3])
        self.ctx.close()

    # ---- helpers
    def sign_in(self, drive):
        self.drive = drive
        self.page.add_init_script(TOKEN)

    def until(self, fn, ms=9000):
        """Waits for something that happens in the fake Drive rather than on the page."""
        t = time.time()
        while time.time() - t < ms / 1000:
            if fn():
                return True
            self.page.wait_for_timeout(60)
        return False

    def open(self):
        self.page.goto(self.base + PAGE, timeout=30000)
        self.page.locator(self.v + ' .dayhead').wait_for()

    def daily(self):
        self.v = '#view-full'
        self.page.locator('.tab[data-view="full"]').click()
        self.page.locator('#view-full .dayhead').wait_for()

    def today(self):
        self.v = '#view-today'
        self.page.locator('.tab[data-view="today"]').click()

    def reload(self):
        self.page.wait_for_timeout(150)
        self.page.reload()
        self.page.locator(self.v + ' .dayhead').wait_for()

    def ev(self, js, arg=None):
        return self.page.evaluate(js, arg) if arg is not None else self.page.evaluate(js)

    def seed(self, items):
        """Put saved records in place before the page starts, in whichever form this half of the site keeps them."""
        self.page.add_init_script("""(()=>{ if(localStorage.getItem('seeded')) return; localStorage.setItem('seeded','1'); const seed=%s, now=Date.now(), items={}, maps={};
          for(const k in seed){ items[k]={id:k, v:seed[k], updatedAt:now}; const i=k.indexOf(':');
            if(i<0) localStorage.setItem('dd-'+k, JSON.stringify(seed[k])); else { const m=maps[k.slice(0,i)]=maps[k.slice(0,i)]||{}; m[k.slice(i+1)]=seed[k]; } }
          for(const m in maps) localStorage.setItem('dd-'+m, JSON.stringify(maps[m]));
          localStorage.setItem('dd.doc', JSON.stringify({doc:{v:1, app:'dumbbell-dojo', items}, dirty:false})); })()""" % json.dumps(items))

    def card(self, ex):
        return self.page.locator('%s .ex-card[data-exid="%s"]' % (self.v, ex))

    def pct(self):
        return self.page.locator('#daypct').inner_text().strip()

    def today_ids(self):
        return self.ev("v=>[...document.querySelectorAll(v+' .exlist .ex-card')].map(c=>c.dataset.exid)", self.v)

    def heading(self):
        return ' '.join(self.ev("v=>document.querySelector(v+' .dayhead h1').textContent", self.v).split())

    def stored(self):
        return self.ev(STORED_JS)

    def pick_day(self, idx):
        self.page.locator('#weekstrip .daychip[data-day="%d"]' % idx).click()

    def place_btn(self, where, scope='#planbar'):
        return self.page.locator('%s [data-place="%s"]' % (scope, where))

    def set_place(self, where):
        self.place_btn(where).click()

    def tick_all(self, skip_opt=True):
        ids = self.ev("""([v,skip])=>[...document.querySelectorAll(v+' .donebtn[aria-pressed="false"]')].filter(b=>!(skip&&EXR[b.dataset.ex].opt)).map(b=>b.dataset.ex)""", [self.v, skip_opt])
        for i in ids:
            self.page.locator('%s .donebtn[data-ex="%s"]' % (self.v, i)).click()
        return ids

    def steps(self, box):
        """the step keys shown in #warmbox or #coolbox, without their 'w:' / 'c:' prefix"""
        return self.ev("(b)=>[...document.querySelectorAll(b+' .flow-card')].map(c=>c.dataset.step.slice(2))", box)

    def tick_step(self, key):
        self.page.locator('#view-today .flow-card[data-step="%s"] .flowtick' % key).click()

    def dk(self, idx):
        return (T0.date() + datetime.timedelta(days=idx - WED)).isoformat()


# ------------------------------------------------------------------ the checks
def data_integrity(s):
    s.open()
    r = s.ev("""()=>{
      const out={missing:[], noGym:[], noMap:[], groups:{}, musMismatch:[], eqHome:[], noEq:[], cardioBad:[], lastNotCardio:[]};
      Object.keys(WORKOUTS).forEach(t=>{ const w=WORKOUTS[t]; if(t==='rest') return;
        w.slots.flat().forEach(id=>{ if(!EXR[id]) out.missing.push(t+':'+id); if(AVOID.has(id)) out.noGym.push(t+':'+id); });
        const last=[].concat(w.slots[w.slots.length-1]); if(!last.every(id=>EXR[id].mus==='Cardio')) out.lastNotCardio.push(t+':'+last); });
      Object.keys(EXR).forEach(id=>{ if(!EXM[id]) out.noMap.push(id); });
      LIB_GROUPS.forEach(([title,cv,sub,ids])=>ids.forEach(id=>{ (out.groups[id]=out.groups[id]||[]).push(title); if(EXR[id]&&EXR[id].mus!==title) out.musMismatch.push(id+' is '+EXR[id].mus+' in '+title); }));
      out.ungrouped=Object.keys(EXR).filter(id=>!out.groups[id]); out.twice=Object.keys(out.groups).filter(id=>out.groups[id].length>1);
      out.ids=Object.keys(EXR); out.eq=Object.fromEntries(Object.keys(EXR).map(id=>[id, EXR[id].eq||'']));
      out.cardio=Object.fromEntries(Object.keys(EXR).filter(id=>EXR[id].mus==='Cardio').map(id=>[id,{opt:!!EXR[id].opt, mins:EXR[id].mins||0, sets:EXR[id].sets}]));
      return out; }""")
    check(not r['missing'], 'every exercise named in a plan exists (%s)' % r['missing'][:5])
    check(not r['noGym'], 'no workout names an exercise from the avoid list (%s)' % r['noGym'])
    check(not r['lastNotCardio'], 'every workout ends with a cardio finisher (%s)' % r['lastNotCardio'])
    check(not r['noMap'], 'every exercise has a muscle map (%s)' % r['noMap'][:5])
    check(not r['ungrouped'], 'every exercise is in an All exercises group (%s)' % r['ungrouped'][:5])
    check(not r['twice'], 'no exercise is in two groups (%s)' % r['twice'][:5])
    check(not r['musMismatch'], "an exercise's group is the one its picker filter uses (%s)" % r['musMismatch'][:3])
    for i in GYM_IDS + CARDIO_IDS + MACHINE_IDS:
        check(i in r['ids'], 'gym exercise %s exists' % i)
        check(bool(r['eq'].get(i)), '%s is tagged with its gym equipment (eq)' % i)
    for i in WARM_IDS:
        check(i in r['ids'], 'warm-up move %s exists' % i)
        check(r['groups'].get(i) == ['Warm-up'], '%s is in the Warm-up group (%s)' % (i, r['groups'].get(i)))
        check(not r['eq'].get(i), '%s needs no gym equipment' % i)
    for i in NEW_HOME_IDS:
        check(i in r['ids'] and not r['eq'].get(i), '%s exists and needs no gym' % i)
    for i in AVOID_IDS:
        check(i in r['ids'], 'not-for-now exercise %s exists' % i)
    home = [i for i in r['ids'] if i not in GYM_IDS + CARDIO_IDS + WARM_IDS + MACHINE_IDS + NEW_HOME_IDS + AVOID_IDS]
    check(len(home) == 54, 'the 54 home and back-care exercises are all still there (%d)' % len(home))
    check(not [i for i in home if r['eq'].get(i)], 'no home exercise is tagged as gym-only')
    for i in CARDIO_IDS:
        c = r['cardio'].get(i)
        check(c is not None, '%s is in the Cardio group' % i)
        if c:
            check(c['opt'], '%s is optional, so it never blocks a finished session' % i)
            check(c['mins'] > 0, '%s has a duration in minutes (%r)' % (i, c['mins']))
    kits = s.ev("Object.keys(EXR).filter(id=>EXR[id].eq&&!AVOID.has(id)&&!KIT_OF[id])")
    check(not kits, 'every gym exercise names the equipment it needs (%s)' % kits[:5])
    lists = s.ev("Object.fromEntries(Object.keys(WORKOUTS).map(t=>[t,baseList(t)]))")
    for t, want in GYM_LISTS.items():
        check(lists.get(t) == want, 'gym %s list is %s (%s)' % (t, want, lists.get(t)))


BODY_KEYS = ['back', 'twist', 'impact', 'knees', 'tired']


def safe_days(s):
    """Every workout x place x body switches x equipment: enough to do, nothing the switches rule out."""
    s.open()
    r = s.ev("""(bk)=>{ const bad=[], few=[], dup=[], noKit=[]; let n=0;
      const kits=[[], ['bench','barbell','cable','lat','legext','legcurl','treadmill','bike','elliptical'], KIT_GYM.map(k=>k.id), ['legpress'], ['cable'], ['bench','cable','treadmill']];
      const benches=['none','flat','adj'], names=Object.keys(WORKOUTS).filter(t=>t!=='rest'), all=Object.keys(EXR);
      PLACES.forEach(p=>{ place=p; (p==='gym'?kits:benches).forEach(kt=>{ kit = p==='gym'? {gym:kt, bench:'none'} : {gym:[], bench:kt};
        for(let m=0;m<32;m++){ body={}; bk.forEach((k,i)=>body[k]=!!(m&(1<<i)));
          names.forEach(t=>{ n++; const l=baseList(t), tag=[p,JSON.stringify(kt),m,t].join('|');
            const b=l.filter(id=>AVOID.has(id)||cautions(id).length); if(b.length) bad.push(tag+':'+b);
            const nk=l.filter(id=>!haveKit(id)); if(nk.length) noKit.push(tag+':'+nk);
            if(new Set(l).size!==l.length) dup.push(tag);
            const core=/^core/.test(t), lifts=l.filter(id=>!EXR[id].opt).length; if(lifts<(core?3:4)) few.push(tag+':'+l); }); } }); });
      place='gym'; return {n, bad, few, dup, noKit}; }""", BODY_KEYS)
    check(r['n'] > 4000, 'all combinations were really tried (%d)' % r['n'])
    check(not r['bad'], 'no day holds an exercise its switches rule out (%d, e.g. %s)' % (len(r['bad']), r['bad'][:2]))
    check(not r['noKit'], 'no day needs equipment that is missing (%d, e.g. %s)' % (len(r['noKit']), r['noKit'][:2]))
    check(not r['dup'], 'no day lists an exercise twice (%s)' % r['dup'][:2])
    check(not r['few'], 'every day keeps at least 4 lifts, 3 on a core day (%d, e.g. %s)' % (len(r['few']), r['few'][:3]))
    # with the switches on, nothing that twists, jars or goes at a fast walk is suggested anywhere else either
    r = s.ev("""()=>{ body={back:true,twist:true,impact:true,knees:true,tired:true}; const bad=[];
      CARE.forEach(c=>c.ex.forEach(id=>{ if(cautions(id).length) bad.push('care '+c.id+':'+id); }));
      PLACES.forEach(p=>{ place=p; Object.keys(WORKOUTS).forEach(t=>['warm','cool'].forEach(w=>flowSteps(w,t,baseList(t)).forEach(x=>{ if(cautions(x.id).length) bad.push(p+t+w+':'+x.id); }))); });
      return {bad, page:document.documentElement.innerHTML.match(/jumping jacks|seated twist/ig)}; }""")
    check(not r['bad'], 'warm-ups, cool-downs and Back care follow the switches too (%s)' % r['bad'][:4])
    check(not r['page'], 'no jumping jacks and no seated twist left in the page (%s)' % r['page'])


def my_setup(s):
    """Nothing has to be set up: every machine is assumed. The body switches, a missing machine and the bench at home are there for exceptions."""
    s.open()
    p = s.page
    check(p.locator('#setupcard').count() == 0, 'nothing on Today asks to be set up')
    check(s.today_ids() == GYM_LISTS['legs'], 'a fresh page already uses the machines (%s)' % s.today_ids())
    p.locator('.tab[data-view="setup"]').click()
    for k in BODY_KEYS:
        check(p.locator('#view-setup [data-body="%s"]' % k).count() == 1, 'there is a %s switch' % k)
    on = [k for k in BODY_KEYS if p.locator('[data-body="%s"]' % k).is_checked()]
    check(on == ['back', 'twist', 'impact'], 'Back-friendly, twisting and jolts start on (%s)' % on)
    p.locator('[data-body="knees"]').check()
    check((s.stored().get('body') or {}).get('knees') is True, 'a switch is saved (%r)' % s.stored().get('body'))
    miss = p.locator('#view-setup details.misskit')
    check(miss.count() == 1 and miss.get_attribute('open') is None, 'the machines are one folded line')
    miss.locator('summary').click()
    off = s.ev("[...document.querySelectorAll('[data-kit]')].filter(x=>!x.checked).map(x=>x.dataset.kit)")
    check(off == [] and p.locator('[data-kit]').count() == 19, 'all 19 pieces are assumed to be there (missing: %s)' % off)
    p.locator('[data-kit="legpress"]').uncheck()
    check((s.stored().get('kit') or {}).get('no') == ['legpress'], 'a missing machine is saved (%r)' % s.stored().get('kit'))
    p.locator('.tab[data-view="today"]').click()
    check(s.today_ids()[0] == 'goblet', 'the goblet squat then takes the leg press slot (%s)' % s.today_ids())
    s.reload()
    check(s.today_ids()[0] == 'goblet', 'and after a reload')
    p.locator('.tab[data-view="setup"]').click()
    p.locator('#view-setup details.misskit > summary').click() if p.locator('#view-setup details.misskit').get_attribute('open') is None else None
    p.locator('[data-kit="legpress"]').check()
    p.locator('.tab[data-view="today"]').click()
    check(s.today_ids()[0] == 'legpress', 'ticking it again brings it back')
    s.set_place('home')
    check(s.today_ids()[0] == 'goblet', 'Home does not use the machine (%s)' % s.today_ids())
    check('hipthrust' not in s.today_ids(), 'no bench at home yet')
    p.locator('.tab[data-view="setup"]').click()
    p.locator('[data-bench="adj"]').click()
    p.locator('.tab[data-view="today"]').click()
    check('hipthrust' in s.today_ids(), 'a bench at home brings the hip thrust (%s)' % s.today_ids())
    s.pick_day(MON)
    check('inclinedb' in s.today_ids() and 'seatedpress' in s.today_ids(), 'and the bench presses (%s)' % s.today_ids())
    # turning Back-friendly off brings the classic lifts back
    p.locator('.tab[data-view="setup"]').click()
    p.locator('[data-body="back"]').uncheck()
    s.pick_day(1)
    check('rdl' in s.today_ids(), 'with Back-friendly off the Romanian deadlift is back (%s)' % s.today_ids())


def old_setup(s):
    """A list of ticked machines saved before every machine was assumed no longer hides the others. The bench at home is kept."""
    s.seed({'kit': {'gym': ['cable', 'treadmill'], 'bench': 'flat'}})
    s.open()
    check(s.today_ids() == GYM_LISTS['legs'], 'the gym Wednesday has its machines (%s)' % s.today_ids())
    check(s.ev('kit.bench') == 'flat', 'the bench at home is still the one that was chosen (%r)' % s.ev('kit.bench'))
    check((s.stored().get('kit') or {}).get('gym') == ['cable', 'treadmill'], 'and the old record itself is not touched')


def care_tick(s):
    """A tick on Back care belongs to today: it must not re-judge days that were trained with another list."""
    mon = s.dk(MON)
    s.seed({'complete:' + mon: True})
    s.open()
    s.page.locator('.tab[data-view="care"]').click()
    s.page.locator('#view-care .donebtn').first.click()
    check(s.stored().get('progress:' + s.dk(WED)), 'the tick is saved for today')
    check(s.stored().get('complete:' + mon), "and Monday's finished workout stays finished")


# ---- the Daily full body tab
def daily_lists(s):
    s.open()
    r = s.ev("""()=>{ const out={days:[], lists:{}, bad:[], few:[]}, d0=new Date(2026,11,16);
      for(let i=0;i<14;i++) out.days.push(dailyType(todayKey(plusDays(d0,i))));
      PLACES.forEach(p=>{ place=p; out.lists[p]={dailyA:baseList('dailyA'), dailyB:baseList('dailyB')}; });
      out.muscles={}; ['dailyA','dailyB'].forEach(t=>{ place='gym'; out.muscles[t]=listMuscles(baseList(t).filter(id=>!EXR[id].opt)).p; });
      const all={}; BODY.forEach(b=>all[b.id]=true); body=all;
      PLACES.forEach(p=>{ place=p; ['none','flat','adj'].forEach(b=>{ kit={...kit, bench:b}; ['dailyA','dailyB'].forEach(t=>{ const l=baseList(t), n=l.filter(id=>!EXR[id].opt).length;
        if(l.some(id=>cautions(id).length||AVOID.has(id))) out.bad.push(p+b+t); if(n!==8) out.few.push(p+b+t+n); }); }); }); place='gym'; return out; }""")
    check(r['days'] == ['dailyB', 'dailyA'] * 7, 'the two versions take turns, day by day (%s)' % r['days'][:4])
    for p in ('gym', 'home'):
        for v in ('dailyA', 'dailyB'):
            check(r['lists'][p][v] == DAILY[p][v], '%s %s is %s (%s)' % (p, v, DAILY[p][v], r['lists'][p][v]))
    both = set(r['lists']['gym']['dailyA']) & set(r['lists']['gym']['dailyB'])
    check(not both, 'at the gym no exercise comes two days running (%s)' % both)
    areas = {'legs': {'quads', 'glutes', 'hamstrings'}, 'chest': {'chest'}, 'back': {'lats', 'upperback'}, 'shoulders': {'frontdelts', 'sidedelts', 'reardelts'}, 'arms': {'biceps', 'triceps'}, 'core': {'abs', 'obliques'}}
    for v in ('dailyA', 'dailyB'):
        for a, ms in areas.items():
            check(ms & set(r['muscles'][v]), '%s trains %s (%s)' % (v, a, r['muscles'][v]))
    check(not r['bad'], 'with every body switch on nothing in it is ruled out (%s)' % r['bad'])
    check(not r['few'], 'and it still has its eight exercises, whatever the bench (%s)' % r['few'])
    s.page.locator('.tab[data-view="week"]').click()
    opts = s.ev("[...document.querySelectorAll('.wk-card[data-day=\"2\"] .daysel option')].map(o=>o.value)")
    check(opts and not [o for o in opts if o.startswith('daily')], 'it is a tab, not one more weekday workout')
    check(s.ev("Object.keys(cleanDays({ppl6:['dailyA','pull','legs','push','pull','legs','rest']})).length") == 0, 'nor can a saved week hold it')


def daily_tab(s):
    s.open()
    p, wed = s.page, s.dk(WED)
    tabs = s.ev("[...document.querySelectorAll('.tab')].map(t=>t.dataset.view)")
    check(tabs[:2] == ['today', 'full'], 'the tab is second in the row (%s)' % tabs[:3])
    s.daily()
    check(s.heading() == 'Daily Full Body', 'its name (%r)' % s.heading())
    check(s.today_ids() == DAILY['gym']['dailyB'], 'version B is filled in on 16 December (%s)' % s.today_ids())
    head = ' '.join(p.locator('#view-full .dayhead').inner_text().split())
    check('Version B' in head and 'version A' in head, 'it says which version, and what comes tomorrow (%r)' % head)
    m = re.search(r'≈ (\d+) min', head)
    check(m and 35 <= int(m.group(1)) <= 47, 'about 40 minutes, the optional bike not counted (%r)' % (m and m.group(0)))
    check(p.locator('#weekstrip').is_hidden() and p.locator('#planbar [data-mode]').count() == 0, 'the week and the plans are out of the way')
    check(s.place_btn('gym').is_visible() and s.place_btn('home').is_visible(), 'Gym and Home stay')
    one = s.ev("['summary','daypct','warmbox','coolbox','checkin','pickwrap','cardmode'].filter(i=>document.querySelectorAll('#'+i).length!==1)")
    check(one == [], 'every part is on the page once (%s)' % one)
    check(s.steps('#warmbox')[-1] == 'light' and 'hip thrust' in p.locator('.flow-card[data-step="w:light"]').inner_text().lower(), 'with its own warm-up and light set')
    n = [s.card(i).locator('.setbtn').count() for i in DAILY['gym']['dailyB'][:8]]
    check(n == [2] * 8, 'two sets of everything (%s)' % n)
    c = s.card('legext')
    c.locator('.winp').fill('plate 5')
    c.locator('.rinp').fill('12')
    c.locator('.setbtn').nth(0).click()
    check(s.pct() == '6%', 'one set of sixteen is 6%% (%r)' % s.pct())
    check(s.ev("document.getElementById('tdisplay').textContent") != '--:--', 'and the rest timer runs')
    s.card('legext').locator('.setbtn').nth(1).click()
    st = s.stored()
    check((st.get('progress:' + wed) or {}).get('legext') and len(st['sets:' + wed]['legext']) == 2, 'the second set finishes the exercise')
    check(s.pct() == '13%', 'one of eight is 13%% (%r)' % s.pct())
    s.reload()
    check(p.locator('#view-full').is_visible() and s.pct() == '13%', 'a reload opens this tab again, with everything there (%r)' % s.pct())
    s.card('legext').locator('.setbtn').nth(1).click()
    check(s.pct() == '6%' and 'legext' not in (s.stored().get('progress:' + wed) or {}), 'a set can be taken back')
    # your own number of sets, for this tab only
    s.card('hipthrust').locator('details.adj > summary').click()
    s.card('hipthrust').locator('.adj [data-cfg="sets"][data-d="1"]').click()
    s.card('hipthrust').locator('.adj [data-cfg="sets"][data-d="1"]').click()
    check(s.card('hipthrust').locator('.setbtn').count() == 4 and s.stored().get('cfg:hipthrust') == {'fs': 4}, 'Adjust changes the sets here (%r)' % s.stored().get('cfg:hipthrust'))
    s.today()
    check(s.today_ids() == GYM_LISTS['legs'] and s.card('hipthrust').locator('.setbtn').count() == 3, "and leaves the weekly plan's three alone")
    check(p.locator('#weekstrip').is_visible() and p.locator('#planbar [data-mode]').count() == 5, 'the week and the plans are back on Today')
    check(p.locator('#view-full .ex-card').count() == 0, 'the other tab is emptied, so nothing is on the page twice')
    # a light day is one set
    s.daily()
    p.locator('#checkin [data-pain="2"]').click()
    p.locator('#checkin [data-energy="1"]').click()
    p.locator('#lightbtn').click()
    check(s.card('machrow').locator('.setbtn').count() == 1, 'a light day is one set each (%d)' % s.card('machrow').locator('.setbtn').count())
    p.locator('#lightbtn').click()
    s.set_place('home')
    check(s.today_ids() == DAILY['home']['dailyB'], 'Home has the dumbbell versions (%s)' % s.today_ids())
    sw, w = s.ev('document.documentElement.scrollWidth'), s.ev('innerWidth')
    check(sw <= w, 'it fits %d px (%d)' % (w, sw))
    # past midnight the open tab turns to the other version
    s.set_place('gym')
    p.clock.set_system_time(T0 + datetime.timedelta(days=1))
    s.ev('dayRollover()')
    check(s.today_ids() == DAILY['gym']['dailyA'], 'the next day is version A (%s)' % s.today_ids())


def daily_counts(s):
    s.seed({'mode': 'full3'})
    s.open()
    p, wed = s.page, s.dk(WED)
    s.daily()
    s.tick_all()
    check(s.pct() == '100%' and s.ev("document.querySelector('#summary').classList.contains('show')"), 'all eight done is 100%%, the bike is optional (%r)' % s.pct())
    check(s.stored().get('complete:' + wed), 'and the day is complete')
    s.today()
    check(p.locator('#weekstrip .daychip[data-day="2"] .done').count() == 1, 'the week strip shows Wednesday done')
    over = s.ev("(()=>{ const d=document.querySelector('#weekstrip .daychip[data-day=\"2\"] .done').getBoundingClientRect(), c=document.querySelector('#weekstrip .daychip[data-day=\"2\"]').getBoundingClientRect(); return d.right-c.right+4; })()")
    check(over <= 0, 'its tick stays inside the box (%.1f px over)' % over)
    note = p.locator('#view-today .donenote')
    check(note.count() == 1 and 'Daily full body' in note.inner_text(), "Today says why its own workout can wait (%r)" % (note.inner_text() if note.count() else ''))
    check(s.pct() != '100%', 'its ring still shows its own list (%r)' % s.pct())
    p.locator('.tab[data-view="week"]').click()
    check('Daily full body' in p.locator('.wk-card[data-day="2"]').inner_text() and p.locator('.wk-card[data-day="2"] .wkdone').count() == 1, 'the Week plan names it')
    p.locator('.tab[data-view="progress"]').click()
    check(p.locator('.pgcell[data-d="%s"]' % wed).get_attribute('data-s') == 'done', 'Progress counts the day')
    s.daily()
    s.card('hipthrust').locator('.donebtn').click()
    check(not s.stored().get('complete:' + wed), 'undoing one exercise un-finishes the day')
    # the other way round
    s.today()
    s.tick_all()
    check(s.stored().get('complete:' + wed), "the plan's own workout still finishes the day")
    s.daily()
    note = p.locator('#view-full .donenote')
    check(note.count() == 1 and 'Full Body B' in note.inner_text(), 'and the daily tab says so (%r)' % (note.inner_text() if note.count() else ''))
    # a rest day of the plan: it counts there too
    p.clock.set_system_time(T0 + datetime.timedelta(days=1))
    s.reload()
    thu = s.dk(3)
    s.tick_all()
    check(s.stored().get('complete:' + thu), 'a rest day of the plan can be a daily full-body day')
    s.today()
    check(p.locator('#weekstrip .daychip[data-day="3"] .done').count() == 1, 'the strip shows it')
    check(s.stored().get('complete:' + wed), 'and yesterday stays done')
    check(s.ev('weekStreak()') == 2, 'both days count for the streak (%r)' % s.ev('weekStreak()'))
    s.set_place('home')
    check(s.stored().get('complete:' + wed), 'also after switching place')


def daily_edits(s):
    s.open()
    p = s.page
    s.daily()
    p.locator('#view-full .rmbtn[data-rm="legext"]').click()
    check('legext' not in s.today_ids(), 'Remove works here')
    check((s.stored().get('customex:g7:dailyB') or {}).get('remove') == ['legext'], 'saved for version B at the gym (%r)' % [k for k in s.stored() if k.startswith('customex')])
    p.locator('#view-full .swapbtn[data-swap="pecdeck"]').click()
    p.locator('#view-full .swapsel').select_option('floorpress')
    check(s.today_ids()[2] == 'floorpress', 'Swap keeps the place in the list (%s)' % s.today_ids())
    p.locator('#pickwrap > summary').click()
    p.locator('#view-full .paddbtn[data-add="calfm"]').click()
    mine = s.today_ids()
    check('calfm' in mine, 'and Add adds (%s)' % mine)
    s.today()
    check(s.today_ids() == GYM_LISTS['legs'], 'the weekly plan does not see these edits (%s)' % s.today_ids())
    s.daily()
    s.set_place('home')
    check(s.today_ids() == DAILY['home']['dailyB'], 'nor does Home')
    s.set_place('gym')
    p.clock.set_system_time(T0 + datetime.timedelta(days=1))
    s.reload()
    check(s.today_ids() == DAILY['gym']['dailyA'], 'tomorrow, version A is untouched (%s)' % s.today_ids())
    p.clock.set_system_time(T0 + datetime.timedelta(days=2))
    s.reload()
    check(s.today_ids() == mine, 'the day after, version B is as you left it (%s)' % s.today_ids())
    check('version B' in p.locator('#resetday').inner_text(), 'the reset button names the version (%r)' % p.locator('#resetday').inner_text())
    p.locator('#resetday').click()
    check(s.today_ids() == DAILY['gym']['dailyB'], 'and one tap restores it')
    # taking everything out leaves nothing to finish: the day must not count by itself
    for i in DAILY['gym']['dailyB'][:8]:
        p.locator('#view-full .rmbtn[data-rm="%s"]' % i).click()
    check(s.today_ids() == ['recumbent'] and not s.stored().get('complete:' + s.dk(4)), 'a list with only the optional bike left is not a finished workout')


def daily_rest(s):
    s.seed({'complete:2026-12-%02d' % d: True for d in range(10, 16)})
    s.open()
    s.daily()
    t = s.page.locator('#checkin').inner_text()
    check('6 days in a row' in t and s.page.locator('#lightbtn').count() == 1, 'after six days in a row a light day is offered (%r)' % t)
    s.page.locator('#lightbtn').click()
    check(s.card('machrow').locator('.setbtn').count() == 1, 'one tap makes it one')
    s.page.locator('#flarebtn').click()
    check('Spine' in s.heading() and s.today_ids() == s.ev('CARE[0].ex'), 'a sore back can still turn the day into the Spine Reset')
    s.page.locator('#resetday').click()
    check(s.heading() == 'Daily Full Body', 'and back')


def daily_progression(s):
    """Two sets are a full session here; the weekly plan still wants all of its own."""
    D = lambda n: (T0 + datetime.timedelta(days=n)).strftime('%Y-%m-%d')
    two = [{'w': 'plate 5', 'r': 15}] * 2
    s.seed({'sets:' + D(-4): {'legext': two}, 'sets:' + D(-2): {'legext': two}})
    s.open()
    t = s.card('legext').locator('.loghint').inner_text()
    check('plate 6' not in t and '3 sets' in t, 'on the plan two sets are not yet the full three (%r)' % t)
    s.daily()
    t = s.card('legext').locator('.loghint').inner_text()
    check('plate 6' in t, 'on the daily tab two full sessions of two sets earn the next step (%r)' % t)


def daily_tally(s):
    if s.label != 'docs/':
        s.open()
        check(True, 'site/ has no link')
        return
    d = FakeDrive(tally_board=tally_doc()); s.sign_in(d)
    s.open()
    act = lambda: d.doc('tally-board.json')['items']['seed-dumbbell']
    s.daily()
    ids = s.tick_all()
    check(s.until(lambda: '2026-12-16' in act()['dates']), 'a finished daily workout ticks Dumbbells (%s)' % act()['dates'])
    w = (act()['log'].get('2026-12-16') or {}).get('what', '')
    check(w.startswith('Daily Full Body: Hip Thrust') and len(w) <= 120, 'and says what it was (%r)' % w)
    s.card(ids[0]).locator('.donebtn').click()
    check(s.until(lambda: '2026-12-16' not in act()['dates']), 'undoing it takes the tick back')


def cautions_shown(s):
    s.open()
    p = s.page
    p.locator('.tab[data-view="library"]').click()
    chip = s.ev("""(ids)=>ids.map(id=>[id, !!document.querySelector('#view-library .ex-card[data-exid="'+id+'"] .notnow')])""",
                AVOID_IDS + ['twist', 'row', 'goodmorning', 'goblet', 'csrow', 'deadbug'])
    got = dict(chip)
    for i in AVOID_IDS + ['twist', 'row', 'goodmorning']:
        check(got[i], '%s is marked "Not for now"' % i)
    for i in ('goblet', 'csrow', 'deadbug'):
        check(not got[i], '%s is not' % i)
    txt = s.ev("""document.querySelector('#view-library .ex-card[data-exid="row"] .notnow').textContent""")
    check('One-Arm Row' in txt or 'Chest-Supported Row' in txt or 'Seated Cable Row' in txt, 'and names a safer swap (%r)' % txt)
    p.locator('.tab[data-view="today"]').click()
    p.locator('#pickwrap > summary').click()
    warn = s.ev("""(ids)=>ids.map(id=>{const b=document.querySelector('#view-today .paddbtn[data-add="'+id+'"]'); return [id, !!b, !!(b&&b.classList.contains('careful'))];})""", ['twist', 'chestpress', 'deadbug'])
    check(warn[0][1] and warn[0][2], 'the picker still offers the Russian twist, with a warning (%s)' % warn[0])
    check(warn[1][1] and not warn[1][2], 'and the machines (%s)' % warn[1])
    check(warn[2][1] and not warn[2][2], 'a safe one carries no warning (%s)' % warn[2])
    p.locator('#view-today .paddbtn[data-add="twist"]').click()
    check('twist' in s.today_ids(), 'your own choice is respected: it can be added')


def old_edits(s):
    """Day edits belong to one workout. An edit from before that was stored must not leak into another plan."""
    reset = ['pelvictilt', 'catcow', 'kneechest', 'childpose', 'cobra', 'figure4', 'hamstring', 'hipflexor', 'supinetwist', 'openbook', 'bwbridge']
    seed = {'customex:0': {'add': reset, 'remove': ['floorpress', 'squeeze', 'fly', 'pullover', 'pushup'], 'swap': {}},
            'customex:g2': {'add': [], 'remove': [], 'swap': {'pallof': 'plank'}}}
    s.page.add_init_script("""(()=>{ if(localStorage.getItem('seeded')) return; localStorage.setItem('seeded','1'); const seed=%s, now=Date.now();
      const items={}; for(const k in seed) items[k]={id:k, v:seed[k], updatedAt:now}; items.place={id:'place', v:'home', updatedAt:now}; items.mode={id:'mode', v:'full3', updatedAt:now};
      localStorage.setItem('dd.doc', JSON.stringify({doc:{v:1, app:'dumbbell-dojo', items}, dirty:false}));
      const cu={}; for(const k in seed) cu[k.slice(9)]=seed[k]; localStorage.setItem('dd-customex', JSON.stringify(cu)); localStorage.setItem('dd-place','"home"'); localStorage.setItem('dd-mode','"full3"'); })()""" % json.dumps(seed))
    s.open()
    s.pick_day(MON)
    ids = s.today_ids()
    check(ids == s.ev("baseList('fullA')"), 'a Monday edit made on another plan leaves Full Body A alone (%d cards: %s)' % (len(ids), ids))
    s.page.locator('#planbar .pbtn[data-mode="bro5"]').click()
    check(set(reset) <= set(s.today_ids()) and 'floorpress' not in s.today_ids(), 'it still applies to the Chest day it was made for (%s)' % s.today_ids())
    s.page.locator('#resetday').click()
    check(s.today_ids() == s.ev("baseList('chest')"), 'and Reset clears it there (%s)' % s.today_ids())
    s.reload()
    s.pick_day(MON)
    check(s.today_ids() == s.ev("baseList('chest')"), 'also after a reload')
    check('customex:0' in s.stored(), 'the old record itself is not deleted')
    # new edits: made on one workout, invisible to the next plan, back when you return
    s.page.locator('#view-today .rmbtn[data-rm="squeeze"]').click()
    s.page.locator('#planbar .pbtn[data-mode="full3"]').click()
    check(s.today_ids() == s.ev("baseList('fullA')"), 'a new edit does not follow you to another plan')
    s.page.locator('#planbar .pbtn[data-mode="bro5"]').click()
    check('squeeze' not in s.today_ids() and 'floorpress' in s.today_ids(), 'and is still there when you switch back (%s)' % s.today_ids())


def strong_back(s):
    s.open()
    p = s.page
    check(s.ev("SCHEDULES.back5") == ['fullA', 'coreA', 'fullB', 'rest', 'fullC', 'coreB', 'rest'], 'Strong Back: three full-body days, two core days, two rests')
    check(s.ev('mode') == 'ppl6', 'nobody is switched to it by the page')
    p.locator('.tab[data-view="setup"]').click()
    p.locator('#view-setup [data-mode="back5"]').click()
    check(s.ev('mode') == 'back5' and s.stored().get('mode') == 'back5', 'one tap picks it')
    p.locator('.tab[data-view="today"]').click()
    check('Full Body B' in s.heading(), 'Wednesday is then Full Body B (%r)' % s.heading())
    s.pick_day(1)
    loaded = s.ev("effectiveList(1).list.filter(id=>EXR[id].mus==='Abs'&&isLoaded(id)).length")
    check(loaded >= 2, 'a core day has at least two weighted core moves (%d)' % loaded)
    r = s.ev("""()=>{ const o={}; PLACES.forEach(q=>{ place=q; ['coreday','coreA','coreB'].forEach(t=>{ o[q+t]=baseList(t).filter(isLoaded).length; }); }); place='gym'; return o; }""")
    check(all(v >= 2 for v in r.values()), 'every core day has weight in it, gym and home (%s)' % r)


def place_switch(s):
    s.open()
    check(s.ev('place') == 'gym', 'a fresh page starts on Gym (%r)' % s.ev('typeof place!=="undefined"?place:null'))
    check(s.place_btn('gym').count() == 1 and s.place_btn('home').count() == 1, 'the plan bar has Gym and Home buttons')
    check(s.place_btn('gym').get_attribute('aria-pressed') == 'true', 'Gym is pressed')
    check(s.today_ids() == GYM_LISTS['legs'], 'Wednesday on Gym is the gym Legs list (%s)' % s.today_ids())
    check(s.steps('#warmbox')[:1] == ['elliptical'], 'the gym warm-up starts on the elliptical (%s)' % s.steps('#warmbox'))
    s.set_place('home')
    check(s.ev('place') == 'home', 'Home switches the place')
    check(s.today_ids() == HOME_LEGS, 'Wednesday on Home is the home Legs list (%s)' % s.today_ids())
    check(s.place_btn('home').get_attribute('aria-pressed') == 'true', 'Home is pressed')
    check(s.stored().get('place') == 'home', 'the choice is saved (%r)' % s.stored().get('place'))
    s.reload()
    check(s.ev('place') == 'home' and s.today_ids() == HOME_LEGS, 'and survives a reload')
    s.page.locator('.tab[data-view="week"]').click()
    check(s.place_btn('home', '#view-week').count() == 1, 'the Week tab has the switch too')
    s.place_btn('gym', '#view-week').click()
    check(s.ev('place') == 'gym', 'the Week tab switch works')
    added = s.ev("document.querySelectorAll('#view-week .wk-card .added').length")
    check(added == 0, 'gym-list exercises are not marked "+ not in the base plan" on the Week tab (%d)' % added)
    wed = s.ev("document.querySelector('#view-week .wk-card[data-day=\"2\"]').textContent")
    check('Leg Extension' in wed, 'the Week card for Wednesday lists the gym exercises')


def per_place_edits(s):
    s.open()
    s.page.locator('#view-today .rmbtn[data-rm="legext"]').click()
    check('legext' not in s.today_ids(), 'Remove takes Leg Extension off the gym Wednesday')
    st = s.stored()
    check((st.get('customex:g2:legs') or {}).get('remove') == ['legext'], 'the gym edit is saved under customex:g2:legs (%r)' % st.get('customex:g2:legs'))
    check('customex:2:legs' not in st, 'and not under the home key customex:2:legs')
    s.set_place('home')
    check(s.today_ids() == HOME_LEGS, 'the home Wednesday is untouched (%s)' % s.today_ids())
    s.page.locator('#view-today .rmbtn[data-rm="boxsquat"]').click()
    check('boxsquat' not in s.today_ids(), 'a home edit works on Home')
    check((s.stored().get('customex:2:legs') or {}).get('remove') == ['boxsquat'], 'and is saved under customex:2:legs')
    s.set_place('gym')
    ids = s.today_ids()
    check('legext' not in ids and 'boxsquat' not in ids and 'legpress' in ids, 'back on Gym the gym edit is still there (%s)' % ids)
    s.page.locator('#resetday').click()
    check(s.today_ids() == GYM_LISTS['legs'], 'Reset restores the gym list')
    s.set_place('home')
    check('boxsquat' not in s.today_ids(), 'and leaves the home edit alone')


def past_days_keep_done(s):
    s.open()
    s.pick_day(MON)
    check(s.today_ids() == GYM_LISTS['push'], 'Monday on Gym is the gym Push list (%s)' % s.today_ids())
    s.tick_all()
    mon = s.dk(MON)
    check(s.stored().get('complete:' + mon), 'ticking every lift (not the optional walk) completes Monday')
    check(s.ev("document.querySelector('#summary').classList.contains('show')"), 'the session summary shows without the walk')
    s.set_place('home')
    check(s.stored().get('complete:' + mon), "switching to Home keeps Monday's completion")
    check(s.ev("document.querySelector('#weekstrip .daychip[data-day=\"0\"] .done')") is not None, 'the strip still shows Monday done')
    s.page.locator('#planbar .pbtn[data-mode="full3"]').click()
    check(s.stored().get('complete:' + mon), "switching plan keeps Monday's completion too")


def picker_and_swap(s):
    s.open()
    s.set_place('home')
    s.pick_day(MON)
    s.page.locator('#pickwrap > summary').click()
    adds = s.ev("[...document.querySelectorAll('#view-today .paddbtn')].map(b=>b.dataset.add)")
    gymish = [a for a in adds if s.ev('(id)=>!!EXR[id].eq', a)]
    check(adds and not gymish, 'on Home the picker offers no gym-only exercise (%s)' % gymish[:4])
    s.page.locator('#view-today .swapbtn[data-swap="floorpress"]').click()
    opts = s.ev("[...document.querySelectorAll('#view-today .swapsel option')].map(o=>o.value).filter(Boolean)")
    check(opts and not [o for o in opts if o in GYM_IDS], 'on Home, Swap offers no gym-only chest exercise (%s)' % opts)
    s.set_place('gym')
    s.page.locator('#pickwrap > summary').click() if not s.ev("document.querySelector('#pickwrap').open") else None
    adds = s.ev("[...document.querySelectorAll('#view-today .paddbtn')].map(b=>b.dataset.add)")
    check('latpull' in adds and 'floorpress' in adds, 'on Gym the picker offers gym and dumbbell exercises')
    s.page.locator('#view-today .swapbtn[data-swap="inclinedb"]').click()
    opts = s.ev("[...document.querySelectorAll('#view-today .swapsel option')].map(o=>o.value).filter(Boolean)")
    check('dbbench' in opts and 'floorpress' in opts, 'on Gym, Swap offers the DB bench press and the floor press (%s)' % opts)


def cardio_cards(s):
    s.open()
    card = s.page.locator('#view-today .ex-card[data-exid="flatwalk"]')
    check(card.count() == 1, 'the gym Wednesday ends with the easy flat walk')
    check(card.locator('.opt-tag').count() == 1, 'it is marked optional')
    ph = card.locator('.loginp').get_attribute('placeholder') if card.locator('.loginp').count() else ''
    check('min' in (ph or ''), 'it has a Log box for minutes (%r)' % ph)
    btn = card.locator('.restbtn[data-rest]')
    check(btn.count() == 1 and 'min' in btn.inner_text(), 'it has a time button (%r)' % (btn.inner_text() if btn.count() else ''))
    if btn.count():
        btn.click()
        check(s.ev("document.getElementById('tdisplay').textContent") == '15:00', 'the time button starts a 15:00 countdown (%r)'
              % s.ev("document.getElementById('tdisplay').textContent"))
    est = s.ev("document.querySelector('#view-today .dayhead .sub').textContent")
    check(re.search(r'≈ \d+ min', est) is not None, 'the session still shows an estimate (%r)' % est)
    s.pick_day(SUN)
    check(s.today_ids() == [], 'Sunday is a rest day')
    rest = s.ev("document.querySelector('#view-today .restcard').textContent")
    check('treadmill' in rest.lower(), 'the gym rest day suggests a treadmill walk')
    s.page.locator('#pickwrap > summary').click()
    s.page.locator('#view-today .paddbtn[data-add="elliptical"]').click()
    check(s.today_ids() == ['elliptical'], 'an elliptical-only Sunday can be added')
    check('Spine Reset' not in s.heading(), 'a cardio-only day is not called a Spine Reset (%r)' % s.heading())


def flow_plans(s):
    """Every workout, at both places, has a sensible warm-up and cool-down."""
    s.open()
    rows = s.ev("""()=>{ const out=[]; PLACES.forEach(p=>{ place=p; Object.keys(WORKOUTS).forEach(t=>{ if(t==='rest') return;
        const list=baseList(t); ['warm','cool'].forEach(w=>{ const st=flowSteps(w,t,list);
          out.push({p, t, w, keys:st.map(x=>x.key), bad:st.filter(x=>!EXR[x.id]||!x.dose||!(x.secs>0)).map(x=>x.key),
            gymOnly:st.filter(x=>EXR[x.id]&&EXR[x.id].eq&&x.key!=='light').map(x=>x.key), mins:flowMinutes(st),
            light:(st.find(x=>x.key==='light')||{}).id||null, first:list[0]}); }); }); }); place='gym'; return out; }""")
    check(len(rows) == 2 * 2 * 20, 'all 20 workouts at 2 places have a warm-up and a cool-down (%d rows)' % len(rows))
    for r in rows:
        tag = '%s %s %s' % (r['p'], r['t'], r['w'])
        check(not r['bad'], '%s: every step has a move, a dose and a length (%s)' % (tag, r['bad']))
        check(len(set(r['keys'])) == len(r['keys']), '%s: no step is listed twice (%s)' % (tag, r['keys']))
        if r['p'] == 'home':
            check(not r['gymOnly'], '%s: nothing needs the gym (%s)' % (tag, r['gymOnly']))
        if r['w'] == 'warm':
            check(r['keys'][0] == ('elliptical' if r['p'] == 'gym' else 'march'), '%s starts by raising the heart rate (%s)' % (tag, r['keys']))
            check(4 <= len(r['keys']) <= 6, '%s has 4 to 6 steps (%s)' % (tag, r['keys']))
            check((4 if r['p'] == 'home' else 7) <= r['mins'] <= (6 if r['p'] == 'home' else 10), '%s takes %s min' % (tag, r['mins']))
        else:
            check(r['keys'][0] == 'easywalk' and 3 <= len(r['keys']) <= 4, '%s: an easy walk, then two or three stretches (%s)' % (tag, r['keys']))
            check(r['mins'] <= 5, '%s stays short (%s min)' % (tag, r['mins']))
    lt = {(r['p'], r['t']): r['light'] for r in rows if r['w'] == 'warm'}
    check(lt[('gym', 'push')] == 'chestpress' and lt[('gym', 'pull')] == 'latpull' and lt[('home', 'push')] == 'floorpress',
          'the light set is the first lift of the day (%s)' % lt)
    bw = s.ev("flowSteps('warm','coreday',['deadbug','birddog']).map(x=>x.key)")
    check('light' not in bw, 'a list with nothing to lift has no light set (%s)' % bw)


def flow_cards(s):
    s.open()
    p = s.page
    wed = s.dk(WED)
    check(s.steps('#warmbox') == GYM_LEGS_WARM, 'the gym Wednesday warm-up (%s)' % s.steps('#warmbox'))
    check(s.steps('#coolbox') == GYM_LEGS_COOL, 'the gym Wednesday cool-down (%s)' % s.steps('#coolbox'))
    order = s.ev("""()=>{ const top=q=>document.querySelector('#view-today '+q).getBoundingClientRect().top;
        return [top('#warmbox'), top('.exlist'), top('#coolbox'), top('#pickwrap')]; }""")
    check(order == sorted(order), 'warm-up above the exercises, cool-down below them (%s)' % order)
    check('leg press' in p.locator('.flow-card[data-step="w:light"]').inner_text().lower(), 'the light set names the first lift')
    p.locator('.flow-card[data-step="w:catcow"]').scroll_into_view_if_needed()
    p.locator('.flow-card[data-step="w:catcow"] canvas').wait_for()
    check(True, 'a step shows its 3D figure')
    how = p.locator('.flow-card[data-step="w:catcow"] details')
    check(how.get_attribute('open') is None, 'How to do it starts closed')
    how.locator('summary').click()
    check('Avoid' in how.inner_text() and how.locator('a.vidlink').count() > 0, 'and opens to the steps, what to avoid and a link')

    for key, want in (('w:elliptical', '5:00'), ('w:hipflexor', '0:30'), ('c:easywalk', '1:00')):
        p.locator('.flow-card[data-step="%s"] .restbtn' % key).click()
        got = s.ev("document.getElementById('tdisplay').textContent")
        check(got == want, '%s starts a %s countdown (%r)' % (key, want, got))
        p.locator('#tstop').click()
    check(p.locator('.flow-card[data-step="w:bwsquat"] .restbtn').count() == 0, 'a move you count in reps has no timer button')

    # ticks: their own, and never part of the workout or the Spine Reset
    s.tick_step('w:catcow')
    tick = p.locator('.flow-card[data-step="w:catcow"] .flowtick')
    check(tick.get_attribute('aria-pressed') == 'true', 'a step can be ticked')
    check('1 of 6' in p.locator('#warmbox summary').first.inner_text(), 'the heading counts it (%r)' % p.locator('#warmbox summary').first.inner_text())
    check(list((s.stored().get('progress:' + wed) or {}).keys()) == ['w:catcow'], 'saved under its own key (%r)' % s.stored().get('progress:' + wed))
    check('0 of 7' in p.locator('#subdone').inner_text(), 'it does not count as an exercise')
    check('Spine Reset today' not in p.locator('.carecta').inner_text(), 'nor as part of the Spine Reset')
    check(s.ev("document.getElementById('tdisplay').textContent") == '--:--', 'and starts no rest')
    s.reload()
    check(p.locator('.flow-card[data-step="w:catcow"] .flowtick').get_attribute('aria-pressed') == 'true', 'it survives a reload')
    s.tick_step('w:catcow')
    check('progress:' + wed not in s.stored(), 'tapping again clears it')

    # the box folds itself when finished, without changing the open / closed choice
    for k in GYM_LEGS_WARM:
        s.tick_step('w:' + k)
    p.wait_for_timeout(100)
    check(s.ev("document.querySelector('#warmbox').open") is False, 'the warm-up folds away once every step is ticked')
    check('done' in p.locator('#warmbox summary').first.inner_text().lower(), 'and says it is done')
    check(s.ev("localStorage.getItem('dd-warm')") != 'false', 'folding itself is not remembered as "keep it closed"')
    check(not s.stored().get('complete:' + wed), 'a finished warm-up does not complete the workout')
    s.reload()
    check(s.ev("document.querySelector('#warmbox').open") is False, 'still folded after a reload')
    s.pick_day(MON)
    check(s.ev("document.querySelector('#warmbox').open") is True, "another day's warm-up is open")
    p.locator('#warmbox > summary').click()
    p.wait_for_timeout(100)
    s.reload()
    s.pick_day(MON)
    check(s.ev("document.querySelector('#warmbox').open") is False, 'closing it yourself is remembered')

    # the workout is complete without either; the cool-down then follows the summary
    s.pick_day(WED)
    s.tick_all()
    check(s.stored().get('complete:' + wed), 'the workout completes without the cool-down')
    tops = s.ev("['#summary','#coolbox'].map(q=>document.querySelector(q).getBoundingClientRect().top)")
    check(tops[0] < tops[1] and tops[1] - tops[0] < 200, 'the cool-down sits right under "Workout complete" (%s)' % tops)
    for k in GYM_LEGS_COOL:
        s.tick_step('c:' + k)
    p.wait_for_timeout(100)
    check(s.ev("document.querySelector('#coolbox').open") is False, 'the cool-down folds away once finished')


def flow_other_days(s):
    s.open()
    p = s.page
    s.set_place('home')
    check(s.steps('#warmbox')[0] == 'march', 'at home the warm-up starts with marching (%s)' % s.steps('#warmbox'))
    p.locator('#view-today .rmbtn[data-rm="goblet"]').click()
    first = s.ev("flowSteps('warm','legs',effectiveList(2).list).find(x=>x.key==='light').id")
    want = next(i for i in s.today_ids() if s.ev("id=>isLoaded(id)&&EXR[id].mus!=='Abs'", i))
    check(first == want != 'goblet', 'removing the first lift moves the light set to the next one with a weight (%s, %s)' % (first, want))
    s.set_place('gym')
    p.locator('#flarebtn').click()
    check(p.locator('#warmbox').count() == 0 and p.locator('#coolbox').count() == 0, 'a flare-up day has neither: the Spine Reset is gentle already')
    p.locator('#resetday').click()
    s.pick_day(SUN)
    check(p.locator('#warmbox').count() == 0 and p.locator('#coolbox').count() == 0, 'a rest day has neither')
    check('warm-up above' not in p.locator('.carecta').inner_text(), 'and does not point at a warm-up that is not there')
    p.locator('#pickwrap > summary').click()
    p.locator('#view-today .paddbtn[data-add="elliptical"]').click()
    check(p.locator('#warmbox').count() == 0, 'a cardio-only day needs no warm-up: its first minutes are one')
    check(p.locator('#coolbox').count() == 1, 'but it still has the stretches')
    p.locator('.tab[data-view="library"]').click()
    check(s.ev("[...document.querySelectorAll('#view-library .lib-group h2')].some(h=>h.textContent.includes('Warm-up'))"), 'All exercises has a Warm-up group')
    p.locator('.tab[data-view="guide"]').click()
    check('Warm-up and cool-down' in p.locator('#view-guide').inner_text() or 'WARM-UP AND COOL-DOWN' in p.locator('#view-guide').inner_text(), 'the Guide explains both')


def flow_phone(s):
    s.open()
    p = s.page
    w = s.ev('innerWidth')
    p.locator('.flow-card[data-step="w:hipflexor"] details summary').click()
    sw = s.ev('document.documentElement.scrollWidth')
    check(sw <= w, 'Today with a step open fits %d px (%d)' % (w, sw))
    small = s.ev("""[...document.querySelectorAll('#view-today .flowtick, #view-today .flow-acts .restbtn')].map(b=>b.getBoundingClientRect())
        .filter(r=>r.height<40||r.height>46||r.width<44).length""")
    check(small == 0, 'the tick and timer buttons fit a thumb without wasting height (%d do not)' % small)
    box = s.ev("getComputedStyle(document.querySelector('.flow-fig canvas')).touchAction")
    check(box == 'pan-y', 'a finger on a small figure still scrolls the page (%r)' % box)
    for k in GYM_LEGS_WARM:
        s.tick_step('w:' + k)
    p.wait_for_timeout(200)
    r = s.ev("""()=>{ const b=document.querySelector('#warmbox').getBoundingClientRect(), n=document.querySelector('.appnav');
        return {top:b.top, nav:n?n.getBoundingClientRect().bottom:0, h:innerHeight}; }""")
    check(r['nav'] - 1 <= r['top'] < r['h'] / 2, 'after the last tick the folded box is at the top, so the first exercise is next (%s)' % r)


def flare_up(s):
    s.open()
    wed = s.dk(WED)
    s.page.locator('#flarebtn').click()
    check('Spine' in s.heading(), 'Sore back today turns the gym Wednesday into the Spine Reset (%r)' % s.heading())
    check(s.today_ids() == s.ev('CARE[0].ex'), 'the list is the Spine Reset moves')
    st = s.stored()
    check((st.get('check:' + wed) or {}).get('reset') is True, 'saved for this one date (%r)' % st.get('check:' + wed))
    check(not [k for k in st if k.startswith('customex:')], 'and not as an edit of every Wednesday')
    s.set_place('home')
    check('Spine' in s.heading(), 'the sore back does not depend on the place')
    s.set_place('gym')
    s.reload()
    check('Spine' in s.heading(), 'still the Spine Reset after a reload')
    s.page.locator('#resetday').click()
    check(s.today_ids() == GYM_LISTS['legs'], 'one tap brings the workout back')
    s.page.locator('#flarebtn').click()
    s.page.clock.set_system_time(T0 + datetime.timedelta(days=7))
    s.reload()
    check(s.today_ids() == GYM_LISTS['legs'], 'the next Wednesday is a workout again, by itself (%s)' % s.today_ids())


def set_tracking(s):
    s.open()
    p, wed = s.page, s.dk(WED)
    c = s.card('legext')
    check(c.locator('.setbtn').count() == 3, 'three sets, three buttons (%d)' % c.locator('.setbtn').count())
    check(s.pct() == '0%', 'the day starts at 0%% (%r)' % s.pct())
    c.locator('.winp').fill('12 kg')
    c.locator('.rinp').fill('10')
    c.locator('.setbtn').nth(0).click()
    got = (s.stored().get('sets:' + wed) or {}).get('legext')
    check(got == [{'w': '12 kg', 'r': 10}], 'a tap saves the set with its weight and reps (%r)' % got)
    check(':' in s.ev("document.getElementById('tdisplay').textContent") and s.ev("document.getElementById('tdisplay').textContent") != '--:--', 'and starts the rest')
    check(s.pct() == '6%', 'one set of eighteen is 6%% (%r)' % s.pct())
    check((s.stored().get('log:legext') or [{}])[-1].get('v') == '12 kg × 10', 'the log line is written too (%r)' % s.stored().get('log:legext'))
    c.locator('.rinp').fill('9')
    c.locator('.setbtn').nth(1).click()
    check('progress:' + wed not in s.stored(), 'two of three sets is not done')
    c.locator('.setbtn').nth(2).click()
    st = s.stored()
    check((st.get('progress:' + wed) or {}).get('legext'), 'the last set marks the exercise done')
    check(st['log:legext'][-1]['v'] == '12 kg × 10, 9, 9', 'the log line holds all three (%r)' % st['log:legext'][-1]['v'])
    check(s.pct() == '17%', 'one exercise of six is 17%% (%r)' % s.pct())
    s.reload()
    check(s.pct() == '17%' and s.card('legext').locator('.setbtn[aria-pressed="true"]').count() == 3, 'all of it survives a reload')
    s.card('legext').locator('.setbtn').nth(2).click()
    st = s.stored()
    check(len(st['sets:' + wed]['legext']) == 2 and 'legext' not in (st.get('progress:' + wed) or {}), 'tapping a set again takes it back, and the tick with it')
    check(s.pct() == '11%', 'and the day goes back to 11%% (%r)' % s.pct())
    # done without sets, and undone
    s.card('legcurl').locator('.donebtn').click()
    check(s.pct() == '28%', 'Mark done counts the whole exercise (%r)' % s.pct())
    s.card('legext').locator('.donebtn').click()
    s.card('legext').locator('.donebtn').click()
    check('legext' not in (s.stored().get('sets:' + wed) or {}), 'undoing a finished exercise clears its sets')
    p.locator('#toast button').click()
    check(len(s.stored()['sets:' + wed]['legext']) == 2, 'and Undo brings them back')
    # 100 % without the optional walk
    for i in ['legext', 'legpress', 'hipthrust', 'pallof', 'sideplank']:
        s.card(i).locator('.donebtn').click()
    check(s.pct() == '100%', 'every lift done is 100%%, the walk is optional (%r)' % s.pct())
    check(s.stored().get('complete:' + wed), 'and the workout is complete')
    check('100' in s.ev("document.querySelector('#weekstrip .daychip[data-day=\"2\"]').textContent") or s.page.locator('#weekstrip .daychip[data-day="2"] .done').count() == 1, 'the week strip shows it')
    p.locator('.tab[data-view="week"]').click()
    txt = p.locator('#weekpct').inner_text().strip()
    check(txt == '17%', 'one session of six is 17%% of the week (%r)' % txt)
    # a bodyweight hold is counted in seconds
    p.locator('.tab[data-view="today"]').click()
    check(s.card('sideplank').locator('.restbtn[data-rest="20"]').count() == 1, 'a hold has a timer for its seconds')


def folding(s):
    s.page.add_init_script("localStorage.setItem('dd-cards','\"one\"')")
    s.open()
    p = s.page
    opened = lambda: s.ev("[...document.querySelectorAll('#view-today .ex-card.open')].map(c=>c.dataset.exid)")
    check(opened() == ['legpress'], 'only the first exercise is open (%s)' % opened())
    h = s.ev("[...document.querySelectorAll('#view-today .ex-card:not(.open)')].map(c=>c.getBoundingClientRect().height).filter(x=>x>76).length")
    check(h == 0, 'a folded card is one line (%d are taller)' % h)
    s.card('legext').locator('.ex-fold').click()
    check(opened() == ['legext'], 'tapping a name opens that one instead (%s)' % opened())
    s.card('legext').locator('.ex-fold').click()
    check(opened() == [], 'and tapping it again folds it (%s)' % opened())
    s.card('legpress').locator('.donebtn').click()
    check(opened() == ['legcurl'], 'finishing one opens the next (%s)' % opened())
    secs = s.ev("[...document.querySelectorAll('#view-today details.sec')].map(d=>d.dataset.sec)")
    check(secs == ['main', 'core', 'cardio'], 'the day has Main, Core and Cardio sections (%s)' % secs)
    check('1 of 4' in p.locator('details.sec[data-sec="main"] > summary').inner_text(), 'a section heading counts (%r)' % p.locator('details.sec[data-sec="main"] > summary').inner_text())
    p.locator('details.sec[data-sec="core"] > summary').click()
    p.wait_for_timeout(60)
    s.reload()
    check(s.ev("document.querySelector('details.sec[data-sec=\"core\"]').open") is False, 'a section you fold stays folded')
    p.locator('#cardmode').click()
    check(len(opened()) == 7, 'Open all shows every card (%d)' % len(opened()))
    for v, sel in (('library', '#view-library details.lib-group'), ('guide', '#view-guide details.fold'), ('care', '#view-care details.fold'), ('dos', '#view-dos details.fold')):
        p.locator('.tab[data-view="%s"]' % v).click()
        check(p.locator(sel).count() >= 3, '%s folds into sections (%d)' % (v, p.locator(sel).count()))
    check(p.locator('#view-dos details.fold[open]').count() <= 1, 'they start folded')
    check(s.ev("[...document.querySelectorAll('#view-care .flag')].every(f=>!f.closest('details'))"), 'the doctor-first list is never folded away')


def adjust(s):
    s.seed({'kit': {'no': ['legpress']}})      # so that the goblet squat is on the list at the gym and at home
    s.open()
    p = s.page
    c = s.card('goblet')
    n = s.ev("rxBase('goblet')")['sets']
    check(c.locator('.setbtn').count() == n, 'the card starts with its own number of sets (%d)' % n)
    c.locator('details.adj > summary').click()
    c.locator('.adj [data-cfg="sets"][data-d="-1"]').click()
    check(s.card('goblet').locator('.setbtn').count() == n - 1, 'one set fewer, one button fewer')
    s.card('goblet').locator('.adj [data-cfg="rest"][data-d="1"]').click()
    s.card('goblet').locator('.adj [data-cfg="hi"][data-d="1"]').click()
    got = s.stored().get('cfg:goblet')
    base = s.ev("rxBase('goblet')")
    check(got == {'sets': base['sets'] - 1, 'rest': base['rest'] + 15, 'hi': base['hi'] + 1}, 'only what you changed is saved (%r, base %r)' % (got, base))
    s.reload()
    check(s.card('goblet').locator('.setbtn').count() == n - 1, 'it survives a reload')
    s.set_place('home')
    check(s.card('goblet').locator('.setbtn').count() == n - 1, 'and belongs to the exercise, so Home has it too')
    s.card('goblet').locator('details.adj > summary').click()
    s.card('goblet').locator('.adj .cfgreset').click()
    check('cfg:goblet' not in s.stored() and s.card('goblet').locator('.setbtn').count() == n, 'Default puts it back')


def check_in(s):
    s.open()
    p, wed = s.page, s.dk(WED)
    check(p.locator('#checkin').count() == 1, 'today asks how you are')
    p.locator('#checkin [data-pain="2"]').click()
    p.locator('#checkin [data-energy="3"]').click()
    check(s.stored().get('check:' + wed) == {'pain': 2, 'energy': 3}, 'saved for the date (%r)' % s.stored().get('check:' + wed))
    check(p.locator('#lightbtn').count() == 0, 'a good day offers nothing special')
    check(p.locator('#checkin [data-pain]').count() == 11, 'the box waits for the last question')
    p.locator('#checkin [data-had="none"]').click()
    check(s.stored().get('check:' + wed) == {'pain': 2, 'energy': 3, 'had': []}, '"None of these" is an answer of its own (%r)' % s.stored().get('check:' + wed))
    check(p.locator('#checkin [data-pain]').count() == 0, 'then the box folds to one line')
    p.locator('#checkin [data-again]').click()
    p.locator('#checkin [data-energy="1"]').click()
    check(p.locator('#lightbtn').count() == 1, 'low energy offers a light day')
    p.locator('#lightbtn').click()
    check(s.card('legext').locator('.setbtn').count() == 2, 'a light day has one set fewer (%d)' % s.card('legext').locator('.setbtn').count())
    s.pick_day(5)
    check(s.card('legext').locator('.setbtn').count() == 3, 'only today, not Saturday')
    s.pick_day(WED)
    p.locator('#lightbtn').click()
    check(s.card('legext').locator('.setbtn').count() == 3, 'and it can be turned off')
    p.locator('#checkin [data-again]').click()
    p.locator('#checkin [data-pain="8"]').click()
    check(p.locator('#checkin #painreset').count() == 1, 'a lot of pain offers the Spine Reset')
    p.locator('#painreset').click()
    check('Spine' in s.heading(), 'one tap switches to it')
    s.pick_day(MON)
    check(p.locator('#checkin').count() == 0, 'other days do not ask')


def videos(s):
    """Every exercise opens one chosen video, never a search. tools/check-videos.py asks YouTube whether they are still there."""
    s.open()
    r = s.ev("""()=>{ const ids=Object.keys(EXR), v=ids.map(i=>[i, REFS[i]&&REFS[i].video]), by={};
      v.forEach(([i,x])=>{ if(x) (by[x.url]=by[x.url]||[]).push(i); });
      return {n:ids.length, none:v.filter(x=>!x[1]).map(x=>x[0]), bad:v.filter(x=>x[1]&&(!/^https:\\/\\/www\\.youtube\\.com\\/watch\\?v=[\\w-]{11}$/.test(x[1].url)||!x[1].source)).map(x=>x[0]),
        twice:Object.values(by).filter(a=>a.length>1), stray:Object.keys(REFS).filter(i=>!EXR[i])}; }""")
    check(r['n'] > 110 and not r['none'], 'each of the %d exercises has a video (missing: %s)' % (r['n'], r['none']))
    check(not r['bad'] and not r['stray'], 'each is a link to one video, with its channel (%s, %s)' % (r['bad'], r['stray']))
    check(sorted(map(sorted, r['twice'])) == [['easywalk', 'flatwalk'], ['mcgillcurl', 'wmcgill']], 'only the same move shares one (%s)' % r['twice'])
    s.daily()
    links = s.ev("[...document.querySelectorAll('#view-full .ex-card .vids')].map(d=>d.textContent)")
    check(len(links) == 9 and all('Video ·' in x for x in links), 'the cards name the channel (%s)' % links)
    check(s.page.locator('a[href*="search_query"]').count() == 0, 'and no card falls back to a search')


def machine_notes(s):
    s.open()
    s.daily()
    p, note = s.page, 'seat 4, back pad 2'
    c = s.card('machrow')
    check(c.locator('.mynote').count() == 0, 'no note, no empty box')
    c.locator('.notebtn').click()
    check(s.ev("document.activeElement.classList.contains('noteinp')"), 'the button opens the field, ready to type')
    size = s.ev("parseFloat(getComputedStyle(document.querySelector('.noteinp')).fontSize)")
    check(size >= 16, 'an iPhone does not zoom in on it (%s px)' % size)
    p.keyboard.type('  seat 4,   back pad 2 ')
    p.keyboard.press('Enter')
    check(s.stored().get('note:machrow') == note, 'Enter saves it, tidied (%r)' % s.stored().get('note:machrow'))
    check(note in s.card('machrow').locator('button.mynote').inner_text() and s.card('machrow').locator('.notebtn').count() == 0, 'and the card shows it')
    s.today()
    s.pick_day(1)
    check(note in s.card('machrow').locator('.mynote').inner_text(), 'also on Tuesday of the weekly plan, where the same machine comes up')
    s.reload()
    s.pick_day(1)
    # change it, then tap a set straight away: both must count
    s.card('machrow').locator('button.mynote').click()
    check(s.card('machrow').locator('.noteinp').input_value() == note, 'a tap on it lets you change it')
    s.card('machrow').locator('.noteinp').fill('seat 5 <b>&"')
    s.card('machrow').locator('.setbtn').first.click()
    check(s.stored().get('note:machrow') == 'seat 5 <b>&"', 'typing and moving on saves too (%r)' % s.stored().get('note:machrow'))
    check(s.card('machrow').locator('.setbtn[aria-pressed="true"]').count() == 1, 'and the tap on the set is not lost')
    check('seat 5 <b>&"' in s.card('machrow').locator('button.mynote').inner_text() and s.card('machrow').locator('.mynote b b').count() == 0, 'what you type is shown as text')
    s.card('machrow').locator('button.mynote').click()
    s.card('machrow').locator('.noteinp').fill('oops')
    p.keyboard.press('Escape')
    check(s.stored().get('note:machrow') == 'seat 5 <b>&"' and s.card('machrow').locator('.noteinp').count() == 0, 'Escape leaves it as it was')
    s.card('machrow').locator('button.mynote').click()
    s.card('machrow').locator('.noteinp').fill('W' * 200)
    n = len(s.card('machrow').locator('.noteinp').input_value())
    s.card('machrow').locator('.notesave').click()
    sw, w = s.ev('document.documentElement.scrollWidth'), s.ev('innerWidth')
    check(len(s.stored().get('note:machrow') or '') == 80 and sw <= w, 'at most 80 letters, and even one long word fits (%d typed, %d of %d px)' % (n, sw, w))
    small = s.ev("[...document.querySelectorAll('.mynote')].filter(b=>b.offsetParent&&b.getBoundingClientRect().height<44).length")
    check(small == 0, 'it is big enough for a thumb')
    s.card('machrow').locator('button.mynote').click()
    s.card('machrow').locator('.noteinp').fill('')
    s.card('machrow').locator('.notesave').click()
    check('note:machrow' not in s.stored() and s.card('machrow').locator('.notebtn').count() == 1, 'empty removes it')
    # a bike has a seat too, and one card's note never lands on another
    s.daily()
    s.card('recumbent').locator('.notebtn').click()
    p.keyboard.type('seat 7')
    s.card('legext').locator('.notebtn').click()
    p.keyboard.type('pad 3')
    p.keyboard.press('Enter')
    st = s.stored()
    check((st.get('note:recumbent'), st.get('note:legext')) == ('seat 7', 'pad 3'), 'each machine keeps its own (%r)' % {k: v for k, v in st.items() if k.startswith('note')})


def since_yesterday(s):
    mon = 'check:' + s.dk(MON)
    s.seed({mon: {'pain': 3, 'energy': 2}})
    s.open()
    p, key, box = s.page, 'check:' + s.dk(WED), s.page.locator('#checkin')
    names = s.ev("[...document.querySelectorAll('#checkin [data-had]')].map(b=>b.textContent)")
    check(names == ['Long scooter ride', 'Lots of walking', 'Long sitting', 'Bad sleep', 'None of these'], 'it asks about the last day (%s)' % names)
    box.locator('[data-pain="7"]').click()
    box.locator('[data-energy="2"]').click()
    check(box.locator('#painreset').count() == 1, 'a lot of pain gets its advice at once, without waiting for the last question')
    box.locator('[data-had="ride"]').click()
    check(s.ev("document.activeElement.dataset.had") == 'ride', 'the keyboard stays where it was')
    box.locator('[data-had="sleep"]').click()
    box.locator('[data-had="sit"]').click()
    box.locator('[data-had="sleep"]').click()
    check((s.stored().get(key) or {}).get('had') == ['ride', 'sit'], 'more than one can be true, and a second tap takes one back (%r)' % s.stored().get(key))
    check(box.locator('[data-had="ride"]').get_attribute('aria-pressed') == 'true' and box.locator('[data-had="none"]').get_attribute('aria-pressed') == 'false', 'the buttons show it')
    box.locator('#cidone').click()
    line = box.locator('.ci-line').inner_text().lower()
    check('long scooter ride, long sitting' in line and '7/10' in line, 'Done folds it to one line (%r)' % line)
    s.reload()
    check(box.locator('.ci-line').count() == 1 and s.stored().get(key) == {'pain': 7, 'energy': 2, 'had': ['ride', 'sit']}, 'after a reload too')
    # any order works
    box.locator('[data-again]').click()
    box.locator('[data-had="none"]').click()
    check(s.stored()[key]['had'] == [] and box.locator('.ci-line').count() == 1, '"None of these" clears them and folds')
    check(s.stored().get(mon) == {'pain': 3, 'energy': 2}, 'a check-in from before this question is left alone')
    s.pick_day(MON)
    check(s.heading() != '' and box.count() == 0, 'and an earlier day is never asked again')


def pain_rows(n, last, pain, had=None, ids=None):
    """n days of check-ins up to and including `last`; pain(i), had(i) and ids(i) say what day i was like."""
    out = {}
    for i in range(n):
        d = last - datetime.timedelta(days=n - 1 - i)
        c = {'pain': pain(i), 'energy': 2}
        if had:
            c['had'] = had(i)
        out['check:' + d.isoformat()] = c
        if ids and ids(i):
            out['progress:' + d.isoformat()] = {x: 1766000000000 for x in ids(i)}
    return out


def before_pain(s):
    """What comes before a sore back: everyday causes. The ride is really worse; sitting is not; sleep is too rare to say."""
    ride = lambda i: i % 3 == 0
    s.seed(dict(pain_rows(24, T0.date(), lambda i: (5 if ride(i) else 2) + (i % 2), lambda i: (['ride'] if ride(i) else []) + (['sit'] if i % 4 < 2 else []) + (['sleep'] if i in (4, 11) else [])),
                **{'check:2026-11-10': {'pain': 9, 'energy': 1}, 'check:2026-08-01': {'pain': 9, 'energy': 1, 'had': ['walk']}}))
    s.open()
    s.page.locator('.tab[data-view="progress"]').click()
    v = s.page.locator('#pgbefore')
    rows = {r[0]: r[1:] for r in s.ev("[...document.querySelectorAll('#pgcause tbody tr')].map(r=>[r.dataset.k, ...[...r.cells].map(c=>c.innerText.replace(/\\s+/g,' ').trim())])")}
    check(list(rows) == ['ride', 'walk', 'sit', 'sleep'], 'one line for each cause (%s)' % rows)
    check('5.5' in rows['ride'][1] and '8 days' in rows['ride'][1] and '2.5' in rows['ride'][2] and '16 days' in rows['ride'][2], 'average pain with it and without it (%s)' % rows['ride'])
    check('worse by 3.0' in rows['ride'][0].lower(), 'a clear difference is named (%s)' % rows['ride'])
    sums = s.ev("""()=>{ const t=[...Array(9).keys()]; checks={}; t.forEach(i=>checks['2026-12-0'+(i+1)]={pain:[4,5,5,5,5,1,1,2,1][i], energy:2, had:i<5?['ride']:[]}); checks['2026-12-10']={pain:1,energy:2,had:[]}; checks['2026-12-11']={pain:1,energy:2,had:[]}; renderProgress();
      const r=document.querySelector('#pgcause tr[data-k="ride"]'); return [...r.querySelectorAll('td b')].map(b=>+b.textContent).concat(+/[\\d.]+$/.exec(r.querySelector('small').textContent)[0]); }""")
    check(len(sums) == 3 and abs(sums[0] - sums[1] - sums[2]) < 0.001, 'the difference is the one you get from the two numbers shown (%s)' % sums)
    check('no clear difference' in rows['sit'][0].lower(), 'a small one is not (%s)' % rows['sit'])
    check('too few' in rows['sleep'][0].lower() and 'too few' in rows['walk'][0].lower(), 'nor is a rare one judged (%s, %s)' % (rows['sleep'], rows['walk']))
    t = v.inner_text().lower()
    check('not proof' in t, 'it says a pattern is not proof')
    check(s.ev('document.documentElement.scrollWidth<=innerWidth'), 'it fits the screen')


def before_pain_lifts(s):
    """Which exercises come before a sore back. Pain is higher after version A; its exercises are always done together, one is not."""
    a, b = ['legpress', 'chestpress', 'latpull', 'sideplank'], ['hipthrust', 'machrow', 'birddog']
    ids = lambda i: ((a if i % 2 else b) + (['pallof'] if i % 4 < 2 else [])) if i != 9 else []
    s.seed(pain_rows(26, T0.date(), lambda i: (5 if (i % 2 == 0 and i != 10) else 2) + (i % 3 == 0), None, ids))
    s.open()
    got = s.ev("liftPatterns(painDays()).out.map(g=>[g.ids, g.q.na, g.q.nb, Math.round(g.q.d*10)/10])")
    check(len(got) == 1 and sorted(got[0][0]) == sorted(a), 'only the ones that came before worse days, as one group (%s)' % got)
    check(got and got[0][1] + got[0][2] == 25, 'each check-in is set against the last workout before it, rest day or not (%s)' % got)
    s.page.locator('.tab[data-view="progress"]').click()
    t = ' '.join(s.page.locator('#pglifts').inner_text().split())
    check('Leg Press' in t and 'Machine Chest Press' in t and '2 more' in t and 'Hip Thrust' not in t, 'Progress names them (%r)' % t)
    check('always done together' in t and 'Swap one' in t, 'and says why it cannot tell them apart, and what to try')
    # pure noise blames nobody
    s.ev("""()=>{ let z=7; const rnd=()=>(z=(z*1103515245+12345)%2147483648)/2147483648; Object.keys(checks).forEach(k=>checks[k].pain=2+Math.floor(rnd()*3)); renderProgress(); }""")
    check(s.ev('liftPatterns(painDays()).out.length') == 0 and 'stands out' in s.page.locator('#pglifts').inner_text(), 'noise blames nothing (%r)' % s.page.locator('#pglifts').inner_text())


def before_pain_few(s):
    s.seed(pain_rows(4, T0.date(), lambda i: 3 + i, lambda i: ['ride'] if i > 1 else [], lambda i: ['legpress']))
    s.open()
    s.page.locator('.tab[data-view="progress"]').click()
    check(s.page.locator('#pgcause').count() == 1 and 'worse' not in s.page.locator('#pgcause').inner_text().lower(), 'four days are not enough to blame anything')
    t = s.page.locator('#pglifts').inner_text()
    check('3 so far' in t, 'and it says how far along it is (%r)' % t)


def progression(s):
    """More weight only after two full sessions at the top of the range, with the back no worse."""
    D = lambda n: (T0 + datetime.timedelta(days=n)).strftime('%Y-%m-%d')
    top = lambda w, r=(12, 12, 12): [{'w': w, 'r': x} for x in r]
    s.seed({'kit': {'no': ['legpress']}, 'sets:' + D(-7): {'legext': top('plate 5', (15, 15, 15)), 'legcurl': top('plate 4', (15, 15, 15)), 'hipthrust': top('20 kg'), 'goblet': top('12 kg', (12, 11, 10))},
            'sets:' + D(-4): {'legext': top('plate 5', (15, 15, 15)), 'legcurl': top('plate 4', (15, 14, 12)), 'hipthrust': top('24 kg'), 'goblet': top('12 kg')},
            'check:' + D(-7): {'pain': 2, 'energy': 2}, 'check:' + D(-4): {'pain': 2, 'energy': 2}})
    s.open()
    h = lambda i: s.card(i).locator('.loghint').inner_text()
    check('plate 6' in h('legext'), 'two full sessions at the top: one step up (%r)' % h('legext'))
    check('plate 5' not in h('legcurl') and '1 more' in h('legcurl'), 'one full session, then a short one: more reps first (%r)' % h('legcurl'))
    check('once more' in h('hipthrust').lower(), 'the top once at a new weight: do it once more (%r)' % h('hipthrust'))
    check(s.card('legext').locator('.winp').input_value() == 'plate 5', 'the boxes start from last time (%r)' % s.card('legext').locator('.winp').input_value())
    s.card('legext').locator('.usebtn').click()
    check(s.card('legext').locator('.winp').input_value() == 'plate 6', 'one tap takes the step')
    r = s.ev("""([a,b])=>{ checks[b]={pain:5,energy:2}; const x=nextStep('legext', todayKey()); checks[b]={pain:2,energy:2}; return x.text; }""", [D(-7), D(-4)])
    check('worse' in r and 'plate 6' not in r, 'with the back worse last time the weight stays (%r)' % r)
    r = s.ev("""()=>[stepWeight('12 kg',1,'goblet'), stepWeight('plate 5',1,'legext'), stepWeight('30 kg',1,'bbbench'), stepWeight('2.5 kg',-1,'goblet'), stepWeight('',1,'goblet'), stepWeight('1 kg',-1,'goblet')]""")
    check(r == ['13 kg', 'plate 6', '32.5 kg', '1.5 kg', '1 kg', '1 kg'], 'weight steps by kind of kit, never below one step (%r)' % r)


def day_moves(s):
    s.open()
    p = s.page
    p.locator('.tab[data-view="week"]').click()
    card = p.locator('#view-week .wk-card[data-day="2"]')
    card.locator('details.dayedit > summary').click()
    check(p.locator('#view-week').is_visible(), 'opening the editor does not leave the Week tab')
    card.locator('.daysel').select_option('upperA')
    check(s.stored().get('days:ppl6') == ['push', 'pull', 'upperA', 'push', 'pull', 'legs', 'rest'], 'another workout on Wednesday (%r)' % s.stored().get('days:ppl6'))
    card = p.locator('#view-week .wk-card[data-day="2"]')
    if not s.ev("document.querySelector('#view-week .wk-card[data-day=\"2\"] .dayedit').open"):
        card.locator('details.dayedit > summary').click()
    card.locator('.daymove').select_option('6')
    check(s.stored().get('days:ppl6') == ['push', 'pull', 'rest', 'push', 'pull', 'legs', 'upperA'], 'moved to Sunday, Sunday\'s rest came here (%r)' % s.stored().get('days:ppl6'))
    s.reload()
    check('Rest' in s.heading(), 'Wednesday is now a rest day (%r)' % s.heading())
    p.locator('#planbar .pbtn[data-mode="ul4"]').click()
    check(s.ev('sched().join()') == s.ev('SCHEDULES.ul4.join()'), 'other plans keep their own week')
    p.locator('#planbar .pbtn[data-mode="ppl6"]').click()
    p.locator('.tab[data-view="week"]').click()
    p.locator('#weekreset').click()
    check('days:ppl6' not in s.stored() and s.ev('sched().join()') == s.ev('SCHEDULES.ppl6.join()'), 'one tap restores the plan\'s own week')


def library_search(s):
    s.open()
    p = s.page
    p.locator('.tab[data-view="library"]').click()
    vis = lambda: s.ev("[...document.querySelectorAll('#view-library .ex-card')].filter(c=>c.checkVisibility()).map(c=>c.dataset.exid)")
    check(vis() == [], 'groups start folded')
    p.locator('#libq').fill('row')
    v = vis()
    check('onearmrow' in v and 'cablerow' in v and 'goblet' not in v, 'search finds the rows (%s)' % v)
    p.locator('#libq').fill('')
    p.locator('#view-library [data-lf="suits"]').click()
    v = vis()
    check('goblet' in v and 'row' not in v and 'legpress' in v and 'jog' not in v, '"Suits me" has the machines and leaves out cautions and the avoid list (%d)' % len(v))
    p.locator('#view-library [data-lf="home"]').click()
    v = vis()
    check('floorpress' in v and 'latpull' not in v, '"Works at home" leaves out the gym (%d)' % len(v))
    p.locator('#libq').fill('zzzz')
    check('Nothing' in p.locator('#libnone').inner_text(), 'an empty result says so')


def tally_doc(**more):
    act = lambda i, name, dates, log=None: {'id': i, 'kind': 'activity', 'name': name, 'color': 1, 'cad': {'type': 'every', 'n': 2}, 'dates': dates, 'log': log or {}, 'updatedAt': 1000}
    items = {'seed-dumbbell': act('seed-dumbbell', 'Dumbbells', ['2026-12-11', '2026-12-14'], {'2026-12-14': {'what': 'Chest', 'mins': 40, 'at': 5}}), 'seed-walk': act('seed-walk', 'Walk', ['2026-12-15']),
             'n1': {'id': 'n1', 'kind': 'note', 'text': 'keep me', 'updatedAt': 5}}
    items.update(more)
    return {'v': 1, 'app': 'tally-board', 'items': items}


def asana_doc():
    t = 1765000000000
    return {'v': 1, 'app': 'asana-rounds', 'items': {
        'routine': {'id': 'routine', 'kind': 'routine', 'poses': [{'id': 'a', 'name': 'A'}, {'id': 'b', 'name': 'B'}], 'rounds': 3, 'updatedAt': 5},
        's-2026-12-16-am': {'id': 's-2026-12-16-am', 'kind': 'session', 'day': '2026-12-16', 'part': 'am', 'poseIds': ['a', 'b'], 'rounds': 3, 'marks': {'%d:%s' % (r, p): t for r in (1, 2, 3) for p in 'ab'}, 'off': {}, 'updatedAt': 9},
        's-2026-12-16-pm': {'id': 's-2026-12-16-pm', 'kind': 'session', 'day': '2026-12-16', 'part': 'pm', 'poseIds': ['a', 'b'], 'rounds': 3, 'marks': {'1:a': t, '1:b': t, '2:a': t, '2:b': t}, 'off': {'2:b': t + 5}, 'updatedAt': 9},
        's-2026-12-14-am': {'id': 's-2026-12-14-am', 'kind': 'session', 'day': '2026-12-14', 'part': 'am', 'compact': True, 'rounds': 4, 'count': 6, 'total': 8, 'full': 3, 'updatedAt': 9}}}


def only_docs(s):
    if s.label == 'docs/':
        return True
    s.open()
    s.page.locator('.tab[data-view="setup"]').click()
    check('Drive' in s.page.locator('#links').inner_text(), 'without Drive, My setup says the links need it')
    s.page.locator('.tab[data-view="today"]').click()
    s.tick_all()
    check(s.page.locator('.asana-line').count() == 0, 'and nothing is shown from the other app')
    return False


def tally_link(s):
    if not only_docs(s):
        return
    d = FakeDrive(tally_board=tally_doc(), asana_rounds=asana_doc()); s.sign_in(d)
    s.open()
    act = lambda i='seed-dumbbell': d.doc('tally-board.json')['items'][i]
    check(s.until(lambda: 'dumbbell-dojo.json' in d.writes or s.ev('STORE.synced')), 'the Dojo signs in')
    s.page.wait_for_timeout(400)
    check('tally-board.json' not in d.writes, 'opening the page writes nothing to Tally Board')
    ids = s.tick_all()
    # another device ticks yesterday while this page is open: that must survive
    other = tally_doc(); a = other['items']['seed-dumbbell']; a['dates'].append('2026-12-15'); a['updatedAt'] = 2000
    d.put('tally-board.json', other)
    check(s.until(lambda: '2026-12-16' in act()['dates']), 'a finished workout ticks Dumbbells today (%s)' % act()['dates'])
    check(act()['dates'] == ['2026-12-11', '2026-12-14', '2026-12-15', '2026-12-16'], 'every other day is kept, the newest too (%s)' % act()['dates'])
    log = act().get('log', {})
    check(log.get('2026-12-14') == {'what': 'Chest', 'mins': 40, 'at': 5}, 'the old session note is untouched')
    e = log.get('2026-12-16') or {}
    check(e.get('src') == 'dojo' and 'Leg Press' in e.get('what', '') and len(e['what']) <= 120, 'it says what was done (%r)' % e)
    t = d.doc('tally-board.json')['items']
    check(t['seed-walk']['dates'] == ['2026-12-15'] and t['n1']['text'] == 'keep me', 'other activities and notes are untouched')
    s.page.locator('#view-today .donebtn[data-ex="%s"]' % ids[0]).click()
    check(s.until(lambda: '2026-12-16' not in act()['dates']), 'undoing the workout takes the tick back')
    check(act()['dates'] == ['2026-12-11', '2026-12-14', '2026-12-15'] and '2026-12-16' not in act()['log'], 'and only that one (%s)' % act()['dates'])
    # a tick made by hand in Tally Board is yours: neither changed nor removed
    mine = d.doc('tally-board.json'); m = mine['items']['seed-dumbbell']; m['dates'].append('2026-12-16'); m['log']['2026-12-16'] = {'what': 'mine', 'at': 7}; m['updatedAt'] = 4e12
    d.put('tally-board.json', mine)
    s.page.locator('#view-today .donebtn[data-ex="%s"]' % ids[0]).click()
    check(s.until(lambda: s.ev("Object.keys(tallyQ).length===0")), 'the waiting tick is dealt with')
    s.page.locator('#view-today .donebtn[data-ex="%s"]' % ids[0]).click()
    check(s.until(lambda: s.ev("Object.keys(tallyQ).length===0")), 'and the undo')
    s.page.wait_for_timeout(300)
    check('2026-12-16' in act()['dates'] and act()['log']['2026-12-16'] == {'what': 'mine', 'at': 7}, 'a tick made by hand stays as it was (%r)' % act()['log'].get('2026-12-16'))
    check('asana-rounds.json' not in d.writes, 'Asana Rounds is never written (%s)' % sorted(set(d.writes)))
    check(s.ev("localStorage.getItem('asanarounds.doc')") is None and s.ev("localStorage.getItem('tally.doc')") is None, 'the other apps\' own copies in this browser are left alone')


def tally_choice(s):
    if not only_docs(s):
        return
    d = FakeDrive(tally_board=tally_doc()); s.sign_in(d)
    s.open()
    act = lambda i: d.doc('tally-board.json')['items'][i]
    s.page.locator('.tab[data-view="setup"]').click()
    s.page.locator('#tallyact option[value="seed-walk"]').wait_for(state='attached')
    names = s.ev("[...document.querySelectorAll('#tallyact option')].map(o=>o.textContent)")
    check('Dumbbells' in names and 'Walk' in names and len(names) == 3, 'My setup offers the activities of Tally Board, and off (%s)' % names)
    s.page.locator('#tallyact').select_option('')
    s.page.locator('.tab[data-view="today"]').click()
    ids = s.tick_all()
    s.page.wait_for_timeout(2500)
    check('tally-board.json' not in d.writes, 'switched off, nothing is written')
    s.page.locator('#view-today .donebtn[data-ex="%s"]' % ids[0]).click()
    s.page.locator('.tab[data-view="setup"]').click()
    s.page.locator('#tallyact').select_option('seed-walk')
    check((s.stored().get('links') or {}).get('tally') == 'seed-walk', 'the choice is saved (%r)' % s.stored().get('links'))
    s.page.locator('.tab[data-view="today"]').click()
    s.page.locator('#view-today .donebtn[data-ex="%s"]' % ids[0]).click()
    check(s.until(lambda: '2026-12-16' in act('seed-walk')['dates']), 'another activity can be the one that is ticked')
    check('2026-12-16' not in act('seed-dumbbell')['dates'], 'and Dumbbells is not')
    # the rescue plan for a sore back is not a dumbbell workout
    s.page.locator('#flarebtn').click()
    check(s.until(lambda: '2026-12-16' not in act('seed-walk')['dates']), 'switching the day to the Spine Reset takes the tick back')
    s.tick_all()
    s.page.wait_for_timeout(2500)
    check('2026-12-16' not in act('seed-walk')['dates'], 'and a finished Spine Reset is not a workout')


def tally_offline(s):
    if not only_docs(s):
        return
    s.open()                              # signed out
    s.tick_all()
    s.page.wait_for_timeout(300)
    check(s.ev("Object.keys(tallyQ)") == ['2026-12-16'], 'signed out, the tick waits')
    d = FakeDrive(); s.sign_in(d)          # no Tally Board file yet
    s.reload()
    check(s.until(lambda: 'dumbbell-dojo.json' in d.writes), 'the workout reaches Drive after signing in')
    s.page.wait_for_timeout(2500)
    check(d.doc('tally-board.json') is None, 'a Tally Board file is never created from here')
    d.put('tally-board.json', tally_doc())
    s.reload()
    check(s.until(lambda: '2026-12-16' in d.doc('tally-board.json')['items']['seed-dumbbell']['dates']), 'the waiting tick lands once there is one')
    n = d.writes.count('tally-board.json')
    s.reload()
    s.page.wait_for_timeout(2500)
    check(d.writes.count('tally-board.json') == n, 'and is not written again at every visit')


def asana_link(s):
    if not only_docs(s):
        return
    d = FakeDrive(asana_rounds=asana_doc()); s.sign_in(d)
    s.open()
    line = s.page.locator('#view-today .asana-line')
    line.wait_for()
    t = ' '.join(line.inner_text().split())
    check('morning 3 of 3' in t and 'evening 1.5 of 3' in t, 'Today shows the rounds of both sessions (%r)' % t)
    check(line.get_attribute('href') == 'asana-rounds.html', 'and leads to the app')
    s.page.locator('.tab[data-view="week"]').click()
    mon = ' '.join(s.page.locator('.wk-card[data-day="0"] .asana-line').inner_text().split())
    check('morning 3 of 4' in mon and 'evening' not in mon, 'Week shows a past day from its own record (%r)' % mon)
    check(s.page.locator('.wk-card[data-day="1"] .asana-line').count() == 0, 'a day without rounds shows nothing')
    check(d.writes.count('asana-rounds.json') == 0, 'Asana Rounds is only read')
    s.page.locator('.tab[data-view="setup"]').click()
    s.page.locator('#asanaon').uncheck()
    s.page.locator('.tab[data-view="today"]').click()
    check(s.page.locator('.asana-line').count() == 0, 'it can be switched off')
    s.ev("""()=>{ ASANA={items:{'s-2026-12-16-am':{kind:'session',marks:5}, routine:'x', 's-2026-12-16-pm':null}}; setLinks({asana:true}); renderToday(); renderWeek(); }""")
    check(s.page.locator('#view-today .dayhead').count() == 1, 'a malformed Asana file does not break the page')


def progress_tab(s):
    seed = {'complete:2026-12-14': True, 'complete:2026-12-09': True, 'complete:2026-10-05': True, 'complete:2026-01-01': True,
            'sets:2026-12-09': {'goblet': [{'w': '10 kg', 'r': 10}] * 3}, 'sets:2026-12-12': {'goblet': [{'w': '12 kg', 'r': 8}, {'w': '12.5 kg', 'r': 8}], 'legpress': [{'w': 'plate 5', 'r': 10}]},
            'log:goblet': [{'d': '2026-11-20', 'v': '8 kg x 12'}, {'d': '2026-12-09', 'v': '10 kg × 10, 10, 10'}],
            'check:2026-12-09': {'pain': 4, 'energy': 2}, 'check:2026-12-12': {'pain': 2, 'energy': 3}, 'check:2026-12-14': {'pain': 3, 'energy': 1}}
    s.seed(seed)
    s.open()
    s.page.locator('.tab[data-view="progress"]').click()
    v = s.page.locator('#view-progress')
    check(v.locator('.pgcell').count() == 84, 'twelve weeks of days (%d)' % v.locator('.pgcell').count())
    st = s.ev("[...document.querySelectorAll('.pgcell')].reduce((o,c)=>{ o[c.dataset.s]=(o[c.dataset.s]||0)+1; return o; },{})")
    check(st == {'done': 3, 'part': 1, 'none': 76, 'future': 4}, 'done, part, none and still to come (%s)' % st)
    check(v.locator('.pgcell[data-d="2026-12-16"]').evaluate("c=>c.classList.contains('now')"), 'today is marked')
    v.locator('.pgcell[data-d="2026-12-12"]').click()
    check('12 Dec' in v.locator('#pgday').inner_text().replace('Dec 12', '12 Dec') and '3 sets' in v.locator('#pgday').inner_text(), 'a tap says what that day was (%r)' % v.locator('#pgday').inner_text())
    opts = s.ev("[...document.querySelectorAll('#pgex option')].map(o=>o.value)")
    check(sorted(opts) == ['goblet', 'legpress'], 'exercises with a weight can be chosen (%s)' % opts)
    v.locator('#pgex').select_option('goblet')
    pts = s.ev("[...document.querySelectorAll('#pgweight .pt')].map(c=>+c.dataset.v)")
    check(pts == [8, 10, 12.5], 'the heaviest set of each session, old log lines too (%s)' % pts)
    rows = s.ev("[...document.querySelectorAll('#pgweight-t tbody tr')].map(r=>r.textContent)")
    check(len(rows) == 3 and '12.5' in rows[0], 'the same numbers as a table, newest first (%s)' % rows)
    pain = s.ev("[...document.querySelectorAll('#pgpain .pt')].map(c=>+c.dataset.v)")
    en = s.ev("[...document.querySelectorAll('#pgenergy .pt')].map(c=>+c.dataset.v)")
    check(pain == [4, 2, 3] and en == [2, 3, 1], 'back pain and energy each have a chart (%s, %s)' % (pain, en))
    box = v.locator('#pgpain svg').bounding_box()
    v.locator('#pgpain svg').hover(position={'x': box['width'] - 12, 'y': 40})
    check('3 of 10' in v.locator('#pgpain .readout').inner_text(), 'pointing at a chart reads the nearest day (%r)' % v.locator('#pgpain .readout').inner_text())
    v.locator('#pgpain svg').focus()
    s.page.keyboard.press('ArrowLeft')
    check('2 of 10' in v.locator('#pgpain .readout').inner_text(), 'and the arrow keys walk through it')
    inside = s.ev("[...document.querySelectorAll('#view-progress svg text')].every(t=>{ const a=t.getBoundingClientRect(), b=t.ownerSVGElement.getBoundingClientRect(); return a.left>=b.left-1&&a.right<=b.right+1; })")
    check(inside, 'no chart label is cut off')
    check(s.ev('document.documentElement.scrollWidth<=innerWidth'), 'Progress fits the screen')
    # live: a set tapped today shows without a reload
    s.page.locator('.tab[data-view="today"]').click()
    s.page.locator('#view-today .setbtn').first.click()
    s.page.locator('.tab[data-view="progress"]').click()
    check(s.page.locator('.pgcell[data-d="2026-12-16"]').get_attribute('data-s') == 'part', 'a set done now is there on the next visit')


def progress_empty(s):
    s.open()
    s.page.locator('.tab[data-view="progress"]').click()
    v = s.page.locator('#view-progress')
    check(v.locator('.pgcell').count() == 84 and v.locator('svg').count() == 0, 'with no records there are no empty charts')
    check(v.locator('.pgempty').count() >= 2, 'it says what will fill them')
    check(v.locator('#pgbefore').count() == 1 and v.locator('#pgcause').count() == 0, 'also what comes before a sore back')


def advice(s):
    s.open()
    s.page.locator('.tab[data-view="dos"]').click()
    s.ev("document.querySelectorAll('main details').forEach(d=>d.open=true)")
    t = s.page.locator('#view-dos').inner_text().lower()
    check('scooter' in t and 'pothole' in t and 'speed breaker' in t, "Do & Don't covers riding a two-wheeler")
    check('stairs' in t and 'knee' in t, 'and stairs')
    s.page.locator('.tab[data-view="guide"]').click()
    s.ev("document.querySelectorAll('main details').forEach(d=>d.open=true)")
    t = s.page.locator('#view-guide').inner_text().lower()
    check('chest pain' in t and 'medical help' in t, 'the Guide says when to stop and get help')
    check('dose' in t and 'doctor' in t, 'and leaves medicine doses to the doctor')
    check('daily full body' in t and 'version a' in t and 'skip' in t, 'and explains the Daily full body tab')
    check('since yesterday' in t and 'not proof' in t and 'seat 4' in t, 'and the question about the last day, and notes on a machine')


def backups(s):
    s.open()
    if not s.ev("typeof importDojo==='function'"):
        check(True, 'site/ has no backup code')
        return
    r = s.ev("""()=>importDojo({mode:'ul4', customex:{0:{add:[],remove:['floorpress'],swap:{}}}, exportedAt:'2026-09-01T00:00:00Z'}, 'merge')""")
    check(r and not r.get('err'), 'an old v1 backup still merges (%r)' % r)
    check((s.stored().get('customex:0') or {}).get('remove') == ['floorpress'], 'its home day edit lands under customex:0')
    r = s.ev("""()=>importDojo({format:'dumbbell-dojo-export', v:2, items:{place:{id:'place', v:'home', updatedAt:Date.now()+1000}, 'customex:g1':{id:'customex:g1', v:{add:['bike'],remove:[],swap:{}}, updatedAt:Date.now()+1000}}}, 'merge')""")
    check(r and r.get('n') == 2, 'a v2 backup with place and a gym edit imports both (%r)' % r)
    check(s.ev('place') == 'home', 'the imported place is used')
    bad = s.ev("""()=>importDojo({format:'dumbbell-dojo-export', v:2, items:{place:{id:'place', v:'moon', updatedAt:Date.now()+5000}}}, 'merge')""")
    check(s.ev('place') == 'home', 'an invalid place in a backup is ignored (%r)' % bad)
    keep = {'sets:2026-12-01': {'goblet': [{'w': '10 kg', 'r': 8}]}, 'cfg:goblet': {'sets': 4}, 'days:ppl6': ['rest', 'pull', 'legs', 'push', 'pull', 'legs', 'push'],
            'check:2026-12-01': {'pain': 3, 'energy': 2, 'had': ['sit']}, 'note:legpress': 'seat 4', 'body': {'back': True, 'twist': True}, 'kit': {'no': ['legpress'], 'bench': 'flat'}, 'customex:g2:legs': {'add': ['calf'], 'remove': [], 'swap': {}}, 'links': {'tally': 'seed-walk', 'asana': False}}
    r = s.ev("""(v)=>{ const items={}; for(const k in v) items[k]={id:k, v:v[k], updatedAt:Date.now()+9000}; items['junk:1']={id:'junk:1', v:1, updatedAt:1}; return importDojo({format:'dumbbell-dojo-export', v:2, items}, 'merge'); }""", keep)
    st = s.stored()
    check(r.get('n') == len(keep) and all(k in st for k in keep), 'a backup carries sets, adjustments, day moves, check-ins and My setup (%r)' % r)
    # malformed records must not break the page
    s.ev("""()=>{ const items={}; [['sets:2026-12-16',{goblet:'x',legcurl:[{w:5},null,{r:'9'}],nope:[]}],['cfg:goblet',{sets:99,hi:'a'}],['days:ppl6',['push','nope']],['check:2026-12-16',{pain:3,had:['nope',7]}],['check:2026-12-15',{pain:3,had:'ride'}],['note:legpress',{x:1}],['note:nope','x'],['kit',7],['body',[]],['links',[3]]].forEach(([k,v])=>items[k]={id:k,v,updatedAt:Date.now()+99000}); importDojo({format:'dumbbell-dojo-export', v:2, items}, 'merge'); renderToday(); renderWeek(); }""")
    s.reload()
    s.pick_day(1)
    check(len(s.today_ids()) > 3, 'malformed records are ignored (%s)' % s.today_ids())
    check(s.ev("[Object.keys(notes).length, checks['2026-12-16'].had, checks['2026-12-15'].had]") == [0, [], None], 'also in notes and check-ins (%s)' % s.ev("[notes, checks]"))


def figures(s):
    s.open()
    s.page.locator('.tab[data-view="library"]').click()
    ids = GYM_IDS + CARDIO_IDS + WARM_IDS + MACHINE_IDS + NEW_HOME_IDS + AVOID_IDS
    res = s.ev("""(ids)=>ids.map(id=>{ const box=document.querySelector('#view-library [data-anim="'+id+'"]');
        if(!box) return [id,'no card'];
        if(!box.dataset.made){ box.dataset.made='1'; makeAnim(id, box); }
        const a=anims.find(x=>x.canvas.parentNode===box); if(!a) return [id,'no anim'];
        draw(a, 0); const d0=a.ctx.getImageData(0,0,a.canvas.width,a.canvas.height).data;
        draw(a, 1); const d1=a.ctx.getImageData(0,0,a.canvas.width,a.canvas.height).data;
        let n=0, diff=0; for(let i=3;i<d1.length;i+=4){ if(d1[i]>0) n++; if(d0[i]!==d1[i]) diff++; }
        return [id, n, diff]; })""", ids)
    for row in res:
        if isinstance(row[1], str):
            check(False, '%s: %s' % (row[0], row[1]))
            continue
        check(row[1] > 1500, '%s draws a figure (%d inked pixels)' % (row[0], row[1]))
        check(row[2] > 50, '%s moves between its two keyframes (%d pixels differ)' % (row[0], row[2]))
    chips = s.ev("[...document.querySelectorAll('#view-library .ex-card[data-exid=\"latpull\"] .eqchip')].map(c=>c.textContent)")
    check(chips and 'Gym' in chips[0], 'a gym exercise card carries a Gym chip (%s)' % chips)
    if SHEET and s.label == 'site/':
        ids = MACHINE_IDS + NEW_HOME_IDS + AVOID_IDS if '--new' in sys.argv else ids
        os.makedirs(SHEET, exist_ok=True)
        url = s.ev("""(ids)=>{ const W=230,H=214, views=[[0.55,0.26],[1.5,0.26],[0.06,0.26]], c=document.createElement('canvas');
            c.width=W*views.length*2; c.height=(H+18)*ids.length; const g=c.getContext('2d'); g.fillStyle='#fff'; g.fillRect(0,0,c.width,c.height);
            ids.forEach((id,r)=>{ const a=anims.find(x=>x.ex===EXR[id]); if(!a) return; g.fillStyle='#000'; g.font='13px sans-serif'; g.fillText(id+' · '+EXR[id].name, 4, r*(H+18)+13);
              views.forEach(([yaw,pitch],v)=>{ [0,1].forEach(k=>{ a.yaw=yaw; a.pitch=a.ex.ly?0.5:pitch; draw(a,k); g.drawImage(a.canvas,0,0,a.canvas.width,a.canvas.height,(v*2+k)*W,r*(H+18)+18,W,H); }); }); });
            return c.toDataURL('image/png'); }""", ids)
        path = os.path.join(SHEET, 'dojo-gym-figures.png')
        with open(path, 'wb') as f:
            f.write(base64.b64decode(url.split(',', 1)[1]))
        print('  contact sheet:', path)


# iPhone Safari stand-ins (as in check-asana-rounds.py): navigator.audioSession, a handle on the page's audio context
# so a check can put it in Safari's "interrupted" state, and counters for resume() calls and the tones scheduled
AUDIO_INIT = """(()=>{window.__tones=0;window.__resumes=0;var C=window.AudioContext||window.webkitAudioContext;
  if(!navigator.audioSession)Object.defineProperty(navigator,'audioSession',{value:{type:'auto'},configurable:true});
  if(C){var o=C.prototype.createOscillator;C.prototype.createOscillator=function(){window.__tones++;return o.apply(this,arguments);};
    var rs=C.prototype.resume;C.prototype.resume=function(){window.__resumes++;return rs.apply(this,arguments);};
    var W=function(x){var c=x===undefined?new C():new C(x);window.__ac=c;return c;};W.prototype=C.prototype;
    window.AudioContext=W;try{delete window.webkitAudioContext;}catch(e){}}})()"""


def rest_sound(s):
    """The rest bell on an iPhone: the silent switch and Safari's "interrupted" audio, with music in mind.
    Off (the default), the page never asks for the 'playback' session, so music from another app keeps playing;
    on, it does, so the bell rings with the silent switch on."""
    p = s.page
    p.add_init_script(AUDIO_INIT)
    s.open()

    def kind():
        return s.ev('navigator.audioSession.type')

    def resumes():
        return s.ev('window.__resumes')

    def interrupt():
        s.ev("Object.defineProperty(window.__ac,'state',{get:()=>'interrupted',configurable:true})")

    p.locator('#tgear').click()
    row, box = p.locator('#tsilentrow'), p.locator('#tsilent')
    check(row.is_visible(), 'Ring on silent shows where the browser has audio sessions (Safari)')
    check('pauses music' in row.inner_text(), 'and says it pauses music (%r)' % row.inner_text())
    check(not box.is_checked(), 'it is off at first')
    p.locator('#tgear').click()

    p.locator('.timerbar .tbtn[data-sec="60"]').click()
    check(kind() == 'auto', "switch off: starting a rest leaves the audio session alone, so music keeps playing (%r)" % kind())
    check(s.ev('!!window.__ac'), 'starting a rest unlocks the sound inside the tap')
    interrupt()
    r = resumes()
    p.locator('#tdisplay').click()
    check(resumes() > r, 'a tap while a rest runs wakes an "interrupted" context (%d)' % (resumes() - r))
    r = resumes()
    s.ev("document.dispatchEvent(new Event('visibilitychange'))")
    check(resumes() > r, 'coming back to the page wakes it too (%d)' % (resumes() - r))
    r, t = resumes(), s.ev('window.__tones')
    s.ev('io && io.disconnect(); visible.clear()')          # the figures are not what this checks, and drawing a minute of them is slow
    p.clock.run_for(61000)
    check('GO' in s.ev("document.getElementById('tdisplay').textContent"), 'the rest ends with GO!')
    check(resumes() > r, 'rest over wakes an "interrupted" context before the bell (%d)' % (resumes() - r))
    check(s.ev('window.__tones') > t, 'and the bell is played (%d tones)' % (s.ev('window.__tones') - t))
    p.locator('#tstop').click()
    s.ev("delete window.__ac.state")
    p.clock.run_for(20000)

    interrupt()
    r = resumes()
    p.locator('#view-today .dayhead h1').click()
    check(resumes() == r, 'with no rest going a tap leaves the sound alone (%d)' % (resumes() - r))
    s.ev("delete window.__ac.state")

    p.locator('#tgear').click()
    box.check()
    check(kind() == 'playback', "switch on: the page asks for the 'playback' session, which the silent switch does not mute (%r)" % kind())
    check(s.ev("localStorage.getItem('dd-silentring')") == 'true', 'the choice is kept on this device')
    s.reload()
    p.locator('#tgear').click()
    check(p.locator('#tsilent').is_checked(), 'and is still on after a reload')
    check(kind() == 'auto', 'nothing is asked for before a tap (%r)' % kind())
    p.locator('.timerbar .tbtn[data-sec="60"]').click()
    check(kind() == 'playback', "on, starting a rest asks for 'playback' (%r)" % kind())
    p.locator('#tsilent').uncheck()
    check(kind() == 'auto', 'turning it off gives the session back, so music can play again (%r)' % kind())
    check(s.ev("localStorage.getItem('dd-silentring')") == 'false', 'and that is kept too')
    p.locator('#tstop').click()


def layout_phone(s):
    s.open()
    w = s.ev('innerWidth')
    sw = s.ev('document.documentElement.scrollWidth')
    check(sw <= w, 'Today fits %d px without sideways scroll (%d)' % (w, sw))
    top = s.ev("document.querySelector('#view-today .dayhead').getBoundingClientRect().top")
    check(top < 350, 'the day starts within the first %d px (%d)' % (350, top))
    small = s.ev("""[...document.querySelectorAll('#view-today .setbtn, #view-today .donebtn, #view-today .ex-fold, #view-today .stepbtn')].filter(b=>b.offsetParent).map(b=>b.getBoundingClientRect()).filter(r=>r.height<40||r.width<40).length""")
    check(small == 0, 'every button of a set fits a thumb (%d do not)' % small)
    for v in ('full', 'week', 'progress', 'guide', 'care', 'dos', 'setup'):
        s.page.locator('.tab[data-view="%s"]' % v).click()
        s.ev("document.querySelectorAll('main details').forEach(d=>d.open=true)")
        sw = s.ev('document.documentElement.scrollWidth')
        check(sw <= w, '%s fits %d px with everything open (%d)' % (v, w, sw))
    s.page.locator('.tab[data-view="today"]').click()
    s.page.locator('#view-today .notebtn').first.click()
    b = s.page.locator('#view-today .notesave').bounding_box()
    check(b is not None and b['x'] + b['width'] <= w and b['height'] >= 40, 'a note being typed fits, with its Save button (%s)' % b)
    s.page.keyboard.press('Escape')
    for p in ('gym', 'home'):
        b = s.place_btn(p).bounding_box()
        check(b is not None and b['x'] >= 0 and b['x'] + b['width'] <= w, 'the %s button is on screen (%s)' % (p, b))
    s.page.locator('#tgear').click()
    has = s.ev("'audioSession' in navigator")
    check(s.page.locator('#tsilentrow').is_hidden() != has, 'Ring on silent shows only where there are audio sessions (%s here)' % has)
    bar = s.page.locator('#timerbar').bounding_box()
    check(bar is not None and bar['x'] >= 0 and bar['x'] + bar['width'] <= w, 'the rest bar with its settings open fits (%s)' % bar)
    s.page.locator('#tgear').click()
    s.page.locator('.tab[data-view="library"]').click()
    sw = s.ev('document.documentElement.scrollWidth')
    check(sw <= w, 'All exercises fits %d px (%d)' % (w, sw))


SECTIONS = (('daily lists', daily_lists, None), ('daily tab', daily_tab, None), ('daily tab 390px', daily_tab, (390, 844)), ('daily counts', daily_counts, None), ('daily counts 390px', daily_counts, (390, 844)),
            ('daily edits', daily_edits, None), ('daily rest', daily_rest, None), ('daily progression', daily_progression, None), ('daily tally', daily_tally, None), ('old setup', old_setup, None), ('care tick', care_tick, None),
            ('data', data_integrity, None), ('safe days', safe_days, None), ('my setup', my_setup, None), ('my setup 390px', my_setup, (390, 844)),
            ('cautions shown', cautions_shown, None), ('old day edits', old_edits, None), ('strong back plan', strong_back, None), ('Home / Gym switch', place_switch, None),
            ('day edits per place', per_place_edits, None), ('past days keep their tick', past_days_keep_done, None),
            ('picker and swap', picker_and_swap, None), ('cardio cards', cardio_cards, None),
            ('warm-up plans', flow_plans, None), ('warm-up cards', flow_cards, None),
            ('warm-up other days', flow_other_days, None), ('warm-up 390px', flow_phone, (390, 844)),
            ('warm-up 320px', flow_phone, (320, 640)), ('flare-up', flare_up, None), ('set tracking', set_tracking, None), ('set tracking 390px', set_tracking, (390, 844)),
            ('folding', folding, None), ('folding 390px', folding, (390, 844)), ('adjust', adjust, None), ('check-in', check_in, None), ('since yesterday', since_yesterday, None), ('since yesterday 390px', since_yesterday, (390, 844)),
            ('videos', videos, None), ('machine notes', machine_notes, None), ('machine notes 390px', machine_notes, (390, 844)),
            ('before pain', before_pain, None), ('before pain 390px', before_pain, (390, 844)), ('before pain lifts', before_pain_lifts, None), ('before pain few', before_pain_few, None), ('progression', progression, None),
            ('day moves', day_moves, None), ('library search', library_search, None), ('library search 390px', library_search, (390, 844)), ('backups', backups, None), ('tally link', tally_link, None), ('tally choice', tally_choice, None), ('tally offline', tally_offline, None),
            ('asana link', asana_link, None), ('asana link 390px', asana_link, (390, 844)), ('progress tab', progress_tab, None), ('progress tab 390px', progress_tab, (390, 844)), ('progress empty', progress_empty, None), ('advice', advice, None), ('3D figures', figures, None),
            ('rest bell sound', rest_sound, None), ('rest bell sound 390px', rest_sound, (390, 844)),
            ('layout 390px', layout_phone, (390, 844)), ('layout 320px', layout_phone, (320, 640)))


def jobs_for(only):
    secs = [x for x in SECTIONS if not only or any(o.lower() in x[0].lower() for o in only)]
    secs.sort(key=lambda x: not x[0].startswith('rest bell'))      # the slowest first, so none of them starts last
    return [(label, x[0]) for x in secs for label in ('docs/', 'site/')]


BROWSER = []


def start_worker():
    pw = sync_playwright().start()
    BROWSER.append(pw.chromium.launch(channel='chrome', headless=not HEADED))


def run_job(job):
    """One section of one half, in a fresh context. Returns its own counts, so nothing is lost or counted twice."""
    label, name = job
    fn, vp = next((f, v) for n, f, v in SECTIONS if n == name)
    PASSES[0], FAILS[:] = 0, []
    t = time.time()
    directory = os.path.join(ROOT, label.strip('/'))
    if not os.path.exists(os.path.join(directory, PAGE)):
        SECTION[0] = label
        check(False, '%s%s does not exist' % (label, PAGE))
        return job, PASSES[0], list(FAILS), 0
    httpd, base = serve(directory)
    s = Session(BROWSER[0], base, label, viewport=vp or (1280, 800))
    try:
        run_section('%s %s' % (label, name), fn, s)
    finally:
        s.finish()
        httpd.shutdown()
    return job, PASSES[0], list(FAILS), time.time() - t


def main():
    arg = lambda name, fb=None: next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--%s=' % name)), fb)
    jobs = jobs_for([a.split('=', 1)[1] for a in sys.argv if a.startswith('--only=')])
    n = 1 if HEADED else min(int(arg('jobs', '8')), max(1, len(jobs)))
    passed, fails, seen, times, t0 = 0, [], set(), [], time.time()
    with multiprocessing.Pool(n, start_worker) as pool:      # each worker takes the next section when it is free
        for job, ok, bad, secs in pool.imap_unordered(run_job, jobs, chunksize=1):
            passed += ok
            fails += bad
            seen.add(job)
            times.append((secs, '%s %s' % job))
    for j in jobs:
        if j not in seen:
            fails.append('%s %s never ran' % j)
    if not jobs:
        fails.append('no section has that name')
    print('slowest: ' + ', '.join('%s %.0f s' % (nm, sc) for sc, nm in sorted(times, reverse=True)[:4]))
    print('\n%d checks passed, %d failed, %d sections, %.0f s' % (passed, len(fails), len(seen), time.time() - t0))
    for x in fails:
        print('  ' + x)
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
