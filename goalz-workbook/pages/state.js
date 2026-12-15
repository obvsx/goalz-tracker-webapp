/* Page state for the kit's static pages. One localStorage key per page (data-state-key on <body>).
   Stored: tab, period, year (Карта продуктов), version, compare, alone (a plan_P# file showing a version
   with no comparison), toggles (changes, only-changed,
   gaps-only), the bar's drop-down search text (by drop-down name), open rows/sections (ids
   built from item ids and product names), scroll position. Periods the shown goals version lacks
   (CFG.available; on ЦЕЛИ those of the picked version, CFG.availableBy; on РЕЗУЛЬТАТЫ CFG.availableResults
   when results wait for approved goals) are greyed in the bar and never chosen. The bar's product and year links carry the tab, period and year to the page they open
   (#carry=1&…), which adopts them as its own state.
   A link hash (#tab=…&period=…&missing=…) overrides the saved state once and shows a chip;
   closing the chip (or going Back off the link) returns to the saved state; the first choice the user
   makes on a link view adopts it as the page's own (saved, the hash dropped). A hash without key=value
   pairs (#it-…, the moved-row icons) is an in-page anchor and leaves the view alone; goalz.html's
   view=<page> (pages/single.py) is not this page's and stays in the address. "Reset view" clears the
   saved state. */
(function () {
  'use strict';
  var body = document.body;
  var KEY = body.getAttribute('data-state-key');
  var cfgEl = document.getElementById('pg-config');
  var CFG = cfgEl ? JSON.parse(cfgEl.textContent) : {};
  var DEF = CFG.defaults || {};
  var override = false;
  // goalz.html (pages/single.py) keeps every page's state inside its one key: window.goalzStore
  var STORE = window.goalzStore || {
    get: function (k) { return localStorage.getItem(k); },
    set: function (k, v) { localStorage.setItem(k, v); },
    remove: function (k) { localStorage.removeItem(k); }
  };

  function blank() {
    return { tab: DEF.tab || null, period: DEF.period || null, year: DEF.year || null, search: {},
             version: DEF.version || null,
             compare: DEF.compare === undefined ? null : DEF.compare, alone: !!DEF.alone,
             toggles: Object.assign({}, DEF.toggles || {}),
             open: {}, clamp: {}, scroll: 0, missing: null };
  }
  function load() {
    var s = blank();
    try {
      var raw = STORE.get(KEY);
      if (raw) {
        var v = JSON.parse(raw);
        ['tab', 'period', 'year', 'version', 'compare', 'alone', 'scroll'].forEach(function (k) { if (v[k] !== undefined) s[k] = v[k]; });
        if (v.toggles) Object.assign(s.toggles, v.toggles);
        if (v.open) s.open = v.open;
        if (v.clamp) s.clamp = v.clamp;
        if (v.search) s.search = v.search;
      }
    } catch (e) { /* storage unavailable: defaults */ }
    return s;
  }
  var st = load();

  function save() {
    if (override) return; // a link view is shown once; it never overwrites the saved state
    try {
      var out = { tab: st.tab, period: st.period, year: st.year, search: st.search, version: st.version, compare: st.compare,
                  alone: st.alone,
                  toggles: st.toggles, open: st.open, clamp: st.clamp,
                  scroll: Math.round(window.scrollY) };
      STORE.set(KEY, JSON.stringify(out));
    } catch (e) { /* ignore */ }
  }

  function all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function valid(list, v) { return list && list.indexOf(v) >= 0; }

  // the periods the bar offers: on ЦЕЛИ those of the picked goals version, on РЕЗУЛЬТАТЫ none while no
  // goals are approved (CFG.availableResults), else the version in force
  function avail() {
    var by = CFG.availableBy;
    if (by && st.tab === 'goals' && by[st.version]) return by[st.version];
    if (CFG.availableResults && st.tab === 'results') return CFG.availableResults;
    return CFG.available;
  }

  // a bar period greyed for the tab / picked version: not clickable and never shown as pressed
  function periodOff(p) {
    var av = avail();
    return !!(CFG.availableBy || CFG.availableResults) && !!av && !valid(av, p);
  }

  function fixState() {
    if (CFG.tabs && !valid(CFG.tabs, st.tab)) st.tab = DEF.tab || CFG.tabs[0];
    if (CFG.years && !valid(CFG.years, st.year)) st.year = DEF.year || CFG.years[CFG.years.length - 1];
    if (CFG.versions) {
      if (!valid(CFG.versions, st.version)) st.version = DEF.version;
      var anc = (CFG.ancestors || {})[st.version] || [];
      if (st.compare && !valid(anc, st.compare)) st.compare = null;
      // a plan_P# file (CFG.alone) may show a later version alone; otherwise it is compared with the one before
      if (!st.compare && anc.length && !(CFG.alone && st.alone)) st.compare = anc[0];
      st.toggles.changes = !!st.compare; // a compared pair always shows its changes
    }
    if (CFG.periods && !valid(CFG.periods, st.period)) st.period = DEF.period || CFG.periods[0];
    var av = avail();
    if (av && av.length && !valid(av, st.period)) st.period = valid(av, DEF.period) ? DEF.period : av[0]; // never a greyed period (R5)
  }

  function apply() {
    fixState();
    // tabs
    all('[data-tab]').forEach(function (b) { b.setAttribute('aria-selected', String(b.getAttribute('data-tab') === st.tab)); });
    all('[data-tab-panel]').forEach(function (p) { p.hidden = p.getAttribute('data-tab-panel') !== st.tab; });
    (CFG.tabs || []).forEach(function (t) { body.classList.toggle('tab-' + t, t === st.tab); }); // e.g. the wide Goals tab
    // periods
    all('[data-period]').forEach(function (b) {
      var p = b.getAttribute('data-period');
      var inBar = !!b.closest('.gz-periods');
      var off = inBar && periodOff(p);
      b.setAttribute('aria-pressed', String(p === st.period && !off));
      if ((CFG.availableBy || CFG.availableResults) && inBar) { // re-grey the bar for the tab / picked version
        b.classList.toggle('off', off);
        if (off) b.setAttribute('aria-disabled', 'true'); else b.removeAttribute('aria-disabled');
      }
    });
    all('[data-period-panel]').forEach(function (p) { p.hidden = p.getAttribute('data-period-panel') !== st.period; });
    (CFG.periods || []).forEach(function (p) { body.classList.toggle('col-' + p, p === st.period); });
    all('[data-period-label]').forEach(function (el) { el.textContent = st.period; });
    // year (Карта продуктов: the rows of the chosen year)
    if (CFG.years) {
      all('[data-year]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-year') === st.year)); });
      all('[data-year-label]').forEach(function (el) { el.textContent = st.year; });
      all('[data-year-row]').forEach(function (r) { r.hidden = r.getAttribute('data-year-row') !== st.year; });
    }
    // the bar's drop-down search boxes
    all('input[data-drop-search]').forEach(function (inp) {
      var q = st.search[inp.getAttribute('data-drop-search')] || '';
      if (inp.value !== q) inp.value = q;
      filterDrop(inp);
    });
    // version + compare
    var anc = (CFG.ancestors || {})[st.version] || [];
    var single = anc.length === 0;
    all('select[data-select="version"]').forEach(function (s) { s.value = st.version || ''; });
    all('select[data-select="compare"]').forEach(function (s) {
      all('option', s).forEach(function (o) { o.disabled = o.value !== '' && !valid(anc, o.value); o.hidden = o.disabled; });
      s.value = st.compare || '';
      s.disabled = single;
    });
    all('[data-goals]').forEach(function (p) { p.hidden = p.getAttribute('data-goals') !== (st.version + '|' + (st.compare || '')); });
    all('[data-version-panel]').forEach(function (p) { p.hidden = p.getAttribute('data-version-panel') !== st.version; });
    all('[data-single-note]').forEach(function (n) { // «первый черновик / первая версия — сравнивать не с чем»
      var v = n.getAttribute('data-single-note');
      n.hidden = !single || (!!v && v !== st.version);
    });
    all('[data-compare-part]').forEach(function (n) { n.hidden = single; });
    // toggles
    if (single) st.toggles.changes = false;
    all('input[data-toggle]').forEach(function (cb) {
      var k = cb.getAttribute('data-toggle');
      cb.checked = !!st.toggles[k];
      if (k === 'changes') cb.disabled = single;
    });
    Object.keys(st.toggles).forEach(function (k) { body.classList.toggle('st-' + k, !!st.toggles[k]); });
    // «только изменения» (ЦЕЛИ) and the one-off "missing" filter from a link
    all('tr[data-item]').forEach(function (tr) {
      var show = true;
      if (st.toggles['only-changed'] && st.compare && tr.getAttribute('data-kind') === 'same'
          && !tr.hasAttribute('data-keep') && tr.closest('table.gl-table')) show = false;
      if (st.missing && tr.hasAttribute('data-missing')) {
        show = show && valid((tr.getAttribute('data-missing') || '').split(' '), st.missing);
      }
      tr.classList.toggle('pg-filtered-out', !show);
      tr.hidden = !show;
      var det = tr.nextElementSibling;
      if (det && det.classList.contains('pg-details')) det.hidden = !show || !st.open[det.getAttribute('data-open-id')];
    });
    // ЦЕЛИ and РЕЗУЛЬТАТЫ: an objective's cell spans its shown rows (an opened (i) row too); it moves to
    // the first shown one, a group with none hides
    all('table.gl-table > tbody[data-group], table.rs-table > tbody[data-group]').forEach(function (tb) {
      var rows = all('tr', tb).filter(function (tr) { return !tr.hidden && (st.toggles.changes || !tr.classList.contains('chg-only')); });
      tb.hidden = rows.length === 0;
      var goal = tb.querySelector('td.goal-col');
      if (!goal || !rows.length) return;
      if (goal.parentNode !== rows[0]) rows[0].insertBefore(goal, rows[0].firstChild);
      goal.rowSpan = rows.length;
    });
    // open rows and sections
    all('details[data-open-id]').forEach(function (d) { d.open = !!st.open[d.getAttribute('data-open-id')]; });
    all('button[aria-controls][data-open-id]').forEach(function (b) {
      var id = b.getAttribute('data-open-id');
      var target = document.getElementById(b.getAttribute('aria-controls'));
      var open = !!st.open[id];
      b.setAttribute('aria-expanded', String(open));
      if (target) {
        var row = target.previousElementSibling;
        target.hidden = !open || (row && row.hidden);
      }
    });
    // portfolio: rows without gaps in the selected period
    all('[data-gaps]').forEach(function (r) {
      r.classList.toggle('no-gaps', !valid((r.getAttribute('data-gaps') || '').split(' '), st.period));
    });
    // chip
    var chip = document.getElementById('pg-chip');
    if (chip) {
      chip.hidden = !st.missing;
      var label = (CFG.missingLabels || {})[st.missing] || st.missing;
      var t = chip.querySelector('[data-chip-text]');
      if (t) t.textContent = 'отбор: не хватает — ' + (label || '').toLowerCase();
    }
    if (window.goalzClamp) window.goalzClamp.refresh(); // cells of a newly shown panel get measured
    if (window.goalzPick) window.goalzPick.refresh(); // the ЦЕЛИ drop-downs show the chosen versions
  }

  function dec(s) { try { return decodeURIComponent(s); } catch (e) { return null; } } // a malformed % never breaks the page

  // the hash: {link: {key: value}} of a link view, {anchor: id} of an in-page anchor (#it-…), or null
  // (none, or only goalz.html's own view=<page>)
  function readHash() {
    var h = (location.hash || '').replace(/^#/, '');
    var out = {}, n = 0, anchor = null;
    h.split('&').forEach(function (kv) {
      if (!kv) return;
      var i = kv.indexOf('=');
      if (i <= 0) { anchor = dec(kv); return; }
      var k = dec(kv.slice(0, i)), v = dec(kv.slice(i + 1));
      if (k === null || v === null || k === 'view') return;
      out[k] = v; n++;
    });
    if (n) return { link: out };
    return anchor ? { anchor: anchor } : null;
  }

  // the address without this page's link part (goalz.html keeps its view=<page>, so Back works)
  function bareUrl() {
    var v = window.goalzView && window.goalzView.current;
    return location.pathname + location.search + (v ? '#view=' + encodeURIComponent(v) : '');
  }
  function dropHash() { if (history.replaceState) history.replaceState(null, '', bareUrl()); }

  // the first choice the user makes on a link view: the view becomes the page's own (R1)
  function adopt() {
    if (!override) return;
    override = false;
    dropHash();
  }

  function cssq(v) { return window.CSS && CSS.escape ? CSS.escape(v) : String(v).replace(/["\\]/g, ''); }

  function applyHash(h) {
    if (!h) return false;
    st = load();
    if (h.carry) { // from another page's bar: its tab, period and year become this page's own
      if (h.tab) st.tab = h.tab;
      if (h.period) st.period = h.period;
      if (h.year) st.year = h.year;
      override = false;
      dropHash();
      apply(); save();
      window.scrollTo(0, st.scroll || 0);
      return true;
    }
    if (h.tab) st.tab = h.tab;
    if (h.period) st.period = h.period;
    if (h.version) { st.version = h.version; st.alone = false; }
    if (h.compare !== undefined) st.compare = h.compare || null;
    if (h.changes !== undefined) st.toggles.changes = h.changes === '1';
    if (h.open) st.open[h.open] = true;
    st.missing = h.missing || null;
    if (h.open || h.missing) st.toggles['only-changed'] = false; // the linked rows show even if unchanged
    override = true;
    apply();
    var target = h.open && document.querySelector('[data-open-id="' + cssq(h.open) + '"]');
    if (target && target.scrollIntoView) target.scrollIntoView({ block: 'start' });
    else window.scrollTo(0, 0);
    return true;
  }

  function closeChip() {
    override = false;
    dropHash();
    st = load();
    apply();
    window.scrollTo(0, st.scroll || 0);
  }

  function filterDrop(inp) {
    var q = inp.value.trim().toLowerCase();
    var drop = inp.closest('.gz-drop');
    all('li[data-name]', drop).forEach(function (li) {
      li.hidden = !!q && li.getAttribute('data-name').toLowerCase().indexOf(q) < 0;
    });
  }

  function setDrop(btn, open) {
    btn.setAttribute('aria-expanded', String(open));
    var menu = document.getElementById(btn.getAttribute('aria-controls'));
    if (menu) menu.hidden = !open;
    if (open && menu) {
      var inp = menu.querySelector('input[data-drop-search]');
      if (inp) inp.focus();
    }
  }
  function closeDrops() {
    all('[data-drop][aria-expanded="true"]').forEach(function (b) { setDrop(b, false); });
  }

  // a product / year / Карта продуктов link of the bar takes this page's tab, period and year along
  function carry(a) {
    var base = a.getAttribute('data-carry') || a.getAttribute('href');
    a.setAttribute('data-carry', base);
    var parts = ['carry=1'];
    if (st.tab) parts.push('tab=' + encodeURIComponent(st.tab));
    if (st.period) parts.push('period=' + encodeURIComponent(st.period));
    var y = CFG.years ? st.year : (CFG.year || st.year); // a product page's year is its own
    if (y) parts.push('year=' + encodeURIComponent(y));
    a.setAttribute('href', base + (base.indexOf('#') >= 0 ? '&' : '#') + parts.join('&'));
    save();
  }

  function setBarHeight() {
    var bar = document.querySelector('.gz-bar');
    if (bar) document.documentElement.style.setProperty('--bar-h', bar.offsetHeight + 'px');
  }

  function cycleTab() {
    if (!CFG.tabs) return;
    var i = CFG.tabs.indexOf(st.tab);
    st.tab = CFG.tabs[(i + 1) % CFG.tabs.length];
  }

  document.addEventListener('click', function (e) {
    var drop = e.target.closest('[data-drop]');
    if (drop) {
      var open = drop.getAttribute('aria-expanded') !== 'true';
      closeDrops();
      setDrop(drop, open);
      return;
    }
    if (!e.target.closest('.gz-drop-menu')) closeDrops();
    var link = e.target.closest('a[data-carry]');
    if (link) { carry(link); return; } // the browser follows the link
    var el = e.target.closest('[data-tab],[data-period],[data-year],[data-action],button[aria-controls][data-open-id]');
    if (!el) return;
    var act = el.getAttribute('data-action');
    if (act !== 'close-chip' && act !== 'reset') adopt();
    if (el.hasAttribute('data-tab')) { st.tab = el.getAttribute('data-tab'); }
    else if (el.hasAttribute('data-period')) {
      if (el.getAttribute('aria-disabled') === 'true') return; // the shown goals version has no such period
      st.period = el.getAttribute('data-period');
    } else if (el.hasAttribute('data-year')) { st.year = el.getAttribute('data-year'); closeDrops(); }
    else if (el.hasAttribute('aria-controls') && el.hasAttribute('data-open-id')) {
      var id = el.getAttribute('data-open-id');
      if (st.open[id]) delete st.open[id]; else st.open[id] = true;
    } else {
      var a = el.getAttribute('data-action');
      if (a === 'view-version') {
        st.tab = el.getAttribute('data-to-tab') || st.tab;
        st.version = el.getAttribute('data-version');
        st.compare = el.getAttribute('data-compare') || null;
        st.alone = false;
        st.toggles.changes = !!st.compare;
      } else if (a === 'compare') {
        st.compare = el.getAttribute('data-compare');
        st.alone = false;
        st.toggles.changes = true;
      } else if (a === 'close-chip') { closeChip(); return; }
      else if (a === 'reset') {
        e.preventDefault();
        try { STORE.remove(KEY); } catch (err) { /* ignore */ }
        override = false;
        dropHash();
        st = blank(); apply(); window.scrollTo(0, 0);
        return;
      } else if (a === 'expand-all' || a === 'collapse-all') {
        all('details[data-open-id], .gz-tw-btn[data-open-id]').forEach(function (d) {
          var id = d.getAttribute('data-open-id');
          if (a === 'expand-all') st.open[id] = true; else delete st.open[id];
        });
      } else return;
    }
    apply(); save();
  });

  document.addEventListener('input', function (e) {
    var el = e.target;
    if (!el.matches || !el.matches('input[data-drop-search]')) return;
    adopt();
    st.search[el.getAttribute('data-drop-search')] = el.value;
    filterDrop(el);
    save();
  });

  document.addEventListener('change', function (e) {
    var el = e.target;
    if (el.matches('input[data-toggle]')) { st.toggles[el.getAttribute('data-toggle')] = el.checked; }
    else if (el.matches('select[data-select="version"]')) { st.version = el.value; st.compare = null; st.alone = false; }
    else if (el.matches('select[data-select="compare"]')) { st.compare = el.value || null; st.alone = !el.value; }
    else return;
    adopt();
    apply(); save();
  });

  // <details> rows: remember open/closed by id
  all('details[data-open-id]').forEach(function (d) {
    d.addEventListener('toggle', function () {
      var id = d.getAttribute('data-open-id');
      if (d.open === !!st.open[id]) return; // apply() set it, not the user
      adopt();
      if (d.open) st.open[id] = true; else delete st.open[id];
      save();
    });
  });

  document.addEventListener('keydown', function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'Escape') { closeDrops(); return; }
    var t = e.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'SELECT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
    if (t && t.closest && t.closest('[role="listbox"]')) return; // the ЦЕЛИ drop-downs use the keys themselves
    var k = e.key;
    var map = { '1': 'Q1', '2': 'Q2', '3': 'Q3', '4': 'Q4', 'y': 'FY', 'Y': 'FY' };
    if (map[k] && valid(CFG.periods, map[k]) && (!avail() || valid(avail(), map[k]))) st.period = map[k];
    else if ((k === 'c' || k === 'C') && CFG.versions && st.compare) st.toggles['only-changed'] = !st.toggles['only-changed'];
    else if ((k === 't' || k === 'T') && CFG.tabs) cycleTab();
    else return;
    adopt();
    apply(); save();
  });

  var timer = null;
  window.addEventListener('scroll', function () {
    if (timer) clearTimeout(timer);
    timer = setTimeout(save, 200);
  }, { passive: true });
  window.addEventListener('resize', setBarHeight);
  window.addEventListener('hashchange', function () {
    var h = readHash();
    if (h && h.link) applyHash(h.link);
    else if (!h && override) closeChip(); // left a link view (Back, or the hash cleared)
    // an in-page anchor (#it-…): the browser scrolls to it, the view stays (B1)
  });

  // opened long cells (pages/kit.js): kept in this page's one key
  window.goalzState = {
    get: function (id) { return !!st.clamp[id]; },
    set: function (id, v) { adopt(); if (v) st.clamp[id] = true; else delete st.clamp[id]; save(); },
    flush: function () { save(); } // before goalz.html switches to another page
  };

  setBarHeight();
  var h0 = readHash();
  if (!(h0 && h0.link && applyHash(h0.link))) {
    apply();
    var to = h0 && h0.anchor && document.getElementById(h0.anchor);
    if (to && to.scrollIntoView) to.scrollIntoView({ block: 'start' });
    else if (st.scroll) window.scrollTo(0, st.scroll);
  }
  setBarHeight();
}());
