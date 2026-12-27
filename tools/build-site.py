"""Build docs/ (the hosted site) from the page sources.

  keycap-atlas.html, strongroom.html  ->  docs/keycap-atlas.html, docs/strongroom.html
      (artifact-style fragments get a real <html><head> and the Drive-backed store)
  site/dumbbell-dojo.html             ->  docs/dumbbell-dojo.html
      (the artifact's browser-only storage becomes per-key Drive sync)
  site/event-log.html                 ->  docs/event-log.html
      (already Drive-native; only the config.js/drive-sync.js tags are injected)
  site/hack-shelf.html                ->  docs/hack-shelf.html
      (Drive-native too; same injection, plus a ban on every markup-string API)
  site/asana-rounds.html              ->  docs/asana-rounds.html
      (Drive-native too; same injection and the same ban on markup-string APIs)
  site/shoebox.html                   ->  docs/shoebox.html
      (its own full-Drive sign-in; only config.js is injected, and any DELETE request is refused)
  site/drop-tray.html                 ->  docs/drop-tray.html
      (Drive-native like Hack Shelf, plus files beside the JSON; no DELETE request either)
  site/sign-desk.html                 ->  docs/sign-desk.html
      (Drive-native like Drop Tray; its signer docs/sign.js is Home Hub's web/sign.js, unchanged)
  site/order-again.html               ->  docs/order-again.html
      (Drive-native like Drop Tray: photos beside the JSON, no DELETE request)
  site/time-took.html                 ->  docs/time-took.html
      (Drive-native like Order Again, no files beside the JSON)
  site/health-record.html             ->  docs/health-record.html
      (Drive-native like Order Again; it also loads event-core.js, for the next test dates)
  seed/export/keycap/shortcuts/*.json ->  docs/data/keycap-atlas.json (starter set)

Every page also gets the strip across the top (docs/app-nav.js: Home, the apps, Games), loaded right after
<body> so it is in place before the page's own content.

Each of the fourteen apps also gets its tab icon: the emoji on its card on Home, drawn by the device's own emoji
font inside a tiny SVG written into the page (a data: URL), so there is no file to fetch and it shows offline too.

Every replacement asserts that its anchor text exists, so a drifted source fails loudly.
"""
import json, os, glob, re, sys, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, 'docs')
os.makedirs(os.path.join(DOCS, 'data'), exist_ok=True)


def rd(p):
    return open(os.path.join(ROOT, p), encoding='utf-8').read()


def wr(p, s):
    f = p[len('docs/'):] if p.startswith('docs/') else ''
    if f in TAB_EMOJI:
        # One of the fourteen apps: its tab shows its Home emoji. It goes at the end of the first <head>, not after the
        # <title>: Tally Board closes its <head> on line 1 and keeps its <title> in the body, and Chrome only takes a
        # tab icon from <head>.
        assert '</head>' in s and 'rel="icon"' not in s, p + ': expected a <head> and no tab icon of its own'
        s = s.replace('</head>', tab_icon(TAB_EMOJI[f]) + '</head>', 1)
    with open(os.path.join(ROOT, p), 'w', encoding='utf-8', newline='\n') as f:
        f.write(s)


def rep(s, old, new, count=1):
    assert old in s, 'anchor not found: ' + old[:80]
    return s.replace(old, new, count)


# Home's fourteen app cards (file, emoji, name): the strip in app-nav.js must match them, and so do the tab icons.
CARD_RE = r'<a class="app" href="([^"]+)"[^>]*><div class="ic">([^<]+)</div><b>([^<]+)</b>'
TAB_EMOJI = {f: i for f, i, _ in re.findall(CARD_RE, rd('docs/index.html'))}


def tab_icon(emoji):
    """The tab icon tag for one app: its Home emoji, centred in a 100x100 SVG, as a data: URL."""
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><text x="50" y="50" font-size="88"'
           ' text-anchor="middle" dominant-baseline="central"'
           " font-family=\"'Segoe UI Emoji','Apple Color Emoji','Noto Color Emoji',sans-serif\">" + emoji + '</text></svg>')
    return '<link rel="icon" href="data:image/svg+xml,' + urllib.parse.quote(svg, safe='/:=,') + '">'


HEAD = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        '<style>:root{color-scheme:light}body{margin:0}[hidden]{display:none!important}</style>\n'
        '<script src="config.js"></script>\n<script src="drive-sync.js"></script>\n')


NAV = '<script src="app-nav.js"></script>'


def wrap(fragment):
    head, body = fragment.split('</style>\n', 1)
    return HEAD + head + '</style>\n</head>\n<body>\n' + NAV + '\n' + body + '\n</body>\n</html>\n'


def with_nav(s, anchor):
    # put the strip's script right after the <body ...> tag found at anchor (asserted, like rep)
    assert anchor in s, 'anchor not found: ' + anchor[:80]
    i = s.index('<body', s.index(anchor))
    j = s.index('>', i) + 1
    return s[:j] + '\n' + NAV + s[j:]


# ---------------------------------------------------------------- Keycap Atlas
ka = rd('keycap-atlas.html')
ka = rep(ka, '<div class="sync" id="sync" data-state="boot"><i></i><span id="syncText">Connecting…</span></div>', '<div id="sync"></div>')
start = ka.index('  /* ---------- cloud-first store ---------- */')
end = ka.index('  /* ---------- state ---------- */')
ka = ka[:start] + r'''  /* ---------- Drive-backed store ---------- */
  var STORE=DriveStore.open({file:'keycap-atlas.json',cacheKey:'ka.doc',empty:function(){return {v:1,app:'keycap-atlas',items:{}};},onChange:function(){renderAll();},onStatus:function(st,a){maybeAutoStarter(a);}});
  DriveStore.mountStatus($('#sync'),STORE);
  function maybeAutoStarter(a){if(Object.keys(STORE.doc.items).length)return;var done=false;try{done=!!localStorage.getItem('ka.starterDone');}catch(e){}if(done)return;
    if(!a.configured||(a.signedIn&&STORE.synced)){try{localStorage.setItem('ka.starterDone','1');}catch(e){}loadStarter();}}
  function items(){var m=STORE.doc.items;return Object.keys(m).map(function(k){return m[k];}).filter(function(it){return it&&!it.deleted&&it.keys;});}
  function put(it){it.updatedAt=Date.now();if(!it.createdAt)it.createdAt=it.updatedAt;STORE.mutate(function(d){d.items[it.id]=it;});}
  function del(id){STORE.mutate(function(d){d.items[id]={id:id,deleted:true,updatedAt:Date.now()};});}
  var starterBusy=false;
  function loadStarter(){if(starterBusy)return;starterBusy=true;toast('Loading the starter set…');
    fetch('data/keycap-atlas.json').then(function(r){return r.json();}).then(function(j){var list=(j&&j.shortcuts)||[],now=Date.now(),n=0;try{localStorage.setItem('ka.starterDone','1');}catch(e){}
      STORE.mutate(function(d){list.forEach(function(s){if(!s||!s.id||!s.keys)return;if(!d.items[s.id]||d.items[s.id].deleted){s.updatedAt=now;s.createdAt=s.createdAt||now;d.items[s.id]=s;n++;}});});toast('Added '+n+' shortcuts');})
    .catch(function(){toast('Could not load the starter set');}).then(function(){starterBusy=false;});}

''' + ka[end:]
ka = rep(ka, "  function items(){return Object.keys(ITEMS).map(function(k){return ITEMS[k];});}\n", '')
ka = rep(ka, "(r.id&&!ITEMS[r.id]&&", "(r.id&&!STORE.doc.items[r.id]&&")
ka = rep(ka, "    if(!vis.length){var msg=items().length?'Nothing matches this filter.':'No shortcuts yet. Add your first one, or import a CSV.';box.appendChild(h('section',{class:'card'},[h('p',{class:'empty',text:msg})]));return;}",
         "    if(!vis.length){var any=items().length,sec=h('section',{class:'card'},[h('p',{class:'empty',text:any?'Nothing matches this filter.':'No shortcuts yet.'})]);if(!any)sec.appendChild(h('div',{class:'acts',style:'margin-top:10px'},[h('button',{class:'btn primary',type:'button',text:'Load the starter set (250 shortcuts)',onclick:loadStarter}),h('span',{class:'hint',text:'Windows, macOS, VS Code, Chrome, Excel, Gmail, Windows Terminal, Claude Code, Bash, IntelliJ, Slack, Terminal.'})]));box.appendChild(sec);return;}")
ka = rep(ka, "  renderAll();initCloud();\n  setInterval(function(){if(DB&&definitive&&Object.keys(PENDING).length)flushPending();},30000);\n", "  renderAll();\n")
ka = rep(ka, "<p>Everything you add is saved to this page's cloud database and shows up on every device you open the link from.",
         "<p>Everything you add is saved to <code>Personal Apps/keycap-atlas.json</code> in your own Google Drive and shows up on every device you sign in from. Without sign-in it still works, saved only in this browser.")
assert 'ITEMS' not in ka.split('<script>')[1] or 'ITEMS[' not in ka, 'stale ITEMS reference'
wr('docs/keycap-atlas.html', wrap(ka))

# ---------------------------------------------------------------- Strongroom
sr = rd('strongroom.html')
sr = rep(sr, '<div class="state" id="lockState" data-state="boot"><i></i><span id="lockStateText">Connecting…</span></div>', '<div id="lockState"></div>')
sr = rep(sr, '<div class="state" id="sync" data-state="boot"><i></i><span id="syncText">Connecting…</span></div>', '<div id="sync"></div>')
start = sr.index('  /* ---------- cloud-first store (ciphertext only) ---------- */')
end = sr.index('  /* ---------- session ---------- */')
sr = sr[:start] + r'''  /* ---------- Drive-backed store (ciphertext only) ---------- */
  var META=null,DOCS={},KEY=null,PLAIN={},undecryptable=0,rekeying=false;
  var STORE=DriveStore.open({file:'strongroom-vault.json',cacheKey:'sr.doc',empty:function(){return {v:1,format:'strongroom-vault',meta:null,items:{}};},
    onChange:function(doc,src){syncViews(src);},onStatus:function(){lockScreen();}});
  DriveStore.mountStatus($('#sync'),STORE);DriveStore.mountStatus($('#lockState'),STORE);
  function syncViews(src){var prevMeta=META,prevDocs=DOCS;META=(STORE.doc.meta&&STORE.doc.meta.salt&&STORE.doc.meta.check)?STORE.doc.meta:null;DOCS={};
    Object.keys(STORE.doc.items||{}).forEach(function(id){var d=STORE.doc.items[id];if(d&&!d.deleted&&d.ct&&d.iv)DOCS[id]=d;});
    if(KEY&&!rekeying){if(!META||(prevMeta&&prevMeta.vid!==META.vid)){var why=META?'The vault key changed on another device. Unlock again.':'The vault was removed on another device.';lock();toast(why);return;}
      var changed=Object.keys(DOCS).filter(function(id){return !prevDocs[id]||prevDocs[id].ct!==DOCS[id].ct;});Object.keys(PLAIN).forEach(function(id){if(!DOCS[id])delete PLAIN[id];});
      decryptMany(changed).then(renderAll);}
    lockScreen();}
  function storeMeta(meta){STORE.mutate(function(d){d.meta=meta;});}
  function storeDoc(doc){STORE.mutate(function(d){d.items[doc.id]=doc;});}
  function storeDel(id){delete PLAIN[id];STORE.mutate(function(d){d.items[id]={id:id,deleted:true,updatedAt:Date.now()};});}

''' + sr[end:]
# session block: remove the old sync-status helper usage and rewrite lockScreen
old_lock = sr[sr.index('  function lockScreen(){'):sr.index("  $('#unlockForm').addEventListener('submit'")]
sr = sr.replace(old_lock, r'''  function lockScreen(){var sub=$('#lockSub'),uf=$('#unlockForm'),cf=$('#createForm'),a=DriveStore.authState();
    if(!SUBTLE){sub.textContent='This browser cannot run the vault\'s encryption. Open the page over HTTPS in a current browser.';uf.hidden=cf.hidden=true;return;}
    if(META){sub.textContent='Enter your master password. It never leaves this device.';uf.hidden=false;cf.hidden=true;return;}
    if(a.signedIn&&!STORE.synced){sub.textContent='Looking in your Google Drive for an existing vault…';uf.hidden=cf.hidden=true;return;}
    if(!a.configured)sub.textContent='Google sign-in is not set up yet (config.js), so a vault created now would live only in this browser.';
    else if(!a.signedIn)sub.textContent='Sign in with Google first, so the vault can be found in your Drive or created there.';
    else sub.textContent='No vault in your Drive yet. Choose a master password: it encrypts everything before anything is stored.';
    uf.hidden=true;cf.hidden=!(a.signedIn||!a.configured);}
''')
sr = rep(sr, "  function lock(){KEY=null;PLAIN={};selected=null;PASTE=[];", "  function lock(){KEY=null;PLAIN={};selected=null;PASTE=[];rekeying=false;")
# change master password: one atomic write of every re-encrypted entry plus the new key record
sr = rep(sr, "openWith(cur,META).then(function(){msg.textContent='Re-encrypting…';return makeMeta(nw);}).then(function(r){var ids=Object.keys(PLAIN),i=0;\n      function next(){if(i>=ids.length)return Promise.resolve();var id=ids[i++],p=PLAIN[id],payload=clone(p);delete payload.id;return encryptJSON(r.key,payload,id).then(function(blob){var d={id:id,vid:r.meta.vid,iv:blob.iv,ct:blob.ct,updatedAt:p.updatedAt||Date.now()};DOCS[id]=d;PENDING[id]='set';cache();return DB?pushDoc(d):Promise.resolve();}).then(next);}\n      return next().then(function(){KEY=r.key;META=r.meta;PENDING.__meta=true;cache();return DB?pushMeta():Promise.resolve();});}).then(function(){msg.textContent='Done. Use the new password from now on, on every device.';$('#cpCur').value=$('#cpNew').value='';setMeter($('#cpMeter'),null,null,'');toast('Master password changed');}).catch(function(e){msg.textContent=e&&e.code?'Some entries were not saved to the cloud yet ('+e.code+'). They will retry; do not lock until the status shows saved.':'The current password is wrong.';}).then(function(){btn.disabled=false;});});",
         "openWith(cur,META).then(function(){msg.textContent='Re-encrypting…';return makeMeta(nw);}).then(function(r){var ids=Object.keys(PLAIN),i=0,out=[];\n      function next(){if(i>=ids.length)return Promise.resolve();var id=ids[i++],p=PLAIN[id],payload=clone(p);delete payload.id;return encryptJSON(r.key,payload,id).then(function(blob){out.push({id:id,vid:r.meta.vid,iv:blob.iv,ct:blob.ct,updatedAt:Date.now()});}).then(next);}\n      return next().then(function(){KEY=r.key;rekeying=true;try{STORE.mutate(function(d){out.forEach(function(x){d.items[x.id]=x;});d.meta=r.meta;});}finally{rekeying=false;}});}).then(function(){msg.textContent='Done. Use the new password from now on, on every device.';$('#cpCur').value=$('#cpNew').value='';setMeter($('#cpMeter'),null,null,'');toast('Master password changed');}).catch(function(){msg.textContent='The current password is wrong.';}).then(function(){btn.disabled=false;});});")
# delete vault
old_del = sr[sr.index("  $('#delVault').addEventListener('click'"):sr.index("  /* ---------- search & keys ---------- */")]
sr = sr.replace(old_del, "  $('#delVault').addEventListener('click',function(){if($('#delConfirm').value!=='DELETE')return;KEY=null;PLAIN={};var ids=Object.keys(DOCS),now=Date.now();STORE.mutate(function(d){ids.forEach(function(id){d.items[id]={id:id,deleted:true,updatedAt:now};});d.meta=null;});$('#settings').close();lock();toast('Vault deleted');});\n\n")
sr = rep(sr, "  lockScreen();initCloud();\n  setInterval(function(){if(DB&&definitive&&Object.keys(PENDING).length)flushPending();},30000);\n", "  syncViews('cache');\n")
sr = rep(sr, "The cloud copy that syncs between your devices is ciphertext only. Keep this artifact private and keep an encrypted backup from Settings somewhere safe.",
         "The file that syncs between your devices, <code>Personal Apps/strongroom-vault.json</code> in your own Google Drive, holds ciphertext only. Keep an encrypted backup from Settings somewhere safe as well.")
for stale in ['PENDING', 'initCloud', 'setSync(', 'metaDefinitive', 'DB.doc', 'pushMeta', 'pushDoc']:
    assert stale not in sr, 'stale reference: ' + stale
wr('docs/strongroom.html', wrap(sr))

# ---------------------------------------------------------------- Dumbbell Dojo
dj = rd('site/dumbbell-dojo.html')
dj = with_nav(dj, '</head><body>')
dj = rep(dj, '<title>Dumbbell Dojo</title>', '<title>Dumbbell Dojo</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
dj = rep(dj, '<div class="tagline">home dumbbells or the apartment gym · every muscle, every variety</div>',
         '<div class="tagline">home dumbbells or the apartment gym · every muscle, every variety</div>\n    <div id="sync"></div>')
old_store = dj[dj.index('/* ---------- storage (safe) ---------- */'):dj.index('function todayKey(d){')]
dj = dj.replace(old_store, r"""/* ---------- storage: one JSON file in Google Drive, cached in this browser ---------- */
function sGet(k, fb){ try{ const v = localStorage.getItem(k); return v===null? fb : JSON.parse(v); }catch(e){ return fb; } }
function sSet(k, v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} }
let mode='ppl6', place='gym', body=cleanBody(null), kit=cleanKit(null), progress={}, complete={}, customEx={}, logs={}, standEvery=0, setsBy={}, cfg={}, dayPlans={}, checks={}, notes={}, links=cleanLinks(null);
const STORE = DriveStore.open({file:'dumbbell-dojo.json', cacheKey:'dd.doc', empty:()=>({v:1, app:'dumbbell-dojo', items:{}}),
  onStatus:st=>{ if(BOOTED && st.state==='saved') linkSoon(400); },
  onChange:(doc, src)=>{ const prevStand=standEvery; hydrate(); if(src==='remote' && BOOTED){ rendered.delete('library'); renderStrip(); safeRenderToday(); renderWeek(); renderCare(); if(currentView==='setup') renderSetup(); else if(currentView==='progress') renderProgress(); else if(currentView==='library'){ rendered.add('library'); renderLibrary(); } if(standEvery!==prevStand) applyStand(standEvery, true); } }});
let BOOTED=false;
function itemVal(k, fb){ const it=STORE.doc.items[k]; return (it && !it.deleted && it.v!==undefined) ? it.v : fb; }
function collect(prefix){ const out={}; Object.keys(STORE.doc.items).forEach(k=>{ if(k.startsWith(prefix)){ const it=STORE.doc.items[k]; if(it && !it.deleted && it.v!==undefined) out[k.slice(prefix.length)]=it.v; } }); return out; }
function hydrate(){ mode=itemVal('mode','ppl6'); if(!SCHEDULES[mode]) mode='ppl6'; place=itemVal('place','gym'); if(!PLACES.includes(place)) place='gym'; body=cleanBody(itemVal('body',null)); kit=cleanKit(itemVal('kit',null)); progress=cleanProgress(collect('progress:')); complete=collect('complete:'); customEx=cleanCustom(collect('customex:')); logs=cleanLogs(collect('log:')); setsBy=cleanSets(collect('sets:')); cfg=cleanCfg(collect('cfg:')); dayPlans=cleanDays(collect('days:')); checks=cleanChecks(collect('check:')); notes=cleanNotes(collect('note:')); links=cleanLinks(itemVal('links',null)); const st=+itemVal('stand',0); standEvery=[0,30,45,60].includes(st)? st : 0; }
function saveKey(k, v){ STORE.mutate(d=>{ d.items[k] = (v===undefined||v===null) ? {id:k, deleted:true, updatedAt:Date.now()} : {id:k, v:v, updatedAt:Date.now()}; }); }
/* Backups. A v2 file carries every item with its timestamp and its tombstones, so a merge can keep whichever side is newer;
   a v1 file (mode, progress, log, ...) is stamped with its export date. how='merge' keeps the newer of file and Drive per key;
   how='replace' makes the file the truth and tombstones everything it does not contain, so every device follows it. */
function readBackup(o){
  if(!o || typeof o!=='object' || Array.isArray(o)) return {err:'not-json'};
  let items=null;
  if(o.format==='dumbbell-dojo-export' && o.items && typeof o.items==='object') items=o.items;
  else if(o.app==='dumbbell-dojo' && o.items && typeof o.items==='object') items=o.items;
  else if(o.format==='dumbbell-dojo-export' || ('mode' in o) || o.progress || o.log || o.logs || o.complete || o.customex || o.customEx){
    const stamp=Date.parse(o.exportedAt)||Date.now(); items={};
    const put=(k,v)=>{ items[k]={id:k, v:v, updatedAt:stamp}; };
    if(o.mode) put('mode', o.mode); if(o.stand!=null) put('stand', o.stand); if(o.place) put('place', o.place); if(o.body) put('body', o.body); if(o.kit) put('kit', o.kit);
    Object.entries(o.progress||{}).forEach(([k,v])=>put('progress:'+k, v)); Object.entries(o.complete||{}).forEach(([k,v])=>put('complete:'+k, v));
    Object.entries(o.customex||o.customEx||{}).forEach(([k,v])=>put('customex:'+k, v)); Object.entries(o.log||o.logs||{}).forEach(([k,v])=>put('log:'+k, v));
  } else return {err:'not-dojo', app:String(o.app||o.format||'')};
  const clean={};
  Object.keys(items).forEach(k=>{ const it=items[k]; if(!it||typeof it!=='object') return;
    if(!(k==='mode'||k==='stand'||k==='place'||k==='body'||k==='kit'||k==='links'||/^(progress|complete|customex|log|sets|cfg|days|check|note):/.test(k))) return;
    if(k==='mode' && !it.deleted && !SCHEDULES[it.v]) return;
    if(k==='place' && !it.deleted && !PLACES.includes(it.v)) return;
    if(k==='stand' && !it.deleted && ![0,30,45,60].includes(+it.v)) return;
    clean[k]= it.deleted? {id:k, deleted:true, updatedAt:+it.updatedAt||Date.now()} : {id:k, v:it.v, updatedAt:+it.updatedAt||Date.now()}; });
  return {items:clean};
}
function importDojo(o, how){
  const r=readBackup(o); if(r.err) return r;
  const clean=r.items, now=Date.now(), empty=!Object.keys(STORE.doc.items).length; let newer=0, kept=0, removed=0;
  if(!Object.keys(clean).length) return {n:0, kept:0, removed:0, err:'empty'};
  STORE.mutate(d=>{
    Object.keys(clean).forEach(k=>{ const cur=d.items[k], inc=clean[k];
      if(how==='replace'){ d.items[k]=Object.assign({}, inc, {updatedAt:now}); newer++; }
      else if(empty || !cur || (+inc.updatedAt||0)>(+cur.updatedAt||0)){ d.items[k]=inc; newer++; }
      else kept++; });
    if(how==='replace') Object.keys(d.items).forEach(k=>{ if(!clean[k] && !d.items[k].deleted){ d.items[k]={id:k, deleted:true, updatedAt:now}; removed++; } });
  });
  return {n:newer, kept, removed};
}
function exportDojo(){ return {format:'dumbbell-dojo-export', v:2, exportedAt:new Date().toISOString(), app:'dumbbell-dojo', items:STORE.doc.items}; }
(function migrateOld(){ if(Object.keys(STORE.doc.items).length) return;
  const o={mode:sGet('dd-mode',null), place:sGet('dd-place',null), body:sGet('dd-body',null), kit:sGet('dd-kit',null), progress:sGet('dd-progress',null), complete:sGet('dd-complete',null), customex:sGet('dd-customex',null), log:sGet('dd-log',null), stand:sGet('dd-stand',null)};
  if(o.mode || o.progress || o.log || o.complete || o.customex) importDojo(o, 'merge'); })();
hydrate();
""")
# persistence seams: the source keeps localStorage, the site writes one Drive item per key
dj = rep(dj, "function saveCustom(idx){ sSet('dd-customex', customEx); }", "function saveCustom(idx){ const k=editKey(idx); saveKey('customex:'+k, customEx[k]||null); }")
dj = rep(dj, "function persistBody(){ sSet('dd-body', body); }", "function persistBody(){ saveKey('body', body); }")
dj = rep(dj, "function persistKit(){ sSet('dd-kit', kit); }", "function persistKit(){ saveKey('kit', kit); }")
dj = rep(dj, "function persistProgress(dk){ sSet('dd-progress',progress); }", "function persistProgress(dk){ saveKey('progress:'+dk, progress[dk]||null); }")
dj = rep(dj, "function persistComplete(dk){ sSet('dd-complete',complete); }", "function persistComplete(dk){ saveKey('complete:'+dk, complete[dk]||null); }")
dj = rep(dj, "function persistLog(exId){ sSet('dd-log',logs); }", "function persistLog(exId){ saveKey('log:'+exId, logs[exId]||null); }")
dj = rep(dj, "function persistMode(){ sSet('dd-mode',mode); }", "function persistMode(){ saveKey('mode',mode); }")
dj = rep(dj, "function persistLinks(){ sSet('dd-links',links); }", "function persistLinks(){ saveKey('links', links); }")
dj = rep(dj, "const LINKS_LIVE=false;                      // the published page has Drive; this one has no other app to talk to\nfunction linkSoon(ms){}\nfunction loadTallyActs(){}\n", r"""const LINKS_LIVE=true;
/* Runs only when signed in and after the Dojo's own file has been read. Tally Board's file is opened like that app opens it (same merge), but
   with a cache of its own that starts empty each time, so neither app can put back what the other has just changed. */
let TALLY=null, tallyBusy=false, linkT=null, asanaAt=0;
function linkOK(){ return DriveStore.authState().signedIn && STORE.synced; }
function linkSoon(ms){ clearTimeout(linkT); linkT=setTimeout(()=>{ if(!linkOK()) return; tallyFlush();
  if(links.asana && Date.now()-asanaAt>300000){ asanaAt=Date.now(); DriveStore.peek('asana-rounds.json').then(d=>{ ASANA=d; fillAsana(); }, ()=>{ asanaAt=Date.now()-240000; }); } }, ms); }
async function tallyRead(){                                  // Tally Board's items as Drive has them now, or null: no answer, or no file
  if(!TALLY){ try{ localStorage.removeItem('dd.tally'); }catch(e){} TALLY=DriveStore.open({file:'tally-board.json', cacheKey:'dd.tally', pollMs:3600000, empty:()=>({v:1, app:'tally-board', items:{}})}); }
  for(let i=0; i<100 && TALLY.busy; i++) await new Promise(r=>setTimeout(r,100));
  TALLY.synced=false; await TALLY.pull(true); if(!TALLY.synced) return null;
  if(!TALLY.fileId){ tallyActs=[]; return null; }
  const own=sGet('tally.doc',null); if(isObj(own) && own.dirty && isObj(own.doc) && isObj(own.doc.items)) TALLY.merge(own.doc);   // changes that app has not sent from this browser yet
  const it=TALLY.doc.items; tallyActs=Object.keys(it).filter(k=>isObj(it[k]) && it[k].kind==='activity' && !it[k].deleted).map(k=>[k, String(it[k].name||'')]); return it; }
async function tallyFlush(){ if(tallyBusy || !Object.keys(tallyQ).length) return; tallyBusy=true; const old=todayKey(plusDays(new Date(),-30));
  try{ const items=await tallyRead(); if(items){ const q={...tallyQ}, r=tallyApply(items, q, links.tally, Date.now());
      if(Object.keys(r.out).length){ TALLY.mutate(d=>Object.assign(d.items, r.out)); await TALLY.push(); }
      Object.keys(q).forEach(dk=>{ if(tallyQ[dk]===q[dk] && (dk<old || (!TALLY.dirty && !r.left.includes(dk)))) delete tallyQ[dk]; }); saveTallyQ(); } }
  catch(e){ console.warn('Tally Board link', e); } finally{ tallyBusy=false; }
  if(tallyActs && tallyActs.length && Object.keys(tallyQ).length) linkSoon(20000); }
async function loadTallyActs(){ if(tallyBusy || !linkOK()) return; tallyBusy=true; try{ await tallyRead(); fillTallyActs(); }catch(e){} finally{ tallyBusy=false; } linkSoon(300); }
document.addEventListener('visibilitychange', ()=>{ if(document.visibilityState==='visible') linkSoon(1500); });
""")
dj = rep(dj, "function persistSets(dk){ sSet('dd-sets',setsBy); }", "function persistSets(dk){ saveKey('sets:'+dk, setsBy[dk]||null); }")
dj = rep(dj, "function persistCfg(id){ sSet('dd-cfg',cfg); }", "function persistCfg(id){ saveKey('cfg:'+id, cfg[id]||null); }")
dj = rep(dj, "function persistDays(){ sSet('dd-days',dayPlans); }", "function persistDays(){ saveKey('days:'+mode, dayPlans[mode]||null); }")
dj = rep(dj, "function persistCheck(dk){ sSet('dd-check',checks); }", "function persistCheck(dk){ saveKey('check:'+dk, checks[dk]||null); }")
dj = rep(dj, "function persistNote(id){ sSet('dd-note',notes); }", "function persistNote(id){ saveKey('note:'+id, notes[id]||null); }")
dj = rep(dj, "function persistStand(min){ sSet('dd-stand',min); }", "function persistStand(min){ saveKey('stand',min); }")
dj = rep(dj, "function persistPlace(){ sSet('dd-place',place); }", "function persistPlace(){ saveKey('place',place); }")
dj = rep(dj, "heart condition, or any medical concern, check with a doctor before starting. Progress data lives only in this browser\n      on this device.</p>",
         "heart condition, or any medical concern, check with a doctor before starting.</p>\n      <h2>Your data</h2>\n      <p>Sets, ticks, check-ins, plan choice, Gym or Home, My setup, and your changes to days and exercises are saved to <b>Personal Apps/dumbbell-dojo.json</b> in your Google Drive when you are signed in (top of the page). An open tab keeps working offline and saves to Drive when back online. Every device you sign in from sees the same log.</p>\n      <p class=\"ex-actions\"><button class=\"tbtn\" id=\"ddExport\" type=\"button\">Download my data (JSON)</button> <button class=\"tbtn\" id=\"ddMergeBtn\" type=\"button\">Merge a backup</button> <button class=\"tbtn\" id=\"ddReplaceBtn\" type=\"button\">Replace everything with a backup</button><input type=\"file\" id=\"ddImport\" accept=\".json,application/json\" hidden><input type=\"file\" id=\"ddReplace\" accept=\".json,application/json\" hidden></p>\n      <p class=\"loglast\">Merge keeps whichever is newer, the file or Drive, key by key; it cannot undo a deletion made after the backup. Replace makes the file the truth on every device: anything not in it is removed.</p>\n      <p id=\"ddConfirm\" hidden></p><p class=\"loglast\" id=\"ddImportMsg\"></p>")
dj = rep(dj, "  foldify(root.querySelector('.guide'), 'guide:', true);\n}\n\nfunction renderPlanBar(){", r"""  foldify(root.querySelector('.guide'), 'guide:', true);
  const ex=document.getElementById('ddExport'); if(ex) ex.addEventListener('click', ()=>{
    const blob=new Blob([JSON.stringify(exportDojo(),null,2)],{type:'application/json'}); const a=document.createElement('a');
    a.href=URL.createObjectURL(blob); a.download='dumbbell-dojo-'+todayKey()+'.json'; document.body.appendChild(a); a.click(); a.remove(); setTimeout(()=>URL.revokeObjectURL(a.href),2000); });
  const msg=document.getElementById('ddImportMsg'), conf=document.getElementById('ddConfirm');
  function afterImport(r, how){
    if(r.err){ msg.textContent = r.err==='not-json' ? 'That file is not JSON.' : r.err==='not-dojo' ? (r.app? 'That is the '+r.app+' file, not a Dumbbell Dojo backup. Nothing imported.' : 'That is not a Dumbbell Dojo backup. Nothing imported.')
      : 'That backup holds no usable records.'; return; }   // nothing was written, so change nothing on screen
    hydrate(); recheckAhead(); renderStrip(); safeRenderToday(); renderWeek(); renderCare(); applyStand(standEvery, true);
    msg.textContent = how==='replace' ? `Replaced: ${r.n} record${r.n===1?'':'s'} restored, ${r.removed} removed.` : `Merged: ${r.n} newer record${r.n===1?'':'s'} taken from the file, ${r.kept} kept because Drive was newer.`; }
  function readFile(f, cb){ const rd=new FileReader(); rd.onload=()=>{ let o=null; try{ o=JSON.parse(rd.result); }catch(e){ cb({err:'not-json'}); return; } cb(null, o); }; rd.readAsText(f); }
  const im=document.getElementById('ddImport'), rp=document.getElementById('ddReplace');
  document.getElementById('ddMergeBtn').addEventListener('click', ()=>im.click());
  document.getElementById('ddReplaceBtn').addEventListener('click', ()=>rp.click());
  im.addEventListener('change', ()=>{ const f=im.files&&im.files[0]; if(!f) return; readFile(f, (err,o)=>{ afterImport(err? err : importDojo(o,'merge'), 'merge'); }); im.value=''; });
  rp.addEventListener('change', ()=>{ const f=rp.files&&rp.files[0]; if(!f) return; readFile(f, (err,o)=>{ if(err){ afterImport(err,'replace'); return; }
    const pre=readBackup(o); if(pre.err){ afterImport(pre,'replace'); return; }
    conf.hidden=false; conf.textContent='Replace everything on every device with "'+f.name+'" ('+Object.keys(pre.items).length+' records)? ';
    const yes=document.createElement('button'); yes.type='button'; yes.className='tbtn'; yes.textContent='Yes, replace';
    const no=document.createElement('button'); no.type='button'; no.className='tbtn stop'; no.textContent='Cancel';
    yes.addEventListener('click', ()=>{ conf.hidden=true; afterImport(importDojo(o,'replace'),'replace'); }); no.addEventListener('click', ()=>{ conf.hidden=true; });
    conf.appendChild(yes); conf.appendChild(document.createTextNode(' ')); conf.appendChild(no); }); rp.value=''; });
}

function renderPlanBar(){""")
dj = rep(dj, "/* ---------- boot ---------- */\nrenderStrip(); renderToday(); renderWeek(); renderLibrary(); renderGuide(); renderCare(); showView(sGet('dd-home','today')==='full'? 'full' : 'today');",
         "/* ---------- boot ---------- */\nDriveStore.mountStatus(document.getElementById('sync'), STORE);\n[renderStrip, renderWeek, renderGuide].forEach(f=>{ try{ f(); }catch(e){ console.error(e); } }); showView(sGet('dd-home','today')==='full'? 'full' : 'today'); BOOTED=true;")
chk = dj
for ok in ["sSet('dd-vol'", "sSet('dd-more:'", "sSet('dd-warm'", "sSet('dd-cool'", "sSet('dd-standnext'", "sSet('dd-silentring'", "sSet('dd-cards'", "sSet('dd-fold:'", "sSet('dd-tallyq'", "sSet('dd-home'"]:
    chk = chk.replace(ok, '')
assert "sSet('dd-" not in chk, 'stale sSet'
wr('docs/dumbbell-dojo.html', dj)

# ---------------------------------------------------------------- Tally Board
tb = rd('site/tally-board.html')
tb = with_nav(tb, '</head><body>')
tb = rep(tb, '<title>Tally Board</title>', '<title>Tally Board</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
tb = rep(tb, '          <div class="sync" id="sync" data-state="local"><i></i><span id="syncText">Local only on this device</span></div>\n', '')
tb = rep(tb, '<div class="datel" id="dateLine"></div>\n', '<div class="datel" id="dateLine"></div>\n    <div id="sync"></div>\n')
start = tb.index("  var ITEMS=load(KEY.items,{});")
end = tb.index("  /* ---------- activities ---------- */")
tb = tb[:start] + r'''  var STORE=DriveStore.open({file:'tally-board.json',cacheKey:'tally.doc',empty:function(){return {v:1,app:'tally-board',items:{}};},
    onChange:function(doc,src){ITEMS=doc.items;if(src==='remote'&&BOOTED)renderAll();}});
  var ITEMS=STORE.doc.items,BOOTED=false;
  (function migrateOld(){if(Object.keys(ITEMS).length)return;var old=load(KEY.items,null);if(old&&Object.keys(old).length){STORE.mutate(function(d){Object.keys(old).forEach(function(id){if(old[id]&&old[id].id&&old[id].kind)d.items[id]=old[id];});});}})();
  function live(kind){return Object.keys(ITEMS).map(function(k){return ITEMS[k];}).filter(function(i){return i&&i.kind===kind&&!i.deleted;});}
  function put(it){it.updatedAt=Date.now();STORE.mutate(function(d){d.items[it.id]=it;});renderAll();}
  function remove(id){var it=ITEMS[id];if(!it)return;it.deleted=true;put(it);}
  if(!Object.keys(ITEMS).length){(function seed(){
    STORE.mutate(function(d){
      [['seed-walk','Walk',0,{type:'daily',n:1}],['seed-dumbbell','Dumbbells',1,{type:'every',n:2}],['seed-badminton','Badminton',2,{type:'weekly',n:2}],['seed-cricket','Cricket',3,{type:'none',n:1}],['seed-rest','Rest day',4,{type:'weekly',n:1}]].forEach(function(s){d.items[s[0]]={id:s[0],kind:'activity',name:s[1],color:s[2],cad:s[3],dates:[],updatedAt:1};});
      d.items['seed-note']={id:'seed-note',kind:'note',text:'Things to remember go here.\nPin the important ones. Put a date on the ones that must not slip.',color:0,pinned:true,remind:'',done:false,updatedAt:1};});})();}

  /* ---------- sync status ---------- */
  DriveStore.mountStatus($('#sync'),STORE);

''' + tb[end:]
tb = rep(tb, "  initSync();\n", "  BOOTED=true;\n")
tb = rep(tb, "Everything you add syncs between your phone and laptop when opened through the artifact link.",
         "Everything you add is saved to <code>Personal Apps/tally-board.json</code> in your Google Drive and follows you to every device you sign in on.")
for stale in ['initSync', 'setSync(', 'queueSync', 'DB.doc']:
    assert stale not in tb, 'stale reference in tally: ' + stale
wr('docs/tally-board.html', tb)

# ---------------------------------------------------------------- Spine Bell
sb = rd('site/spine-bell.html')
sb = with_nav(sb, '</head><body>')
sb = rep(sb, '<title>Spine Bell</title>', '<title>Spine Bell</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
sb = rep(sb, '      <div class="sync" id="sync" data-state="local"><i></i><span id="syncText">Local only on this device</span></div>\n', '')
sb = rep(sb, '<div class="chip" id="todayChip">Today · 0 blocks · stood up 0×</div>\n', '<div class="chip" id="todayChip">Today · 0 blocks · stood up 0×</div>\n    <div id="sync"></div>\n')
sb = rep(sb, "  var DAYS=load(KEY.days,{});", r'''  var STORE=DriveStore.open({file:'spine-bell.json',cacheKey:'spinebell.doc',empty:function(){return {v:1,app:'spine-bell',items:{}};},merge:mergeDays,
    onChange:function(doc,src){DAYS=doc.items;if(src==='remote'&&BOOTED){renderToday();renderDiary();renderCharts();}}});
  var DAYS=STORE.doc.items,BOOTED=false;
  (function migrateOld(){if(Object.keys(DAYS).length)return;var old=load(KEY.days,null);if(old&&Object.keys(old).length){STORE.mutate(function(d){Object.keys(old).forEach(function(k){if(old[k]&&old[k].day)d.items[k]=old[k];});});}})();''')
sb = rep(sb, "  function persistDays(){var cut=dayOffset(-90);Object.keys(DAYS).forEach(function(k){if(k<cut)delete DAYS[k];});save(KEY.days,DAYS);}",
         "  function persistDays(){var cut=dayOffset(-90);Object.keys(DAYS).forEach(function(k){if(k<cut)delete DAYS[k];});}")
start = sb.index("  /* ---------- cross-device sync (Artifact db, when available) ---------- */")
end = sb.index("  var el={")
sb = sb[:start] + r'''  /* ---------- cross-device sync: one JSON file in Google Drive; counters merge per device, diary by time ---------- */
  function mergeDays(local,remote){var out={},newer=false,keys={};
    Object.keys((local&&local.items)||{}).concat(Object.keys((remote&&remote.items)||{})).forEach(function(k){keys[k]=1;});
    Object.keys(keys).forEach(function(k){var a=local.items&&local.items[k],b=remote.items&&remote.items[k];
      if(!a){out[k]=b;return;}if(!b){out[k]=a;newer=true;return;}
      var rec={day:k,devices:{},diary:{}},ids={};
      Object.keys(a.devices||{}).concat(Object.keys(b.devices||{})).forEach(function(id){ids[id]=1;});
      Object.keys(ids).forEach(function(id){var x=(a.devices||{})[id],y=(b.devices||{})[id];
        if(!x)rec.devices[id]=y;else if(!y){rec.devices[id]=x;newer=true;}else if((+x.updatedAt||0)>(+y.updatedAt||0)){rec.devices[id]=x;newer=true;}else rec.devices[id]=y;});
      var da=a.diary||{},db=b.diary||{};if((+da.updatedAt||0)>(+db.updatedAt||0)){rec.diary=da;newer=true;}else rec.diary=Object.keys(db).length?db:da;
      out[k]=rec;});
    return {doc:{v:1,app:'spine-bell',items:out},localNewer:newer};}
  function queueSync(){STORE.mutate(function(){});}
  DriveStore.mountStatus($('#sync'),STORE);

''' + sb[end:]
sb = rep(sb, "  initSync();\n", "  BOOTED=true;\n")
sb = rep(sb, "Add this page to your home screen for one-tap access.</p>",
         "Add this page to your home screen for one-tap access. Counters and the diary are saved to <code>Personal Apps/spine-bell.json</code> in your Google Drive and follow you to every device you sign in on.</p>")
for stale in ['initSync', 'setSync(', 'pushDay', 'DB.doc', 'firstSnap']:
    assert stale not in sb, 'stale reference in spine bell: ' + stale
assert 'window.APPNAV_GUARD=' in sb, 'spine bell must ask the strip to check before leaving a running countdown'
wr('docs/spine-bell.html', sb)

# ---------------------------------------------------------------- Event Log
# Written Drive-native by hand, so there is no storage block to swap: the page calls
# DriveStore directly and falls back to browser-only storage when drive-sync.js is absent
# (which is what lets site/event-log.html be opened straight from the filesystem).
el = rd('site/event-log.html')
el = with_nav(el, '<body>\n<main id="app">')
el = rep(el, '<title>Event Log</title>',
         '<title>Event Log</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
el = rep(el, '<script src="../docs/event-core.js"></script>', '<script src="event-core.js"></script>')   # its dates and states; Home loads it too
assert "file:'event-log.json'" in el, 'anchor not found: event-log Drive store'
assert 'cacheKey:\'eventlog.doc\'' in el, 'anchor not found: event-log cache key'
assert 'innerHTML' not in el, 'event log must build DOM with h(), not innerHTML'
# a second `function foo(){}` at the same nesting level is hoisted over the first and wins
# silently; that cost an afternoon once, so the build refuses to ship it
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', el, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in event log (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/event-log.html', el)

# ---------------------------------------------------------------- Hack Shelf
# Drive-native like Event Log and built the same way, in its own block so the two pages can
# change independently. The ban is wider than Event Log's: this page renders text and code the
# user typed, so every markup-string API is refused, not only the one.
hs = rd('site/hack-shelf.html')
hs = with_nav(hs, '<body>\n<main id="app">')
hs = rep(hs, '<title>Hack Shelf</title>',
         '<title>Hack Shelf</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
assert "file:'hack-shelf.json'" in hs, 'anchor not found: hack-shelf Drive store'
assert "cacheKey:'hackshelf.doc'" in hs, 'anchor not found: hack-shelf cache key'
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in hs, 'hack shelf must build DOM with h(), never ' + _api
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', hs, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in hack shelf (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/hack-shelf.html', hs)

# ---------------------------------------------------------------- Asana Rounds
# Drive-native and built like Hack Shelf, in its own block. It brings its own merge (ticks and
# unticks combine cell by cell), so the store must be opened with it.
ar = rd('site/asana-rounds.html')
ar = with_nav(ar, '<body>\n<main id="app">')
ar = rep(ar, '<title>Asana Rounds</title>',
         '<title>Asana Rounds</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
assert "file:'asana-rounds.json'" in ar, 'anchor not found: asana-rounds Drive store'
assert "cacheKey:'asanarounds.doc'" in ar, 'anchor not found: asana-rounds cache key'
assert 'merge:mergeDocs' in ar, 'asana rounds must open its store with its own cell-by-cell merge'
assert 'window.APPNAV_GUARD=' in ar, 'asana rounds must ask the strip to check before leaving a running hold timer'
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in ar, 'asana rounds must build DOM with h(), never ' + _api
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', ar, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in asana rounds (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/asana-rounds.html', ar)

# ---------------------------------------------------------------- Shoebox
# A file manager over the whole of Google Drive. It has its own sign-in (the full-Drive scope, with the
# token under its own key) and calls the Drive API itself, so only config.js is injected: drive-sync.js
# would sign it in with the other pages' narrow scope. Deleting must only ever move things to Drive's
# Trash, so the build refuses a DELETE request or an Empty Trash call anywhere in the page.
sx = rd('site/shoebox.html')
sx = with_nav(sx, '<body data-auth="out">')
sx = rep(sx, '<title>Shoebox</title>', '<title>Shoebox</title>\n<script src="config.js"></script>')
assert "SCOPE='https://www.googleapis.com/auth/drive';" in sx, 'anchor not found: shoebox full-Drive scope'
assert "TOKEN_KEY='shoebox.token';" in sx, 'anchor not found: shoebox token key'
assert 'drive-sync.js' not in sx and 'drivesync' not in sx, 'shoebox must not share the other pages\' sign-in'
assert not re.search(r'''['"]DELETE['"]''', sx), 'shoebox must never send DELETE: deleting only moves things to Trash'
assert 'emptyTrash' not in sx, 'shoebox must never empty Drive\'s Trash'
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in sx, 'shoebox must build DOM with h(), never ' + _api
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', sx, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in shoebox (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/shoebox.html', sx)

# ---------------------------------------------------------------- Drop Tray
# A clipboard shared by your devices. Drive-native and built like Hack Shelf, in its own block: the
# store must keep its quick poll and its 60-day tombstones, the page shows text you pasted (so every
# markup-string API is refused), and it keeps files in Drive, which it may only ever move to the
# Trash, so a DELETE request or an Empty Trash call is refused as in Shoebox.
dt = rd('site/drop-tray.html')
dt = with_nav(dt, '<body>\n<main id="app">')
dt = rep(dt, '<title>Drop Tray</title>',
         '<title>Drop Tray</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
assert "file:'drop-tray.json'" in dt, 'anchor not found: drop-tray Drive store'
assert "cacheKey:'droptray.doc'" in dt, 'anchor not found: drop-tray cache key'
assert 'pollMs:8000' in dt and 'tombstoneDays:60' in dt, 'drop tray must poll every 8 s and keep tombstones for 60 days'
assert not re.search(r"""['"]DELETE['"]""", dt), 'drop tray must never send DELETE: files only go to the Trash'
assert 'emptyTrash' not in dt, 'drop tray must never empty Drive\'s Trash'
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in dt, 'drop tray must build DOM with h(), never ' + _api
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', dt, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in drop tray (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/drop-tray.html', dt)

# ---------------------------------------------------------------- Sign Desk
# Signing a PDF or a photo anywhere. The signer is Home Hub's web/sign.js, kept here unchanged as docs/sign.js
# (not built: copy it across when Home Hub's changes); the source loads it as ../docs/sign.js so it opens
# straight from the filesystem. Built like Drop Tray: the page shows names you chose, so every markup-string
# API is refused, and it keeps signed copies in Drive, so no DELETE request and no Empty Trash.
sd = rd('site/sign-desk.html')
sd = with_nav(sd, '<body>\n<main id="app">')
sd = rep(sd, '<title>Sign Desk</title>',
         '<title>Sign Desk</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
sd = rep(sd, '<script src="../docs/sign.js"></script>', '<script src="sign.js"></script>')
assert "file:'sign-desk.json'" in sd, 'anchor not found: sign-desk Drive store'
assert "cacheKey:'signdesk.doc'" in sd, 'anchor not found: sign-desk cache key'
assert 'HubSign.setup(' in sd and "keys:'signdesk.'" in sd, 'sign desk must set the signer up with its own store and keys'
assert not re.search(r"""['"]DELETE['"]""", sd), 'sign desk must never send DELETE'
assert 'emptyTrash' not in sd, 'sign desk must never empty Drive\'s Trash'
_sj = rd('docs/sign.js')
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in sd, 'sign desk must build DOM with h(), never ' + _api
    assert _api not in _sj, 'docs/sign.js must build DOM with createElement, never ' + _api
assert 'window.HubSign={open:open,isOpen:isOpen,setup:setup};' in _sj, 'docs/sign.js is not a signer HubSign.setup can set up'
_hh = os.path.join(os.path.dirname(ROOT), 'home-hub', 'web', 'sign.js')
if os.path.isfile(_hh):
    assert open(_hh, encoding='utf-8').read() == _sj, 'docs/sign.js differs from Home Hub\'s web/sign.js: copy it across'
else:
    print('SKIPPED: docs/sign.js was not compared with Home Hub\'s (../home-hub is not beside this repo)')
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', sd, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in sign desk (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/sign-desk.html', sd)

# ---------------------------------------------------------------- Order Again
# Restaurants and the dish worth ordering again at each. Drive-native and built like Drop Tray: it shows names you
# typed, so every markup-string API is refused, and it keeps dish photos in Drive, which it may only ever move to
# the Trash, so a DELETE request or an Empty Trash call is refused too.
oa = rd('site/order-again.html')
oa = with_nav(oa, '<body>\n<main id="app">')
oa = rep(oa, '<title>Order Again</title>',
         '<title>Order Again</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
assert "file:'order-again.json'" in oa, 'anchor not found: order-again Drive store'
assert "cacheKey:'orderagain.doc'" in oa, 'anchor not found: order-again cache key'
assert "FOLDER='Order Again'" in oa, 'order again must keep its photos in Personal Apps/Order Again'
assert not re.search(r"""['"]DELETE['"]""", oa), 'order again must never send DELETE: photos only go to the Trash'
assert 'emptyTrash' not in oa, 'order again must never empty Drive\'s Trash'
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in oa, 'order again must build DOM with h(), never ' + _api
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', oa, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in order again (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/order-again.html', oa)

# ---------------------------------------------------------------- Time Took
# How long things take, with the details that explain it, timers that ring a little before the usual time, and
# trips timed leg by leg. Drive-native and built like Order Again, minus the photos: one JSON file, nothing beside it.
tt = rd('site/time-took.html')
tt = with_nav(tt, '<body>\n<main id="app">')
tt = rep(tt, '<title>Time Took</title>',
         '<title>Time Took</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
assert "file:'time-took.json'" in tt, 'anchor not found: time-took Drive store'
assert "cacheKey:'timetook.doc'" in tt, 'anchor not found: time-took cache key'
assert 'DriveStore.files' not in tt and not re.search(r"""['"]DELETE['"]""", tt), 'time took keeps no files and deletes nothing in Drive'
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in tt, 'time took must build DOM with h(), never ' + _api
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', tt, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in time took (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/time-took.html', tt)

# ---------------------------------------------------------------- Health Record
# Test results over time. Drive-native and built like Order Again (report files beside the JSON). It also writes the next
# test dates into Event Log's file, through Event Log's own code and with its own copy, as Home does.
hr = rd('site/health-record.html')
hr = with_nav(hr, '<body>\n<main id="app">')
hr = rep(hr, '<title>Health Record</title>',
         '<title>Health Record</title>\n<script src="config.js"></script>\n<script src="drive-sync.js"></script>')
hr = rep(hr, '<script src="../docs/event-core.js"></script>', '<script src="event-core.js"></script>')
assert "file:'health-record.json',cacheKey:'health.doc'" in hr, 'anchor not found: health-record Drive store'
assert "file:'event-log.json',cacheKey:'health.eventlog'" in hr, "health record must open Event Log's file with its own cache key"
assert not re.search(r"""['"]DELETE['"]""", hr) and 'files.trash' not in hr, 'health record removes no file from Drive'
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in hr, 'health record must build DOM with h(), never ' + _api
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', hr, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in health record (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/health-record.html', hr)

# ---------------------------------------------------------------- Steady Pace
# A page to read, not an app: no Drive, no sign-in, so no config.js or drive-sync.js, and it is linked from Home's
# Career list rather than from the cards and the strip. The repo is public and the address carries a real name, so
# it must stay out of search results (tools/check-steady-pace.py also searches it for names).
sp = rd('site/steady-pace.html')
sp = with_nav(sp, '<body>\n<main id="app">')
assert '<meta name="robots" content="noindex">' in sp, 'steady pace must ask search engines not to list it'
assert 'drive-sync.js' not in sp, 'steady pace stores nothing, so it must not load the Drive code'
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in sp, 'steady pace must build DOM with h(), never ' + _api
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', sp, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in steady pace (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/steady-pace.html', sp)

# ---------------------------------------------------------------- Flow Lens
# A tool, not an app: it draws Mermaid flowcharts and sequences, numbers the arrows and traces paths, keeping only its settings and
# the last diagram in this browser, so no Drive code. Mermaid itself is vendored (docs/vendor, see its README.txt), so
# the built page also works offline, opened straight from disk. Linked from Home's Career list, like Steady Pace.
fl = rd('site/flow-lens.html')
fl = with_nav(fl, '<body>\n<div id="app">')
fl = rep(fl, '<script src="../docs/vendor/mermaid@12.4.1/mermaid.min.js"></script>', '<script src="vendor/mermaid@12.4.1/mermaid.min.js"></script>')
assert os.path.isfile(os.path.join(DOCS, 'vendor', 'mermaid@12.4.1', 'mermaid.min.js')), 'docs/vendor/mermaid@12.4.1/mermaid.min.js is missing (see docs/vendor/README.txt)'
assert '<meta name="robots" content="noindex">' in fl, 'flow lens must ask search engines not to list it'
assert 'drive-sync.js' not in fl, 'flow lens stores nothing in Drive, so it must not load the Drive code'
assert sorted(re.findall(r'<script src="([^"]+)"', fl)) == ['app-nav.js', 'vendor/mermaid@12.4.1/mermaid.min.js'], 'flow lens must load only local scripts (no CDN), so it works offline'
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in fl, 'flow lens must build DOM with h()/createElementNS, never ' + _api
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', fl, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in flow lens (the later one silently wins): ' + ', '.join(_dupes)
wr('docs/flow-lens.html', fl)

# ---------------------------------------------------------------- launcher
# docs/index.html is written by hand; in a browser tab every app and game it links to opens in a new tab, so the
# launcher stays open (in the installed app, app-nav.js opens them in the same window instead, so Back works)
_idx = rd('docs/index.html')
_links = re.findall(r'<a\b[^>]*\bhref="[^"#]*\.html"[^>]*>', _idx)
assert len(_links) >= 19, 'launcher: expected the fourteen apps and five games, found %d page links' % len(_links)
_all_links = [a for a in re.findall(r'<a\b[^>]*\bhref="[^"]*"[^>]*>', _idx) if not re.search(r'href="#', a)]
_same_tab = [a for a in _all_links if 'target="_blank"' not in a or 'rel="noopener"' not in a]
assert not _same_tab, 'launcher links must open in a new tab (target="_blank" rel="noopener"): ' + ', '.join(re.search(r'href="([^"]*)"', a).group(1) for a in _same_tab)
# the Today list shows text you typed, so the launcher is held to the same rules as Hack Shelf
assert '<link rel="manifest" href="manifest.webmanifest">' in _idx, 'launcher must link docs/manifest.webmanifest (it is what makes the site installable)'
assert os.path.isfile(os.path.join(DOCS, 'manifest.webmanifest')), 'docs/manifest.webmanifest is missing'
for _ic in json.load(open(os.path.join(DOCS, 'manifest.webmanifest'), encoding='utf-8'))['icons']:
    assert os.path.isfile(os.path.join(DOCS, *_ic['src'].split('/'))), 'manifest icon missing (run tools/make-icons.py): ' + _ic['src']
assert "navigator.serviceWorker.register('sw.js')" in _idx, 'launcher must register sw.js'
assert "DriveStore.open({file:'home.json'" in _idx, "anchor not found: launcher's home.json Drive store"
# Home shows what is due in Event Log: the same file and rules, but its own copy in the browser, never Event Log's
assert "DriveStore.open({file:'event-log.json',cacheKey:'home.eventlog'" in _idx, "launcher: Event Log's file must be opened with Home's own cache key"
assert "['eventlog.doc','health.eventlog'].forEach" in _idx and "['home.eventlog','health.eventlog'].forEach" in rd('docs/event-log.html') and "['eventlog.doc','home.eventlog'].forEach" in rd('docs/health-record.html'), 'Home, Event Log and Health Record must follow each other\'s copy'
for _f in ('docs/index.html', 'docs/event-log.html', 'docs/health-record.html'):
    assert rd(_f).count('<script src="event-core.js"></script>') == 1, _f + ' must load event-core.js once'
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in _idx, 'launcher must build DOM with createElement/textContent, never ' + _api
_decls = re.findall(r'^  function ([A-Za-z_$][\w$]*)\s*\(', _idx, re.M)
_dupes = sorted({n for n in _decls if _decls.count(n) > 1})
assert not _dupes, 'duplicate function declarations in the launcher (the later one silently wins): ' + ', '.join(_dupes)

# ---------------------------------------------------------------- the strip (docs/app-nav.js)
# One list of pages lives in app-nav.js; it must be Home's fourteen cards, in the same order, with the same names and icons.
_nav = rd('docs/app-nav.js')
_nav_pages = re.findall(r"\{ file: '([^']+)', name: '([^']+)', short: '[^']+', icon: '([^']+)' \}", _nav)
_cards = re.findall(CARD_RE, _idx)
assert len(_cards) == 14 and len(TAB_EMOJI) == 14, 'expected fourteen app cards on Home (found %d)' % len(_cards)
for _f, _i, _n in _cards:
    _pg = rd('docs/' + _f)
    _icons = re.findall(r'<link rel="(?:shortcut )?icon"[^>]*>', _pg)
    assert _icons == [tab_icon(_i)], 'docs/%s must have exactly one tab icon, its Home emoji %s (found %s)' % (_f, _i, [x[:90] for x in _icons])
    assert _pg.index(_icons[0]) < _pg.index('</head>') < _pg.index('<body'), 'docs/%s: the tab icon must be in <head>' % _f
assert _nav_pages == [(f, n, i) for f, i, n in _cards], "app-nav.js pages must match Home's cards (file, order, name, icon):\n  strip: %s\n  Home:  %s" % (_nav_pages, [(f, n, i) for f, i, n in _cards])
for _api in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
    assert _api not in _nav, 'app-nav.js must build the strip with createElement/textContent, never ' + _api
for _f in [f for f, _, _ in _nav_pages] + ['index.html']:
    _pg = rd('docs/' + _f)
    assert _pg.count(NAV) == 1, 'docs/%s must load app-nav.js exactly once (found %d)' % (_f, _pg.count(NAV))
    assert re.search(r'<body[^>]*>\n' + re.escape(NAV), _pg), 'docs/%s must load app-nav.js right after <body>' % _f
assert "navigator.serviceWorker.register('sw.js')" in _nav, 'app-nav.js must register sw.js on every page (the offline cache)'

# ---------------------------------------------------------------- the offline cache (docs/sw.js)
# What the worker fetches when it installs: every name must exist, and every app on the strip must be in it, or the
# installed app could not open that app with no signal until it had been opened once online.
_sw = rd('docs/sw.js')
_m = re.search(r'var PRECACHE = \[(.*?)\];', _sw, re.S)
assert _m, 'anchor not found: PRECACHE in sw.js'
_pre = re.findall(r"'([^']+)'", _m.group(1))
for _u in _pre:
    if _u != './':
        assert os.path.isfile(os.path.join(DOCS, *_u.split('/'))), 'sw.js PRECACHE names a missing file: ' + _u
_missing = [f for f, _, _ in _nav_pages if f not in _pre] + [f for f in ('./', 'index.html', 'app-nav.js', 'drive-sync.js', 'config.js', 'event-core.js') if f not in _pre]
assert not _missing, 'sw.js PRECACHE must include every app and the shared files: missing ' + ', '.join(_missing)
assert "url.origin !== self.location.origin" in _sw, 'sw.js must leave other sites (Google sign-in, Drive) alone'

# ---------------------------------------------------------------- starter data
docs = []
for f in sorted(glob.glob(os.path.join(ROOT, 'seed', 'export', 'keycap', 'shortcuts', '*.json'))):
    j = json.load(open(f, encoding='utf-8'))
    d = j.get('data') if isinstance(j, dict) and isinstance(j.get('data'), dict) else j
    if d and d.get('id') and d.get('keys'):
        docs.append(d)
docs.sort(key=lambda d: d.get('order', 0))
if docs:
    with open(os.path.join(DOCS, 'data', 'keycap-atlas.json'), 'w', encoding='utf-8') as f:
        json.dump({'format': 'keycap-atlas', 'v': 1, 'shortcuts': docs}, f, ensure_ascii=False)
    print('built docs/: keycap-atlas, strongroom, dumbbell-dojo, tally-board, spine-bell, event-log, hack-shelf, asana-rounds, shoebox, drop-tray, sign-desk, order-again, time-took, health-record, data/keycap-atlas.json (%d shortcuts)' % len(docs))
else:
    print('built docs/: keycap-atlas, strongroom, dumbbell-dojo, tally-board, spine-bell, event-log, hack-shelf, asana-rounds, shoebox, drop-tray, sign-desk, order-again, time-took, health-record (seed/export absent, data/keycap-atlas.json kept as is)')
