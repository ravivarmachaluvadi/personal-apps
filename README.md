# Personal Apps

Fourteen single-file web apps that keep everything in **your own Google Drive**, not in any app's database. Thirteen
of them store their data as one JSON file each (Drop Tray also keeps the pictures and files you send through it,
Sign Desk the signed copies you choose to keep, Order Again the dish photos and Health Record the lab reports you
attach, as ordinary files beside its JSON file); the fourteenth,
**Shoebox**, is a calmer way to look after the photos and PDFs already in your Drive. Open them from a laptop or a phone, sign in with Google once per device, and every device sees the
same data. The **Continue with Google** button sits in the header of every page; until you tap it on a device,
that device keeps its data only in its own browser (the header then says *changes waiting*).

| App | Page | Drive file (in `My Drive/Personal Apps`) |
|---|---|---|
| Keycap Atlas | `docs/keycap-atlas.html` | `keycap-atlas.json` — shortcuts and commands, by app and OS |
| Strongroom | `docs/strongroom.html` | `strongroom-vault.json` — password vault, ciphertext only |
| Dumbbell Dojo | `docs/dumbbell-dojo.html` | `dumbbell-dojo.json` — ticks (timestamps), weight logs, sets, plan choice, My setup (body switches, missing machines), day edits, check-ins, your notes on exercises, links; also ticks one activity in `tally-board.json` |
| Tally Board | `docs/tally-board.html` | `tally-board.json` — activities, session log, plans, milestones, notes |
| Spine Bell | `docs/spine-bell.html` | `spine-bell.json` — per-device counters and the daily diary |
| Event Log | `docs/event-log.html` | `event-log.json` — event types, one-off and repeating events, settings |
| Hack Shelf | `docs/hack-shelf.html` | `hack-shelf.json` — entries (write-up, code, fields, tags), topics, usage, settings |
| Asana Rounds | `docs/asana-rounds.html` | `asana-rounds.json` — the routine, and each day's morning and evening ticks |
| Shoebox | `docs/shoebox.html` | none — it works on your Drive's own files and folders ([details](#shoebox-your-photos-and-papers-in-drive)) |
| Drop Tray | `docs/drop-tray.html` | `drop-tray.json` — text you sent between devices; pictures and files in `Drop Tray/` ([details](#drop-tray-one-clipboard-for-all-your-devices)) |
| Sign Desk | `docs/sign-desk.html` | `sign-desk.json` — your named signatures and initials, and the clear-after setting; signed copies you keep in `Sign Desk/` ([details](#sign-desk-sign-a-pdf-or-a-photo-anywhere)) |
| Order Again | `docs/order-again.html` | `order-again.json` — restaurants, the dishes tried at each and how they were; dish photos in `Order Again/` ([details](#order-again-the-dish-worth-ordering-again)) |
| Time Took | `docs/time-took.html` | `time-took.json` — activities and every timing of them: details, trip legs, running timers ([details](#time-took-how-long-things-take)) |
| Health Record | `docs/health-record.html` | `health-record.json` — tests, and each report's date, lab, results and ranges; attached reports in `Health Record/`; also puts the next test dates in `event-log.json` ([details](#health-record-test-results-over-time)) |

`docs/index.html` is the **Home** page: today's to-dos (`home.json`), then a launcher for all fourteen apps, the
Learning Hub, career links, the tools that run only on this laptop, and the games. In a browser tab every link
opens in a new tab, so Home stays open (the build checks every link). It can be installed on a phone as an app;
see [Home](#home-todays-to-dos-and-every-link). Every page, Home included, has a strip across the top with Home,
the apps used most and the rest under **More**; see [Moving between apps](#moving-between-apps-the-strip-home-and-back). `docs/drive-sync.js` is the shared storage layer; `docs/config.js`
holds the one setting you must fill in (the Google OAuth client ID).

## How the storage works

- Each page keeps one JSON document: `{ v, items: { id: { ..., updatedAt } } }`.
- The browser caches the document in `localStorage` and remembers whether it has unsaved changes, so pages open
  instantly and work offline. Nothing is lost if you are signed out; it is uploaded on the next sign-in.
- The pages themselves open with no signal too, once a device has opened the site online: `docs/sw.js` keeps a
  copy of every page (see [Opening with no signal](#opening-with-no-signal)).
- A change is uploaded about 1.5 s after you make it. Before uploading, the page checks whether the Drive file
  changed since it last looked; if so it merges first (newest `updatedAt` wins per item, deletions are
  tombstones) and then writes. Other devices pick changes up within about 90 s, or immediately when the page is
  reopened or brought back to the foreground.
- Access uses the `drive.file` scope, which only lets the pages see files they created themselves. Shoebox is
  the exception: it has its own sign-in with access to the whole Drive (see its section).
- The vault file contains only AES-256-GCM ciphertext plus the salt used to stretch the master password.
  The master password never leaves the browser. There is no reset.

## Setup status (done on 2026-09-06)

- Hosted at https://ravivarmachaluvadi.github.io/personal-apps/ from the GitHub repo `ravivarmachaluvadi/personal-apps`
  (Pages serves `docs/` on `main`). Deploy = commit and `git push origin main`.
- Google Cloud project `personal-apps-507811` ("Personal Apps"): Drive API enabled, OAuth consent screen External,
  test user = your Gmail, Web client "Personal Apps site" with origins `https://ravivarmachaluvadi.github.io` and
  `http://localhost:8000`. The client ID is in `docs/config.js`; it is public by design and only works from those
  origins. Manage it at https://console.cloud.google.com/auth/overview?project=personal-apps-507811.
- Local testing: `python -m http.server 8000 --directory docs`, then http://localhost:8000/.

If sign-in ever stops working: check the Audience page of that console project (publishing status and test users)
and that the origin you are using is listed on the client.

### 3. First run

- **Keycap Atlas**: press *Load the starter set* to add the 250 shortcuts and the `caffeinate` commands, or import
  `seed/shortcuts.json`.
- **Strongroom**: choose a master password, then Settings → Import a file → `vault-import.csv` (delete the CSV
  and the source PDF afterwards).
- **Dumbbell Dojo**: Guide tab → *Import a backup* if you exported data from the old page; otherwise just start.

On a phone: open the site, sign in, and use *Install app* (see [Home](#home-todays-to-dos-and-every-link)).

## Home: today's to-dos and every link

`docs/index.html`, hand-written (the build only checks it). Top to bottom:

| Section | What it holds |
|---|---|
| Today | The to-do list: add (with an optional due date), tick, untick, delete with *Undo*, and *Paste a list* (one to-do per line; `-`, `*`, `1.` and `[ ]` bullets are dropped). Below it, *From Event Log*: what is overdue, due today or due in the next seven days |
| Apps | The fourteen app cards; on a phone (560 px or narrower) two columns, icon and name only |
| Learning | The Learning Hub on GitHub Pages and its seven tools |
| Career | Portfolio, the Java practice website (Code Viewer's website copy on the Learning Hub) and the `java-interview-practice` repo |
| On this laptop | Code Viewer (`127.0.0.1:8025`), Java Concurrency Learning Tool (`127.0.0.1:8028`), Home Hub (`localhost:8765`); each starts from its Desktop icon and works only while running |
| Games | The five games |

### The to-do list

- One Drive file, `home.json`, opened with `DriveStore.open` and the default merge (newest `updatedAt` per item
  wins; a delete is a tombstone). The browser cache key is `drivesync.home.json`.
- An item is `{text, due, done, doneDay, createdAt, updatedAt}`; `due` and `doneDay` are local `YYYY-MM-DD`
  dates or `''`.
- Open items sort by due date, undated last, so overdue ones come first and show their date in red. Due today
  says *today*, due tomorrow says *tomorrow*.
- A ticked item shows under *Done today* on the day it was ticked. From the next day it is no longer shown,
  but it stays in the file. A page left open past midnight moves to the new day by itself.
- Typed text reaches the page only through `textContent`; the build refuses every markup-string API in this
  page, as it does for Hack Shelf.

### From Event Log

Dates planned in [Event Log](#event-log-plan-tick-archive-look-up) show here too, so nobody has to open that page to
find out what is due.

| On Home | How it works |
|---|---|
| What is listed | Everything overdue, due today, and due in the next seven days, in date order; one line under it names what comes after that |
| A repeat | At most two lines: its last missed date (*and 9 earlier*) and its next one, so a daily habit does not fill the list. Missed dates before the last one you ticked are not shown |
| The tick | Marks it done in Event Log, with *Undo* for eight seconds. Later: Event Log → History → *Reopen* |
| The title | Opens Event Log on that date (`event-log.html#ev=<id>`) |
| Nothing planned | One line saying what would show here, and a link to add a date (`event-log.html#add`) |

- The rules are Event Log's own: both pages load `docs/event-core.js`, so they cannot disagree on what is overdue.
- Home opens `event-log.json` with a cache key of its own (`home.eventlog`) and never writes Event Log's
  (`eventlog.doc`): two open pages writing one copy would lose changes. Instead each page looks into the other's copy
  when it opens, when it comes back into view and as soon as that copy changes, and takes what is newer
  (`EventCore.follow`). So a tick shows on the other page at once, also when signed out.
- Reading writes nothing to Drive, and no `event-log.json` is made for someone who never used Event Log.
- The dates of a repeat are records made half a year ahead. If Event Log was not opened for so long that they ran out,
  Home makes the next ones itself.

### Install on a phone

1. Open https://ravivarmachaluvadi.github.io/personal-apps/ in Chrome and tap **Continue with Google** once.
2. Chrome menu (⋮) → **Install app** (or **Add to Home screen**). On an iPhone or iPad: Share → **Add to Home
   Screen**.
3. It opens full-screen from its own icon. Inside the installed app, Home's cards and the strip open each app in
   the same window, so the phone's Back gesture works and you stay in the app (see
   [Moving between apps](#moving-between-apps-the-strip-home-and-back)). Learning Hub, portfolio and the laptop
   tools still open outside it.

What makes it installable: `docs/manifest.webmanifest` (name *Personal Apps*, short name *Home*, standalone),
the icons in `docs/icons/` (192, 512 and a maskable 512, drawn by `python tools/make-icons.py`), and Home
registering `docs/sw.js` (every page registers it too, through `app-nav.js`). Once installed, Home hides its
*Install it on a phone* card: `app-nav.js` marks `<html data-installed>` in the installed app.

### Testing

`python tools/check-launcher.py` (a few seconds, headless Chrome, signed out, every outside request blocked)
runs the to-do list on a fixed date (2026-11-06): order, overdue, markup shown as text, tick and untick, delete
and Undo, paste, reload, and the next day. It also checks every same-site link answers 200, that the external
links are exactly the planned ones, the manifest and its icons, the service worker, and layout at 390 and
1280 px in light and dark. `LAUNCHER_SHOTS=<folder>` saves a screenshot of each layout. The *From Event Log* list is
checked by `tools/check-event-log.py`.

## Moving between apps: the strip, Home and Back

Every page (Home and the fourteen apps) starts with a strip: **Home**, the eight apps used most, then **More**, a
button that opens the other six and **Games** (Home's Games section). Home's cards and the strip share one order, the
apps most used first, going by when each last saved something to Drive (checked 27 Dec 2026):

| Place | Apps |
|---|---|
| In the strip | Dumbbell Dojo, Asana Rounds, Spine Bell, Time Took, Event Log, Order Again, Strongroom, Drop Tray |
| Under More | Health Record (new on 27 Dec 2026), Hack Shelf, Sign Desk, Shoebox (it keeps no file of its own, so it cannot be dated), Tally Board, Keycap Atlas, Games |

An app from under More joins the strip while you are on it. The list under More shows full names in two columns; it
closes with Esc, a tap anywhere else, or when the keyboard moves on. It is `docs/app-nav.js`, one shared file, loaded right after `<body>` (the build
adds the tag to every app page; Home has it by hand), so it is in place before the page's own content and nothing
jumps. It stays stuck to the top while you scroll.

| Where | What happens |
|---|---|
| Laptop, wide window | Icon and short name for every item in the strip; the current page is shaded with an accent underline |
| Phone, narrow window | Icons only (the current page keeps its name); Home stays pinned on the left and More on the right, and what is between them scrolls sideways; the current page is scrolled into view |
| An app, browser tab | Strip links open in the same tab; Ctrl+click or middle-click opens a new one. Tapping the current page scrolls back to the top |
| Home, browser tab | Strip links open new tabs, like Home's cards, so Home stays open |
| Installed app (phone or laptop) | Home's own links and the strip open in the same window, so the phone's Back works. A **‹ Back** arrow appears at the left of the strip when there is a page to go back to (`navigation.canGoBack`); a browser tab has its own Back, so it never shows there |

**Saving before leaving.** A plain click on a strip link (or on a Home link in the installed app) first calls
`DriveStore.flushAll(2500)` in `drive-sync.js`, which saves every store with a change waiting at once instead of
after the usual 1.5 s pause, then navigates. Signed out there is nothing to send, so it goes straight away. The
phone's own Back gesture cannot wait: a change made in the last moment before it stays on the device and goes up
the next time that app opens, as when a tab is closed.

**Asking before leaving a running timer.** A page may define `window.APPNAV_GUARD`, a function that returns a
sentence while leaving would cost something, or nothing. When it returns one, the strip and the Back arrow first
show **Leave this page?** with that sentence and three buttons: **Stay** (already chosen, so Enter, Esc or a tap
outside keep you there), **Open in a new tab** (browser tab only; in the installed app a new tab would drop you
out of it) and **Leave anyway**. Ctrl+click never asks, because it keeps the page open. Two pages use it for a timer (Time Took and Health Record use
it for a form with something typed and not saved, or a file still on its way to Drive):

| Page | Asks while | What it says leaving costs |
|---|---|---|
| Spine Bell | a work block, break or timer is running (not paused) | Nothing can ring while you are away. The run is saved, so the time keeps counting, and on return a block that ended says *Timer ended while this page was closed* (it does not ring then) |
| Asana Rounds | the hold timer is running (not paused) | Nothing can ring while you are away. The hold is kept in this browser (`asanarounds.hold`), so the countdown keeps going and is there on return; a hold that ended meanwhile shows *Time up*. A paused hold is kept as it is, so leaving it asks nothing |

The phone's own Back gesture does not ask; only the strip and the Back arrow do.

**Keys on the laptop.** **Alt+0** is Home and **Alt+1** to **Alt+9** the first nine apps, in the strip's order
(Dumbbell Dojo is Alt+1, and Alt+9 is the first one under More); each item's tooltip names its key. A key does what a plain click on that strip item
does, so a running timer still asks first and a waiting change is still saved; on Home in a browser tab it opens a
new tab, like Home's links. The keys do nothing while you type in a box, while a dialog is open (Keycap Atlas's
drill, Flow Lens's pop-ups), with Ctrl, Shift or Cmd held (Ctrl+Alt is AltGr on some keyboards), or when the page
has already used the key itself. They match the key's position (`e.code`), so a Mac's Option characters do not
matter.

**Worth knowing.** Leaving Strongroom locks the vault. An upload still running in Drop Tray or Shoebox is cut off
if you switch away. The games keep their full screen and have no strip.

**One list.** The fourteen apps (file, name, icon) live in `app-nav.js`'s `PAGES`, and `SHOWN` says how many are in the
strip; the build refuses to ship it if it
differs from Home's cards in file, order, name or icon, so adding an app means adding it in both places.

**Tab icons.** Each app's browser tab shows the same emoji as its card on Home (🧘 Asana Rounds, 🔔 Spine Bell
and so on). `tools/build-site.py` writes it into the page's `<head>` as a tiny SVG in a `data:` URL, drawn by the
device's own emoji font, so there is no image file to keep, fetch or cache, and it shows offline too. It goes at
the end of the first `<head>`, not after the `<title>`: Tally Board keeps its `<title>` in the body, and Chrome
takes a tab icon only from `<head>`. Until 12 Dec 2026 only Home, Steady Pace and Flow Lens had one; every other
tab showed the browser's blank page. The build refuses a page whose icon is missing or differs from its Home
emoji, and `check-nav.py` draws each one at tab size.

**Fitting into every page.** Every class the strip uses starts with `appnav-`, because pages have their own
short class names (Dumbbell Dojo's `.more` put a dashed border and 18 px on the strip before that). The strip
cancels any padding the page gives `<body>` (Dumbbell Dojo has 16 px) so it runs edge to edge; it re-measures
after the page has parsed, because the older pages set that padding below the strip's script. It publishes its
height as `--appnav-h` on `<html>`, and the pages' own sticky panels (Keycap Atlas, Strongroom and Shoebox rails,
Hack Shelf's topic list and toolbar) sit at `calc(var(--appnav-h,0px) + …)` so they stop below it.

**Testing.** `python tools/check-nav.py` (about 40 seconds, headless Chrome; `--only=links`, `layout`, `more`, `tabs`,
`installed`, `guard` or `keys` runs one part, so parts can run side by side) opens all fourteen pages at 390 and
1280 px in light and dark: one strip, first in `<body>`, edge to edge, the same boxes and fonts as on Home (any
page CSS that leaks in shows up), Home's order and icons, the current page marked, no sideways page scroll,
36 px tap targets, 4.5:1 contrast, names at 1280 px, the current app in view at 390 px, More always on screen, and nothing of the page
sticking underneath it. More opens inside the window, holds exactly the apps that are not in the strip, and closes in each
of the ways above. Then same-tab and Ctrl+click, Home's new tabs, and the installed app: same window, Back
appearing and working. Chrome cannot fake `display-mode: standalone` (CDP ignores it), so the checker sets
`window.APPNAV_TEST_INSTALLED` before the page loads; nothing is stored, so it cannot stick in a real browser.
Those installed-app checks run with Chrome's back/forward cache switched on (Playwright turns it off by default):
on a phone, Back brings a page back from that cache exactly as it was left, and an early version of the strip
stopped responding after that. The checker confirms the page really came from the cache before testing it.
Before leaving a running timer, in both themes at both widths: Asana Rounds and Spine Bell ask instead of leaving;
the question fits, reads at 4.5:1 and has Stay chosen; Esc, Stay and Open in a new tab keep the timer running;
Ctrl+click does not ask; Leave anyway goes; and what each says is checked against what really happens on return
(Asana's countdown gone, Spine Bell's block still counting). Installed, Back asks too, with no new-tab button.
Asana Rounds' hold is checked to still be running on return, and a paused one to leave without asking. The keys:
Alt+0 and Alt+1..9 in strip order with their tooltips, same tab from an app and a new tab from Home, nothing while
typing, with Ctrl or Shift, with a dialog open or when the page used the key, and the question with a timer
running. Home's install card shows in a browser tab and is hidden in the installed app.
Finally, with the fake Google Drive from `check-drop-tray.py`, a change made just before tapping Home must be in
Drive before Home opens. `NAV_SHOTS=<folder>` saves a screenshot of every page.

## Opening with no signal

The apps keep their data in the browser and upload it on the next sign-in, and since Dec 2026 the pages themselves
open with no signal too (a gym basement, a bus), on any device that has opened the site online once.
`docs/sw.js` does it; every page registers it through `app-nav.js` once the page has loaded.

| What | How |
|---|---|
| Saved in advance | When the worker installs: Home, the fourteen apps, Steady Pace, Flow Lens, `app-nav.js`, `drive-sync.js`, `config.js`, `event-core.js`, `sign.js`, the manifest, the icons and the Keycap Atlas starter set (`PRECACHE`; the build checks every name exists and every app is in it) |
| Saved on first use | Anything else on the site (Flow Lens's 5 MB Mermaid, the games), the first time it is opened online |
| Online | Network first: you always get the newest version, and the saved copy is refreshed with it |
| No answer | The saved copy, if the network fails or says nothing for 4 seconds; that slow answer still refreshes the copy when it comes. For 30 seconds after, a page's scripts and files take the saved copy at once, so they do not each wait 4 seconds again; opening a page always tries the network first |
| Never saved | A page never opened on this device and not saved in advance shows *No connection*, with a link Home |
| Other sites | Never touched: Google sign-in, the Drive API and fonts go out exactly as before |

Sign-in and Shoebox need the network by nature; with no signal every other app works on its browser copy and shows
*changes waiting* until it can upload. Changing `sw.js` (any byte) makes browsers install it again, which saves
the `PRECACHE` list afresh; a new cache name (`CACHE`) also deletes the old copies.

**Testing.** `python tools/check-offline.py` (about 20 seconds) serves a copy of `docs/` it can switch off: opened
once online, then with the server off, Home, every app, Steady Pace and Flow Lens must open with their strip and
the same title, with no page error; a to-do added with no signal must survive a reload; a never-opened game must
show *No connection*; with the server back and a page changed on it, the changed page must open (and become the
saved copy); and with a server that answers only after 15 seconds, a page must still open within 6. Run against
the old worker (no fetch handler) it fails 6 of 9 checks.

## Steady Pace: a page to read

`docs/steady-pace.html`, built from `site/steady-pace.html`, is linked from Home's Career list. It shows what an
engineering day really looks like, with sources, then has daily targets, a guilt check, and 73 copy-ready phrases
for 28 situations with managers, leads, peers and clients.

It is a page to read, not an app: no sign-in, no Drive file, and nothing stored except its own light/dark choice
(the switch at the top right, key `steadypace.theme`). It has the strip, but it is not one of Home's cards.

The repo is public and the address carries a real name, so the page has `noindex` and names no person or company.
`noindex` only keeps it out of search results: anyone with the link can read it.

Phrases and guilt pairs are the `GROUPS` and `PAIRS` arrays at the top of the page's script. To check it:
`python tools/check-steady-pace.py`. `PACE_SHOTS=<folder>` saves a screenshot of each layout.

## Flow Lens: Mermaid flowcharts and sequence diagrams you can trace

`docs/flow-lens.html`, built from `site/flow-lens.html`, is linked from Home's Career list. Paste Mermaid text, open
files or a whole folder, or drop them on the page, and it draws the diagram fitted to the screen. For a flowchart
(sequence diagrams have their own table below):

| What | How it works |
|---|---|
| Numbers on the arrows | In the order the arrows are written in the text (since 17 Dec 2026), which is how diagrams drawn from code number theirs. Style → Number order can make it **Level by level** instead, as it was before: breadth-first from the start boxes (no arrow in), each box's arrows in the order written; loops with no start box continue from the first box written. The **Numbers** button on the zoom bar, or N, hides and shows them, and that is remembered. |
| A diagram with its own numbers | Flow Lens adds none on top. When the arrow labels are numbered (`1. Save`, `(2) Save`, `3: Save`, `Step 4`, `5a.`, `1.2`, `F01`, circled or keycap digits, or plain `6 Save`), the side pane, Find, Copy and the walk use those numbers, and an arrow the diagram left unnumbered is named by its boxes. When at least half of the boxes are numbered instead, the arrows get no number at all. A plain number of 100 or more beside a numbered label (`201 Created` beside `1. POST`) is not taken for a step. The status line and the side pane say so. The Numbers button (N) shows Flow Lens's numbers instead, for that diagram only: the next one opened starts with its own again; edits and live saves keep the choice. |
| Click a box or an arrow | **After** (the default) lights everything reachable after it, down to every end box, and fades the rest. **Before** lights, in blue, everything that leads into it, back to the start boxes. **Both** shows the two at once; an arrow on both sides (a loop through the pick) is drawn as the way on. The side panel lists each separate path, in reading order; a path stops at an end or start box, or where it meets a box it already passed ("loops back to X", "round a loop from X"). Click a path to show only it. At most 500 paths are listed each way. The choice of way is kept. |
| Just this | The fourth choice beside Before, After and Both: a click lights only what you clicked. On an arrow: that arrow and its two boxes. On a box: the box, its own arrows one step each way (the ways in blue, the ways out orange) and the boxes at their other ends, listed under "Leads here" and "Goes on from here", one row per arrow. A self-loop counts as a way out. Copy all starts with "Arrows in and out of box …" or "Just arrow 3 (…)". The choice is kept, like the others. |
| Pick arrows one at a time | Ctrl+click an arrow (its line, number or label; Shift+click and Cmd+click work too) to add it to the picked arrows; Ctrl+click a picked one to drop it. Only the picked arrows and their boxes light up, with each number ringed, whatever way is chosen. If an arrow was already selected by a plain click, it becomes the first pick. The panel lists them in the order picked, each with a copy button and a × that drops it; the title reads "Arrows 1, 4, 3", and Copy all gives "3 picked arrows" then one numbered line each. Ctrl+click on a box or on empty space changes nothing; a plain click starts afresh; Esc clears. Ctrl+click in the panel's list of arrows picks too. No walking (each row is one arrow). An edit keeps the picks that are still in the text. A phone has no Ctrl key, so picking needs a keyboard. |
| A folder, several files, or a `.md` with several diagrams | Opens a list beside the text: one entry per ```` ```mermaid ```` block, named after the heading above it (a `.mmd` is named after its file), grouped by file path. The first is drawn at once; ‹ › or the `[` `]` keys step through, and the filter matches heading, file name or diagram text. A folder is searched for `.md`, `.markdown`, `.mmd` and `.mermaid` files, skipping `node_modules` and folders starting with a dot; files over 2 MB are skipped. Edits stay with their diagram while the list is open; after a reload, Reopen (below) brings the list back. |
| Find a box | The magnifier in the zoom bar, or `/` (Ctrl+F while the drawing has focus): type part of a box's text or id, an arrow's number (the one in use: the diagram's own, if it has them, and `1` also finds `F01`), or part of an arrow's label. ↑ ↓ and Enter, or a click, selects it, traces it and zooms it to the middle of the view (at least actual size, but never cropped). |
| Copy a path | The button beside each path copies it as one line of text, e.g. `Valid? → [2: yes] → Save it → [4] → Done`. Copy all copies the whole list, numbered, under a first line saying what was traced (and both halves under Both). |
| Live files | In Chrome, Open, Folder and a drop read files through file handles, and the file of the diagram shown is checked about once a second while the page is in view: a save redraws it, keeping the zoom and the selection, and a diagram added to the file joins the list. A **Live** mark above the text shows this. Edits typed here are never overwritten: a save on disk turns the mark into **Saved on disk**, and clicking it takes the file as saved. A moved or deleted file shows **File gone**, and the drawing stays. |
| Reopen | The handles are kept in this browser (IndexedDB database `flowlens`), so after a reload a ↺ button names the last folder or file. One click reads it again as it is now (Chrome may ask to allow it), at the diagram shown last. Closing the list forgets it. |
| Fit, zoom, full screen | Fit after every drawing (and again, above the zoom bar, if a box would sit under it). Wheel zooms, drag pans, double-click fits. The percentage in the zoom bar is a field: type 75 or 75% and press Enter (or leave the field), and the middle of the view stays; below 2 or above 800 it takes the nearest limit, and Esc or something that is no number brings the old value back. Keys: F fit, + and − zoom, 0 actual size, / find, N numbers, M map, → and ← walk a path, Esc clears one layer at a time (the walk, then the trace, then a part shown on its own). |
| Big drawings | A drawing whose labels would be under 6 px at Fit opens at a readable size instead (labels about 11 px), at the box the flow starts from, kept inside the drawing's edges. F still fits all of it. The Style pop-up can turn this off ("Big drawings open at a readable size"). |
| The map | Bottom left, while part of the drawing is off screen: every box, group and arrow in miniature, what is traced lit, and a frame for what the screen shows. Click or drag on it to move the view. The map button in the zoom bar (or M) hides it, and that is remembered. On a phone it sits above the zoom bar. |
| Show only this | With something traced or picked, **Show only these N boxes** (or **Show only path k**, **Show only arrow N**, with one row picked) redraws just that part, laid out on its own, so a big diagram's branch can be read. The arrows keep their numbers and the boxes their roles, groups, classes and styles. A bar at the top says what is shown ("From Orders · 12 of 48 boxes") with **Show everything**; inside a part you can trace and show a part again, and **Back** (or Esc) goes up one level. The text is never changed: the part is worked out again from it on every edit or saved file, and if the traced box is gone the whole drawing comes back with a note. Opening another diagram shows all of it. |
| Walk a path | The ▶ beside each path, or → once something is traced (the picked path, else path 1). Each step lights one more arrow, rings the arrow and the box it lands on, and shows the steps still to come faintly. The view glides to the step: both boxes in the middle at actual size at least, or, when they are too far apart to show both readably, the box it lands on. A bar at the top says "Step 3 of 41 · Arrow 16: A → B", with ◀ ▶ and ×. ← steps back, Esc stops (the path stays picked). Picking another box, path or direction stops it. |
| Drawn as the Live Editor draws | Mermaid 12's defaults, the same as the Mermaid Live Editor: the ELK layout (right-angled arrows, groups that never overlap), the `neo` look and the `redux-color` theme (`redux-dark-color` on a dark page), with HTML labels, so a long name stays whole and its box grows. Settings saved before this change move to the new look; a look picked on purpose (hand-drawn) stays. |
| Style pop-up | **Live Editor look** (puts theme, layout and look back to the above and turns role colours off). Mermaid theme (Auto follows the page; the redux, neo and older themes), layout (ELK, or Dagre as older Mermaid drew), curved/straight/stepped arrows (Dagre only: ELK routes its own, and the menu says so), neo, classic or hand-drawn look, the order Flow Lens numbers arrows in, and switches for role colours (start green, decision amber, end red; a box with its own `style` or `classDef` keeps it) and the moving dashes on a traced flow (off under reduced motion). A diagram's own front matter or `%%{init}%%` still wins, as in Mermaid. |
| Hiding the side panes | Each pane has a hide button in its header (the text on the left, the paths on the right). A hidden pane leaves a thin strip at the edge: click it to bring the pane back. The right strip shows how many paths the current trace has. Hidden stays hidden, also when you trace something and after a reload, until you open it again; the Text and Steps buttons in the bar do the same. The close button (×) is different: it clears the trace, and the next click opens the pane again. On a phone there are no strips; the bar's buttons do it. |
| SVG and PNG | The whole drawing as shown (numbers, colours, highlight), PNG at twice the size. |

A sequence diagram (since 17 Dec 2026; before that it was drawn cropped to one participant, on the page and in both
downloads, and nothing in it could be clicked):

| What | How it works |
|---|---|
| Numbers on the messages | 1, 2, 3 down the page, on the sender's line. With `autonumber` the numbers Mermaid drew are kept and used instead (whatever they start from or step by), and numbers typed into the messages are kept as in a flowchart. The Numbers button and N hide and show them. |
| Walk through it | → starts at the first message (or goes on from the one picked) and lights one message and its two ends at a time; the ones already seen stay clearer than those to come. ← steps back, Esc stops. The bar at the top gives the message and the block it is in ("Message 5: Database → Orders (ok) · alt: in stock"). The view moves only when the message cannot be read where it is. |
| Click a participant | Its top or bottom box, its line or an activation bar: only its messages stay lit, those it receives in blue and those it sends in orange, with their notes. The side pane lists them in order with the block each is in, and **Walk its messages** goes through only those. |
| Click a message | Its line, its text or its number lights it and its two ends, and marks it in the side pane's list of all messages. A row in the list does the same. |
| Find and Copy | `/` finds a participant or a message by its text, or a message by its number. **Copy all** copies the messages listed, one a line: `6. Orders → Web app: 201 Created [alt: in stock]`. |
| Names at the top | Once the participants have scrolled off the top, their names stay there, each over its own line. |
| Where it opens | Whole when its text is at least 9 px that way, else at the top at a readable size (9 to 11 px): as wide as the screen if that can be read, else at the participant who sends the first message. Same switch as for big drawings. |

Before, After and Both, Show only this and Ctrl+click are not offered for a sequence: it is one line in time, so
everything above a message is before it.

How it knows the boxes and arrows: Mermaid's own parser (`mermaid.mermaidAPI.getDiagramFromText`, then the flowchart
db's vertices, edges and subgraphs), matched to the drawing by id: a box's `<g>` is `<svg id>-<domId>`, an arrow's
path carries `data-id` = the edge id; a self-loop is one such path under ELK and three paths named
`<box>-cyclic-special-1/mid/2` under Dagre. Labels are HTML (`htmlLabels: true`), as in the Live Editor; Chrome still
draws them into the PNG export without tainting the canvas (checked on Mermaid 12.4.1 in Dec 2026). Mermaid 12 writes
an inline `stroke-dasharray` on every arrow under the neo look, so the traced-flow dashes are `!important`. In a sequence
the model is the db's `getActors()` and `getMessages()` (each message's kind is a number named in `LINETYPE`), and the
drawing carries `data-et` and `data-id` on every participant, lifeline, message line and note; a message's text has no
id but is drawn just before its line, and its `autonumber` just after. A sequence has no `g.root`, which is why it was
once measured by its first `<g>`, a single participant. Other diagram
types are drawn as they are, without numbers or tracing: the first official example of each of the 34 types in
Mermaid 12.4.1's docs (class, sequence, ER, state, mindmap, architecture, block, C4, Cynefin, event modeling, Gantt, git,
Ishikawa, kanban, packet, pie, quadrant, radar, the four railroad kinds, requirement, Sankey, swimlane, timeline,
tree view, treemap, use case, journey, Venn, Wardley, XY) drew offline in Dec 2026. ZenUML is the exception: it is a
separate add-on package, not included, and the page says so. The ELK/Dagre choice is given to flowcharts only; given
to every type, it broke mindmaps.

How a part is drawn on its own: Flow Lens writes new Mermaid text from what Mermaid's parser read (`getVertices`,
`getEdges`, `getSubGraphs`, `getClasses`, and `getData()` for which group each box sits in). Classic shapes go back in
brackets, newer ones as `@{ shape: ... }`; every label is quoted; each arrow keeps its id (`A L_A_B_0@--> B`), which is
how its number carries over; front matter and `%%{init}%%` lines are copied first. Mermaid stores `#quot;` and `#35;`
in its text as placeholder characters (`ﬂ°quot¶ß`), which are put back (the side pane and Find used to show them raw).
The checker parses a diagram with every shape, arrow kind, label form, nested groups, classes, a style and a
`linkStyle` both ways and compares them (`window.FlowLens.focusSource` is the last text drawn this way).

It stores no Drive file: the last diagram and the settings stay in this browser (`flowlens.src`,
`flowlens.settings`, `flowlens.theme`). It has the strip, but it is not one of Home's cards. Mermaid 12.4.1 is
vendored in `docs/vendor` (see its README.txt), so the page loads nothing from a CDN and works offline, opened straight
from disk: on the laptop, `docs/flow-lens.html` in this clone (the Desktop shortcut "Flow Lens" opens it).

Dropping a folder works on the website and on a copy opened from disk: the page asks Chrome for a handle to what was
dropped (`getAsFileSystemHandle`), and a handle reads a folder even on a disk page. Without handles the page falls back
to folder entries, which Chrome refuses on a disk page (`readEntries` fails with an EncodingError), and then it says to
use the Folder button. Browsers without Chrome's pickers (`showOpenFilePicker`, `showDirectoryPicker`) get the plain
file inputs: everything works there except Live and Reopen. Either way the files are only read in the browser.

**A copy with nothing of this site in it:** `python -I tools/standalone-flow-lens.py <output.html>` writes Flow Lens
as one file (about 5.9 MB, most of it Mermaid with its ELK layout) built from `site/`, so it has no strip and no link back here. Mermaid and its licence are
written into it, its icon is a data URI, and the Google Fonts links are dropped, so it makes no network request at all
and needs nothing beside it: copy it anywhere and double-click it. It is a snapshot, so run the command again after
changing Flow Lens. `check-flow-lens.py --only=standalone` makes one in a temporary folder and checks it.

**Embed mode (`?embed=1`), for Review Buddy:** Review Buddy is a separate project, an IntelliJ plugin that shows code
paths as diagrams. It carries the standalone file and shows it inside the IDE with `?embed=1&theme=dark` (or `light`).
The page without `?embed=1` is unchanged.

| | In embed mode |
|---|---|
| Hidden | The text pane, Samples, Open, Folder, Reopen, the light/dark button and the strip. A dropped file is ignored. Style, Steps, Find, the map, Numbers, walk and SVG/PNG stay |
| Starts | Empty ("Nothing to show yet"). It never opens the last diagram and never saves the plugin's, and it doesn't use this device's saved theme |
| Steps pane | Opens only from its button, then stays. Opened by a click, it would move the drawing between the two clicks of a double-click |
| Calls the plugin makes | `FlowLens.load(src, {keepView})`, `FlowLens.select(id)` or `select({message: k})` (says whether it found it; brings an off-screen box into view), `FlowLens.theme('light' or 'dark')` |
| What the plugin hears | `FlowLens.onOpen(fn)`: a double-click on a box `{kind:'node', id}`, an arrow `{kind:'edge', id, from, to}` or a sequence message `{kind:'message', index, from, to}` (index 1 = the first message written). `FlowLens.onWalk(fn)`: each walk step, the same plus `step` and `of`. A callback that throws is logged as a warning and the page carries on |

A page that defines `window.FLOW_LENS_SOURCE` before Flow Lens starts opens that diagram (embed mode or not). That is the
plugin's fallback when the IDE has no built-in browser: a copy opened in a normal one. `check-flow-lens.py
--only=embed` checks all of it, on the served page and on a standalone file opened from disk.

To check it: `python -I tools/check-flow-lens.py` (several minutes, headless Chrome, every outside request blocked;
one section opens the file from disk, and real drops go through Chrome's own drag input over CDP). Chrome's pickers
are its own dialogs, which a test cannot click, so the live-files section drops a real folder or file, keeps its
handle back from the page and makes the pickers return it: reading, watching and storing the handle are the page's own
code. Not covered: the pickers themselves, the permission prompt Reopen can raise after Chrome restarts, and touch
drags on the map (mouse drags are checked).
`FLOW_SHOTS=<folder>` saves a screenshot of each layout.

## Light and dark

Every page starts on **Auto** and follows the device. Where to switch:

| Page | Switch |
|---|---|
| Launcher, Keycap Atlas, Dumbbell Dojo, Tally Board, Spine Bell, Asana Rounds, Shoebox, Drop Tray, Sign Desk, Order Again, Time Took, Health Record | Sun/moon button in the header |
| Strongroom | Sun/moon button in the header and on the lock screen, plus Settings → Appearance |
| Event Log, Hack Shelf | Settings → Appearance (Auto / Light / Dark), saved with the page's data |

The header buttons remember the choice **per page, per device** (`<page>.theme` in `localStorage`), and a small
script in `<head>` applies it before the first paint. Switching back to the theme the device already uses returns
the page to Auto, so it follows the device again.

Faint secondary text (`--faint`) is set per page to reach 4.5:1 contrast on every background in both themes, and
the two-letter badges use `--mg-ink` (white in light mode, near-black in dark mode, where the badge colours are
pastels). A page that can be forced light on a dark device must say `color-scheme:light` in its light block, or
the browser keeps drawing dark-scheme controls (Dumbbell Dojo's day names were white on white that way).

## Timers and reminders on a phone

- A phone browser pauses a page that is not on screen (another app in front, or the screen locked), so no web
  page can ring a bell from the background. Spine Bell therefore keeps the screen awake while a countdown runs
  (toggle in Rhythm); leave it open and face up. When you come back to a page whose time ran out, it rings then.
- **Android**: while a countdown runs, Spine Bell shows *Hand this countdown to the phone's Clock app*. That
  opens the phone's own Clock with the same timer, which rings from anywhere. The Rhythm toggle *Also set the
  phone's Clock timer* does this automatically on every start. Both use the standard `SET_TIMER` intent; they
  need a Clock app that supports it (Google Clock and Samsung Clock do). Untested on real hardware so far.
- **Notifications**: Android Chrome shows the Spine Bell, Tally Board, Dumbbell Dojo and Event Log banners
  through `docs/sw.js` (Android refuses page-level notifications).
- **A date, not a countdown** (a bill, a renewal, an appointment): Event Log's *Put on my calendar* hands it to your
  calendar app, which does ring with the phone in your pocket, on Android and iPhone alike.
- **iPhone sound**: Safari gives web audio the "ambient" session, which the ring/silent switch mutes, and after a
  locked screen, a call or another app's sound it leaves the sound "interrupted". All four timers (Asana Rounds,
  Spine Bell, Dumbbell Dojo's rest bell, Time Took's ring) wake interrupted sound on a tap, on return to the page and before the bell.
  Ringing **with the silent switch on** needs the "playback" session (iOS 17 and later), which also pauses music
  playing from another app, so it is a choice:

  | Page | Rings on silent | Where to change it |
  |---|---|---|
  | Asana Rounds | always (confirmed on the iPhone, Dec 2026) | not changeable |
  | Spine Bell | yes by default | Rhythm → *Ring on silent* (`silentRing` in `spinebell.settings`) |
  | Dumbbell Dojo | no by default, so gym music keeps playing | the rest bar's ⚙ → *Ring on silent (pauses music)* (`dd-silentring`) |
  | Time Took | yes by default (the ring is there so the milk does not boil over) | Settings → *Ring on silent* (`timetook.silentRing`) |

  Both switches are per device and show only where the browser has audio sessions (Safari). Off, the page never
  touches the session (and gives it back if it had asked for playback), so the bell is heard only with the silent
  switch off, over the music.
- **Just a timer**: the fourth Rhythm preset in Spine Bell is a plain countdown, either N minutes or "ring at"
  a clock time, one bell and no break cycle. The clock time is one-off; the next start uses the minutes.
- **Breaks start when you start them**: tapping the work bell only stops it. Spine Bell then waits on
  *Break when ready* with *Start break* (the countdown begins on that tap) and *Skip break*, which goes straight
  to the next block. While idle, *Break* and *Long break* run a break with no work block before it; it leaves the
  block number alone. *Stood up* counts breaks started, so a skipped or snoozed bell does not count.
  `tools/check-spine-bell.py` drives all of this on a fake clock.

## Tally Board: the tick and the session log

A tick records **that** a day happened; the **Log** tab records **what** happened, so a gap of a few days can
still be filled in accurately later.

- **Log a session** takes a day (any day up to today), an activity, what you did, how long in minutes, how hard
  (Easy / Steady / Hard) and a free note. Picking the same day and activity again reloads what is stored, so the
  one form adds, edits and back-fills. Saving with every detail blank is still a plain tick.
- **+ Something else** names an activity that is not on the board yet and creates it with no target ("just
  tracking"), so an unplanned swim or gym class can be logged without reshaping the plan. A name that already
  exists is reused rather than duplicated.
- **Days with nothing logged** lists the last 14 days that carry no tick at all; tapping one loads it into the
  form. The Today tab shows the same nudge for the last 7 days, but deliberately keeps it out of the tab badge
  and the daily notification, which stay reserved for cadence targets and reminders.
- **Plans and sessions are separate records.** A calendar plan ("Badminton, 6pm") keeps its own done/cancelled
  state; the session records what was actually done. When they differ, both survive — the history shows
  *Planned: Badminton (did not happen)* above *Cricket — Sunday match*. The Today tab's past-plan row therefore
  offers a third button, **Did something else**, next to Done and Cancelled.
- **Where the details show up**: the activity card's *Last session* line and its four-week strip (a square with a
  dot has details on it; tapping any square opens that day in the Log), the calendar's day panel, and the month
  grid's tooltips.

### Data shape

Each activity carries the existing `dates: ["YYYY-MM-DD", …]` plus an optional
`log: { "YYYY-MM-DD": { what, mins, effort, note, at } }`. Every streak, percentage and total still reads
`dates` alone, so an activity saved before this change needs no migration and keeps working untouched.
Unticking a day also drops that day's `log` entry, so details never outlive the tick they belong to.

## Event Log: plan, tick, archive, look up

Tally Board answers *did a thing happen on a day*. Event Log answers *what is coming, what did I miss, and when
did that happen* — discrete dated events with a lifecycle. The two do not share data.

### Types

Every event belongs to a type you define yourself: name, 1–3 character code, colour, and how long its resolved
events stay in the active views. A type marked **log only** is for things you record after the fact (a test
result): an event dated today or earlier is saved as already done, and the type cannot carry a repeat. A date still to
come is planned whatever its type (until December 2026 it was saved as done, so it never showed as due). The form says
which of the two will happen before you press *Add*.

### The three states, and the one that is not stored

`planned`, `done` and `cancelled` are stored. **`missed` is not** — it is derived as
`state === 'planned' && date < today`. Nothing writes it, because the only writer a static page could have is
*whichever device happened to be open at midnight*, which would record which browser you opened rather than a
fact, and would churn the merge on every device for no information.

### Archiving replaces purging

Resolved events, and missed dates of a repeat, drop out of Today, Calendar and Timeline once they are older than the
archive window (default 30 days, overridable per type and per event, `Never` allowed). A **one-off date you missed does
not**: the licence still has to be renewed, so it stays under *Overdue* until you tick or skip it. What has left lives on
in **History**,
which is searchable by text, type, state and any from/to date range. **Nothing is ever deleted automatically.** Deleting is
always a button you press.

History lists **every** event by default — planned, done, missed and skipped — newest first (or oldest first),
25, 50 or 100 to a page, with the filters narrowing that list. Any filter change goes back to page 1. Search also
matches month names, so `september rent` works. The exports cover every page of the filtered list; the bulk
*Delete these N* only appears once a filter is on, because unfiltered it would mean every event in the file
(that stays behind *type DELETE* in Settings).

Archiving is derived the same way `missed` is: `isArchived()` is a date comparison evaluated inside each view's
filter, so changing the window is instant, free and reversible, and the backlog is never rewritten. Events you
still want in front of you carry a **Keep** pin, which overrides the window and shows them under *Kept here*.

### Repeats

`every N days`, `weekly on chosen weekdays`, `monthly on a day-of-month` (or the last day), and `yearly`. Each
occurrence is its own record with its own done-or-missed state, generated 180 days ahead by default. Where a
day does not exist — the 31st in November, 29 February in a common year — you choose **use the last day** or
**skip the month**; the rule dialog previews the next six dates from the same function the generator uses.

The correctness rule that makes repeats safe to edit:

```
occurrence id = 'o-' + ruleId + '-' + rule.rev + '-' + date
```

The id is deterministic, so two devices generating the same occurrence converge on one record instead of
duplicating it. Editing *when* a rule fires bumps `rev`, which tombstones only the **future, planned,
untouched, unpinned** occurrences of the old revision and generates the new revision under fresh ids. Anything
you already ticked, skipped or edited by hand is never touched — history is immutable. A rule you delete
leaves its history behind; a second button deletes that too.

A generated date is stamped `updatedAt: 1`, the oldest possible. When two copies meet, the newest stamp wins, so a date
that one device has only just worked out can never undo the tick you gave the same date on another.

### Put on my calendar

Every planned date and every repeat (Types tab) has a **Put on my calendar** button, and it is offered right after you
add one. Choose when to be reminded (on the day, or 1, 3 or 7 days before) and at what time; for a repeat, the whole
repeat or only this date. The preview says exactly what your calendar will get.

- *Open Google Calendar* is an ordinary link that opens Google Calendar with everything filled in. **Press Save there.**
  The page has no access to your calendar: it asks for no permission, and it cannot see whether you saved, or change or
  delete the entry later. The row says *sent to calendar*, or *calendar has the old date* once you move it.
- *Calendar file* is the same entry as an `.ics` file with an alarm, for Apple Calendar and others.
- The entry holds the title, when it is due and a link back to tick it off. Your note is left out: the text travels in a
  web address.
- Google's own notification comes 30 minutes before the entry by default; a link cannot set that.

What Google Calendar does with a repeat in such a link was tried in the real thing on 27 December 2026 (nothing saved):

| Repeat | Google Calendar shows | What Event Log sends |
|---|---|---|
| Every N days, weekly, monthly on a day, yearly | The same repeat | The same repeat |
| The last day of the month (`BYMONTHDAY=-1`) | *Monthly on day 31*, which leaves out the short months | The 28th: early, never late |
| The 29th to 31st, or the last day where there is none | *Unsupported recurrence* | The 28th: early, never late |
| Some days before the 1st to 7th | (never the same day of the month) | A fixed day of the month before, at least that many days ahead |
| Every second week on several days, some of them moved into another week | Depends on where your week starts | Not offered; one date at a time |

An all-day entry would be announced at 5 pm the day before, so Event Log always sends a timed one.

### Reminders

Both switched **off** by default, in Settings.

- **Browser notifications** reuse `docs/sw.js`. One banner per day per device. They only fire while the page is
  open — a static page cannot wake itself in the background.
- **Calendar export**, for many dates at once, writes an `.ics` (one `VEVENT` per occurrence, never an `RRULE`, stable `UID` so
  re-importing updates rather than duplicates). Import it and your phone's own calendar owns the alarm, which
  is the only thing that rings with the phone in your pocket.

### Testing it without waiting real days

Settings → Developer → **Pretend today is**. Stored in `localStorage` only, never in Drive, with a banner while
it is on. Every view, the archive derivation and the generator all read `today()`, so one date change exercises
all three.

### Checking it

`python tools/check-event-log.py` (about 20 seconds, headless Chrome, a fixed date, nothing reaches Google) drives both
the built page and `site/event-log.html`: everyday use, log-only types, overdue and archiving, the calendar dialog, the
file, links to a date, and the layout at 390 and 1280 px in light and dark. It also drives Home's list: order, tick and
undo, both pages open at once, a pretend Drive, an old copy in the browser, and the installed app. Every repeating entry
is unrolled by `python-dateutil`, which shares no code with the page, and compared with the page's own dates (about 1,500
combinations): never late, never missing, at most three days early. `--only=home` runs part of it;
`EVENTLOG_SHOTS=<folder>` saves screenshots.

## Dumbbell Dojo notes (after the 2026-09-14 review)

- **Plans**: keys `back5`, `ppl6`, `ul4`, `full3`, `bro5` are stored in Drive, so never rename them. `ppl6` (Push / Pull / Legs, each muscle
  twice a week) is the default; `ul4` is the 4-day Upper / Lower plan for sport or flare-up weeks; `full3` is a real full-body A / B / C;
  `bro5` is the six-session body-part split; `back5` (Strong Back, added 2026-12-26) is three full-body days, two short core and
  easy-cardio days and two rests, recommended on My setup but never switched on by the page. The plan bar above the week strip switches between them from the Today tab.
- **Daily full body** (tab `full`, since 2026-12-27): one workout for any day, in two versions that take turns by the date (`dailyType(date)`:
  even days since 1970 are `dailyA`, odd ones `dailyB`). Both are ordinary `WORKOUTS` entries with a `daily` letter, kept out of the week
  editor and `cleanDays`. They share no exercise at the gym and ask for two sets each: `rx` returns `dailySets`, or your own number
  (`fs` in `cfg:<exercise>`), while the global `daily` is true. A day reference is 0–6 for a weekday of the plan and 10–16 for the daily
  workout of that weekday (`dayDate`, `dayType`, `otherList`). `renderToday` draws whichever of the two tabs is open into `dayRoot()`, and
  `showView` empties the other one, so ids such as `#summary` exist once. Edits go to `customex:g7:dailyA` (gym) or `customex:7:dailyA` (home).
- **A day is complete** when the plan's list *or* the daily one is finished (`recomputeComplete`, `listDone`); a list with only optional cardio
  left needs a tick of its own. The tab that was not used says so (`doneElsewhere`), Tally Board gets the name of the one that was. After six
  finished days in a row (`daysInRow`) the check-in offers a light day. The page opens on the training tab used last (`dd-home`, per device).
- **Day edits** are stored per weekday as `{add, remove, swap}`; Swap keeps the replacement in the original's slot. "Reset Wednesday
  to default" (whichever day it is) undoes them and keeps that day's ticks and logs. "Sore back today" is not a day edit any more: it sets
  `reset` in that date's check-in, so the Spine Reset is there for one date and the workout is back the next week.
- **Ticks** store a timestamp (not `true`) so the session summary can say how long the session took. Completion is recomputed
  whenever the list changes (`recomputeComplete`), for today and later days; a tick on Back care re-judges today only.
- **Backups**: the export is v2 (`items` with timestamps and tombstones). *Merge a backup* keeps whichever is newer per key;
  *Replace everything* makes the file the truth and tombstones what it lacks. Files from the other apps are refused.
- **Tombstones** in `drive-sync.js` are kept for ten years (`TOMBSTONE_DAYS`), so a device left closed for months cannot resurrect
  deletions.
- **Rest timer**: the countdown survives a reload (`sessionStorage`), "GO!" stays until tapped, a notification goes through `sw.js`
  when Alerts are enabled, and on Android a link hands the countdown to the Clock app. The bar follows a running rest onto other tabs.
  On an iPhone the bell rings on silent only with ⚙ → *Ring on silent (pauses music)* on (`dd-silentring`, per device, off by
  default because the gym music plays from the same phone); see [Timers and reminders on a phone](#timers-and-reminders-on-a-phone).
  `tools/check-dumbbell-dojo.py --only=rest` checks it.
- **Rendering**: All exercises, Back care and Do & Don't render on first visit. Today's 3D canvases are built at once (`mountAnims(root, true)`);
  everywhere else a card's canvas is built when it scrolls into view, and the animation loop stops when nothing is visible.
- **Do & Don't tab**: `DOS` holds the pairs and `figSVG` draws the side-view figures from a few joint coordinates.
- **Sets** (`sets:<date>` = `{exercise: [{w, r}, ...]}`, since 2026-12-26): one entry per finished set. The last set ticks the exercise in
  `progress:<date>`, which is still what completion reads, so older days need no conversion. `log:<exercise>` keeps its one text line per
  date, now written from the sets. `rx(id, date)` is what a card asks for: `rxBase` read from the exercise's `sets` text, your
  `cfg:<exercise>` changes, and one set fewer on a light day.
- **Percent**: `exFrac` (sets done of sets asked, or 1 when ticked), `listFrac` (optional cardio left out), `dayFrac`. Same numbers in the
  ring, the section bars, the week strip and the Week plan.
- **When to add weight** is `nextStep`: two sessions in a row with every set at the top of the range at the same weight, and no more back
  pain on the second than on the first (`check:<date>`). `stepWeight` knows the step (2.5 kg on a bar, a plate on a stack, 1 kg on a dumbbell).
- **Check-in** (`check:<date>` = `{pain, energy, had, light, reset}`) and **your week** (`days:<plan>` = seven workouts; `sched()` returns it or the
  plan's own). A record that is malformed is dropped by its `clean…` function, never repaired in place.
- **What comes before a sore back** (since 2026-12-27): `had` in a check-in lists what the day before was like, with the IDs of `SINCE`
  (`ride`, `walk`, `sit`, `sleep`; never rename them). `[]` means "none of these"; no `had` at all means not answered, and that day is not
  counted. `beforePainHTML` on Progress compares the average pain with and without each one over 12 weeks, and does the same for the exercises
  of the last workout in the three days before a check-in. Exercises that were always done on the same days are one group with one number.
- **Its bars** (`BAR`) come from a simulation of pain that has nothing to do with anything, 3,000 runs each. Lower them and it blames at random.

| Compared | Needed before it says "worse" | Wrongly names at least one |
|---|---|---|
| Four everyday causes | 5 days on each side, 1 point apart, 2.5 standard errors | 0.6 to 4.6% of runs |
| Exercises | 6 check-ins on each side, 1 point apart, 3 standard errors | up to 3.1% of runs |

  A cause that really adds 2 points of pain was found in 58% of runs after 4 weeks of daily check-ins, 92% after 8 and 99% after 12.

- **Your note on an exercise** (`note:<exercise id>`, at most 80 letters, since 2026-12-27) is shown on its card on every plan. It is a record
  of its own, not part of `cfg:`, so *Default* under Adjust cannot erase it. Leaving the field saves without drawing the card again:
  a new card would swallow the tap on a set that made you leave the field.
- **Today's cards** are drawn by `dayCardHTML`; after a tap only the changed cards are drawn again (`refreshCard`, `refreshDay`).
  `exCardHTML` is the full card of All exercises and Back care. One card is open at a time unless you choose *Open all* (`dd-cards`, per
  device); sections you fold stay folded (`dd-fold:<section>`). `foldify` turns the headings of the long pages into fold-outs.
- **Tally Board link** (`links` = `{tally, asana}`, since 2026-12-26): finishing a workout queues a tick in `dd-tallyq` (this device), and
  `tallyFlush` reads `tally-board.json` afresh, applies the queue with `tallyApply` and saves. Ticks it makes carry `src:'dojo'` in the
  activity's `log`; only those are ever changed or removed, so a tick or session made by hand in Tally Board stays. It never creates the
  file, and it uses a cache of its own (`dd.tally`, emptied at each start) so the two apps cannot overwrite each other's copy. The Spine Reset is
  not a workout and ticks nothing.
- **Asana Rounds link**: read with `DriveStore.peek('asana-rounds.json')`, which caches and writes nothing. Do not `DriveStore.open` that
  file from another page: it needs Asana's own cell-by-cell merge.
- **Progress tab**: day grid, heaviest set per exercise, back pain and energy, all computed from the saved items (nothing new is stored).
  One hue (`--chart`) because each chart has one series; each has a table under it. It is drawn when the tab shows, to the page's width.
- **Slots** (since 2026-12-26): `WORKOUTS[type].slots` is one list per workout for both places. Each slot names exercises that train
  the same thing, best first, and `baseList(type)` takes the first that fits the equipment (`haveKit`) and the body switches
  (`cautions`) and is not on the list yet; a slot with nothing that fits is skipped. So a machine exercise always has its dumbbell or
  floor version behind it. `place` (`gym`, the default, or `home`) decides which equipment counts.
- **My setup** (keys `body` and `kit`): `BODY` lists the switches and the tags each one leaves out, `TAGS` the tags of each exercise,
  `SAFER` what a "Not for now" note suggests instead. `KIT_GYM` is the equipment list, `KIT_OF` what each exercise needs. Every machine is
  assumed to be there; `kit.no` holds the ones marked missing. The list of ticks that `kit.gym` was before 2026-12-27 is ignored on reading; at home only a bench counts (`none`, `flat`, `adj`). A tagged exercise leaves the plans but can still be added by
  hand (⚠ in Add and Swap). `AVOID` exercises are only shown in All exercises, so they can be recognised. Never rename an id in any of these.
- **Day edits belong to place, weekday and workout**: `customex:<day>:<workout>` at home, `customex:g<day>:<workout>` at the gym. Records
  from before that (`customex:0`, `customex:g0`) are still read, but only where everything they remove or swap belongs to that workout
  (its slots plus `was`, what the day used to hold); before, an edit made on one plan showed up on the same weekday of every plan. Old
  records are never deleted; an empty new record means "ignore the old one here". Switching plan, place or setup re-checks completion
  for today and later days only, so a day already trained keeps its tick.
- **Gym exercises** carry `eq` (`bench`, `barbell`, `cable`, `machine`, `cardio`) and need an entry in `KIT_OF`. Their
  cards show a "Gym ·" chip. Their IDs are stored in Drive, so never rename them: `bbbench`, `dbbench`, `inclinedb`, `latpull`,
  `cablerow`, `csrow`, `facepull`, `pullthrough`, `seatedpress`, `cablelateral`, `bbcurl`, `pushdown`, `legext`, `legcurl`,
  `hipthrust`, `pallof`, `inclinewalk`, `bike`, `elliptical`; since 2026-12-26 also `chestpress`, `pecdeck`, `machrow`, `revpec`, `straightarm`,
  `assistpull`, `mshoulder`, `legpress`, `hipabd`, `hipadd`, `calfm`, `cablekick`, `cablecurl`, `curlm`, `antihold`, `recumbent`.
- **Videos**: every exercise has one chosen video in `REFS`; a new exercise without one falls back to a YouTube search. 60 were
  chosen on 2026-12-27 by looking at their frames, so that the machine and the movement match the card. They have no written page link yet
  (MuscleWiki refuses scripts). `python tools/check-videos.py` asks YouTube whether all of them are still there; it needs the
  internet, so run it by hand once in a while.
- **Cardio cards** (`inclinewalk`, `bike`, `elliptical`) are optional (`opt`), count `mins` in the session estimate, have a Log box
  and a "Time N min" button on the rest timer. Every workout ends with the easy flat walk (`flatwalk`) or, on core days, the
  recumbent or spin bike when there is one.
- **Warm-up and cool-down** (added 2026-12-15): two fold-out boxes on Today, `#warmbox` above the exercises and `#coolbox` under
  the session summary. `flowSteps('warm'|'cool', type, list)` builds the steps from `FLOW`: each workout has a kind (`FLOW_KIND`:
  upper, pull, lower, core, full) and each kind a short list. The warm-up opens with `flowStart()` (the first cardio machine the gym has, marching
  at home) and ends with a light set of the day's first loaded lift, so it follows Remove and Swap. A rest day and a flare-up day
  have neither box; a cardio-only day has only the cool-down.
- **Warm-up ticks** sit in the same `progress:<date>` record as the exercise ticks, under `w:<step>` and `c:<step>`. They never count
  towards the workout or the Spine Reset. A finished box folds itself; only folding it by hand is remembered (`dd-warm`, `dd-cool`,
  per device). `estMinutes` adds both boxes to the session estimate.
- **Warm-up moves** are the `Warm-up` group: `march`, `easywalk`, `armcircles`, `wallscap`, `bladesqueeze`, `hiphinge`, `bwsquat`.
  Stored in Drive when ticked or added to a day, so never rename them. The other steps reuse Back care moves.
- **More than two keyframes** in `p` play round in a loop (`march`, `armcircles`); two swing back and forth. `protract` on a pose
  moves the shoulders forward or back, for the shoulder-blade moves.
- **3D props**: a prop is a `box`, a `seg` (one line) or a `quad` (a flat pad). `cable:{at, from}` draws the cable from the hands
  to the pulley. Bells are `wrists`, `bar` (plates), `latbar`, `handle`, `handles`, `handleR`, `chest`, or a machine's pad:
  `ankles`, `kneepad`, `kneepads`, `kneetop`, `footplate`.
- **Checker**: `python tools/check-dumbbell-dojo.py` runs every workout against every place, body switch and a range of
  equipment, the Gym/Home switch, per-place day edits, old edits not leaking, past-day ticks, Add and Swap
  filtering, cardio cards, notes, what comes before a sore back, the warm-up and cool-down of every workout, backups and every new 3D figure on both `docs/` and `site/`, eight sections at a
  time (`--jobs=1` for one, `--only=name` for part of it). `--sheet DIR` saves a picture of every
  new figure from three angles; look at it after changing a pose.

## Hack Shelf: find it again, copy it, keep it fresh

Hack Shelf is for the things you learned or discovered and want to reuse: a command, a fix, a gotcha, a list of
facts. Keycap Atlas stays the place for one keystroke or one command per app and OS (with its drill); Strongroom
stays the place for real secrets.

### An entry

One card with a title and any mix of:

- a **write-up** — paragraphs, `- ` bullets, `1. ` numbered lines, `` `inline code` `` and `https://` links. That
  is the whole formatting set; anything else you type, HTML included, is shown as literal text;
- **code blocks**, each with a language and its own Copy button;
- **fields** — key → value rows, such as *Port → 5432* or *Source → a link*;
- **tags**, and exactly **one topic** (or none).

A collapsed card shows a one-line summary and a **Copy** that copies the first code block, or the first field
when there is no code. Tap the title for everything else: per-block and per-field Copy, Edit, Pin, Duplicate,
Copy as Markdown and Delete. An open card drops the header Copy, because each block and field has its own.

The list is built to be scanned rather than read: each card has a stripe down its left edge in its topic's colour,
a code entry shows a language chip (*Java*, *AutoHotkey*), and the collapsed preview is two lines — two lines of
the write-up, or two coloured lines of code with imports, package lines and comments skipped.

**Settings → Appearance → Accent colour** picks Plum (the default), Teal, Indigo or Amber. It is stored with the
other settings, so it follows you across devices; every accent clears 4.5:1 as text and as a button in both
themes. A backup made before accents existed restores exactly as it was (Plum), with no setting added.

### Code colouring

Code blocks are coloured by the language typed on the block: Java, Kotlin, JavaScript / TypeScript, JSON, Python,
Bash / Shell, PowerShell, Command Prompt, SQL, C / C++ / C#, Go, Rust and YAML (common spellings such as `ts`,
`py`, `ps1` or `c#` work). Keywords, strings, comments, numbers, types, calls, shell flags and variables each get
a colour that clears 4.5:1 on the code background in both themes. A block with no language, or one not on the
list, still colours its strings and numbers but nothing else, so a `#` in prose never turns into a comment.

The colouring is a small tokenizer inside the page (no library, works offline). It only wraps slices of the saved
text in spans, never parses anything as markup, and Copy still reads the saved record, so what you copy is always
exactly what you saved. A block over 16 lines shows its first 16, fades, and opens in place with **Show all N
lines**, instead of scrolling inside the card.

### Finding it again

| Way | How it works |
|---|---|
| Search | Every word must appear somewhere: title, write-up, code, languages, field keys, tags, topic name |
| Topics and tags | The rail on a laptop, a fold-out row on a phone. Tags combine (AND); a tag on a card filters too |
| Smart order (default) | Pinned first, then `(1 + uses) / (1 + days since last use ÷ 30)`, so frequent *and* recent wins |
| Revisit tab | Up to 5 entries you have not opened, copied or edited for 30 days, oldest first |

A **use** is a copy that actually reached the clipboard, or a click on a link in the entry. Opening a card is not a
use, but it does count as having looked at the entry. **Still useful** in Revisit puts an entry away for twice as
long each time (30 → 60 → 120 → 240 → 365 days); pinned entries never come back, because you see them already.
The batch is fixed when you open the tab, so copying from a card there does not make it vanish.

### Sensitive fields: hidden on screen, not encrypted

Tick **Sensitive** on a field and its value shows as dots until you tap Reveal (and hides again when the page goes
to the background). Copy works without revealing it. Sensitive values are left out of search, so a guess typed
into the search box cannot confirm a secret, and Copy as Markdown writes `(hidden)`. But the value is stored as
**plain text** in `hack-shelf.json`, like everything else in that file.

When a value looks like a real secret — a GitHub, Slack, AWS, Google or `sk-` key, a private key block, or a login
token (JWT) — the editor says so and points to Strongroom. It never stops you saving, and Settings can turn it off.

### Data shape, and why usage lives apart

Everything is a record in `items`, told apart by `kind`:

| kind | id | What it holds |
|---|---|---|
| `entry` | `e…` | title, `topicId`, tags, write-up, `blocks[{id, lang, code}]`, `fields[{id, k, v, secret}]` |
| `meta` | `m-<entry id>` | `pinned`, `uses`, `lastUsed`, `lastSeen`, `reviewedOn`, `interval` |
| `topic` | `t…` | name, colour 0–7 |
| `settings` | `settings` | theme, Revisit batch size and first wait, the secret warning on/off |

Drive sync keeps whichever copy of a record was saved last. Copies, pins and Revisit answers are frequent and
happen on whichever device is in your hand; if they stamped the entry itself, copying a snippet on the phone could
throw away an edit made on the laptop that had not uploaded yet. So they write only `meta`, and the entry changes
only when you edit it. The worst a race can cost is one use count or one pin, never an edit. The editor also warns
before saving over an entry that changed on another device since you opened it.

Topics are referenced by id, so renaming one is a single write. **No topic** is not stored: an entry has no topic
when its `topicId` is empty or points at a deleted topic. Deleting a topic is therefore one tombstone, and its
entries simply read as *No topic* without being rewritten.

### Backups and testing

Settings → **Export JSON** writes `hack-shelf-YYYY-MM-DD.json`. **Import** accepts only that file or the Drive
file itself; another app's file is refused by name. A merge keeps each record's own timestamp, so an old backup
never overwrites a newer edit; *replace* makes the file the truth and deletes what it lacks.

Settings → Developer → **Pretend today is** moves this browser's date (never Drive's), so Revisit can be watched
without waiting a month. Copies and reviews made while pretending are dated with the pretend day.

### The Guide tab

The third tab (or `?`) is the manual: what goes in each editor box, the write-up formatting, topic versus tag,
how Revisit decides and what its three answers do, finding and reusing, and sensitive values. The formatting
examples are drawn by the page's own renderer, so the cheat-sheet cannot drift from what the write-up box really
does. **Templates** — a command hack, a config snippet, a lesson learned, a fact sheet and a login with a
sensitive field — open the editor pre-filled; nothing is saved until you press Save, and a template's topic is
reused if one with that name exists, otherwise created on save. Reading the Guide writes nothing.

## Asana Rounds: which round, which asana, morning and evening

For a fixed routine done twice a day: the same asanas in order, repeated for a number of rounds. The page answers
three things at a glance: **which session** (Morning or Evening, and whether each is finished), **which round**
("Round 3 of 5") and **which asana now and which next**. Tap **Done → next** after each asana.

- **The order is round by round**: all the asanas once, then again from the first, until the rounds are done.
  "Current" is always the first unticked cell in that order, so a skipped one is never lost.
- **Undo** takes back the last tick. The grid below is the same routine as a table (asanas down the side, rounds
  across); tap any cell to tick or untick it by hand.
- **Morning and Evening** each have their own grid, and **the clock picks which one opens**: Morning before the
  hour Evening starts (12 noon unless you change it in Edit routine, 9 am to 8 pm), Evening from it. A page left
  open moves to Evening at that hour by itself. You can always tap the other session.
- **The clock never moves you out of a session you are in**: once you tick, tap a session or start the timer, the
  page stays on that session. After a reload past the switch hour, a morning ticked in the last 30 minutes and
  not finished still opens as Morning, so a phone that reloads the tab mid-session does not strand it. When the
  morning is done it says so, and the big button becomes *Start evening*.
- **A new day starts empty on its own**, at midnight: progress is stored per date and per session, so nothing has
  to be reset or deleted. An evening finished after midnight counts as the next day.
- **Last 14 days** shows two dots per day (top morning, bottom evening), each with the rounds done written in it:
  asanas ticked ÷ asanas per round, so 26 ticks of 10 asanas reads `2.6`. It is cut to one decimal, never rounded
  up, so a dot reads the full count (filled) only when every cell is ticked; 49 of 50 reads `4.9`. No ticks, no
  number. The Morning and Evening buttons above still count whole rounds (`2/5 rounds`).
- **Edit routine** renames, reorders, adds and removes asanas, sets the rounds (1–10) and the hour Evening starts. It starts with Left Fold,
  Right Fold, Left Raise, Right Raise, 45D, SLP BackBend, 2Sd45, Cobra, Sit BackBend and Plank, 5 rounds. Today
  follows the routine as it is now; past days keep the routine they were done with.
- **Start this session over** clears only the session on screen, after asking.

### Hold timer

The now card has a countdown for the asana on screen. **Each asana keeps its own length**, saved with the routine
(so it syncs like the rest): tap a chip while that asana is on screen, or set it in Edit routine.

| Part | What it does |
|---|---|
| Chips | 0:30, 0:45, 1:00, 1:04 and **Custom** (minutes and seconds, 0:05 to 10:00; anything outside is brought into range). An asana never given a length gets 0:30. Picking one while the timer runs restarts it at the new length |
| Start / Pause / Resume, Reset | Counts to a clock time, not by counting ticks, so a page the phone stalled still shows the right time when you come back |
| Sound | Three soft beeps in the last 3 seconds, then a rising chime and a vibration at time up. The chime repeats every 4 s, four times in all, until you tap the timer or Done. The speaker button mutes it on this device only (`asanarounds.sound` in `localStorage`); turning it back on plays one beep |
| Time up | Ticks nothing by itself: you tap **Done → next**. Done ticks the asana and the timer stops on the next asana's length; it waits for **Start**, so you get into the next pose first. Done in the middle of a hold stops it the same way |
| Following you | Undo, a grid tap, the other session or a new day stops the timer and shows the new asana's length. It hides when the session is finished |
| Screen and title | The screen is kept on while a hold runs or rings (where the browser allows it), and the tab title shows the countdown |

A locked phone or a page in the background cannot ring: phone browsers pause the page. The time stays right and
the chime plays when you come back. (Dumbbell Dojo's notifications and Android Clock hand-off are not used here.)
Leaving the page and coming back finds the hold where it was. It is kept in this browser (`asanarounds.hold` in
`localStorage`, never in Drive) and comes back only if its asana is still the one on screen for that session today
(it then also keeps the page on that session):

| Kept as | On return |
|---|---|
| Running | Carries on to the same end time |
| Paused | Still paused at the same time left |
| Ran out while the page was closed | *Time up*, with "Time ran out while this page was closed"; it rings only if that was at most 2 minutes ago, and a hold that ended more than 30 minutes ago is dropped |
| Time up, already rung | *Time up* again, without ringing |

Undo, Reset, Done, a grid tap, the other session and a new day forget it, as they stop the timer. The strip at the
top still asks before leaving while a hold runs, because nothing can ring while you are away
(`window.APPNAV_GUARD`; see [Moving between apps](#moving-between-apps-the-strip-home-and-back)).

### Data shape

| Item | Holds |
|---|---|
| `routine` | `poses: [{id, name, sec}]` (`sec`: the hold length in seconds, 5–600, default 30), `rounds`, `pmFrom` (the hour Evening starts, 9–20, default 12) |
| `s-<date>-am`, `s-<date>-pm` | `poseIds` and `rounds` the day was done with, `marks` and `off` (cell → time) |

A cell is ticked when its time in `marks` is later than its time in `off`. Because every tick and untick carries
its own time, the page brings its own merge: two devices' copies of one session combine cell by cell, so a phone
that had not caught up with Drive cannot wipe ticks made on the laptop (and the other way round). Every other item
merges like the rest of the apps, newest wins. Sessions older than 30 days are folded down to their totals, so the
file stays small.

### Testing

`python tools/check-asana-rounds.py` drives the built page and the source page in headless Chrome, signed out,
with every request off the local server aborted, so it cannot touch your Drive. It covers a full morning, Undo,
reloads, a pretend next day (`asanarounds.faketoday` in `localStorage`; a banner says when it is set), grid taps,
the routine editor, Start over, the theme switch, the phone (390 px) and laptop layouts in both themes with text
contrast, and the two-device merge run on the page's own merge code. The hold timer runs on Playwright's fake
clock (time moves only when the checker moves it): lengths per asana, pause, the last-3-seconds beeps, time up
ticking nothing, the chime stopping, Done leaving the next hold to wait for Start, Reset, Undo, the hold kept
through a reload (running, paused, ended 1, 5 and 40 minutes before, another asana on screen), Custom's range,
the editor's dropdowns, muting, and the end of a session. Headless Chrome plays no sound, so the checker counts
the tones the page schedules and the vibrations it asks for.
Every run happens at a fixed time on a fixed day (8 am, 9 am for the timer), because the hour decides the
session; a separate fake-clock run covers the 12:00 switch, a page left open across it, a morning in progress
after a reload, the 30-minute limit, a hold running across 12:00 and the Edit routine setting.

## Shoebox: your photos and papers in Drive

Shoebox shows your Google Drive as big thumbnails and plain folders. It keeps nothing of its own: every action
is a change to your Drive, so the Drive website and app always agree with it.

| Area | What it does |
|---|---|
| Browse | My Drive with folders first, a clickable folder path, grid or list, sort by name / newest / largest, *Load more* for big folders. Back and reload keep your place (it is in the address bar) |
| File types | Every file says what it is — *Excel*, *Word*, *PowerPoint*, *PDF*, *Google Sheet*, *Google Doc*, *Google Slides*, *CSV*, *ZIP* and so on — with its own icon and colour (Office files are a square with W, X or P; Google's own files are a page). Drive's type decides; the file's extension only counts when Drive's type says nothing |
| Places | **My Drive**, **Starred** (Drive's own stars), **Recent** (newest files first) and **Trash** |
| Find | Search by name across the whole Drive; *All / Photos / PDFs* filters every view |
| Upload | The Upload button, or drag files anywhere onto the page (a dashed line above the files says so on a computer); drop them on a folder's tile to upload straight into that folder. Several files at once, a progress bar each, Cancel and Retry |
| Look | Tap a photo for full screen (arrow keys or swipe for the next); PDFs open inside the page |
| Tidy | Rename, move (a folder picker), star, delete; **Select** to do any of these to many items at once |
| Download | Files as they are; Google Docs, Sheets, Slides and Drawings as PDF |

**Deleting only ever moves things to Drive's Trash, and it always asks first.** The question names the file (or
says how many items are going, and for a folder how many are inside it), and **Cancel** has the focus, so Enter or
a stray tap never deletes by accident; Esc cancels too. That holds for the menu, the selection bar and the Delete
key alike. After a yes, *Undo* shows for a few seconds, and the Trash view has *Restore*. Google empties Trash after 30 days;
Shoebox itself never deletes anything permanently, and `tools/build-site.py` refuses to build the page if a
`DELETE` request or an *Empty Trash* call ever appears in it.

**Sign-in.** Shoebox has its own *Continue with Google*, separate from the other pages, because it needs the
full-Drive permission (`https://www.googleapis.com/auth/drive`) where the others only see their own files. Its
token is kept under `shoebox.token`. The first time, Google shows *Google hasn't verified this app*: that is
expected for an app only you use; choose **Advanced**, then **Go to Personal Apps**. If the consent screen offers a
Google Drive tick box, leave it ticked, or the page says it has no access. *Sign out* only forgets the token in
this browser: revoking it would also sign the other pages out, because they share one Google client. To remove
the permission completely, go to https://myaccount.google.com/permissions and remove *Personal Apps*. If Google
ever refuses the full-Drive permission outright, add the `.../auth/drive` scope on the **Data Access** page of the
console project.

**Search matches the start of words**, because that is how Drive's name search works: *pass* finds
`passport.pdf`, *port* does not.

**Thumbnails.** Google's thumbnail link loads as a plain image for you as the owner (checked on the real Drive on
2026-10-04; fetching it with the sign-in token is refused by Google, so the page never tries that). If the link
fails, the page downloads the photo itself and shrinks it in the browser (photos up to 30 MB). A way that keeps
failing is skipped for the rest of the visit, and only thumbnails near the screen are fetched, so a hidden tab
loads none until you look at it. Formats a browser cannot draw (iPhone HEIC photos in Chrome, for one) show an icon, and the
viewer offers Download and *Open in Drive* instead.

**PDFs** open in the browser's own viewer where it has one (desktop Chrome, Edge, Firefox, Safari). Android
Chrome has none, so there the pages are drawn by PDF.js 6.3, loaded from cdnjs the first time you open a PDF.

**Uploads.** Files up to 5 MB go up in one request; bigger ones use Drive's resumable upload, which works
straight from the browser (a 6 MB file on the real Drive, 2026-10-04). If a browser ever blocks that route, the page first checks whether the file arrived anyway (same name, size and folder,
changed in the last ten minutes), and only sends it again, in one request, if it did not, so a blocked answer
never leaves two copies. Two files upload at a time. Whole folders cannot be uploaded yet; drop the files inside
them instead.

**Not in this version:** sharing links, *Shared with me* and shared drives, uploading a folder, downloading as
zip, video playback, offline copies, emptying Trash.

**Testing.** `python tools/check-shoebox.py` drives the built page in headless Chrome against a fake Google: a
stub of Google's sign-in script and an in-memory Drive that answers every request the page makes. Any other
request to a Google host is aborted and reported, so the checker cannot touch your real Drive. It needs Python
Playwright and Chrome, and internet for one check (PDF.js from cdnjs). It covers browsing, every action above,
Undo and Restore, both upload routes and their fallbacks, dropping files on the page and on a folder, the
thumbnail fallbacks, the type label of each kind of file, an expired sign-in, the phone (390 px) and laptop
(1280 px) layouts in both themes, and text contrast (type labels included).

## Drop Tray: one clipboard for all your devices

For moving a snippet, a command, a screenshot or a file from one laptop to another without messaging it to
yourself. Hack Shelf stays the place for things worth keeping; Drop Tray is for things in transit, and it clears
itself.

| Area | What it does |
|---|---|
| Send | **Ctrl+V** anywhere on the page (not inside a box) sends what you copied at once: text, code or a picture. Paste into the box to edit first, then **Send** or Ctrl+Enter. **Choose files**, or drag files anywhere onto the page (a dashed outline says where) |
| Pick up | Your other devices show a new drop within about 8 seconds while the page is open, and at once when you click into the page. A drop from another device is outlined for a moment, and the tab title counts drops that arrived while you were looking elsewhere |
| Copy | Text is copied exactly as it was sent, tabs and spaces included (on Windows the clipboard itself stores line ends as CRLF). Pictures are copied as PNG: a JPEG is redrawn as PNG first, because Chrome only puts PNG on the clipboard. Files have **Download**. **C** (outside a box, no Ctrl) copies the newest drop that fits on a clipboard, skipping files |
| Copy new drops to this clipboard | A switch under the device name, off until you turn it on, and per device (`droptray.autocopy`). A drop that arrives from another device goes onto this device's clipboard as soon as you click into the page, so switching laptops is: click the tab, press Ctrl+V. A browser lets a page write the clipboard only while it has the focus, so a drop that arrives while you are elsewhere waits for that click; a newer one replaces it. Text and pictures only, and only drops sent in the last hour, so a device opened after a weekend copies nothing old |
| Notify me of new drops | The second switch, also per device (`droptray.notify`), asks the browser's permission once. A notification ("New drop from Home laptop" and the first line, or the file's name) shows when a drop arrives while the page is in another tab or behind another window; clicking it brings the tab forward (through `docs/sw.js`, which Android needs). The page does not check Drive while hidden, so with this on it looks every 20 seconds; browsers slow that down in a tab left hidden for long, and it stops when the hour-long sign-in runs out |
| What each drop says | Text, Code, Link, or the file's type (Excel, PDF, ZIP, PNG…), which device sent it, when, and how big. A single web address gets **Open** (only `http` and `https` ever become links) |
| Long text | Over 12 lines (or 1,500 characters) shows the first 12 lines and *Show all N lines*. Text over 200 KB goes up as a `.txt` file; its first lines are kept for the preview, and **Copy all** fetches the rest |
| Device name | Asked once per device and kept in that browser (`droptray.device`), with **Rename** beside it. Your own drops say *from this device* |
| Pin and Delete | Pinned drops sit in their own list and never clear. Delete asks first (Cancel has the focus, Esc cancels), then offers Undo for 6 seconds; a file goes to Drive's Trash once the Undo has passed |
| Clean-up | Settings → *Clear drops after*: 1, 3, **7** (the default), 14 or 30 days, or *Until I delete them*. The setting is shared by every device. Files that no drop points at and that are over a day old (an upload whose tab closed half-way) are swept too, at most once an hour per device |

**Signed out.** Text you send waits on the device (the header says *changes waiting*) and goes up after
*Continue with Google*. Pictures and files need the sign-in first. On a device that has signed in before
(`droptray.wasSignedIn`), the first click anywhere on the page after the hour runs out signs it back in, because
any click is what lets Google's window open; the window may flash open and close. It asks once: after you close
Google's window, clicks are only clicks, and *Continue with Google* stays at the top. A click that also presses
Send or Copy shares that one sign-in rather than opening a second window.

**Not for secrets.** Text and files are stored as they are, unencrypted, in your Drive. Passwords belong in
Strongroom.

### Where the data lives

| What | Where |
|---|---|
| Text drops, the list of every drop, the clear-after setting | `Personal Apps/drop-tray.json` |
| Pictures and files, and text over 200 KB | ordinary files in `Personal Apps/Drop Tray/` |
| Device name and id, theme | `localStorage` on that device (`droptray.*`) |

| kind | id | What it holds |
|---|---|---|
| `drop`, text | `d…` | `text`, `size`, `from` (device name), `dev` (device id), `createdAt`, `pinned` |
| `drop`, file | `d…` | `fileId`, `name`, `mime`, `size`, `from`, `dev`, `createdAt`, `pinned`; long text adds `asText`, `head`, `lines` |
| `settings` | `settings` | `keepDays`: 1, 3, 7, 14, 30, or 0 for never |

A file is uploaded first and its drop is written only once Drive has it, so another device never sees a drop
whose file is not there yet. A drop never changes after it is sent except for its pin, so the shared newest-wins
merge is enough. Deletions are remembered for 60 days instead of ten years (`tombstoneDays`), so the JSON file
stays small however many drops pass through; a drop that comes back from a device left closed for longer is older
than any clear-after setting, and is cleared again.

**Sync speed.** This page polls Drive every 8 seconds while it is on screen (the other pages: 90) and saves
0.3 seconds after a change (the others: 1.5). A poll is one small request for the file's modified time; the file
itself is read only when it changed.

**The shared file helpers.** `drive-sync.js` gained `DriveStore.files` for this page: `folder(name)`,
`folders(name)`, `upload(file, {folderId, name, onProgress})`, `download(id)`, `trash(id)` and `list(folderId)`.
The uploads are Shoebox's: one request up to 5 MB, a resumable session above that, and when the browser hides
Google's answer, a look for the file before sending it again, so a blocked answer never leaves two copies. They
use the same `drive.file` sign-in as the JSON files, because the site can read every file it created, from any
device. Nothing in them deletes a file for good; `tools/build-site.py` refuses the page if a `DELETE` request or
an *Empty Trash* call appears in it.

**Testing.** `python tools/check-drop-tray.py` drives the built page in headless Chrome as two laptops sharing
one in-memory fake Drive (the sign-in is a stub, and any other request to a Google host is aborted; a laptop
looking at another window or tab is pretended by overriding `document.hasFocus` and `document.hidden`, and
notifications are recorded instead of shown), then the
source page with no Drive at all. It covers paste on one laptop and pickup on the other, both by the poll and on
clicking in; exact copies; the box and Ctrl+Enter; links; folding; pictures (PNG, and JPEG copied as PNG); files
by Choose files and by dragging, in one request and resumable; downloads compared byte for byte; text over
200 KB; pin; delete, Undo and the Trash; auto-copy (on arrival and on clicking back in, pictures, files left
alone, off by default, nothing older than an hour on a newly opened device); C; a click renewing the sign-in
(after a reload too, once only, one window with Send); notifications (behind another window, in a hidden tab by
the 20-second check, none while you look, none when off); the upload fallbacks, a failed upload and Retry, Cancel
and the 100 MB limit; signed out and an expired sign-in; the clean-up on a fake clock (30 days, 7 days, pinned, swept leftovers,
never, and 60-day tombstones); and the phone (390 px) and laptop (1280 px) layouts in both themes, with text
contrast.

**Not in this version:** staying signed in for more than an hour (that needs a server), a notification when a
drop arrives while the page is closed, the phone's Share menu sending to Drop Tray, colouring code, encryption,
sending a whole folder.

## Sign Desk: sign a PDF or a photo anywhere

For signing when you are away from home, or the laptop is off. At home, Home Hub signs the same way (and also
signs Word files, which a browser cannot open). Sign Desk *is* Home Hub's signer: `docs/sign.js` is Home Hub's
`web/sign.js`, unchanged, so the two look and work alike.

| Step | What happens |
|---|---|
| Open | **Choose a PDF or photo to sign**, drag it onto the page, or copy it and press Ctrl+V. A Word file is not opened: the page says to save it as PDF in Word, or to sign it with Home Hub at home. A PDF with a password asks for it (kept nowhere); a protected PDF's signed copy is made of pictures of its pages, with no password |
| Sign | **Signature**, **Initials**, **Text** (today's date, in handwriting or typed), **Tick ✓** (a tick or a cross in a form's box), **Pen**, and **Every page** for a selected piece, **with date** (today's date under the signature, in handwriting), and **Templates** (below). Blue or black ink; **Fine**, **Medium** or **Bold** (per device), and a signature's line is as thick whatever size you wrote it in the box |
| Save | On a laptop the signed copy downloads at once (`name (signed).pdf`); on a phone the page offers **Share…** (where the browser can share files) and **Download**. The switch *Also copy to Google Drive › Personal Apps › Sign Desk* keeps a copy there too; it is on until you turn it off, per device |

**Your signatures and initials, by name.** The first is drawn when you first press Signature (or Initials) and is
called *My signature* (*My initials*). Keep as many as you need, one for each bank's specimen signature for example:
in the signer, **+ New signature** draws another and asks its name (*HDFC*, *SBI*); the names are buttons, the one
used last stays chosen on each device, and **Rename**, **Draw again** and **Delete** work on the chosen one. The page
lists them all under *Your signatures and initials*, with **Rename** and **Delete** (it asks first; Esc keeps it).
They are kept in `Personal Apps/sign-desk.json` in your Drive, so every device you sign in on has them, and a
deleted one is kept there as a deletion, so a device still holding a copy drops it. The single signature and
initials saved before names read as *My signature* and *My initials*. Signed in, the signer waits for its first
look at Drive (at most 5 s) before offering an empty pad, so a new device never replaces a saved signature with a
quick scribble. Signed out, the page says to continue with Google first.

**Form templates.** Place everything on a form you sign often, then **Templates › Save as template** and name it.
Opening a document with the same pages (number and sizes) offers it, on any device you sign in on: **Use it**
places each piece where it was, with today's date. Templates are items of `sign-desk.json` (kind `tpl`), so they
follow you like the signatures, and Home Hub has them too.

**Signed copies in Google Drive.** The page lists the copies kept in `Personal Apps/Sign Desk/`, newest first, with
**Download**, **Share…** (where the browser can share files) and **Delete**. Delete asks first (Cancel is chosen),
then takes the copy off the list with **Undo** for 6 seconds; after that it goes to Google Drive's Trash, where
Google keeps it 30 days. **Clear signed copies after** 7, 30 or 90 days (or Never, the default) sends older copies
to the Trash whenever a device looks at the list; the setting is shared by your devices. Documents themselves are
never stored, except the signed copies you keep.

**The same as Home Hub's.** Home Hub (at home) shares this very file: Google Drive for desktop keeps
`sign-desk.json` on the laptop, and each time Home Hub's signer opens it reads the file, keeps the newer of each
item (deletions too) and writes its own changes into it, editing it in place (so Drive keeps it as the file this page
may open). A signature, initials or template made in either app is in the other once Google Drive has synced.
`tools/sign-desk-items.example.json` is the shape both keep to; Home Hub has the same file in its tests, and the
checker compares the two.

**Libraries.** PDF.js 6.3.289 and pdf-lib 1.17.1 from cdnjs, the Caveat 5.3.0 font from jsDelivr: the same
versions Home Hub serves from its own folder.

**It is a picture of your signature**, as when you sign on paper and scan it. It is not an Aadhaar eSign or a DSC
signature, which some government forms require.

**Testing.** `python tools/check-sign-desk.py` drives the built page in headless Chrome as a laptop and a phone on
the fake Google Drive from `check-drop-tray.py`, then the source page with no Drive. PDF.js, pdf-lib and the font
are answered from Home Hub's copies beside this repo (no internet needed); if Home Hub is not there they come from
the CDNs and the checker says so. It covers: `docs/sign.js` being Home Hub's; signed out, then in; Word and other
files explained, not opened; signature, initials on every page and ticks on a plain page, a page turned 90 degrees
and a page with a crop box, each landing inside its box in the downloaded PDF and nowhere outside it; the copy in
Drive (the same bytes); the phone getting the laptop's signature, Share and Download, the switch off and
remembered; paste and drag; several signatures by name, renamed and deleted on the page, the phone following;
a template saved on the laptop offered to the phone and placed there; a PDF with a password opened and signed,
its copy without a password; the signed-copies list, Download, Delete with Cancel and Undo, and the clear-after setting (a 10-day-old copy
trashed at 7 days, a 2-day-old one kept, nothing touched at Never); 390 and 1280 px in both themes with 4.5:1
contrast.

## Order Again: the dish worth ordering again

For the restaurants you try. At each one you have several dishes, and usually one is the one to get. Order Again
keeps that pair (the place and the dish to order) and the dishes to skip, so next time you know what to order there,
or where to go for a good biryani.

| Screen | What it does |
|---|---|
| Places (opens first) | Search a place or a dish; **Recent**, **Near me** or **A–Z**; area chips. Each card shows the name, area · cuisine, the ★ dishes as its headline (the 👍 ones when there is no ★), what to skip, how many dishes and the last visit, and the ★ dish's photo |
| Dishes | Every dish as a pair: "★ Boneless Chicken Biryani — Meghana Foods · Koramangala". **Best first** sorts ★, 👍, 😐, 👎, then the most recent; a search matches the dish, its note and its place |
| A place | Its dishes grouped Must order, Good, OK and Skip, each with photo, price, note and "Tried 3× · last 12 Nov", **Had it again today** and **Edit**. Above them: **+ Add a dish here**, **Open in Google Maps**, **Save location here** and **Edit place** (which has Delete place) |
| + Add a dish | One screen: the restaurant (pick a saved one, or type a new one with its area and cuisine; the last area used is filled in), the dish, one of four verdicts, then an optional photo, price, date and note. On a place's page it starts at that place, with **Change** |

**The four verdicts:** ★ Must order, 👍 Good, 😐 OK, 👎 Skip. Skip is kept on purpose, so you never order it again.

**The same dish, the same place.** A dish typed again at a place where it is already saved (case, spacing and
punctuation do not count) is the same dish: saving adds the day to its tried dates instead of making a copy, and the
form says so before you save. A new place typed with the name and area of one you already have goes into that one
("Added to Meghana Foods, which you already had"); the same name in another area is a separate branch.

### Near me

| Where | What happens |
|---|---|
| **Near me** in the list | Asks the browser where you are each time you tap it, then sorts by straight-line distance: "100 m", "5.4 km". Places with no saved location follow under *No location saved*. A refused location says so and goes back to Recent |
| **Save my location here** on a new place | Stores where you stand as the place's location, for adding it at the table |
| **Save location here** on a place | Adds or moves the location later, while you are there |
| + Add a dish | If the page may already use your location, the saved place within 300 m is offered first ("At Andhra Spice? · 100 m"); if not, a **Places near me** button asks. Nothing asks for your location by itself |
| Open in Google Maps | `https://www.google.com/maps/search/?api=1&query=` with the saved coordinates, or the name and area. No map is drawn in the page and no map key is used |

### Photos

- A photo is redrawn on the device before it is kept: longest side 1600 px, JPEG at 0.82 (a few hundred KB). That
  also drops the camera's own data, such as where it was taken. A format the browser cannot open (an iPhone HEIC
  in Chrome on Windows, for one) is refused with a note.
- It waits in this browser's IndexedDB (`orderagain` › `pending`) and the dish stores `{lid}`. Once signed in, and
  once the page has found `Personal Apps` in Drive (so a first sign-in never makes two of it), it uploads to
  `Personal Apps/Order Again/` and the dish then stores `{fileId}`. Signed out, offline, or after a failed upload it
  keeps waiting and shows *Waiting to upload*; it is tried again when you come back to the page, when the
  connection returns, and every 30 s while anything waits. Your other devices show *Photo still on the device that
  took it* until then.
- A photo is downloaded once per device and kept in IndexedDB (`orderagain` › `photos`), so it is not fetched again
  on the next visit. Place cards load theirs only when scrolled near.
- Removing a photo, deleting a dish, or deleting a place with its dishes sends the files to Drive's Trash (after the
  6-second Undo, for deletes). A trash that cannot be sent yet (signed out) is kept in `orderagain.trash` and sent
  later. The build refuses the page if a `DELETE` request or an *Empty Trash* call appears in it.

### Data shape

| kind | id | What it holds |
|---|---|---|
| `place` | `r…` | `name`, `area`, `cuisine`, `note`, `lat` and `lng` when saved, `createdAt` |
| `dish` | `d…` | `placeId`, `name`, `verdict` (`must`, `good`, `ok`, `skip`), `price` (a number or `''`), `note`, `tried` (local `YYYY-MM-DD` dates), `photos` (`{fileId, at}` or `{lid, at}`), `createdAt` |
| `settings` | `settings` | `lastArea` |

Places and dishes are separate items, so the shared newest-wins merge never lets an edit to a place undo an edit to
one of its dishes. Settings › **Export a backup** writes `order-again-YYYY-MM-DD.json` (`format: 'order-again'`;
photos stay in Drive and are not in it). **Import a backup** takes that file or the Drive file itself, refuses
another app's, and keeps whichever copy of each entry is newer. Settings › Developer › **Pretend today is** moves
this browser's date (`orderagain.faketoday`), with a banner while it is on. Settings and the guide show under the
list only, so a place and the form stay about the food.

Kept on this device only (`localStorage`): `orderagain.theme`, `orderagain.faketoday`, `orderagain.trash`. Leaving a
half-typed dish through the strip asks first (`window.APPNAV_GUARD`).

**Testing.** `python -I tools/check-order-again.py` (under a minute, headless Chrome) drives the built page as a
phone and a laptop on the fake Google Drive from `check-drop-tray.py`, then the source page with no Drive. It covers:

| Part | Checked |
|---|---|
| Places and dishes | Save refusing an empty form and a missing verdict; grouping by verdict; the ★ headline and the skip line; Dishes best first and a search across places; area chips, A–Z and Recent; a place typed again in the same area; tried again by button and by typing; edit; delete and Undo for a dish and for a place with its dishes; markup typed as a name staying text; a reload |
| Near me | Playwright's geolocation at fixed points: the order, the exact distance text, the 300 m offer, the Maps links, saving a location later, a refused location |
| Photos | Added signed out and kept over a reload; a failed upload retried; shrunk to 1600 px; the same bytes on the laptop; not downloaded twice; the large view; removal and delete sending files to the Trash, never `DELETE`; an edit on one device reaching the other |
| Backup, layout | Export and import, another app's file refused; 390 and 1280 px in both themes with 4.5:1 contrast, no sideways scroll, 44 px verdict buttons |

`--only=places`, `near`, `photos`, `backup`, `layout` or `site` runs one part. Not covered: a real camera, a real GPS
fix and its permission prompt, and HEIC photos from an iPhone.

## Time Took: how long things take

For the everyday things worth timing: how long 1 litre of milk takes to warm on the small stove (and that it
boils over at 26 minutes), or how long home to office takes by walk and two buses against the metro. Time Took
keeps each timing with the details that explain it, so next time it can say how long it usually takes, ring a
little before that, and show what makes it faster or slower.

| Screen | What it does |
|---|---|
| Now (opens first) | The running timers, then one button per activity (most recently used first, with "usual 26 min" or, learnt from the Log, "usually 24 min · 5 runs"), **+ New activity** and **✎ Already happened**. An empty page offers two examples to start from, *Warm milk* and *Home → Office* |
| A running timer | Big elapsed clock from the stored start time (so it survives a locked phone, a reload or another device), and with a ring time a countdown to it with a filling bar ("17:00 left", then "2:00 over"); for a trip, the legs; the ring line (**🔔 Ring at**, **🔊 Test**, on a phone **⏰ Phone timer**); **■ Stop** and **Discard** (with Undo). The start time (**Started earlier?** −1 / −2 / −5 min or a typed time) and the details fold under one line that still shows them ("Started 7:00 am · 1 L, small"), so two timers fit on a phone screen; while timers run, the page's one-line description steps aside. Several can run at once; tapping an activity that is already running goes to its timer instead of starting a second |
| Stop | For an activity that keeps its runs: saves the end time at once, then asks how it went (the details again plus the ones asked only at the stop, like *Outcome*, the legs, a note); **Later** keeps it as it is. For one that keeps none: saves nothing and says how long it took, with **Keep it** to save that one run |
| ✎ Already happened | The activity (or a new one), the date, start and end times *or* start and minutes *or* just minutes, the details, the legs with their minutes (they add up to the total when no total is given), a note |
| Log | Finished timings of the last 30 days, newest first, by day: duration, time range, detail chips, and for a trip a bar split by leg with "🚶 8 · 🧍 6 · 🚌 500D 32" under it. **Show older (N)** adds 90 days at a time (a year of two trips a day, 730 runs, took about a second to draw at phone speed, measured with Chrome's CPU slowed 4×). A filter per activity. A tap opens it to edit or delete (with Undo) |
| Insights | Per activity: runs, usually (the median), fastest, slowest, the last ten; **Compare by** any detail, the start hour or (trips) the route, each with its median and count; for a trip, the usual route leg by leg, the slowest part and the usual waiting. Rename, mark as a trip, or delete the activity here |

**Details.** Each timing carries free *detail = value* pairs. An activity remembers its details in order; a detail
added at the stop is an *end detail* (asked at the stop, never filled in at the start). Starting fills the start
details from the last timing (1 L, small stove), and each row offers the values it has had as one-tap chips, most
used first. Values are compared ignoring case, accents, punctuation and spacing.

**Usual time (changed 21 Dec 2026, Ravi's choice).** Warm milk takes 26 minutes every time, so an activity has a
**usual time** you set: when adding it, or in Insights. It wins over everything else. Only an activity with none
learns it: the median of the finished timings whose start details match this one (same Quantity, same Stove), or
with none, of all its timings. Before this, the usual time was always learnt, so a 2-minute test run pulled Warm
milk to "usually 25".

**The ring** goes off **exactly at the usual time**, pre-filled on every start and changeable for that run; a
changed time offers *Make 28 min the usual time for Warm milk*. (It used to come 15 % early, 21 for 25, which looked
wrong.) It says what it is based on ("Your usual time: 26 min", or "based on 3 runs with Quantity = 1 L, Stove =
small"). Changing a detail moves a learnt ring, unless a ring time was typed by hand. It is on by default except
for trips; switching it off is remembered per activity (`ring` on the activity). When it comes due it chimes every
3 s until tapped, for at most a minute, and the run keeps `rungAt` so another device does not ring it too. A page
that comes back to a ring time up to 2 minutes late rings then (a phone that slept through it); later than that the
card only says *Ring time passed*. The bar says the ring time and, when late, how late: "Boil eggs: 12 min, its usual
time. It is 14 min now. Check it now." While a ring waits or rings, the page asks the browser to keep the screen on.

**⏰ Phone timer** (on a phone, beside the ring) hands the ring to the phone's own Clock app, which rings even when
the phone is locked. Android takes it straight from a link (`AlarmClock.ACTION_SET_TIMER`, as Spine Bell does).
iPhone has no such link, so the first tap shows how to make a one-step Shortcut once (*Start Timer* for *Shortcut
Input* seconds, named **Time Took timer**); after that the button runs
`shortcuts://run-shortcut?name=Time%20Took%20timer&input=text&text=<seconds left>`. Settings has the same set-up.
Neither has been tried on a real phone yet.
**No web page can ring while the phone is locked or another app is in front**, so the page must stay open on
screen; it says so beside the ring and in Settings.

**iPhone: keeping the sound awake.** On 21 Dec 2026 the iPhone (installed app, screen on, silent switch on) showed
the ring's banner on time but made no sound, while Android rang. Safari lets a page start sound only inside a tap,
and the ring comes from the clock many minutes after the last tap, by when iOS has put the unused sound to sleep
(Asana Rounds rings within a minute of its tap, so it never met this). Since then the tap that starts a timer with a
ring plays a silent sample, and until the ring has rung a loop of noise far below hearing keeps the sound awake
(with *Ring on silent* that pauses music from other apps while a ring waits). If the sound is asleep anyway, the
card says to tap the page once, and the ringing bar says *No sound? Tap here to hear it*: a tap on it plays the ring
at once. **🔊 Test** beside the ring and **Test the ring sound** in Settings play it on demand. Whether this cures the
iPhone was not yet confirmed on the phone when it shipped.

**Log or not.** Each activity has a switch, *Save each run to the Log*: Warm milk can be just a timer while
Home → Office saves every trip to compare routes. Trips save by default, others don't; ticking *It has parts* in the
new-activity form ticks it too. Typing a run in with **✎ Already happened** always saves it, with the minutes
pre-filled from the usual time.

**Trips in legs.** An activity marked *It has parts, like a commute* times legs: **Next leg** chips for Walk, Wait,
Bus, Metro, Train, Auto, Cab, Bike and Other, each with an optional label (the bus number). The last trip's route
comes back one leg at a time as the first chip (*Bus 500D ›*), so a usual commute is one tap per change, and a
new trip starts on the usual first leg. **↶ Undo last leg** takes back a wrong tap. A leg lasts from its tap to the
next one; the first starts with the timer.

### Data shape

| kind | id | What it holds |
|---|---|---|
| `activity` | `a…` | `name`, `trip`, `keys` (start details), `endKeys` (stop details), `usual` (minutes you set, when set), `keep` (Stop saves runs to the Log; missing means "if it is a trip"), `ring` (the last on/off choice, when made), `createdAt` |
| `run` | `r…` | `activityId`, `start` and `end` (ms; `end` is null while it runs), `mins` (typed, with no times), `day` (local `YYYY-MM-DD`), `fields` (`[{k, v}]`), `legs` (`[{mode, label, at}]` timed or `[{mode, label, mins}]` typed), `note`, `ringOn`, `ringMin`, `ringAuto`, `rungAt`, `createdAt` |

Leg modes are stored as `walk`, `wait`, `bus`, `metro`, `train`, `auto`, `cab`, `bike`, `other`: never rename them. A
running timer is an ordinary item, so it syncs like any other and the newest change wins. Settings › **Export a
backup** writes `time-took-YYYY-MM-DD.json` (`format: 'time-took'`); **Import a backup** keeps whichever copy of
each entry is newer and refuses another app's file.

Kept on this device only (`localStorage`): `timetook.theme`, `timetook.silentRing`, `timetook.shortcut` (the
iPhone Shortcut was made), `timetook.rang` (rings this
device already rang or found too late, so a reload does not ring again), and `timetook.local` for the browser-only
copy. Leaving a half-typed timing through the strip asks first; running timers simply keep running.

**Testing.** `python -I tools/check-time-took.py` (about 3 minutes, headless Chrome) drives the built page on
Playwright's fake clock, so a 26-minute wait is a jump, and the fake Google Drive from `check-drop-tray.py`. Tones
are counted as oscillators started and the screen-awake lock is a stub. It covers:

| Part | Checked |
|---|---|
| Timer | The examples; start at once; details saved as typed; Started earlier; the stop saved at once and the finish form; last time's start details but not its outcome; the ring offered at the usual time and its basis; the screen kept on; two timers at once; the chime, again 3 s later, stopped by a tap; *Rang*; Later; Discard with Undo; a reload |
| Ring | The ring moving with the details and their chips; a typed ring time kept; 20 minutes late: no ring and *passed*; 1 minute late: it rings; ring off remembered per activity; *Ring on silent* asking for and giving back the playback session |
| Legs | The first leg; leg minutes from taps; the bus number; Undo last leg; four timed legs saved; the usual route offered one tap at a time with its label; 44 px buttons at 390 px |
| Already happened | Refused with no time; minutes only; start and end; start and minutes; value chips most used first; a new activity in the form; a new trip from Now; legs adding up to the total |
| Insights and Log | Tiles, last runs, compare by a detail, by hour and by route against the same sums done in Python; leg by leg, slowest leg, waiting; rename; Log order by day, the leg bar's proportions and its words, chips, the filter; an edit keeping leg times; delete with Undo |
| Polish | Usual-time boxes with no made-up number; a second tap on a running activity going to its timer; the countdown and its bar; the fold closed by default and showing the details in one line; two timers' Stop buttons on a 390 × 844 screen; the plain ring wording, early and late; counting over; the Log's 30 days and Show older; no Phone timer on a computer |
| Phone timer | As an iPhone: the first tap explains the Shortcut and opens nothing, then runs it with the 720 s left, remembers it, and the next tap goes straight there with the time now left. As Android: the `SET_TIMER` intent with the seconds and the activity's name |
| Usual time | A new activity with a usual time: the ring pre-filled and on, "Your usual time", the start button; a changed ring offered as the usual and made so; ringing exactly at it; Stop keeping nothing, with *Keep it* saving one run; changing the usual time and the Log switch in Insights; a set usual time beating learnt runs; Already happened pre-filled and following the activity chosen |
| Sound asleep | With the context reporting *suspended* (as iOS does): the card asks for a tap, the bar says *Tap here to hear it*, a tap on it chimes at once and the ring goes on; the start tap's silent sample, the keep-awake loop only while a ring waits, and both Test buttons |
| Phone and laptop | A timer started on the phone shows on the laptop from the same moment with its details, is stopped there, and leaves the phone |
| Layout | 390 and 1280 px in both themes: no sideways scroll, 4.5:1 contrast |

`--only=timer`, `ring`, `usual`, `polish`, `asleep`, `legs`, `past`, `insights`, `devices`, `layout` or `site` runs one part. Not covered: a real
iPhone (the ring with the silent switch, the screen staying on, a timer surviving a locked phone on a bus).

## Health Record: test results over time

A lab report says how you were on one day. Health Record keeps the numbers from every report together, so you can see
what changed, what is outside its range, and when to test again. It compares each value with the range printed on that
same report, which you copy in with it. It has no ranges of its own and says nothing about what a result means: that is
a question for a doctor.

| Screen | What it does |
|---|---|
| Latest (opens first) | **Next tests** with their dates; then every test with its latest value, *In range*, *Below its range* or *Above its range* in words, the value before it and a small line of the last eight. A chip shows only those outside their range; from nine tests on, a search box |
| One test | The value, a chart over time with the latest range shaded, a table of every result with its own range and lab, *Test again*, rename, delete |
| Reports | Each report with its date, lab and tests; a tap opens it for changes |
| For a doctor | One table of the latest values, up to three earlier ones and the ranges: print it, save it as a PDF, or copy it as text; optionally only what is outside its range |

**Adding a report.** One date, one lab, as many tests as it has. **Same tests as last time** lists them with their units
and ranges, so only the values are left to type; lines without a value are not saved. A half-typed report is kept on the
device, because a phone may drop the page while you look at the PDF.

**Paste results.** Copy the text of a report and paste it. A line is taken when it has a name, a value, and a unit or a
range; when a PDF gives every cell on its own line, they are put together again. Each line it reads becomes a row with
the original text under it, to check before saving. The text is read in the page, is sent nowhere and is not kept. A
test it already knows keeps its name, also under a name it had before.

| What counts | Rule |
|---|---|
| Outside the range | Below the low end or above the high end; the ends themselves are inside. Either end may be empty (*up to 200*, *40 or more*) |
| `<0.5` and `>90` | Kept as typed, and judged only when the answer is certain (`<0.5` against 0.4 to 4 is not) |
| Words (*Negative*, `120/80`) | Kept and shown, never judged or drawn |
| Another unit | Never on the same chart: the chart uses the unit of the latest result, the table has all of them |

**The next test, in Event Log.** *Test again* takes an interval (counted from the last result) or a date, for a whole
report or one test. Tests due on the same day become one planned event in `event-log.json`, under your type named Health
(made if there is none), so Home shows it when it is near. Saving a newer result ticks it off and plans the next one; a
date that was made and overtaken on the same day is just removed, so typing in old reports leaves no trail. An event you
renamed, moved, skipped, ticked or deleted in Event Log stays as you made it. One switch in Settings turns all of it off.

The page writes that file as Home does: through `docs/event-core.js`, with its own copy (`health.eventlog`), and only
when both files have been read from Drive or you are signed out. Home, Event Log and Health Record look into each
other's copies, so it also works signed out in one browser.

**Data.** `Personal Apps/health-record.json`, one item per thing so two devices can add at once:

| kind | id | What it holds |
|---|---|---|
| `test` | `t…` | `name`, `aka` (names it had before), `every` (months, 0 for not planned), `on` (a date you chose) and `onLast` (the last result when you chose it) |
| `report` | `p…` | `date`, `lab`, `note`, `files` (`[{id, name}]` in `Personal Apps/Health Record/`), `results` (`[{t, v, u, lo, hi}]`: test, value as typed, unit, range), `createdAt` |
| `settings` | `settings` | `log`: false keeps the dates out of Event Log |

It is an ordinary file, not encrypted like Strongroom's: whoever can open your Drive or your browser can read it. The
page removes no file from Drive; taking an attached report off leaves it in its folder. On the device only:
`health.theme`, `health.draft`, `health.doc` and `health.eventlog` (the copies), and `health.local` for the browser-only
copy. **Export a backup** writes `health-record-YYYY-MM-DD.json`; importing keeps whichever copy of an entry is newer.

**Testing.** `python -I tools/check-health-record.py` (about 45 seconds, headless Chrome, the fake Google Drive from
`check-drop-tray.py`; every name and number in it is made up). `--only=read`, `report`, `edit`, `again`, `devices`,
`doctor`, `layout` or `site` runs one part, so parts can run side by side.

| Part | Checked |
|---|---|
| `read` | Twenty ways a lab writes a line and what must come out; page numbers, ages, dates and phone numbers left alone; one cell per line; the sample's date; values and ranges, ends included |
| `report`, `edit` | Every refusal in the form; Enter not saving; Same tests; chart, table, units; Back never leaving the page; rename, join two names, delete, each with Undo; the draft |
| `again` | Dates at the end of a month; one event per date; ticked off, moved, switched off; what you did in Event Log respected; Home and Event Log showing it at once, signed out |
| `devices` | Typed signed out on the phone, seen on the laptop; no date added twice; a report file whole and in its folder; a failed upload said; nothing deleted in Drive |
| `doctor`, `layout`, `site` | The table, the copied text, print from the dark theme; backups; 390 and 1280 px in both themes: nothing sticking out, no broken headings, 4.5:1 contrast |

Not covered: real lab PDFs (the lines tested are written after common formats), a real iPhone, and the real Drive.

## Sign-in details worth knowing

- The Google token lasts one hour. After that the pages show *Continue with Google* again; one tap, no consent
  screen. Data entered while signed out is kept and uploaded after the tap.
- Sign out from the status pill at the top of any page.
- If a browser blocks the Google pop-up, allow pop-ups for the site once.

## Where things live

`docs/` is the only place the apps live now. `docs/river-rapids/` and the other game folders were copied in from
the old `Documents/FromClaude/FromClaude/Personal` folder and are linked from the launcher.

`archive/` is gitignored — it exists on disk only, never in the repo, and holds copies kept purely for reference:

- `archive/from-claude-2026-09-03/` — the 3 September Dumbbell Dojo, Spine Bell and Tally Board (artifact
  versions, no Drive sync).
- `archive/superseded/` — `dumbbell-dojo-artifact-2026-09-06.html` (the last artifact-database version, which
  used to sit in a tracked `artifacts/` folder) and `vroom-valley.v1.bak` (which used to be served publicly from
  `docs/vroom-valley/`). Nothing reads either; both remain recoverable from git history as well.

## Repository layout

- `docs/` — the site. `tools/build-site.py` regenerates the fourteen pages from the sources below (and adds the
  strip's script to each); run it after editing any source. It leaves `docs/data/keycap-atlas.json` alone unless the gitignored `seed/export/` folder
  is present. `docs/sw.js` is the service worker: the offline copies and the notifications (not built, edit in
  place; see [Opening with no signal](#opening-with-no-signal)).
- `keycap-atlas.html`, `strongroom.html` — page sources (artifact-style fragments; the build adds the storage layer
  and the HTML skeleton).
- `site/dumbbell-dojo.html`, `site/tally-board.html`, `site/spine-bell.html` — page sources (originally exported
  from their artifacts, now maintained here); the build swaps their storage code for the Drive layer and moves
  the sign-in control into the header. Dumbbell Dojo's muscle maps (which muscles each exercise and each day
  works, front and back) live in the source as `EXM` and `MM_SHAPES`.
- `site/event-log.html` — page source, hand-written and Drive-native: it calls `DriveStore` directly and falls
  back to browser-only storage when `drive-sync.js` is absent, so it opens straight from the filesystem. The
  build only injects the two script tags, then asserts the store is wired, that the page uses no `innerHTML`,
  and that no function is declared twice (a duplicate is hoisted over the first and wins silently).
- `docs/event-core.js` — Event Log's dates, states, repeats and calendar entries, shared with Home's *From Event Log*
  list; not built. The source page loads it as `../docs/event-core.js`, which the build points at `event-core.js`.
- `site/hack-shelf.html` — page source, built exactly like Event Log. Because it renders text and code you typed,
  the build refuses every markup-string API (`innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`),
  where Event Log's build refuses only `innerHTML`.
- `site/asana-rounds.html` — page source, built like Hack Shelf (same ban on markup-string APIs and duplicate
  functions). The build also asserts the store is opened with the page's own cell-by-cell merge.
- `tools/check-asana-rounds.py` — Asana Rounds' checker (see *Testing* in the Asana Rounds section).
- `site/shoebox.html` — page source for Shoebox. It does not use `drive-sync.js`: it has its own full-Drive
  sign-in and calls the Drive API itself, so the build injects only `config.js`. The build also refuses every
  markup-string API, any `DELETE` request or *Empty Trash* call, and a duplicate function declaration.
- `tools/check-shoebox.py` — Shoebox's checker (see *Testing* in the Shoebox section).
- `site/drop-tray.html` — page source for Drop Tray, built like Hack Shelf (every markup-string API and a
  duplicate function are refused) and, like Shoebox, refused if it ever sends `DELETE` or empties the Trash.
  The build also asserts its 8-second poll and its 60-day tombstones.
- `tools/check-drop-tray.py` — Drop Tray's checker (see *Testing* in the Drop Tray section).
- `site/sign-desk.html` — page source for Sign Desk, built like Drop Tray. It loads `../docs/sign.js`, which the
  build points at `sign.js`.
- `docs/sign.js` — Home Hub's signer (`home-hub/web/sign.js`), copied unchanged; not built. The build and
  `tools/check-sign-desk.py` refuse it if it differs from Home Hub's copy beside this repo.
- `tools/check-sign-desk.py` — Sign Desk's checker (see *Testing* in the Sign Desk section).
- `site/order-again.html` — page source for Order Again, built like Drop Tray (every markup-string API, a duplicate
  function, a `DELETE` request and an *Empty Trash* call are refused). The build also asserts its photos folder.
- `tools/check-order-again.py` — Order Again's checker (see *Testing* in the Order Again section).
- `site/time-took.html` — page source for Time Took, built like Order Again (every markup-string API, a duplicate
  function and a `DELETE` request are refused); it keeps no files beside its JSON.
- `tools/check-time-took.py` — Time Took's checker (see *Testing* in the Time Took section).
- `site/health-record.html` — page source for Health Record, built like Order Again. It also loads
  `../docs/event-core.js`, which the build points at `event-core.js`, and opens Event Log's file with its own cache key.
- `tools/check-health-record.py` — Health Record's checker (see *Testing* in the Health Record section).
- `docs/index.html` — Home, hand-written in place. The build checks that every link opens in a new tab, that the
  manifest and its icons exist, that `sw.js` is registered and the `home.json` store is wired, and refuses every
  markup-string API and a duplicate function.
- `docs/app-nav.js` — the strip at the top of every page (not built, edit in place). The build adds its script tag
  right after `<body>` on the fourteen app pages and checks that every page loads it exactly once, that its app list
  matches Home's cards and that it uses no markup-string API.
- `tools/check-nav.py` — the strip's checker (see *Testing* in Moving between apps).
- `tools/check-offline.py` — the offline checker (see [Opening with no signal](#opening-with-no-signal)).
- `docs/manifest.webmanifest`, `docs/icons/` — what makes the site installable; `tools/make-icons.py` redraws
  the icons.
- `tools/check-launcher.py` — Home's checker (see *Testing* in the Home section).
- `tools/check-event-log.py` — Event Log's checker, and that of Home's *From Event Log* list (see *Checking it* in the
  Event Log section). Needs `pip install python-dateutil`; its pretend Drive is the one in `check-dumbbell-dojo.py`.
- `seed/shortcuts.txt`, `seed/build-seed.mjs` — the starter shortcut set and its builder.
- `seed/ocr-notebook-to-csv.py` — turns OCR text of a scanned password notebook into the vault's import CSV.
- `seed/text-notebook-to-csv.py` — the same for a notebook already typed as plain text (blank line between
  entries). It reuses the OCR script's block parser, so the two stay in step.
- `tools/cdp.py` — drives an already-running Chrome (started with `--remote-debugging-port=9222`) through
  Playwright, for screenshotting a page while working on it. A dev convenience; the site does not need it.
- `seed/export/` — gitignored. The per-shortcut JSON exported from the old Keycap Atlas artifact; present it and
  `build-site.py` regenerates `docs/data/keycap-atlas.json`, absent it leaves that file alone.

## Getting existing passwords in

Never paste real passwords into a Claude conversation. Use Strongroom's own importers: **Settings → Paste a
list** (one account per line, or `Label: value` blocks) or **Settings → Import a file** (CSV from Chrome, Edge,
Bitwarden, 1Password, Excel, or this vault). Bank, Card, Wi-Fi and Identity types are inferred from labels; extra
fields hold account numbers, PINs, expiry dates and the like. For a scanned notebook, run local OCR and
`seed/ocr-notebook-to-csv.py`; only masked summaries are printed.

### Entry types

Login, Bank, Card, Wi-Fi, Secure note, Identity and Other are built in. Beyond those, the Type dropdown in an
entry ends with **+ Add a new type…**: pick it, name the type (up to 24 characters), and save. The name is
stored on the entry itself, so it is encrypted and syncs like the rest of the vault — there is no separate
list of types to keep in step. Every type in use then shows up in the left rail with its count, and in the Type
dropdown of every other entry.

Typing a name that already exists reuses it whatever the capitalisation, and typing a built-in name (“Card”)
maps back to the built-in. A custom type disappears on its own once no entry uses it. An import keeps an
unrecognised `type` or folder column as a custom type instead of dropping it to Login.

### A login used on more than one site

Some accounts sign in on two addresses with the same username and password — EPFO's Unified Portal and its
Passbook site, for example. Keep them as **one** entry (two entries would also flag the password as reused):
the main address goes in *Website*, and the other in an extra field. **+ Website** in the editor adds that
field for you, labelled *Other website*; rename it (“Passbook”). Any extra field whose value is a web address
— `https://…`, `www.…`, or a bare domain like `example.gov.in` — gets **Open** and **Copy** buttons in the
entry, exactly like *Website*, and search finds the entry by either address. A field marked secret never
turns into a link. It is an ordinary extra field, so nothing about the stored entry, the CSV export or the
import changed. Links only ever open as `http(s)://`; anything else gets `https://` in front.

### Light and dark

The sun/moon button in the header (and in the corner of the lock screen) switches between light and dark.
**Settings → Appearance** has *Auto / Light / Dark*; Auto follows the device's own setting and is the
default. The choice is kept in this browser (`sr.theme` in `localStorage`), not in the vault, because the lock
screen needs it before anything is decrypted — so each device keeps its own. A small script in `<head>`
applies it before the first paint, so the page never flashes the other theme.

### Keyboard

`/` jumps to search. **Enter** in the search box opens the top match, **↓** opens the next one and moves into
the list, and **↑ / ↓** anywhere else walk through the results. **Esc** closes the open entry first, then
clears the search. Rows also have one-click copy buttons for the username and the password (shown on hover
on a laptop, always on a phone); a copy button turns into a tick for a moment when the copy worked.

The rail remembers the last view between visits, with one exception: unlocking always leaves a health view
(*Weak*, *Reused*, *Older than a year*) for *Everything*, because a short health list right after unlocking looks
like missing entries. A type view such as *Login* is a deliberate choice and stays.

## Adding an app in Keycap Atlas

**+ New app** beside the *Apps* heading opens the Add dialog with the app set to *+ New app…* and a name box. The
same choice sits at the bottom of the App list when adding or editing any shortcut, so a shortcut can also be moved
into a new app. An app is only the name on its shortcuts: it appears with the first shortcut you save under it and
leaves the list when its last one is deleted or moved. A new name that differs only in case or spacing from an
existing app (*claude code* for *Claude Code*) files under the existing one instead of making a twin.

## Keys notation in Keycap Atlas

Join simultaneous keys with `+`, separate steps with a space: `Ctrl+Shift+P`, `Ctrl+K Ctrl+S`, `g i`, `Alt+H O I`.
`Win`, `Cmd`, `Opt`, `Super` are understood; on macOS entries they render as ⌘ ⌥ ⇧ ⌃. Switch the Add dialog to
*Command line* for things like `caffeinate -t 3600`; those render as a copyable command chip.

## The earlier Claude artifacts

The first versions of these pages were Claude artifacts using the artifact database. They still exist but are
superseded by this site; nothing new should be entered there. Their data was exported to `seed/export/`.
