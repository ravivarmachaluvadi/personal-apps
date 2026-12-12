"""Order Again checker: drives the page in headless Chrome, as a phone and a laptop sharing one fake Google Drive.

  python -I tools/check-order-again.py            # docs/order-again.html (built), then site/order-again.html
  python -I tools/check-order-again.py --headed   # watch it

Nothing here can reach the real Google Drive: sign-in and Drive are the fakes from check-drop-tray.py (imported,
not copied), and every other outside request is aborted. Dates are pinned with the page's own "Pretend today is"
(localStorage orderagain.faketoday), and places are found with Chrome's own geolocation, set by Playwright.

Exit code 0 means every check passed; each failure is printed with the section it came from.
"""
import base64, hashlib, importlib.util, io, json, math, os, re, sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('check_drop_tray', os.path.join(ROOT, 'tools', 'check-drop-tray.py'))
dt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dt)
dt.PAGE, dt.DOC = 'order-again.html', 'order-again.json'
check, run_section, wait_until, nap, ratio = dt.check, dt.run_section, dt.wait_until, dt.nap, dt.ratio

HEADED = '--headed' in sys.argv
SUB = 'Order Again'
DAY1, DAY2 = '2026-12-05', '2026-12-07'
A = (12.9352, 77.6245)       # a restaurant in Koramangala
NEAR_A = (12.9360, 77.6250)  # standing about 100 m from it
B = (12.9750, 77.5950)       # another one, about 5.4 km from NEAR_A
FAR = (13.1000, 77.6000)     # nowhere near either
UNDO_MS = 6000


def metres(a, b):
    """The same sum the page does (haversine, mean Earth radius)."""
    R = 6371008.8
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def dist_text(m):
    if m < 1000:
        return '%d m' % (int(m / 10 + 0.5) * 10)
    if m < 10000:
        return '%.1f km' % (m / 1000)
    return '%d km' % int(m / 1000 + 0.5)


def jpeg(w, h, seed=3):
    """A photo-like JPEG: a gradient with noise, so it does not shrink to nothing."""
    from PIL import Image
    g = Image.linear_gradient('L').resize((w, h))
    n = Image.effect_noise((w, h), 30 + seed)
    img = Image.merge('RGB', (g, n, Image.blend(g, n, 0.5)))
    b = io.BytesIO()
    img.save(b, 'JPEG', quality=90)
    return b.getvalue()


def image_size(data):
    from PIL import Image
    return Image.open(io.BytesIO(data)).size


class S(dt.Session):
    """One device. today pins the page's date; geo sets where Chrome says the device is."""

    def __init__(self, browser, base, fake, viewport=(1280, 900), today=DAY1, geo=None):
        dt.Session.__init__(self, browser, base, fake, viewport=viewport,
                            prefs={'orderagain.faketoday': today} if today else None)
        if geo:
            self.geo(geo)

    def geo(self, ll):
        self.ctx.grant_permissions(['geolocation'], origin=self.base.rstrip('/'))
        self.ctx.set_geolocation({'latitude': ll[0], 'longitude': ll[1], 'accuracy': 15})

    def no_geo(self):
        self.ctx.clear_permissions()

    def go(self, h=''):
        self.page.evaluate('(h)=>{location.hash=h;}', h)
        nap(120)

    def view(self):
        return self.page.evaluate("""(()=>{for(const v of ['listView','placeView','formView']){const e=document.getElementById(v);if(e&&!e.hidden)return v;}return '';})()""")

    def places(self):
        return self.page.eval_on_selector_all('#list > li', """els=>els.map(e=>({sep:e.classList.contains('sep'),id:e.dataset.id||'',
            name:(e.querySelector('.pname')||{}).textContent||'',meta:(e.querySelector('.pmeta')||{}).textContent||'',
            dist:(e.querySelector('.dist')||{}).textContent||'',must:(e.querySelector('.must')||{}).textContent||'',
            skip:(e.querySelector('.skip')||{}).textContent||'',count:(e.querySelector('.count')||{}).textContent||'',
            match:(e.querySelector('.match')||{}).textContent||'',text:e.textContent}))""")

    def drows(self):
        return self.page.eval_on_selector_all('#list > li.drow', """els=>els.map(e=>({id:e.dataset.id,verdict:e.dataset.verdict,
            name:(e.querySelector('.dname')||{}).textContent||'',place:(e.querySelector('.dplace')||{}).textContent||''}))""")

    def dishes(self):
        """The dishes on the place page, in order, with the group each sits in."""
        return self.page.eval_on_selector_all('#placeView section.grp li.dish', """els=>els.map(e=>({id:e.dataset.id,
            group:e.closest('section.grp').dataset.v,name:(e.querySelector('.dname')||{}).textContent||'',
            tried:(e.querySelector('.tried')||{}).textContent||'',price:(e.querySelector('.price')||{}).textContent||'',
            note:(e.querySelector('.note')||{}).textContent||'',
            photo:(e.querySelector('.ph')||{dataset:{}}).dataset.state||'',phText:(e.querySelector('.ph')||{}).textContent||''}))""")

    def dish(self, name):
        got = [d for d in self.dishes() if d['name'] == name]
        return got[0] if got else None

    def items(self, kind=None):
        its = self.page.evaluate('window.OrderAgain.items()')
        return [i for i in its.values() if i and not i.get('deleted') and (kind is None or i.get('kind') == kind)]

    def add(self, place, dish, verdict, area=None, cuisine=None, price=None, note=None, photo=None, pick=None,
            loc=False, here=False):
        p = self.page
        p.locator('#addHere' if here else '#addBtn').click()
        p.locator('#formView').wait_for(state='visible')
        if not here:
            if p.locator('#placeLock').is_visible():   # + Add a dish on a place's page starts at that place
                p.locator('#placeChange').click()
            p.locator('#fPlace').fill(place)
            if pick:
                p.locator('#placeSugg .sugg[data-id="%s"]' % pick).click()
        if area is not None and p.locator('#newPlace').is_visible():
            p.locator('#fArea').fill(area)
        if cuisine is not None and p.locator('#newPlace').is_visible():
            p.locator('#fCuisine').fill(cuisine)
        if loc:
            p.locator('#fLoc').check()
            p.wait_for_function("document.querySelector('#locState').dataset.state==='got'")
        p.locator('#fDish').fill(dish)
        p.locator('#fVerdict .verdict[data-v="%s"]' % verdict).click()
        if price is not None:
            p.locator('#fPrice').fill(str(price))
        if note:
            p.locator('#fNote').fill(note)
        if photo:
            p.set_input_files('#fPhoto', files=[{'name': 'IMG_1234.jpg', 'mimeType': 'image/jpeg', 'buffer': photo}])
            p.wait_for_function("(()=>{var i=document.querySelector('#fPhotos .fph img');return !!i&&i.complete&&i.naturalWidth>0;})()", timeout=15000)
        p.locator('#fSave').click()
        p.wait_for_function("location.hash.indexOf('#place=')===0")
        nap(80)
        return p.evaluate('decodeURIComponent(location.hash.slice(7))')

    def edit(self, name):
        p = self.page
        p.locator('#placeView li.dish', has=p.locator('.dname', has_text=name)).first.locator('[data-act="edit"]').click()
        p.locator('#formView').wait_for(state='visible')

    def act(self, name, act):
        p = self.page
        p.locator('#placeView li.dish', has=p.locator('.dname', has_text=name)).first.locator('[data-act="%s"]' % act).click()
        nap(80)

    def set_today(self, d):
        self.page.evaluate("(d)=>localStorage.setItem('orderagain.faketoday',d)", d)
        self.page.reload()
        self.page.locator('#list').wait_for(state='attached')

    def sort(self, how):
        self.page.locator('.sortb[data-sort="%s"]' % how).click()
        nap(80)

    def search(self, text):
        self.page.locator('#q').fill(text)
        nap(80)

    def tab(self, which):
        self.page.locator('#tabDishes' if which == 'dishes' else '#tabPlaces').click()
        nap(80)

    def open_settings(self):
        """Settings sits under the list only: a place's page and the form stay about the food."""
        if not self.page.locator('#settings').is_visible():
            self.go('')
        if not self.page.evaluate("document.querySelector('#settings').open"):
            self.page.locator('#settings summary').click()

    def pending(self):
        return self.page.evaluate('window.OrderAgain.pending()')


def fake_items(fake, kind=None):
    d = fake.doc() or {}
    return [i for i in (d.get('items') or {}).values() if i and not i.get('deleted') and (kind is None or i.get('kind') == kind)]


def fake_photos(fake):
    fid = fake.folder(SUB)
    return [f for f in fake.files.values() if fid and fid in f['parents'] and not f['trashed']] if fid else []


# ------------------------------------------------------------------ places and dishes, signed out
def places_and_dishes(browser, base):
    s = S(browser, base, dt.FakeDrive())
    p = s.page
    try:
        def flow():
            s.open()
            check(p.locator('#empty').is_visible(), 'a first visit says there is nothing yet')
            check('5 Dec 2026' in (p.locator('#fakeBanner').text_content() or ''), 'a banner says the page is pretending today is 5 Dec 2026')

            # nothing typed: Save explains instead of saving
            p.locator('#addBtn').click()
            p.locator('#formView').wait_for(state='visible')
            p.locator('#fSave').click()
            check(s.view() == 'formView' and 'restaurant' in (p.locator('#fMsg').text_content() or '').lower(), 'Save with nothing typed asks for the restaurant')
            p.locator('#fPlace').fill('Meghana Foods')
            p.locator('#fDish').fill('Boneless Chicken Biryani')
            p.locator('#fSave').click()
            check(s.view() == 'formView' and 'how was it' in (p.locator('#fMsg').text_content() or '').lower(), 'Save without a verdict asks how it was')
            p.locator('#fCancel').click()
            check(s.view() == 'listView', 'Cancel goes back to the list')
            check(not s.items(), 'nothing was saved by the failed tries')

            m = s.add('Meghana Foods', 'Boneless Chicken Biryani', 'must', area='Koramangala', cuisine='Andhra', price=350, note='Ask for extra raita')
            check(p.locator('#pvName').text_content() == 'Meghana Foods', 'saving opens the place')
            d = s.dish('Boneless Chicken Biryani')
            check(d and d['group'] == 'must', 'the dish sits under Must order')
            check(d and '350' in d['price'] and d['note'] == 'Ask for extra raita', 'with its price and note (%s)' % d)
            check(d and '1×' in d['tried'] and '5 Dec' in d['tried'], 'tried once, on 5 Dec (%s)' % (d and d['tried']))

            p.locator('#addHere').click()
            p.locator('#formView').wait_for(state='visible')
            check(p.locator('#placeLock').is_visible() and 'Meghana Foods' in p.locator('#placeLock').text_content(), '+ Add a dish here keeps the place chosen')
            check(not p.locator('#newPlace').is_visible(), 'and asks nothing about a new place')
            p.locator('#fCancel').click()
            s.add(None, 'Paneer 65', 'skip', here=True)
            s.add(None, 'Chicken 65', 'good', here=True, price=280)
            groups = [(x['group'], x['name']) for x in s.dishes()]
            check(groups == [('must', 'Boneless Chicken Biryani'), ('good', 'Chicken 65'), ('skip', 'Paneer 65')], 'grouped Must order, Good, Skip: %s' % groups)
            heads = p.eval_on_selector_all('#placeView section.grp:not([hidden]) h3', 'els=>els.map(e=>e.textContent)')
            check(len(heads) == 3 and 'Skip' in heads[-1], 'three group headings, Skip last: %s' % heads)

            s.go('')
            pl = s.places()
            check(len(pl) == 1 and pl[0]['name'] == 'Meghana Foods', 'the list shows the place')
            check(pl and 'Boneless Chicken Biryani' in pl[0]['must'] and '★' in pl[0]['must'], 'its headline is the ★ dish: %r' % (pl and pl[0]['must']))
            check(pl and 'Paneer 65' in pl[0]['skip'], 'and it says what to skip: %r' % (pl and pl[0]['skip']))
            check(pl and pl[0]['count'].startswith('3 dishes'), '3 dishes tried: %r' % (pl and pl[0]['count']))
            check(pl and 'Koramangala' in pl[0]['meta'] and 'Andhra' in pl[0]['meta'], 'area and cuisine shown: %r' % (pl and pl[0]['meta']))

            n = s.add('Nagarjuna', 'Chicken Biryani', 'good', area='Residency Road', cuisine='Andhra')
            # on a place's page, + Add a dish starts at that place; a new place starts with the area used last
            p.locator('#addBtn').click()
            p.locator('#formView').wait_for(state='visible')
            check(p.locator('#placeLock').is_visible() and 'Nagarjuna' in p.locator('#placeLock').text_content(), "on a place's page, + Add a dish starts at that place")
            p.locator('#placeChange').click()
            p.locator('#fPlace').fill('Truffles')
            check(p.locator('#fArea').input_value() == 'Residency Road', 'a new place starts with the last area used (%r)' % p.locator('#fArea').input_value())
            p.locator('#fCancel').click()
            t = s.add('Truffles', 'Ragi Burger', 'ok', area='Koramangala', cuisine='Burgers')

            s.go('')
            s.tab('dishes')
            rank = {'must': 0, 'good': 1, 'ok': 2, 'skip': 3}
            rows = s.drows()
            check(len(rows) == 5, 'the Dishes tab lists all 5 dishes (%d)' % len(rows))
            check([rank[r['verdict']] for r in rows] == sorted(rank[r['verdict']] for r in rows), 'best first: %s' % [r['verdict'] for r in rows])
            s.search('biryani')
            rows = s.drows()
            check([(r['name'], r['verdict']) for r in rows] == [('Boneless Chicken Biryani', 'must'), ('Chicken Biryani', 'good')], 'biryani: the ★ one first, then the good one: %s' % rows)
            check(rows and 'Meghana Foods' in rows[0]['place'] and 'Koramangala' in rows[0]['place'], 'each says where: %r' % (rows and rows[0]['place']))
            p.locator('#list li.drow').first.click()
            # On 12 Dec 2026 this failed in about half the runs, then in none of the next 19; the cause was not found
            # (Playwright's click already returns after the page's hashchange handler has drawn the place). So it waits
            # briefly, and on a failure says what was on screen, so the next failure shows why.
            opened = lambda: s.view() == 'placeView' and p.locator('#pvName').text_content() == 'Meghana Foods'
            check(wait_until(opened, 3), 'a dish row opens its place (saw view %r, name %r, address %r)'
                  % (s.view(), p.locator('#pvName').text_content(), p.evaluate('location.hash')))

            s.go('')
            s.tab('places')
            check(p.locator('#q').input_value() == 'biryani', 'the search stays when switching tabs')
            pl = s.places()
            check(sorted(x['name'] for x in pl) == ['Meghana Foods', 'Nagarjuna'], 'biryani on Places: the two places that have one (%s)' % [x['name'] for x in pl])
            mg = [x for x in pl if x['name'] == 'Meghana Foods']
            check(mg and 'Boneless Chicken Biryani' in mg[0]['match'], 'and says which dish matched: %r' % (mg and mg[0]['match']))
            s.search('')
            p.locator('#areas .chip[data-area="Koramangala"]').click()
            nap(80)
            check(sorted(x['name'] for x in s.places()) == ['Meghana Foods', 'Truffles'], 'the Koramangala chip shows only its places')
            p.locator('#areas .chip[data-area=""]').click()
            nap(80)
            check(len(s.places()) == 3, 'All shows every place again')
            s.sort('az')
            check([x['name'] for x in s.places()] == ['Meghana Foods', 'Nagarjuna', 'Truffles'], 'A–Z')
            s.sort('recent')
            check(s.places()[0]['name'] == 'Truffles', 'Recent: the place visited last comes first')

            # the same place typed again, in the same area, is not a second place
            again = s.add('meghana  foods', 'Mutton Fry', 'good', area='koramangala')
            check(again == m, 'a place typed again in the same area goes into the one you already had')
            check('already' in s.toast().lower(), 'and says so: %r' % s.toast())
            check(len(s.items('place')) == 3, 'still three places')

            # another day: tried again, and a dish typed again
            s.set_today(DAY2)
            s.go('#place=' + m)
            s.act('Chicken 65', 'again')
            d = s.dish('Chicken 65')
            check(d and '2×' in d['tried'] and '7 Dec' in d['tried'], 'Had it again today: tried 2×, last 7 Dec (%r)' % (d and d['tried']))
            s.act('Chicken 65', 'again')
            check('already' in s.toast().lower(), 'twice on one day counts once: %r' % s.toast())
            p.locator('#addHere').click()
            p.locator('#fDish').fill('boneless chicken biryani')
            check('had this' in (p.locator('#fExisting').text_content() or '').lower(), 'typing a dish already tried here says so: %r' % p.locator('#fExisting').text_content())
            check(p.locator('#fVerdict .verdict[data-v="must"]').get_attribute('aria-pressed') == 'true', 'and starts on its verdict')
            p.locator('#fSave').click()
            p.wait_for_function("location.hash.indexOf('#place=')===0")
            check(len([x for x in s.dishes() if x['name'].lower() == 'boneless chicken biryani']) == 1, 'no second copy of the dish')
            d = s.dish('Boneless Chicken Biryani')
            check(d and '2×' in d['tried'], 'it now reads tried 2× (%r)' % (d and d['tried']))

            # edit: Skip -> OK moves it
            s.edit('Paneer 65')
            check(p.locator('#fDish').input_value() == 'Paneer 65', 'Edit opens the dish')
            p.locator('#fVerdict .verdict[data-v="ok"]').click()
            p.locator('#fSave').click()
            p.wait_for_function("location.hash.indexOf('#place=')===0")
            d = s.dish('Paneer 65')
            check(d and d['group'] == 'ok', 'an edited verdict moves the dish to OK')

            # delete a dish, then Undo
            s.edit('Mutton Fry')
            p.locator('#fDelete').click()
            check(p.evaluate("document.activeElement&&document.activeElement.dataset.act==='no'"), 'deleting asks first, with Cancel chosen')
            p.locator('#formView .ask [data-act="yes"]').click()
            p.wait_for_function("location.hash.indexOf('#place=')===0")
            check(s.dish('Mutton Fry') is None, 'the dish is gone')
            check('Undo' in (p.locator('#toastAct').text_content() or '') and p.locator('#toastAct').is_visible(), 'with an Undo')
            p.locator('#toastAct').click()
            nap(100)
            check(s.dish('Mutton Fry') is not None, 'Undo brings it back')

            # delete a whole place: asks, Esc keeps it; yes removes it and its dishes; Undo brings both back
            s.go('#place=' + t)
            p.locator('#editPlaceBtn').click()
            p.locator('#pDelete').click()
            check(p.evaluate("document.activeElement&&document.activeElement.dataset.act==='no'"), 'deleting a place asks first, with Cancel chosen')
            check('1 dish' in (p.locator('#placeView .ask').text_content() or ''), 'and says how many dishes go with it: %r' % p.locator('#placeView .ask').text_content())
            p.keyboard.press('Escape')
            nap(80)
            check(p.locator('#placeView .ask').count() == 0 and s.view() == 'placeView', 'Esc keeps it')
            p.locator('#pDelete').click()
            p.locator('#placeView .ask [data-act="yes"]').click()
            nap(120)
            check(s.view() == 'listView' and 'Truffles' not in [x['name'] for x in s.places()], 'the place is gone')
            check(not [i for i in s.items('dish') if i.get('placeId') == t], 'and so are its dishes')
            p.locator('#toastAct').click()
            nap(120)
            check('Truffles' in [x['name'] for x in s.places()], 'Undo brings the place back')
            check([i['name'] for i in s.items('dish') if i.get('placeId') == t] == ['Ragi Burger'], 'with its dish')

            # typed text is text
            evil = '<b>x</b><img src=x onerror="window.__xss=1">'
            s.add('Nagarjuna', evil, 'ok', pick=n)
            d = s.dish(evil)
            check(d is not None, 'a name with markup shows exactly as typed')
            check(p.locator('#placeView li.dish img[src="x"]').count() == 0 and not p.evaluate('window.__xss'), 'and never becomes markup')

            # the place's own edit
            s.go('#place=' + n)
            p.locator('#editPlaceBtn').click()
            p.locator('#pCuisine').fill('Andhra meals')
            p.locator('#pSave').click()
            nap(80)
            check('Andhra meals' in p.locator('#pvMeta').text_content(), 'editing a place saves its cuisine')

            p.reload()
            p.locator('#list').wait_for(state='attached')
            s.go('')
            check(len(s.places()) == 3, 'after a reload: still three places')
            s.go('#place=' + m)
            check(len(s.dishes()) == 4, 'and Meghana Foods still has its four dishes (%d)' % len(s.dishes()))
            check('Saved in this browser' in (p.locator('#foot').text_content() or '') or 'changes waiting' in (p.locator('#sync').text_content() or ''),
                  'signed out, it says the changes wait on this device')
        run_section('places and dishes', flow)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ near me
def near_me(browser, base):
    s = S(browser, base, dt.FakeDrive(), geo=A)
    p = s.page
    try:
        def flow():
            s.open()
            a = s.add('Andhra Spice', 'Gongura Mutton', 'must', area='Koramangala', loc=True)
            s.geo(B)
            b = s.add('MTR', 'Rava Idli', 'must', area='Lalbagh', loc=True)
            c = s.add("Brahmin's Coffee Bar", 'Idli Vada', 'good', area='Basavanagudi')
            pl = {x['id']: x for x in s.items('place')}
            check(abs(pl[a].get('lat', 0) - A[0]) < 1e-6 and abs(pl[a].get('lng', 0) - A[1]) < 1e-6, 'Save my location stores where you are: %s' % {k: pl[a].get(k) for k in ('lat', 'lng')})
            check('lat' not in pl[c], 'a place saved without it has no location')

            s.geo(NEAR_A)
            s.go('')
            s.sort('near')
            p.wait_for_function("document.querySelector('#list .dist')!==null")
            pl = s.places()
            order = ['sep' if x['sep'] else x['id'] for x in pl]
            check(order == [a, b, 'sep', c], 'Near me: nearest first, then the places with no location: %s' % order)
            want = {a: dist_text(metres(NEAR_A, A)), b: dist_text(metres(NEAR_A, B))}
            got = {x['id']: x['dist'] for x in pl if not x['sep']}
            check(got.get(a) == want[a] and got.get(b) == want[b], 'distances %s, expected %s' % (got, want))
            check([x for x in pl if x['sep']][0]['text'].strip().lower().startswith('no location'), 'the rest sit under "No location saved"')
            s.tab('dishes')
            check([r['name'] for r in s.drows()][:2] == ['Gongura Mutton', 'Rava Idli'], 'Dishes, Near me: nearest place first')
            s.tab('places')

            # adding at the table: the place you are at is offered first
            p.locator('#addBtn').click()
            p.locator('#nearSugg').wait_for(state='visible', timeout=6000)
            check('Andhra Spice' in p.locator('#nearSugg').text_content(), 'Add offers the place within 300 m: %r' % p.locator('#nearSugg').text_content())
            p.locator('#nearSugg').click()
            check(p.locator('#placeLock').is_visible() and 'Andhra Spice' in p.locator('#placeLock').text_content(), 'one tap chooses it')
            p.locator('#placeChange').click()
            check(p.locator('#fPlace').is_visible(), 'and Change lets you type another')
            p.locator('#fCancel').click()
            s.geo(FAR)
            p.locator('#addBtn').click()
            nap(1500)
            check(not p.locator('#nearSugg').is_visible(), 'nothing is offered when no saved place is within 300 m')
            p.locator('#fCancel').click()

            s.go('#place=' + a)
            href = p.locator('#mapsLink').get_attribute('href') or ''
            check(href.startswith('https://www.google.com/maps/search/?api=1&query=') and '12.9352' in href and '77.6245' in href, 'Open in Google Maps goes to the saved spot: %s' % href)
            check(p.locator('#mapsLink').get_attribute('target') == '_blank', 'in a new tab')
            s.go('#place=' + c)
            href = p.locator('#mapsLink').get_attribute('href') or ''
            check('Coffee' in href and 'Basavanagudi' in href, 'without a location it searches the name and area: %s' % href)

            # a place saved without one can get it later, on the spot
            s.geo(NEAR_A)
            p.locator('#locBtn').click()
            check(wait_until(lambda: 'lat' in {x['id']: x for x in s.items('place')}[c], 4), 'Save location here adds it later')

            # location refused
            s.no_geo()
            s.go('')
            s.sort('recent')
            s.sort('near')
            check(wait_until(lambda: 'location' in s.toast().lower(), 14), 'a refused location says so: %r' % s.toast())
        run_section('near me', flow)
        s.report()
    finally:
        s.close()


# ------------------------------------------------------------------ photos, and two devices sharing one Drive
def photos_two_devices(browser, base):
    fake = dt.FakeDrive()
    ph = S(browser, base, fake, viewport=(390, 844))
    lap = None
    try:
        def flow():
            nonlocal lap
            p = ph.page
            ph.open()
            big = jpeg(3000, 2000)
            m = ph.add('Meghana Foods', 'Boneless Chicken Biryani', 'must', area='Koramangala', photo=big)
            d = ph.dish('Boneless Chicken Biryani')
            check(d and d['photo'] == 'pending', 'signed out, the photo waits on the phone: %s' % (d and d['photo']))
            loaded = "(()=>{var i=document.querySelector('#placeView li.dish .ph img');return !!i&&i.complete&&i.naturalWidth>0;})()"
            check(wait_until(lambda: p.evaluate(loaded), 5), 'and is shown from the phone')
            p.reload()
            p.locator('#list').wait_for(state='attached')
            ph.go('#place=' + m)
            check(wait_until(lambda: p.evaluate(loaded), 5), 'still shown after a reload (kept on the phone)')
            check(ph.pending() == 1, 'one photo waiting (%s)' % ph.pending())
            check(not fake.uploads, 'nothing went to Drive while signed out')

            # the list file is already in Drive (made by an earlier visit), so only the photo's upload can fail
            pa = fake.add('Personal Apps', dt.FOLDER, fake.root)
            fake.add(dt.DOC, 'application/json', pa, json.dumps({'v': 1, 'app': 'order-again', 'items': {}}).encode())
            fake.flags['multipart'] = 'fail'
            ph.sign_in()
            check(wait_until(lambda: [x for x in fake_items(fake, 'dish') if x.get('name') == 'Boneless Chicken Biryani'], 8), 'signing in saves the dish to Drive')
            dd = [x for x in fake_items(fake, 'dish') if x.get('name') == 'Boneless Chicken Biryani']
            check(dd and dd[0].get('photos') and dd[0]['photos'][0].get('lid') and not dd[0]['photos'][0].get('fileId'), 'with its photo marked as still on the phone: %s' % (dd and dd[0].get('photos')))
            check(not fake_photos(fake), 'a failed upload leaves no file')
            check(ph.pending() == 1, 'and the photo keeps waiting')

            lap = S(browser, base, fake)
            q = lap.page
            lap.open()
            lap.sign_in()
            check(wait_until(lambda: [x for x in lap.places() if x['name'] == 'Meghana Foods'], 8), 'the laptop gets the place from Drive')
            lap.go('#place=' + m)
            d = lap.dish('Boneless Chicken Biryani')
            check(d and d['photo'] == 'remote' and 'still on' in d['phText'].lower(), 'the laptop says the photo is still on the other device: %r' % (d and (d['photo'], d['phText']),))

            fake.flags['multipart'] = 'ok'
            ph.focus()
            check(wait_until(lambda: len(fake_photos(fake)) == 1, 10), 'coming back to the page retries the upload')
            f = fake_photos(fake)[0] if fake_photos(fake) else None
            check(f and f['mimeType'] == 'image/jpeg', 'a JPEG in Personal Apps/Order Again')
            if f:
                check(image_size(f['content']) == (1600, 1067), 'shrunk to 1600 px on its longest side: %s' % (image_size(f['content']),))
                check(len(f['content']) < len(big), 'and smaller than the original (%d < %d)' % (len(f['content']), len(big)))
                check(wait_until(lambda: [x for x in fake_items(fake, 'dish') if (x.get('photos') or [{}])[0].get('fileId') == f['id']], 8), 'the dish in Drive now points at the file')
                dd = [x for x in fake_items(fake, 'dish') if x.get('name') == 'Boneless Chicken Biryani']
                check(dd and not any(ph_.get('lid') for ph_ in dd[0].get('photos') or []), 'and no longer at the phone')
            check(ph.pending() == 0, 'nothing waiting on the phone any more')

            lap.focus()
            img = "(()=>{var i=document.querySelector('#placeView li.dish .ph img');return !!i&&i.complete&&i.naturalWidth>0;})()"
            check(wait_until(lambda: q.evaluate(img), 10), 'the laptop shows the photo')
            if f:
                sha = q.evaluate("""async()=>{const i=document.querySelector('#placeView li.dish .ph img');const b=await (await fetch(i.src)).arrayBuffer();
                    return [...new Uint8Array(await crypto.subtle.digest('SHA-256',b))].map(x=>x.toString(16).padStart(2,'0')).join('');}""")
                check(sha == hashlib.sha256(f['content']).hexdigest(), 'byte for byte the file in Drive')
            pid_ = f['id'] if f else ''
            before = fake.media.count(pid_)
            q.reload()
            q.locator('#list').wait_for(state='attached')
            lap.go('#place=' + m)
            check(wait_until(lambda: q.evaluate(img), 6), 'after a reload the laptop still shows it')
            check(before >= 1 and fake.media.count(pid_) == before, 'without downloading it again (%d downloads before, %d after)' % (before, fake.media.count(pid_)))
            lap.go('')
            check(wait_until(lambda: q.evaluate("(()=>{var i=document.querySelector('#list li.place .thumb img');return !!i&&i.complete&&i.naturalWidth>0;})()"), 6), 'the list shows the ★ dish photo on the place card')
            lap.go('#place=' + m)

            q.locator('#placeView li.dish .ph img').first.click()
            check(q.locator('#viewer').is_visible(), 'tapping the photo shows it large')
            q.keyboard.press('Escape')
            check(not q.locator('#viewer').is_visible(), 'Esc closes it')

            # an edit on the laptop reaches the phone
            lap.edit('Boneless Chicken Biryani')
            q.locator('#fVerdict .verdict[data-v="good"]').click()
            q.locator('#fSave').click()
            q.wait_for_function("location.hash.indexOf('#place=')===0")
            check(wait_until(lambda: [x for x in fake_items(fake, 'dish') if x.get('verdict') == 'good'], 8), 'the laptop saves the edit to Drive')
            p.reload()
            p.locator('#list').wait_for(state='attached')
            ph.go('#place=' + m)
            check(wait_until(lambda: (ph.dish('Boneless Chicken Biryani') or {}).get('group') == 'good', 8), 'the phone gets it')

            # a second photo on the laptop, signed in, goes straight up; removing it sends the file to the Trash
            lap.add(None, 'Chicken 65', 'good', here=True, photo=jpeg(800, 600, seed=9))
            check(wait_until(lambda: len(fake_photos(fake)) == 2, 10), 'signed in, a photo uploads at once')
            c65 = [x for x in fake_items(fake, 'dish') if x.get('name') == 'Chicken 65']
            check(wait_until(lambda: [x for x in fake_items(fake, 'dish') if x.get('name') == 'Chicken 65' and (x.get('photos') or [{}])[0].get('fileId')], 8), 'and the dish points at it')
            lap.edit('Chicken 65')
            q.locator('#fPhotos [data-act="rmphoto"]').first.click()
            q.locator('#fSave').click()
            q.wait_for_function("location.hash.indexOf('#place=')===0")
            check(wait_until(lambda: len(fake_photos(fake)) == 1, 8), 'a removed photo goes to the Trash')

            # deleting a dish sends its photo to the Trash once Undo has passed, never DELETE
            lap.edit('Boneless Chicken Biryani')
            q.locator('#fDelete').click()
            q.locator('#formView .ask [data-act="yes"]').click()
            q.wait_for_function("location.hash.indexOf('#place=')===0")
            nap(1500)
            check(len(fake_photos(fake)) == 1, 'the photo stays while Undo is still possible')
            nap(UNDO_MS)
            check(wait_until(lambda: not fake_photos(fake), 6), 'then goes to the Trash')
            check(all(f2['trashed'] for f2 in fake.files.values() if f2['mimeType'] == 'image/jpeg'), 'both photos are in the Trash')
            check(not fake.deletes, 'nothing was deleted for good (%s)' % fake.deletes[:2])
            check(wait_until(lambda: not [x for x in fake_items(fake, 'dish') if x.get('name') == 'Boneless Chicken Biryani'], 8), 'and the dish is gone from Drive')
        run_section('photos on two devices', flow)
        ph.report()
        if lap:
            lap.report()
    finally:
        ph.close()
        if lap:
            lap.close()


# ------------------------------------------------------------------ backups
def backup(browser, base):
    s = S(browser, base, dt.FakeDrive())
    s2 = S(browser, base, dt.FakeDrive())
    try:
        def flow():
            p = s.page
            s.open()
            s.add('Meghana Foods', 'Boneless Chicken Biryani', 'must', area='Koramangala')
            s.add(None, 'Paneer 65', 'skip', here=True)
            s.open_settings()
            with p.expect_download() as dl:
                p.locator('#exportBtn').click()
            name = dl.value.suggested_filename
            data = open(dl.value.path(), 'rb').read()
            check(name == 'order-again-2026-12-05.json', 'the backup is named by date: %s' % name)
            j = json.loads(data)
            check(j.get('format') == 'order-again' and len([i for i in j['items'].values() if i.get('kind') == 'dish']) == 2, 'it holds both dishes')

            q = s2.page
            s2.open()
            s2.open_settings()
            q.set_input_files('#importFile', files=[{'name': 'x.json', 'mimeType': 'application/json', 'buffer': json.dumps({'v': 1, 'app': 'drop-tray', 'items': {'d1': {'kind': 'drop', 'text': 'hi'}}}).encode()}])
            check(wait_until(lambda: 'not an order again' in s2.toast().lower(), 4), "another app's file is refused: %r" % s2.toast())
            check(not s2.items(), 'and nothing is added')
            q.set_input_files('#importFile', files=[{'name': name, 'mimeType': 'application/json', 'buffer': data}])
            check(wait_until(lambda: 'imported' in s2.toast().lower(), 4), 'a backup imports: %r' % s2.toast())
            s2.go('')
            check([x['name'] for x in s2.places()] == ['Meghana Foods'], 'and its place shows')
            q.set_input_files('#importFile', files=[{'name': name, 'mimeType': 'application/json', 'buffer': data}])
            nap(200)
            check(len(s2.items('dish')) == 2, 'importing it twice adds nothing twice')
        run_section('backup', flow)
        s.report()
        s2.report()
    finally:
        s.close()
        s2.close()


# ------------------------------------------------------------------ layout and contrast
def sample_backup():
    items, n, t = {}, 0, 1764900000000
    names = ['Sri Udupi Park Vegetarian Restaurant and Sweets', 'Meghana Foods', 'Truffles', 'Nagarjuna',
             'The Permit Room', 'Empire Restaurant', 'CTR Shri Sagar', 'Vidyarthi Bhavan']
    verdicts = ['must', 'good', 'ok', 'skip']
    for i, nm in enumerate(names):
        rid = 'r%02d' % i
        items[rid] = {'id': rid, 'kind': 'place', 'name': nm, 'area': ['Koramangala 5th Block', 'Indiranagar', 'Malleshwaram'][i % 3],
                      'cuisine': 'South Indian, Andhra and North Indian', 'note': '', 'createdAt': t + i, 'updatedAt': t + i}
        for k in range(4):
            n += 1
            did = 'd%03d' % n
            items[did] = {'id': did, 'kind': 'dish', 'placeId': rid, 'name': ['Boneless Chicken Biryani Family Pack', 'Ghee Roast Masala Dosa', 'Filter Coffee', 'Paneer Butter Masala with Butter Naan'][k],
                          'verdict': verdicts[(i + k) % 4], 'price': 120 + 40 * k, 'note': 'Ask for it extra spicy, and with the green chutney on the side' if k == 0 else '',
                          'tried': ['2026-11-%02d' % (k + 1), '2026-12-0%d' % (k + 1)], 'photos': [], 'createdAt': t + n, 'updatedAt': t + n}
    return json.dumps({'format': 'order-again', 'v': 1, 'items': items}).encode()


HEX_OF = """()=>{var cv=document.createElement('canvas');cv.width=cv.height=1;var x=cv.getContext('2d',{willReadFrequently:true});
  function hex(c){x.clearRect(0,0,1,1);x.fillStyle='#000';x.fillStyle=c;x.fillRect(0,0,1,1);var d=x.getImageData(0,0,1,1).data;return '#'+[d[0],d[1],d[2]].map(v=>v.toString(16).padStart(2,'0')).join('');}
  function bg(e){while(e){var c=getComputedStyle(e).backgroundColor;if(c&&c!=='rgba(0, 0, 0, 0)'&&c!=='transparent')return c;e=e.parentElement;}return getComputedStyle(document.body).backgroundColor;}
  var out=[];document.querySelectorAll('.pname,.pmeta,.must,.skip,.count,.dname,.dplace,.vbadge,.tried,.price,.note,.chip,.sortb,.tab,.hint,.foot,.lead,.verdict,#fakeBanner,.sep,.grp h3').forEach(function(e){
    if(!e.offsetParent)return;out.push([e.className||e.id||e.tagName,hex(getComputedStyle(e).color),hex(bg(e))]);});return out;}"""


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
                    check(p.evaluate('document.documentElement.scrollWidth') <= w, 'an empty page fits %d px' % w)
                    s.open_settings()
                    p.set_input_files('#importFile', files=[{'name': 'b.json', 'mimeType': 'application/json', 'buffer': data}])
                    wait_until(lambda: len(s.places()) == 8, 4)

                    def fits(what):
                        nap(150)
                        sw = p.evaluate('document.documentElement.scrollWidth')
                        check(sw <= w, '%s fits %d px without sideways scroll (%d)' % (what, w, sw))
                    fits('the places list')
                    contrast(p, scheme, 'places')
                    s.tab('dishes')
                    fits('the dishes list')
                    contrast(p, scheme, 'dishes')
                    s.tab('places')
                    s.go('#place=r00')
                    fits('a place')
                    contrast(p, scheme, 'place')
                    p.locator('#addHere').click()
                    fits('the add form')
                    contrast(p, scheme, 'form')
                    hs = p.eval_on_selector_all('#fVerdict .verdict', 'els=>els.map(e=>e.getBoundingClientRect().height)')
                    check(len(hs) == 4 and min(hs) >= 44, 'the four verdict buttons are at least 44 px tall: %s' % hs)
                    v = p.evaluate("""(()=>{var cs=getComputedStyle(document.documentElement);var o={};
                        ['--bg','--surface','--surface-2','--text','--muted','--faint','--accent','--accent-ink','--danger','--must','--good','--ok','--skip'].forEach(k=>o[k]=cs.getPropertyValue(k).trim());return o;})()""")
                    for fg in ('--text', '--muted', '--faint', '--accent', '--danger', '--must', '--good', '--ok', '--skip'):
                        for bg in ('--bg', '--surface', '--surface-2'):
                            r = ratio(v[fg], v[bg])
                            check(r >= 4.5, '%s on %s is %.2f:1 in %s (needs 4.5)' % (fg, bg, r, scheme))
                    r = ratio(v['--accent-ink'], v['--accent'])
                    check(r >= 4.5, 'button text on accent is %.2f:1 in %s' % (r, scheme))
                    fab = p.locator('#addBtn')
                    if fab.is_visible():
                        bb = fab.bounding_box()
                        check(bb['height'] >= 44, 'the add button is at least 44 px tall (%d)' % bb['height'])
                run_section('layout %s %dpx' % (scheme, w), one)
                s.report()
            finally:
                s.close()


def contrast(p, scheme, where):
    for cls, fg, bg in p.evaluate(HEX_OF):
        r = ratio(fg, bg)
        check(r >= 4.5, '%s: %s text is %.2f:1 in %s (needs 4.5)' % (where, cls, r, scheme))


# ------------------------------------------------------------------ the source page, no Drive at all
def source_page(browser):
    httpd, base = dt.serve(os.path.join(ROOT, 'site'))
    s = S(browser, base, None)
    try:
        def local():
            p = s.page
            s.open()
            check('only in this browser' in (p.locator('#foot').text_content() or ''), 'the source page says it saves only in this browser')
            m = s.add('Meghana Foods', 'Boneless Chicken Biryani', 'must', area='Koramangala', photo=jpeg(400, 300))
            p.reload()
            p.locator('#list').wait_for(state='attached')
            s.go('')
            check([x['name'] for x in s.places()] == ['Meghana Foods'], 'it is still there after a reload')
            s.go('#place=' + m)
            check(wait_until(lambda: p.evaluate("(()=>{var i=document.querySelector('#placeView li.dish .ph img');return !!i&&i.complete&&i.naturalWidth>0;})()"), 5), 'and so is its photo, kept in this browser')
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
    only = [a[7:] for a in sys.argv if a.startswith('--only=')]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=not HEADED)
        for label, flow in (('places and dishes', places_and_dishes), ('near me', near_me), ('photos', photos_two_devices),
                            ('backup', backup), ('layout', layout)):
            if only and label.split()[0] not in only:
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
