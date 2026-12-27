/* event-core.js: what Event Log knows about dates, kept in one file because two pages need it: Event Log itself
 * (site/event-log.html) and the "From Event Log" list on Home (docs/index.html). Every function but the last takes
 * records and gives an answer, touching no page and saving nothing. Not built; edit in place.
 *
 *   EventCore.make({items: function(){return the items map}, today: function(){return 'YYYY-MM-DD'}})
 *     .events() .rules() .types() .typeOf(e) .ruleOf(e) .getSettings()
 *     .stateOf(e)            done | cancelled | missed | planned; missed is worked out, never stored
 *     .isArchived(e)         has it left the active views?
 *     .reconcile()           {writes, capHit}: the records to save so that every repeat has its next dates
 *     .due(days)             {list: [{e, late, more}], next}: what wants attention now, and what comes after it
 *     .behind(days)          a repeat has a date within so many days that is not a record yet (run reconcile)
 *   EventCore.nextDates(rule, from, to, limit)         the dates of a repeat
 *   EventCore.remind(eventOrRule, {lead, time}, now)   one calendar entry that reminds you, or why it cannot
 *   EventCore.googleUrl(reminder, details, timezone)   the link that opens Google Calendar with that entry filled in
 *   EventCore.follow(store, key, changed)              pick up what the other page did in this browser
 *
 * Every date is a local 'YYYY-MM-DD' string. Checked by tools/check-event-log.py. */
(function (global) {
  'use strict';
  var DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
  var WDL = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  var MOL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  var MOS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function keyOf(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function toDate(k) { var p = String(k).split('-'); return new Date(+p[0], +p[1] - 1, +p[2]); }
  function addDays(k, n) { var d = toDate(k); d.setDate(d.getDate() + n); return keyOf(d); }
  function diffDays(a, b) { return Math.round((toDate(b) - toDate(a)) / 86400000); }
  function weekStart(k) { var d = toDate(k); var dow = (d.getDay() + 6) % 7; return addDays(k, -dow); }
  function daysInMonth(y, m0) { return new Date(y, m0 + 1, 0).getDate(); }
  function byTime(a, b) { var x = a.time || '99:99', y = b.time || '99:99'; return x < y ? -1 : x > y ? 1 : String(a.title || '').localeCompare(String(b.title || '')); }
  function byDate(a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : byTime(a, b); }

  /* ---------- recurrence ---------- */
  var GUARD = 4000, MAX_PER_RULE = 400, MAX_TOTAL = 2000;
  function nextDates(rule, fromKey, toKey, limit) {
    var out = [];
    if (!rule || !rule.start) return out;
    var start = rule.start;
    var stop = (rule.until && rule.until < toKey) ? rule.until : toKey;
    if (stop < start) return out;
    var cap = (+rule.count > 0) ? +rule.count : 0, made = 0;
    var n = Math.max(1, Math.min(365, +rule.n || 1));
    var i, k, key, day, dim;
    if (rule.freq === 'weekly') {
      var wd = (rule.wd && rule.wd.length) ? rule.wd : [toDate(start).getDay()];
      var anchor = weekStart(start), w = anchor;
      for (i = 0; i < GUARD && w <= stop; i++) {
        if (Math.round(diffDays(anchor, w) / 7) % n === 0) {
          for (var j = 0; j < 7; j++) {
            var d = addDays(w, j);
            if (d < start) continue;
            if (d > stop) break;
            if (wd.indexOf(toDate(d).getDay()) < 0) continue;
            if (cap && made >= cap) return out;
            made++;
            if (d >= fromKey) { out.push(d); if (out.length >= limit) return out; }
          }
        }
        w = addDays(w, 7);
      }
      return out;
    }
    if (rule.freq === 'monthly') {
      var sd = toDate(start), y0 = sd.getFullYear(), m0 = sd.getMonth();
      var dom = domOf(rule);
      for (i = 0; i < GUARD; i++) {
        var mm = m0 + i * n, yy = y0 + Math.floor(mm / 12), m2 = ((mm % 12) + 12) % 12;
        dim = daysInMonth(yy, m2);
        if (dom === -1) day = dim;
        else if (dom <= dim) day = dom;
        else if (rule.clamp === 'skip') { if (yy > y0 + 200) break; continue; }
        else day = dim;
        key = yy + '-' + pad(m2 + 1) + '-' + pad(day);
        if (key > stop) break;
        if (key < start) continue;
        if (cap && made >= cap) break;
        made++;
        if (key >= fromKey) { out.push(key); if (out.length >= limit) return out; }
      }
      return out;
    }
    if (rule.freq === 'yearly') {
      var y1 = toDate(start).getFullYear(), md = monthDayOf(rule), mo = md[0], dy = md[1];
      for (i = 0; i < GUARD; i++) {
        var yy2 = y1 + i * n;
        dim = daysInMonth(yy2, mo);
        if (dy <= dim) day = dy;
        else if (rule.clamp === 'skip') { if (yy2 > y1 + 400) break; continue; }
        else day = dim;
        key = yy2 + '-' + pad(mo + 1) + '-' + pad(day);
        if (key > stop) break;
        if (key < start) continue;
        if (cap && made >= cap) break;
        made++;
        if (key >= fromKey) { out.push(key); if (out.length >= limit) return out; }
      }
      return out;
    }
    k = start;
    for (i = 0; i < GUARD && k <= stop; i++) {
      if (cap && made >= cap) break;
      made++;
      if (k >= fromKey) { out.push(k); if (out.length >= limit) return out; }
      k = addDays(k, n);
    }
    return out;
  }
  /* the day a monthly repeat asks for (-1 = the last one), and the month and day of a yearly one */
  function domOf(r) { return (r.dom === -1) ? -1 : Math.max(1, Math.min(31, +r.dom || toDate(r.start).getDate())); }
  function monthDayOf(r) {
    var s = toDate(r.start);
    return [(r.month === undefined || r.month === null) ? s.getMonth() : +r.month, Math.max(1, Math.min(31, +r.day || s.getDate()))];
  }
  function occId(r, seq) { return 'o-' + r.id + '-' + (+r.rev || 1) + '-' + seq; }

  /* ---------- records ---------- */
  var SDEF = { notify: false, notifyHour: 8, ics: false, icsAlarm: false, archiveDays: 30, horizonDays: 180, theme: 'auto' };
  function make(o) {
    var items = o.items, today = o.today;
    function live(kind) { var all = items(), out = []; Object.keys(all).forEach(function (k) { var it = all[k]; if (it && !it.deleted && it.kind === kind) out.push(it); }); return out; }
    function types() { return live('type').sort(function (a, b) { return (a.order || 0) - (b.order || 0) || String(a.name || '').localeCompare(String(b.name || '')); }); }
    function rules() { return live('rule'); }
    function events() { return live('event'); }
    function pick(id, kind) { var t = id ? items()[id] : null; return (t && !t.deleted && t.kind === kind) ? t : null; }
    function typeById(id) { return pick(id, 'type'); }
    function typeOf(e) { return typeById(e.typeId); }
    function ruleOf(e) { return pick(e.ruleId, 'rule'); }
    function getSettings() { var s = items().settings, out = {}; Object.keys(SDEF).forEach(function (k) { out[k] = (s && !s.deleted && s[k] !== undefined) ? s[k] : SDEF[k]; }); return out; }

    function stateOf(e) { if (e.state === 'done') return 'done'; if (e.state === 'cancelled') return 'cancelled'; return e.date < today() ? 'missed' : 'planned'; }
    function own(e) { return e.archiveDays !== null && e.archiveDays !== undefined; }
    function effArchiveDays(e) {
      if (own(e)) return e.archiveDays;
      var t = typeOf(e); if (t && own(t)) return t.archiveDays;
      return getSettings().archiveDays;
    }
    function archiveAnchor(e) {
      if (e.state === 'done' || e.state === 'cancelled') return e.doneAt ? keyOf(new Date(e.doneAt)) : e.date;
      return e.date;
    }
    function isArchived(e) {
      if (e.keep) return false;
      var open = e.state !== 'done' && e.state !== 'cancelled';
      if (open && e.date >= today()) return false;
      /* a missed one-off (a test, a bill, a renewal) still has to be done, so it waits for Done or Skip however old it
         is. A missed date of a repeat does leave: the next one takes its place */
      if (open && !e.gen && !own(e)) return false;
      var d = effArchiveDays(e); if (d < 0) return false;
      return addDays(archiveAnchor(e), d) <= today();
    }

    function sweepable(e, r) {
      return e.kind === 'event' && !e.deleted && e.gen && e.ruleId === r.id
        && (+e.rev || 0) < (+r.rev || 1) && e.state === 'planned'
        && e.date >= today() && !e.touched && !e.keep;
    }
    function orphaned(e) {
      return e.kind === 'event' && !e.deleted && e.gen && e.ruleId && !ruleOf(e)
        && e.state === 'planned' && e.date >= today() && !e.touched && !e.keep;
    }
    /* A generated date is stamped 1, the oldest possible: the newest stamp wins when copies meet, and a date that a
       device has only just worked out must not undo the tick you gave the same date on another device. */
    function reconcile() {
      var all = items(), writes = [], now = Date.now(), rs = rules(), capHit = false;
      Object.keys(all).forEach(function (k) {
        var e = all[k];
        if (!e || e.kind !== 'event' || e.deleted) return;
        var hit = orphaned(e);
        if (!hit) for (var i = 0; i < rs.length; i++) { if (sweepable(e, rs[i])) { hit = true; break; } }
        if (hit) writes.push({ id: e.id, kind: 'event', deleted: true, updatedAt: now });
      });
      var dead = {}; writes.forEach(function (w) { dead[w.id] = 1; });
      var from = today(), to = addDays(from, Math.max(30, Math.min(730, getSettings().horizonDays)));
      var liveCount = events().length;
      rs.forEach(function (r) {
        if (r.paused) return;
        var dates = nextDates(r, from, to, MAX_PER_RULE + 1);
        if (dates.length > MAX_PER_RULE) { dates = dates.slice(0, MAX_PER_RULE); capHit = true; }
        for (var i = 0; i < dates.length; i++) {
          if (liveCount + writes.length >= MAX_TOTAL) { capHit = true; return; }
          var id = occId(r, dates[i]);
          if (all[id] || dead[id]) continue;
          writes.push({ id: id, kind: 'event', typeId: r.typeId, title: r.title, date: dates[i],
            time: r.time || '', state: 'planned', note: r.note || '', doneAt: null,
            ruleId: r.id, rev: (+r.rev || 1), seq: dates[i], gen: true, touched: false, keep: false,
            archiveDays: null, icsSeq: 0, updatedAt: 1 });
        }
      });
      return { writes: writes, capHit: capHit };
    }
    function behind(days) {
      var all = items(), t = today(), to = addDays(t, days);
      return rules().some(function (r) { return !r.paused && nextDates(r, t, to, MAX_PER_RULE).some(function (d) { return !all[occId(r, d)]; }); });
    }

    /* What wants attention: everything missed, and everything within `days`. A repeat gives at most two lines, its last
       missed date (unless a later one is done) and its next one, so a daily habit never fills the list. `next` is the
       first thing after that, also when it is a repeat's date too far ahead to be a record yet. */
    function due(days) {
      var all = items(), t = today(), soon = addDays(t, days), list = [], by = {}, next = null;
      function later(x) { if (!next || byDate(x, next) < 0) next = x; }
      function ahead(e) { if (e.date <= soon) list.push({ e: e, late: false, more: 0 }); else later(e); }
      events().forEach(function (e) {
        if (!DATE_RE.test(e.date)) return;
        var open = e.state !== 'done' && e.state !== 'cancelled';
        if (!e.gen || !e.ruleId) {
          if (!open || isArchived(e)) return;
          if (e.date < t) list.push({ e: e, late: true, more: 0 }); else ahead(e);
          return;
        }
        var g = by[e.ruleId] = by[e.ruleId] || { late: [], done: '', ahead: null };
        if (!open) { if (e.date > g.done) g.done = e.date; }
        else if (e.date < t) { if (!isArchived(e)) g.late.push(e); }
        else if (!g.ahead || byDate(e, g.ahead) < 0) g.ahead = e;
      });
      Object.keys(by).forEach(function (id) {
        var g = by[id], late = g.late.filter(function (e) { return e.date > g.done; }).sort(byDate);
        if (late.length) list.push({ e: late[late.length - 1], late: true, more: late.length - 1 });
        if (g.ahead) ahead(g.ahead);
      });
      rules().forEach(function (r) {
        if (r.paused || (by[r.id] && by[r.id].ahead)) return;   // paused, or its next date is counted already
        nextDates(r, addDays(soon, 1), addDays(t, 366 * 5), 30).some(function (d) {
          if (all[occId(r, d)]) return false;              // a record already: counted above, or done, skipped or deleted
          later({ id: '', title: r.title, date: d, time: r.time || '', ruleId: r.id });
          return true;
        });
      });
      list.sort(function (a, b) { return byDate(a.e, b.e); });
      return { list: list, next: next };
    }

    return { live: live, types: types, rules: rules, events: events, typeById: typeById, typeOf: typeOf, ruleOf: ruleOf, getSettings: getSettings,
      stateOf: stateOf, effArchiveDays: effArchiveDays, isArchived: isArchived, reconcile: reconcile, behind: behind, due: due };
  }
  /* the same record with another state; the caller stamps updatedAt when it saves */
  function withState(e, st) { var c = JSON.parse(JSON.stringify(e)); c.state = st; c.doneAt = (st === 'planned') ? null : Date.now(); return c; }

  /* ---------- a reminder in a calendar ----------
   * One calendar entry, `lead` days before the date, at a time. Always a timed entry: tried in Google Calendar on
   * 27 December 2026, a timed one is announced 30 minutes before, while an all-day one is announced at 5 pm the day
   * before. A repeat becomes one repeating entry, but only in the forms that Google's own screen showed back
   * correctly: every N days, weekly on weekdays, monthly on a day number, yearly. It turned "the last day" into
   * "day 31" and called "the 28th, 29th or 30th, whichever is last" unsupported, so a day that some months do not
   * have is reminded on the 28th or before: early, but never late and never left out. */
  function ordinal(n) { var t = n % 100; return n + ((t > 10 && t < 14) ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th'); }
  function dayMonth(d, m0) { return d + ' ' + MOS[m0]; }
  function inDays(n) { return n === 1 ? 'tomorrow' : n === 7 ? 'in a week' : 'in ' + n + ' days'; }
  function plural(n, one) { return n > 1 ? n + ' ' + one + 's' : one; }

  function remindOnce(e, lead, time, now) {
    var date = addDays(e.date, -lead), p = toDate(e.date), title = e.title || 'Event';
    if (date < now.day || (date === now.day && time <= now.time)) return { ok: false, why: 'past' };
    return { ok: true, whole: false, lead: lead, first: e.date, date: date, time: time, mins: (!lead && e.time) ? 60 : 15,
      title: lead ? title + ' (due ' + dayMonth(p.getDate(), p.getMonth()) + ')' : title, rrule: '', every: '', exact: true, note: '' };
  }
  /* how a repeat becomes a repeating entry: {rrule, at(date) -> the reminder's date, exact, due, every, note}, or null */
  function pattern(r, lead) {
    var n = Math.max(1, Math.min(365, +r.n || 1)), back = function (k) { return addDays(k, -lead); };
    if (r.freq === 'weekly') {
      var wd = (r.wd && r.wd.length) ? r.wd : [toDate(r.start).getDay()];
      var iso = wd.map(function (d) { return (d + 6) % 7 - lead % 7; }), before = iso.filter(function (i) { return i < 0; }).length;
      var days = iso.map(function (i) { return (i + 7) % 7; }).sort();
      /* every second week on several days: which days share a week depends on where the calendar starts its week */
      if (n > 1 && days.length > 1 && ((before && before < days.length) || days.indexOf(6) >= 0)) return null;
      return { rrule: 'FREQ=WEEKLY;INTERVAL=' + n + ';BYDAY=' + days.map(function (i) { return ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'][i]; }).join(','),
        at: back, exact: true, due: 'due ' + inDays(lead), note: '',
        every: 'every ' + plural(n, 'week') + ' on ' + days.map(function (i) { return WDL[(i + 1) % 7].slice(0, 3); }).join(', ') };
    }
    if (r.freq === 'monthly') {
      var dom = domOf(r), gone = dom === -1 || dom > 28;
      if (gone && dom !== -1 && r.clamp === 'skip') {
        if (lead) return null;                             // the months it skips do have the day before
        return { rrule: 'FREQ=MONTHLY;INTERVAL=' + n + ';BYMONTHDAY=' + dom, at: back, exact: true, due: '', note: '', every: 'every ' + plural(n, 'month') + ' that has a day ' + dom };
      }
      var x = Math.min(gone ? 28 : dom, 28) - lead, prev = x < 1, day = prev ? 28 + x : x;
      return { rrule: 'FREQ=MONTHLY;INTERVAL=' + n + ';BYMONTHDAY=' + day, exact: !gone && !prev,
        at: function (k) { var d = toDate(k); return keyOf(new Date(d.getFullYear(), d.getMonth() - (prev ? 1 : 0), day)); },
        due: 'due on the ' + (dom === -1 ? 'last day of the month' : ordinal(dom)),
        every: 'every ' + plural(n, 'month') + ' on the ' + ordinal(day),
        note: gone ? 'Not every month has that day and calendars get it wrong, so this always reminds you on the ' + ordinal(day) + ': early, never late.'
          : prev ? 'Months differ in length, so this always reminds you on the ' + ordinal(day) + ' of the month before: at least ' + plural(lead, 'day').replace(/^day$/, '1 day') + ' ahead.' : '' };
    }
    if (r.freq === 'yearly') {
      /* 2001 is not a leap year: a day counted back from there is at most a day early in a leap year */
      var md = monthDayOf(r), dim = daysInMonth(2001, md[0]);
      if (md[1] > dim && r.clamp === 'skip') return null;  // 29 February, leap years only
      var ref = new Date(2001, md[0], Math.min(md[1], dim) - lead), off = ref.getFullYear() - 2001, leap = new Date(2004, md[0], Math.min(md[1], daysInMonth(2004, md[0])) - lead);
      var same = ref.getMonth() === leap.getMonth() && ref.getDate() === leap.getDate();
      return { rrule: 'FREQ=YEARLY;INTERVAL=' + n, exact: same,
        at: function (k) { return keyOf(new Date(toDate(k).getFullYear() + off, ref.getMonth(), ref.getDate())); },
        due: 'due ' + dayMonth(Math.min(md[1], daysInMonth(2004, md[0])), md[0]), every: 'every ' + plural(n, 'year') + ' on ' + dayMonth(ref.getDate(), ref.getMonth()),
        note: same ? '' : 'In a leap year it reminds you a day earlier.' };
    }
    return { rrule: 'FREQ=DAILY;INTERVAL=' + n, at: back, exact: true, due: 'due ' + inDays(lead), every: 'every ' + plural(n, 'day'), note: '' };
  }
  function remindRepeat(r, lead, time, now) {
    if (r.paused) return { ok: false, why: 'paused' };
    var p = pattern(r, lead), first = '', date = '';
    if (!p) return { ok: false, why: 'pattern' };
    nextDates(r, now.day, addDays(now.day, 366 * 100), 20).some(function (d) {
      var k = p.at(d);
      if (k < now.day || (k === now.day && time <= now.time)) return false;
      first = d; date = k; return true;
    });
    if (!first) return { ok: false, why: 'over' };
    var left = (r.until || +r.count > 0) ? nextDates(r, first, r.until || addDays(first, 366 * 400), GUARD).length : 0, title = r.title || 'Event';
    return { ok: true, whole: true, lead: lead, first: first, date: date, time: time, mins: (!lead && p.exact && r.time) ? 60 : 15,
      title: (lead || !p.exact) ? title + ' (' + p.due + ')' : title, rrule: left === 1 ? '' : p.rrule + (left ? ';COUNT=' + left : ''),
      every: left === 1 ? 'the last one' : p.every + (left ? ', ' + left + ' times' : ''), exact: p.exact, note: p.note };
  }
  /* now = {day:'YYYY-MM-DD', time:'HH:MM'}; why = past | over (a repeat with nothing left) | pattern | paused */
  function remind(src, opt, now) {
    var lead = Math.max(0, +opt.lead || 0), time = /^\d\d:\d\d$/.test(opt.time || '') ? opt.time : '09:00';
    return (src.kind === 'rule' ? remindRepeat : remindOnce)(src, lead, time, now);
  }
  /* 'YYYYMMDDTHHMM00' for its start and end, in local time */
  function span(m) {
    var d = toDate(m.date), hm = m.time.split(':'), z = new Date(d.getFullYear(), d.getMonth(), d.getDate(), +hm[0], +hm[1] + m.mins);
    return [m.date.replace(/-/g, '') + 'T' + hm[0] + hm[1] + '00', keyOf(z).replace(/-/g, '') + 'T' + pad(z.getHours()) + pad(z.getMinutes()) + '00'];
  }
  function googleUrl(m, details, tz) {
    var q = { action: 'TEMPLATE', text: m.title, dates: span(m).join('/') };
    if (tz) q.ctz = tz;
    if (details) q.details = details;
    if (m.rrule) q.recur = 'RRULE:' + m.rrule;
    return 'https://calendar.google.com/calendar/render?' + Object.keys(q).map(function (k) { return k + '=' + encodeURIComponent(q[k]); }).join('&');
  }

  /* ---------- the other page, in the same browser ----------
   * Event Log and Home each keep their own copy of event-log.json in this browser: if two open pages wrote one copy,
   * the slower one would wipe out what the other had just saved. So each page looks into the other's copy when it
   * opens, when it comes back into view and as soon as that copy changes, and takes whatever is newer there. That is
   * what makes a tick on Home show in Event Log at once, also when you are not signed in. A copy that has nothing
   * unsent and is no newer than ours is left alone: it can only hold things that have since been deleted. */
  function follow(store, key, changed) {
    function look() {
      var c = null; try { c = JSON.parse(localStorage.getItem(key)); } catch (e) {}
      var theirs = c && c.doc && c.doc.items, mine = store.doc.items;
      if (!theirs || typeof theirs !== 'object') return;
      if (!c.dirty && store.remoteModified && String(c.remoteModified || '') <= store.remoteModified) return;
      var ids = Object.keys(theirs).filter(function (id) {
        var x = mine[id], y = theirs[id];
        return y && typeof y === 'object' && (x ? (+y.updatedAt || 0) > (+x.updatedAt || 0) : !y.deleted);
      });
      if (!ids.length) return;
      var take = function (doc) { ids.forEach(function (id) { doc.items[id] = theirs[id]; }); };
      if (c.dirty) store.mutate(take); else { take(store.doc); store.persist(); }   // already in Drive: nothing to send
      changed();
    }
    global.addEventListener('storage', function (e) { if (e.key === key) look(); });
    document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'visible') look(); });
    look();
  }

  global.EventCore = { make: make, follow: follow, nextDates: nextDates, occId: occId, withState: withState, remind: remind, googleUrl: googleUrl, span: span,
    pad: pad, keyOf: keyOf, toDate: toDate, addDays: addDays, diffDays: diffDays, weekStart: weekStart, daysInMonth: daysInMonth, byDate: byDate, byTime: byTime,
    DATE_RE: DATE_RE, WDL: WDL, MOL: MOL, MOS: MOS, SDEF: SDEF };
})(window);
