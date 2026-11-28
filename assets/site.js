/* Shared site script: global search (header box, home page, search page), topics menu, theme toggle.
   Search runs against /search-index.json in the browser. When the semantic API is live, set API below
   and results come from the server instead (the browser falls back to the local index if it is down). */
(function () {
  'use strict';
  var API = '/api/search';              // meaning-based search on the server; set to null to use only the in-browser keyword search
  var INDEX_URL = '/search-index.json';
  // Ranking: relevance first, then a nudge for newer pages, so of two similar matches the newer one comes first.
  // A brand-new page gets up to +FRESH_WEIGHT on a 0..1 relevance scale; the nudge halves every FRESH_HALF_LIFE days.
  var FRESH_WEIGHT = 0.3, FRESH_HALF_LIFE = 180;
  var MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  var STOP = {a:1,an:1,the:1,of:1,in:1,on:1,to:1,and:1,or:1,is:1,are:1,was:1,were:1,for:1,with:1,by:1,at:1,from:1,it:1,this:1,that:1,do:1,does:1,did:1,be:1,as:1,i:1,me:1,my:1,about:1,what:1,why:1,how:1};
  var data = null, loading = null;

  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
  function words(s) { return (String(s).toLowerCase().match(/[\p{L}\p{M}\p{N}]+/gu) || []); }
  function stem(w) {
    if (w.length < 4 || /[^\x00-\x7f]/.test(w)) return w;
    w = w.replace(/ies$/, 'y').replace(/sses$/, 'ss').replace(/([^s])s$/, '$1');
    var m = w.replace(/(ing|ed)$/, ''); if (m.length >= 3) w = m;
    if (w.length > 3) w = w.replace(/e$/, '');
    return w;
  }
  function terms(q) {
    var ws = words(q), keep = ws.filter(function (w) { return !STOP[w]; });
    if (!keep.length) keep = ws;
    var seen = {}, out = [];
    keep.forEach(function (w) { var s = stem(w); if (!seen[s]) { seen[s] = 1; out.push({raw: w, stem: s}); } });
    return out;
  }

  function load() {
    if (loading) return loading;
    loading = fetch(INDEX_URL, {cache: 'no-cache'}).then(function (r) { return r.json(); }).then(function (d) {
      var df = {};
      d.cats = {}; (d.categories || []).forEach(function (c) { d.cats[c.slug] = c; });
      d.pageById = {}; (d.pages || []).forEach(function (p) { d.pageById[p.id] = p; });
      d.chunks.forEach(function (c) {
        c.tf = {}; words(c.t).forEach(function (w) { var s = stem(w); c.tf[s] = (c.tf[s] || 0) + 1; });
        c.hs = {}; words(c.h + ' ' + c.pt).forEach(function (w) { c.hs[stem(w)] = 1; });
        c.ts = {}; words((c.tg || []).join(' ')).forEach(function (w) { c.ts[stem(w)] = 1; });
        Object.keys(c.tf).forEach(function (k) { df[k] = (df[k] || 0) + 1; });
      });
      d.df = df; data = d; return d;
    });
    return loading;
  }

  function localSearch(q, cat) {
    var ts = terms(q); if (!ts.length) return [];
    var N = data.chunks.length, res = [];
    data.chunks.forEach(function (c) {
      if (cat && c.c !== cat) return;
      var s = 0, hit = 0;
      ts.forEach(function (t, i) {
        var k = t.stem, tf = c.tf[k] || 0, d = data.df[k] || 0;
        if (!tf && i === ts.length - 1 && k.length >= 3) {          // typing the last word: allow prefixes
          for (var w in c.tf) { if (w.indexOf(k) === 0) { tf += c.tf[w]; d = Math.max(d, 1); } }
        }
        var idf = Math.log(1 + N / (1 + d)), part = 0;
        if (tf) part += idf * (1 + Math.log(tf));
        if (c.hs[k]) part += idf * 2;
        if (c.ts[k]) part += idf * 1.5;
        if (part) { hit++; s += part; }
      });
      if (!hit) return;
      s *= 0.4 + hit / ts.length;
      res.push({c: c, score: s});
    });
    res.sort(function (a, b) { return b.score - a.score; });
    if (res.length) { var floor = res[0].score * 0.35; res = res.filter(function (r) { return r.score >= floor; }); }
    return res.map(function (r) { return toHit(r.c, q, r.score); });
  }

  function snippet(text, q) {
    var low = text.toLowerCase(), at = -1, ws = words(q);
    for (var i = 0; i < ws.length && at < 0; i++) { if (!STOP[ws[i]]) { at = low.indexOf(ws[i]); } }
    if (at < 0) { var ts = terms(q); for (var j = 0; j < ts.length && at < 0; j++) { at = low.indexOf(ts[j].stem); } }
    var start = Math.max(0, (at < 0 ? 0 : at) - 70), out = text.slice(start, start + 230);
    if (start > 0) out = '… ' + out.replace(/^\S*\s/, '');
    if (start + 230 < text.length) out = out.replace(/\s\S*$/, '') + ' …';
    return out;
  }
  function mark(html, q) {
    var alts = [];
    terms(q).forEach(function (t) { [t.raw, t.stem].forEach(function (w) { if (w.length >= 3 && alts.indexOf(w) < 0) alts.push(w); }); });
    if (!alts.length) return html;
    alts.sort(function (a, b) { return b.length - a.length; });
    var re = new RegExp('(' + alts.map(function (w) { return w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }).join('|') + ')', 'gi');
    return html.replace(re, '<mark>$1</mark>');
  }
  function toHit(c, q, score) {
    var cat = data.cats[c.c] || {name: c.cn, group: ''};
    return {url: c.u, title: c.pt, cat: c.c, catName: cat.name || c.cn, group: cat.group || '', heading: c.h, snippet: snippet(c.t, q), score: score, page: c.p};
  }

  function dateOf(h) { var p = data && data.pageById && data.pageById[h.page]; return p ? (p.date || p.added || '') : ''; }
  function fmtDate(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || ''); if (!m) return '';
    return (+m[3]) + ' ' + MONTHS[+m[2] - 1] + ' ' + m[1];
  }
  function freshness(iso) {
    var t = Date.parse((iso || '') + 'T00:00:00Z'); if (isNaN(t)) return 0;
    var days = Math.max(0, (Date.now() - t) / 864e5);
    return Math.pow(0.5, days / FRESH_HALF_LIFE);
  }
  /* order whole pages by relevance plus freshness; sections of one page keep their order and stay together */
  function rerank(hits) {
    if (!hits.length) return hits;
    var order = [], by = {}, top = 0;
    hits.forEach(function (h, i) {
      h.date = h.date || dateOf(h);
      var k = h.page || h.url.split('#')[0], s = +h.score || 0;
      if (!by[k]) { by[k] = {hits: [], best: s, first: i, date: h.date}; order.push(k); }
      by[k].hits.push(h); if (s > by[k].best) by[k].best = s;
      if (s > top) top = s;
    });
    order.forEach(function (k) { var g = by[k]; g.rank = (top ? g.best / top : 0) + FRESH_WEIGHT * freshness(g.date); });
    order.sort(function (a, b) { return (by[b].rank - by[a].rank) || (by[a].first - by[b].first); });
    var out = []; order.forEach(function (k) { out.push.apply(out, by[k].hits); });
    return out;
  }

  function search(q, cat) {
    if (API) {
      var url = API + '?q=' + encodeURIComponent(q) + (cat ? '&cat=' + encodeURIComponent(cat) : '');
      var ctl = window.AbortController ? new AbortController() : null, timer = ctl ? setTimeout(function () { ctl.abort(); }, 6000) : null;
      var api = fetch(url, ctl ? {signal: ctl.signal} : undefined).then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (j) {
        clearTimeout(timer);
        return (j.results || []).map(function (r) { r.group = r.group || ''; return r; });
      });
      return Promise.all([api, load().catch(function () { return null; })]).then(function (both) { return rerank(both[0]); })
        .catch(function () { clearTimeout(timer); return load().then(function () { return rerank(localSearch(q, cat)); }); });
    }
    return load().then(function () { return rerank(localSearch(q, cat)); });
  }

  function hitHtml(h, q, i) {
    return '<a class="ss-hit" role="option" id="ss-hit-' + i + '" href="' + esc(h.url) + '">' +
      '<span class="ss-hit-top"><span class="ss-tag ' + (h.group ? 'g-' + h.group : '') + '">' + esc(h.catName) + '</span>' +
      '<span class="ss-hit-page">' + esc(h.title) + '</span>' +
      (h.date ? '<time class="ss-hit-date" datetime="' + esc(h.date) + '">' + esc(fmtDate(h.date)) + '</time>' : '') + '</span>' +
      (h.heading && h.heading !== h.title ? '<span class="ss-hit-h">' + esc(h.heading) + '</span>' : '') +
      '<span class="ss-hit-s">' + mark(esc(h.snippet), q) + '</span></a>';
  }
  function onePerPage(hits) {
    var seen = {}, out = [];
    hits.forEach(function (h) { if (!seen[h.page || h.url]) { seen[h.page || h.url] = 1; out.push(h); } });
    return out;
  }

  /* ---------- search boxes ---------- */
  function bindSearch(form) {
    var input = form.querySelector('input'), panel = form.querySelector('.ss-panel');
    if (!input || !panel) return;
    var timer = null, apiTimer = null, current = -1, token = 0, lastQ = '';
    function close() { panel.hidden = true; input.setAttribute('aria-expanded', 'false'); current = -1; }
    function items() { return panel.querySelectorAll('.ss-hit'); }
    function select(n) {
      var list = items(); if (!list.length) return;
      current = (n + list.length) % list.length;
      list.forEach(function (el, i) { el.setAttribute('aria-selected', i === current ? 'true' : 'false'); });
      list[current].scrollIntoView({block: 'nearest'});
      input.setAttribute('aria-activedescendant', list[current].id);
    }
    function run() {
      var q = input.value.trim(); lastQ = q;
      if (q.length < 2) { close(); return; }
      var my = ++token, upgraded = false;
      panel.hidden = false; input.setAttribute('aria-expanded', 'true');
      if (!panel.innerHTML) panel.innerHTML = '<p class="ss-status">Searching…</p>';
      function paint(hits) {
        hits = onePerPage(hits).slice(0, 6); current = -1;
        if (!hits.length) { panel.innerHTML = '<p class="ss-status">No matches for “' + esc(q) + '”. Try fewer or different words.</p>'; return; }
        panel.innerHTML = hits.map(function (h, i) { return hitHtml(h, q, i); }).join('') +
          '<a class="ss-all" href="/search/?q=' + encodeURIComponent(q) + '">See all results</a>';
      }
      if (API) {                                           // keyword results appear at once, the server's answer replaces them
        load().then(function () { if (my === token && !upgraded) paint(rerank(localSearch(q))); }).catch(function () {});
        clearTimeout(apiTimer);
        apiTimer = setTimeout(function () { search(q).then(function (hits) { if (my === token) { upgraded = true; paint(hits); } }); }, 250);
      } else {
        search(q).then(function (hits) { if (my === token) paint(hits); });
      }
    }
    input.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(run, 120); });
    input.addEventListener('focus', function () { load().catch(function () {}); if (input.value.trim().length >= 2 && panel.innerHTML) { panel.hidden = false; } });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); if (panel.hidden) run(); else select(current + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); select(current - 1); }
      else if (e.key === 'Escape') { close(); }
      else if (e.key === 'Enter' && current >= 0) { e.preventDefault(); var a = items()[current]; if (a) { location.href = a.getAttribute('href'); } }
    });
    document.addEventListener('click', function (e) { if (!form.contains(e.target)) close(); });
  }

  /* ---------- search results page ---------- */
  function resultsPage() {
    var out = document.getElementById('ss-results'); if (!out) return;
    var chips = document.getElementById('ss-filter'), count = document.getElementById('ss-count');
    var params = new URLSearchParams(location.search), q = (params.get('q') || '').trim(), cat = params.get('cat') || '';
    var sortBox = document.getElementById('ss-sort'), sort = params.get('sort') === 'new' ? 'new' : 'best';
    var form = document.querySelector('.ss-main .ss-search'), input = form && form.querySelector('input');
    if (input) { input.value = q; }
    function groupByPage(hits) {
      var order = [], by = {};
      hits.forEach(function (h) {
        var k = h.page || h.url.split('#')[0];
        if (!by[k]) { by[k] = {top: h, more: [], cat: h.cat}; order.push(k); } else by[k].more.push(h);
      });
      return order.map(function (k) { return by[k]; });
    }
    function groupHtml(g, i) {
      var more = g.more.filter(function (h) { return h.heading !== g.top.heading && h.heading !== h.title; });
      var seen = {}; more = more.filter(function (h) { if (seen[h.heading]) return false; seen[h.heading] = 1; return true; }).slice(0, 3);
      return '<div class="ss-result">' + hitHtml(g.top, q, i).replace(' role="option"', '') +
        (more.length ? '<div class="ss-more"><span>Also on this page:</span>' + more.map(function (h) {
          return '<a href="' + esc(h.url) + '">' + esc(h.heading) + '</a>'; }).join('') + '</div>' : '') + '</div>';
    }
    function paint(all) {
      var groups = groupByPage(all), counts = {}, names = {};
      groups.forEach(function (g) { counts[g.cat] = (counts[g.cat] || 0) + 1; names[g.cat] = g.top; });
      var shown = cat ? groups.filter(function (g) { return g.cat === cat; }) : groups;
      if (sort === 'new') {
        shown = shown.map(function (g, i) { return {g: g, i: i}; }).sort(function (a, b) {
          var da = a.g.top.date || '', db = b.g.top.date || '';
          return da < db ? 1 : da > db ? -1 : a.i - b.i;
        }).map(function (x) { return x.g; });
      }
      if (sortBox) {
        sortBox.hidden = shown.length < 2;
        [].forEach.call(sortBox.querySelectorAll('button'), function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-sort') === sort)); });
      }
      chips.innerHTML = Object.keys(counts).length > 1 ? ('<button type="button" class="ss-chip" data-cat="" aria-pressed="' + (!cat) + '">All <b>' + groups.length + '</b></button>' +
        Object.keys(counts).map(function (k) { return '<button type="button" class="ss-chip g-' + names[k].group + '" data-cat="' + esc(k) + '" aria-pressed="' + (cat === k) + '">' + esc(names[k].catName) + ' <b>' + counts[k] + '</b></button>'; }).join('')) : '';
      count.textContent = shown.length ? shown.length + ' page' + (shown.length === 1 ? '' : 's') + ' match “' + q + '”' : '';
      out.innerHTML = shown.length ? shown.map(groupHtml).join('') :
        '<div class="ss-empty">Nothing matched “' + esc(q) + '”. Try fewer words, or a different way of saying it.</div>';
    }
    if (!q) { out.innerHTML = '<div class="ss-empty">Type something above to search every topic on the site.</div>'; return; }
    document.title = 'Search: ' + q + ' · ' + (document.title.split(' · ').pop() || '');
    search(q).then(function (hits) {
      paint(hits);
      chips.addEventListener('click', function (e) {
        var b = e.target.closest('.ss-chip'); if (!b) return;
        cat = b.getAttribute('data-cat');
        var u = new URL(location.href); if (cat) u.searchParams.set('cat', cat); else u.searchParams.delete('cat');
        history.replaceState(null, '', u); paint(hits);
      });
      if (sortBox) sortBox.addEventListener('click', function (e) {
        var b = e.target.closest('button'); if (!b) return;
        sort = b.getAttribute('data-sort') === 'new' ? 'new' : 'best';
        var u = new URL(location.href); if (sort === 'new') u.searchParams.set('sort', 'new'); else u.searchParams.delete('sort');
        history.replaceState(null, '', u); paint(hits);
      });
    });
  }

  /* ---------- menu + theme + shortcut ---------- */
  function init() {
    document.querySelectorAll('.ss-search').forEach(bindSearch);
    resultsPage();
    var menu = document.querySelector('.ss-menu');
    if (menu) {
      document.addEventListener('click', function (e) { if (menu.open && !menu.contains(e.target)) menu.open = false; });
      document.addEventListener('keydown', function (e) { if (e.key === 'Escape') menu.open = false; });
    }
    var tb = document.querySelector('.ss-theme');
    if (tb) tb.addEventListener('click', function () {
      var root = document.documentElement, cur = root.getAttribute('data-theme');
      if (!cur) cur = (window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
      var next = cur === 'dark' ? 'light' : 'dark'; root.setAttribute('data-theme', next);
      try { localStorage.setItem('ss-theme', next); } catch (e) {}
    });
    document.addEventListener('keydown', function (e) {
      if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
      var t = e.target, tag = t && t.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (t && t.isContentEditable)) return;
      var boxes = document.querySelectorAll('.ss-search input'), box = null;
      for (var i = 0; i < boxes.length; i++) { if (boxes[i].offsetParent !== null) { box = boxes[i]; break; } }
      if (box) { e.preventDefault(); box.focus(); box.select(); }
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
