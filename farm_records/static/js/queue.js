/* Offline outbox. Saving writes to IndexedDB first (instant), then sends in the background.
   Key = {batch}_{date}_{type}, so editing an unsent entry replaces it and a retry can never duplicate. */
(function () {
  var DB = 'farm', STORE = 'outbox', ERR = 'farm_last_error';
  var mem = {}, useMem = !window.indexedDB;
  function open() {
    return new Promise(function (ok, no) {
      var r = indexedDB.open(DB, 1);
      r.onupgradeneeded = function () { r.result.createObjectStore(STORE, { keyPath: 'key' }); };
      r.onsuccess = function () { ok(r.result); }; r.onerror = function () { no(r.error); };
    });
  }
  function run(mode, fn) {
    if (useMem) return Promise.resolve(fn(null));
    return open().then(function (db) {
      return new Promise(function (ok, no) {
        var t = db.transaction(STORE, mode), req = fn(t.objectStore(STORE));
        t.oncomplete = function () { ok(req && 'result' in req ? req.result : undefined); };
        t.onerror = function () { no(t.error); };
      });
    }).catch(function () { useMem = true; return fn(null); });
  }
  var store = {
    all: function () { return run('readonly', function (s) { return s ? s.getAll() : Object.keys(mem).map(function (k) { return mem[k]; }); }); },
    get: function (k) { return run('readonly', function (s) { return s ? s.get(k) : mem[k]; }); },
    put: function (i) { return run('readwrite', function (s) { if (s) return s.put(i); mem[i.key] = i; }); },
    del: function (k) { return run('readwrite', function (s) { if (s) return s.delete(k); delete mem[k]; }); }
  };
  function csrf() { var m = document.cookie.match(/csrftoken=([^;]+)/); return m ? m[1] : ''; }
  function setErr(t) { try { t ? localStorage.setItem(ERR, t) : localStorage.removeItem(ERR); } catch (e) {} }
  function showErr() {
    var b = document.getElementById('qbadge'), t = null; if (!b) return;
    try { t = localStorage.getItem(ERR); } catch (e) {}
    b.className = t ? 'on' : ''; b.textContent = t ? 'Problem: ' + t + ' (tap to hide)' : '';
    b.onclick = function () { setErr(null); showErr(); };
  }
  var listeners = [];
  function changed() { listeners.forEach(function (f) { f(); }); }

  function sendOne(item) {
    var ctl = new AbortController(), t = setTimeout(function () { ctl.abort(); }, 15000), fd = new FormData();
    Object.keys(item.fields).forEach(function (k) { fd.append(k, item.fields[k]); });
    return fetch(item.url, { method: 'POST', body: fd, signal: ctl.signal, credentials: 'same-origin',
      headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'fetch' } }).then(function (r) {
      clearTimeout(t);
      if ((r.headers.get('content-type') || '').indexOf('json') < 0 || r.redirected) return { keep: true, login: true };
      return r.json().then(function (j) {
        if (j.ok) return { keep: false, ok: true };
        return r.status >= 500 ? { keep: true } : { keep: false, ok: false, msg: j.error || 'The server did not accept this entry.' };
      });
    }).catch(function () { clearTimeout(t); return { keep: true }; });
  }
  var sending = false;
  function flush() {
    if (sending) return Promise.resolve({});
    sending = true; var results = {};
    function next(list) {
      var item = list.shift();
      if (!item) return Promise.resolve();
      return sendOne(item).then(function (res) {
        results[item.key] = res;
        if (res.keep) return null;                       // offline or logged out: stop, keep everything queued
        return store.del(item.key).then(function () {
          if (!res.ok) setErr(item.label + ': ' + res.msg);
          return next(list);
        });
      });
    }
    return store.all().then(next).catch(function () {}).then(function () { sending = false; showErr(); changed(); return results; });
  }
  window.FarmQueue = { store: store, flush: flush, onChange: function (f) { listeners.push(f); } };

  /* ---- Count of unsent entries on the tabs and header, on every page ---- */
  var countQ = function () {
    store.all().then(function (items) {
      var n = items.length;
      document.querySelectorAll('[data-qcount]').forEach(function (e) { e.textContent = n; });
      document.querySelectorAll('[data-qdot]').forEach(function (e) { e.classList.toggle('hide', !n); });
      document.querySelectorAll('[data-qwait], [data-qwait2]').forEach(function (e) { e.classList.toggle('hide', !n); });
    });
  };
  listeners.push(countQ); countQ();

  /* ---- Today: one checklist row per job. Unsent entries show amber until they reach the server. ---- */
  var pill = document.getElementById('sync');
  if (pill) {
    var summaryOf = function (it) {
      if (it.type === 'daily') return it.eggs + ' eggs';
      if (it.type === 'feed') return it.kg + ' kg';
      if (it.type === 'lights') return it.ltxt || 'Lights';
      if (it.type === 'weekly') return (it.fields && it.fields.avg_body_weight_g ? Number(it.fields.avg_body_weight_g).toLocaleString('en-GB') : '') + ' g average';
      return '';
    };
    var render = function () {
      store.all().then(function (items) {
        var online = navigator.onLine, n = items.length, done = 0, total = 0, perHouse = {};
        pill.className = 'sync' + (!online || n ? ' wait' : '');
        pill.textContent = (online ? 'Online' : 'Offline') + (n ? ' • ' + n + ' saved on phone' : '');
        document.querySelectorAll('[data-task][data-kind]').forEach(function (row) {
          var d = row.dataset, it = items.filter(function (i) { return i.type === d.kind && i.batch === d.batch && i.date === d.date; })[0];
          var tv = row.querySelector('.tv'), tb = row.querySelector('.tb');
          if (it) { d.live = summaryOf(it); row.className = 'task queued'; tv.textContent = d.live + ', saved on phone'; tb.textContent = 'Change'; }
          else if (d.live) { row.className = 'task done'; tv.textContent = d.live; tb.textContent = 'Change'; d.done = '1'; }   // sent: keep showing what was saved
          var isDone = !!(it || d.done || d.live);
          total++; if (isDone) done++;
          var h = perHouse[d.batch] = perHouse[d.batch] || { done: 0, total: 0 };
          h.total++; if (isDone) h.done++;
        });
        document.querySelectorAll('[data-rem]').forEach(function (row) {     // reminders go away once the job is saved or queued
          var d = row.dataset, q = items.some(function (i) { return i.type === d.kind && i.batch === d.batch && i.date === d.date; });
          var t = document.querySelector('[data-task][data-kind="' + d.kind + '"][data-batch="' + d.batch + '"]');
          row.hidden = q || !!(t && (t.dataset.done || t.dataset.live));
        });
        var rc = document.getElementById('remind');
        if (rc) rc.hidden = !rc.querySelector('[data-rem]:not([hidden])');
        document.querySelectorAll('[data-card]').forEach(function (c) {
          var h = perHouse[c.dataset.card], e = c.querySelector('[data-hcount]');
          if (h && e) { e.textContent = h.done + ' of ' + h.total; e.classList.toggle('all', h.done === h.total); }
        });
        var t = document.getElementById('progtxt'); if (t) t.textContent = done + ' of ' + total + ' jobs done';
        var bar = document.getElementById('progbar'); if (bar) { bar.style.setProperty('--n', done); bar.style.setProperty('--t', total || 1); }
      });
    };
    listeners.push(render); render();
    window.addEventListener('offline', render);
    if (navigator.onLine) fetch('/waiting/', { credentials: 'same-origin' }).catch(function () {});   // lets the service worker keep a copy for offline
  }
  window.addEventListener('online', function () { flush(); });

  /* ---- My entries: show entries still waiting on the phone ---- */
  var cards = document.querySelectorAll('.day[data-date], .cal [data-date]');
  if (cards.length) {
    var overlay = function () {
      store.all().then(function (items) {
        items.filter(function (i) { return i.type === 'daily' || i.type === 'feed' || i.type === 'lights'; }).forEach(function (it) {
          var day = document.querySelector('.day[data-date="' + it.date + '"]');
          var hd = day && day.querySelector('.hd[data-batch="' + it.batch + '"]');
          var chip = hd && hd.querySelector('.c[data-k="' + it.type + '"]');
          if (chip) { chip.className = 'c q'; }
          var cell = document.querySelector('.cal a.cell[data-date="' + it.date + '"]');
          if (cell && it.type === 'daily' && !/done/.test(cell.className)) cell.classList.add('q');
        });
      });
    };
    overlay(); listeners.push(overlay);
  }

  /* ---- Vaccinations list: mark items already given on this phone ---- */
  var vcards = document.querySelectorAll('.vt[data-vtask]');
  if (vcards.length) {
    var overlayV = function () {
      store.all().then(function (items) {
        vcards.forEach(function (v) {
          var vi = items.filter(function (i) { return i.type === 'vaccine' && i.batch === v.dataset.vtask; })[0];
          var q = v.querySelector('[data-q]'), go = v.querySelector('.mini.go');
          if (q) q.classList.toggle('hide', !vi);
          if (go) go.textContent = vi ? 'Change' : 'Mark as given';
        });
      });
    };
    overlayV(); listeners.push(overlayV);
  }

  /* ---- Steppers: + and - change a number; the number can also be typed ---- */
  document.querySelectorAll('[data-step]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var inp = document.getElementById(btn.dataset.step), dec = parseInt(inp.dataset.dec || '0', 10);
      var d = parseFloat(btn.dataset.delta), min = parseFloat(inp.min), max = parseFloat(inp.max);
      var lo = isNaN(min) ? 0 : min, v = parseFloat(inp.value);
      if (isNaN(v)) {                                  // first tap on an empty box
        var st = parseFloat(inp.dataset.start);
        v = st > 0 ? st : (d > 0 ? d : 0);             // start value (e.g. yesterday's weight), else 1 or 0
      } else { v = v + d; }
      v = Math.min(max, Math.max(lo, v));
      inp.value = v.toFixed(dec);
      inp.dispatchEvent(new Event('input', { bubbles: true }));
    });
  });

  /* ---- Waiting to send page ---- */
  var wl = document.getElementById('waitlist');
  if (wl) {
    var KINDS = { daily: 'Eggs', feed: 'Feed', weekly: 'Bird weights', note: 'Problem', vaccine: 'Vaccine', lights: 'Lights' };
    var wic = document.getElementById('wic'), whead = document.getElementById('whead'), wsub = document.getElementById('wsub');
    var sendNow = document.getElementById('sendnow'), wmsg = document.getElementById('wmsg');
    var say = function (t) { wmsg.textContent = t || ''; wmsg.classList.toggle('hide', !t); };
    var pretty = function (iso) {
      var p = (iso || '').split('-'); if (p.length < 3) return iso || '';
      return new Date(+p[0], +p[1] - 1, +p[2]).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });
    };
    var renderWait = function () {
      store.all().then(function (items) {
        items.sort(function (a, b) { return a.ts - b.ts; });
        var n = items.length, online = navigator.onLine;
        wic.className = 'ic ' + (n ? 'wait' : 'ok');
        whead.textContent = n ? (n === 1 ? '1 entry waiting' : n + ' entries waiting') : 'Everything is sent';
        wsub.textContent = n ? (online ? 'Signal found. Tap Send now.' : 'No signal right now. They are safe on this phone.') : 'Nothing is waiting on this phone.';
        sendNow.disabled = !n;
        if (!n && /Still no signal/.test(wmsg.textContent)) say('');
        wl.textContent = '';
        items.forEach(function (it) {
          var card = document.createElement('section'); card.className = 'card wi';
          var top = document.createElement('div'); top.className = 'wi-top';
          var t = document.createElement('div'); var b = document.createElement('b'); b.textContent = (KINDS[it.type] || 'Entry') + ' · ' + (it.house || it.label || '');
          var d = document.createElement('span'); d.className = 'dd'; d.textContent = pretty(it.date);
          t.appendChild(b); t.appendChild(d);
          var tag = document.createElement('span'); tag.className = 'tag wait'; tag.textContent = 'On phone';
          top.appendChild(t); top.appendChild(tag);
          var v = document.createElement('p'); v.className = 'vals';
          if (it.rows) {
            it.rows.forEach(function (r) { var l = document.createElement('div'); l.className = 'wv'; var a = document.createElement('span'); a.textContent = r[0]; var c = document.createElement('b'); c.textContent = r[1]; l.appendChild(a); l.appendChild(c); v.appendChild(l); });
          } else v.textContent = (it.summary || '').replace(/^[^:]*:\s*/, '');
          var when = document.createElement('p'); when.className = 'dd';
          when.textContent = 'Saved on this phone at ' + new Date(it.ts).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
          var act = document.createElement('div'); act.className = 'wi-act';
          var ch = document.createElement('a'); ch.className = 'mini'; ch.textContent = 'Change';
          ch.href = '/batch/' + it.batch + '/' + (it.type === 'daily' ? 'daily' : it.type) + '/' + (it.url && /day=yesterday/.test(it.url) ? '?day=yesterday' : '');
          var rm = document.createElement('button'); rm.type = 'button'; rm.className = 'mini danger'; rm.textContent = 'Remove';
          rm.addEventListener('click', function () {
            if (!confirm('Remove this entry? It has not reached the farm yet, so it will be lost.')) return;
            store.del(it.key).then(function () { say('Entry removed.'); changed(); });
          });
          if (it.type !== 'note' && it.type !== 'vaccine') act.appendChild(ch);
          act.appendChild(rm);
          card.appendChild(top); card.appendChild(v); card.appendChild(when); card.appendChild(act); wl.appendChild(card);
        });
      });
    };
    sendNow.addEventListener('click', function () {
      sendNow.disabled = true; sendNow.textContent = 'Sending...'; say('');
      store.all().then(function (before) {
        return flush().then(function (res) {
          return store.all().then(function (after) {
            var sent = before.length - after.length, vals = Object.keys(res || {}).map(function (k) { return res[k]; });
            var login = vals.some(function (r) { return r.login; }), rejected = vals.filter(function (r) { return r.keep === false && r.ok === false; }).length;
            var parts = [];
            if (sent - rejected > 0) parts.push(sent - rejected + ' sent to the farm server.');
            if (rejected) parts.push(rejected + ' not accepted. Read the red message at the top.');
            if (login) parts.push('Your login ran out. Log in again; your entries stay on this phone.');
            else if (after.length) parts.push('Still no signal. Your entries are safe. Try again later.');
            say(parts.join(' '));
          });
        });
      }).then(function () { sendNow.textContent = 'Send now'; renderWait(); });
    });
    listeners.push(renderWait); renderWait();
    window.addEventListener('offline', renderWait); window.addEventListener('online', renderWait);
  }

  /* ---- Entry forms ---- */
  var form = document.querySelector('form[data-queue-form]');
  if (form) {
    var d = form.dataset, clientId = d.type === 'note' ? ('n' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10)) : '', key = d.type === 'note' ? 'note_' + clientId : d.batch + '_' + d.date + '_' + d.type, saved = document.getElementById('saved'), err = document.getElementById('formerr');
    var btn = document.getElementById('savebtn');
    var $ = function (n) { return form.elements[n]; };
    var num = function (n) { var v = $(n) && $(n).value; return v === '' || v == null ? 0 : parseFloat(v); };
    var dots = document.getElementById('dots');
    if (dots) for (var k = 0; k < 30; k++) dots.appendChild(document.createElement('i'));
    var confirmZero = false;
    var t12 = function (hhmm) {
      var p = (hhmm || '').split(':'); if (p.length < 2 || p[0] === '') return '-';
      var h = +p[0], m = p[1], ap = h >= 12 ? 'pm' : 'am'; h = h % 12 || 12; return h + ':' + m + ' ' + ap;
    };
    var lmin = function () {
      var a = ($('on_time').value || '').split(':'), b = ($('off_time').value || '').split(':');
      if (a.length < 2 || b.length < 2 || a[0] === '' || b[0] === '') return null;
      return ((((+b[0]) * 60 + (+b[1])) - ((+a[0]) * 60 + (+a[1]))) % 1440 + 1440) % 1440;
    };
    var ltext = function (m) { return Math.floor(m / 60) + ' h' + (m % 60 ? ' ' + (m % 60) + ' min' : ''); };
    var calc = function () {
      if (d.type === 'lights') {
        var lm = lmin();
        document.getElementById('ltotal').textContent = lm ? ltext(lm) : '0 h';
        document.getElementById('lon').textContent = t12($('on_time').value); document.getElementById('loff').textContent = t12($('off_time').value);
        return;
      }
      if (d.type === 'feed') {
        var kg = num('feed_kg'), live = parseInt(d.live || '0', 10);
        document.getElementById('total').textContent = kg ? String(Math.round(kg * 10) / 10) : '0';
        document.getElementById('perbird').textContent = kg && live ? Math.round(kg * 1000 / live) : 0;
        btn.textContent = kg ? 'Save ' + (Math.round(kg * 10) / 10) + ' kg of feed' : 'Save feed';
        return;
      }
      if (d.type !== 'daily') return;
      var tr = Math.round(num('trays')), lo = Math.round(num('loose_eggs'));
      document.getElementById('total').textContent = tr * 30 + lo;
      document.getElementById('p-trays').textContent = tr; document.getElementById('p-loose').textContent = lo;
      var pg = document.getElementById('p-good');
      if (pg) pg.textContent = Math.max(0, tr * 30 + lo - Math.round(num('cracked') + num('dirty') + num('rejected')));
      btn.textContent = 'Save ' + (tr * 30 + lo) + ' eggs'; confirmZero = false;
      if (dots) Array.prototype.forEach.call(dots.children, function (c, i) { c.className = i < lo ? 'on' : ''; });
    };
    if (d.type === 'daily' || d.type === 'feed' || d.type === 'lights') { form.addEventListener('input', calc); calc(); }
    if (d.type === 'lights') {
      document.querySelectorAll('.t12').forEach(function (e) { e.textContent = t12(e.dataset.t); });
      var ap = document.getElementById('asplanned');
      if (ap) ap.addEventListener('click', function () { $('on_time').value = d.planOn; $('off_time').value = d.planOff; calc(); err.textContent = ''; });
    }
    if (d.type === 'note') form.addEventListener('change', function () { err.textContent = ''; });

    /* Weekly: weigh birds one by one; the average is worked out here. */
    var weights = [], sample = parseInt(d.sample || '10', 10), confirmFew = false, avgMode = false;
    var weigher = document.getElementById('weigher');
    var setMode = function (avg) {
      avgMode = avg;
      weigher.classList.toggle('hide', avg); document.getElementById('avgmode').classList.toggle('hide', !avg);
      if (avg) $('birds_weighed').value = '';
    };
    var refresh = function () {
      var chips = document.getElementById('chips'), n = weights.length, sum = 0;
      chips.textContent = '';
      weights.forEach(function (w, i) {
        sum += w; var b = document.createElement('button'); b.type = 'button'; b.className = 'chip2';
        b.textContent = w + ' g  ×'; b.setAttribute('aria-label', 'Remove ' + w + ' grams');
        b.addEventListener('click', function () { weights.splice(i, 1); refresh(); }); chips.appendChild(b);
      });
      var avg = n ? Math.round(sum / n) : '';
      document.getElementById('wcount').textContent = n; document.getElementById('wavg').textContent = n ? avg : 0;
      $('avg_body_weight_g').value = avg; $('birds_weighed').value = n || ''; confirmFew = false;
    };
    if (weigher) {
      var bird = document.getElementById('bird');
      var add = function () {
        var v = parseFloat(bird.value);
        if (isNaN(v) || v < 30 || v > 4000) { err.textContent = 'Type the weight of one bird in grams, for example 1950.'; return; }
        err.textContent = ''; weights.push(Math.round(v)); bird.value = ''; refresh(); bird.focus();
      };
      document.getElementById('addbird').addEventListener('click', add);
      bird.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); add(); } });
      document.getElementById('knowavg').addEventListener('click', function () { weights = []; setMode(true); });
      document.getElementById('useweigher').addEventListener('click', function () { $('avg_body_weight_g').value = ''; setMode(false); refresh(); });
      if (d.existing) setMode(true);
    }
    store.get(key).then(function (it) {      // an unsent entry wins over what the server page shows
      if (!it) return;
      Object.keys(it.fields).forEach(function (k) { if ($(k) && k !== 'date') $(k).value = it.fields[k]; });
      calc();
      if (weigher && it.fields.avg_body_weight_g && !it.fields.birds_weighed) setMode(true);
    });
    var showSaved = function (ok, house, rows) {
      form.classList.add('hide'); saved.classList.remove('hide');
      var yd = document.getElementById('yday'); if (yd) yd.classList.add('hide');
      saved.querySelector('.ic').className = 'ic ' + (ok ? 'ok' : 'wait');
      saved.querySelector('h2').textContent = ok ? 'Saved to farm server' : 'Saved on phone';
      saved.querySelector('.sub').textContent = ok ? 'Your supervisor can see it now.' : 'Waiting for signal.';
      saved.querySelector('.sh').textContent = house;
      var box = saved.querySelector('.rows'); box.textContent = '';
      rows.forEach(function (r) {
        var row = document.createElement('div'); row.className = 'r';
        var a = document.createElement('span'); a.textContent = r[0]; var b = document.createElement('b'); b.textContent = r[1];
        row.appendChild(a); row.appendChild(b); box.appendChild(row);
      });
      var note = saved.querySelector('.notebox'); note.classList.toggle('hide', ok);
      note.textContent = 'No signal right now. It is safe on this phone and will send by itself when the signal comes back. You can close this page.';
      window.scrollTo(0, 0);
    };
    form.addEventListener('submit', function (e) {
      e.preventDefault(); err.textContent = '';
      var fields = {}; new FormData(form).forEach(function (v, k) { if (k !== 'csrfmiddlewaretoken') fields[k] = v; });
      var rows, eggs = null, ltxtv = '';
      if (d.type === 'daily') {
        if (!fields.avg_egg_weight_g) { err.textContent = 'Enter the average egg weight. Tap + to start.'; return; }
        eggs = Math.round(num('trays') * 30 + num('loose_eggs'));
        if (eggs === 0 && !confirmZero) { confirmZero = true; err.textContent = 'The total is 0 eggs. Tap Save again if that is right.'; return; }
        var bad = Math.round(num('cracked') + num('dirty') + num('rejected'));
        if (bad > eggs) { err.textContent = 'Cracked, dirty and odd eggs add up to more than the total eggs. Check the numbers.'; return; }
        rows = [['Eggs', String(eggs)]];
        if (bad) rows.push(['Good eggs', String(eggs - bad)], ['Cracked', String(Math.round(num('cracked')))], ['Dirty', String(Math.round(num('dirty')))], ['Soft or odd shaped', String(Math.round(num('rejected')))]);
        rows.push(['Average weight', num('avg_egg_weight_g').toFixed(1) + ' g'], ['Birds died', String(Math.round(num('deaths')))]);
        if (fields.trays === '') fields.trays = '0'; if (fields.loose_eggs === '') fields.loose_eggs = '0';
      } else if (d.type === 'lights') {
        var lm2 = lmin();
        if (!$('on_time').value) { err.textContent = 'Enter when the lights went on.'; return; }
        if (!$('off_time').value) { err.textContent = 'Enter when the lights went off.'; return; }
        if (!lm2) { err.textContent = 'The lights cannot go on and off at the same time.'; return; }
        rows = [['Lights on', t12($('on_time').value)], ['Lights off', t12($('off_time').value)], ['Light in the house', ltext(lm2)]];
        ltxtv = t12($('on_time').value) + ' to ' + t12($('off_time').value) + ' (' + ltext(lm2) + ')';
      } else if (d.type === 'vaccine') {
        var gd = form.querySelector('input[name=given_date]:checked');
        if (!gd) { err.textContent = 'Choose the day you gave it.'; return; }
        if (fields.expiry_date && fields.expiry_date < gd.value) { err.textContent = 'This vaccine is past its expiry date. Do not use it. Tell your supervisor.'; return; }
        if (!fields.expiry_date) delete fields.expiry_date;
        var gp = gd.value.split('-');
        rows = [['Vaccine', d.vname], ['House', d.house], ['Given on', new Date(+gp[0], +gp[1] - 1, +gp[2]).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })]];
        if (fields.expiry_date) { var ep = fields.expiry_date.split('-'); rows.push(['Expires', new Date(+ep[0], +ep[1] - 1, +ep[2]).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })]); }
      } else if (d.type === 'note') {
        var pickB = form.querySelector('input[name=batch]:checked'), pickC = form.querySelector('input[name=category]:checked');
        if (!pickB) { err.textContent = 'Choose where the problem is: a house or the whole farm.'; return; }
        if (!pickC) { err.textContent = 'Choose what the problem is.'; return; }
        if (pickC.value === 'other' && !(fields.text || '').trim()) { err.textContent = 'Write a few words about the problem.'; return; }
        fields.client_id = clientId; fields.batch = pickB.value;
        if (!fields.urgent) delete fields.urgent;
        d.house = pickB.dataset.name; d.label = pickB.dataset.name;
        rows = [['Where', pickB.dataset.name], ['Problem', pickC.dataset.name]];
        if ((fields.text || '').trim()) rows.push(['Note', fields.text.trim()]);
        if (fields.urgent) rows.push(['Urgent', 'Yes']);
      } else if (d.type === 'feed') {
        if (!(num('feed_kg') > 0)) { err.textContent = 'Enter how many kg of feed you gave. Tap + to start.'; return; }
        var live2 = parseInt(d.live || '0', 10), kgv = Math.round(num('feed_kg') * 10) / 10;
        rows = [['Feed given', kgv + ' kg']];
        if (live2) rows.push(['Per bird', Math.round(kgv * 1000 / live2) + ' g']);
        fields.feed_kg = String(kgv);
      } else {
        if (!fields.avg_body_weight_g) { err.textContent = weigher && !avgMode ? 'Add at least one bird weight first.' : 'Enter the average bird weight. Tap + to start.'; return; }
        if (weigher && !avgMode && weights.length < sample && !confirmFew) {
          confirmFew = true; err.textContent = 'You weighed ' + weights.length + ' of ' + sample + ' birds. Tap Save again to save anyway.'; return;
        }
        rows = [['Average bird weight', fields.avg_body_weight_g + ' g']];
        if (fields.birds_weighed) rows.push(['Birds weighed', fields.birds_weighed]);
      }
      var item = { key: key, url: form.getAttribute('action') || location.pathname, fields: fields, label: d.label, house: d.house, rows: rows,
                   summary: d.label + ': ' + rows.map(function (r) { return r[1]; }).join(', '),
                   type: d.type, batch: d.type === 'note' ? 'note' : d.batch, date: d.date, eggs: eggs, kg: d.type === 'feed' ? fields.feed_kg : null, ltxt: ltxtv || null, ts: Date.now() };
      btn.disabled = true;
      store.put(item).then(function () {
        showSaved(false, d.label, rows); changed();        // instant: already safe on the phone
        return flush();
      }).then(function (res) {
        var r = res && res[key];
        if (r && r.ok) { setErr(null); showSaved(true, d.label, rows); }
        else if (r && r.keep === false) {                  // server refused: show why, let them fix it
          setErr(null); saved.classList.add('hide'); form.classList.remove('hide'); var yd2 = document.getElementById('yday'); if (yd2) yd2.classList.remove('hide');
          btn.disabled = false; err.textContent = r.msg;
        }
      });
    });
  }

  document.querySelectorAll('form[data-logout]').forEach(function (f) {
    f.addEventListener('submit', function (e) {
      if (f.dataset.checked) return;
      e.preventDefault();
      if (!navigator.onLine) { alert('You have no signal. Log out when you are back online.'); return; }
      store.all().then(function (items) {
        if (items.length && !confirm(items.length + ' entry not sent yet. If you log out now it may be lost. Log out anyway?')) return;
        if (navigator.serviceWorker && navigator.serviceWorker.controller) navigator.serviceWorker.controller.postMessage('clear');
        f.dataset.checked = 1; f.submit();
      });
    });
  });
  showErr(); flush();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(function () {});
})();
