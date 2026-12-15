/* Shared behaviour of the kit pages (added to piece 2 on request).
   1. Long methodology cells are clamped to 3 lines on screen; «показать всё» opens one cell, «свернуть»
      closes it. The button shows only when the text really overflows. Opened cells are remembered
      through window.goalzState (the page's one localStorage key), by stable ids clamp-<period>-<item>-meth.
   2. Issue badges and the remarks mark after a name (✱): hover or focus shows the full text in a
      popover, a click pins it open, a click outside or Esc closes it. The popover flips left near the
      right edge of the window.
   3. The ЦЕЛИ drop-downs «Версия» / «сравнить с» (pages/goals.py picker): a button opens a list of
      versions; ↑ ↓ Home End move, Enter or Space picks, Esc or Tab closes. The hidden <select> under each
      stays the state's source (pages/state.js): a pick sets it and fires its change event; refresh() shows
      what the state chose (state.js calls it after every change). */
(function () {
  'use strict';
  function all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function state() { return window.goalzState || { get: function () { return false; }, set: function () {} }; }

  // ---------------------------------------------------------------- clamped cells
  function refresh() {
    all('.clamp').forEach(function (c) {
      var btn = c.nextElementSibling; // pages/diff.py clamped(): the button follows its cell
      if (!btn || !btn.hasAttribute('data-clamp')) return;
      var open = !!state().get(c.id);
      c.classList.toggle('open', open);
      btn.setAttribute('aria-expanded', String(open));
      btn.setAttribute('aria-controls', c.id);
      if (open) { btn.hidden = false; btn.textContent = btn.getAttribute('data-less') || 'свернуть'; return; }
      btn.textContent = btn.getAttribute('data-more') || 'показать всё';
      if (!c.offsetParent) return; // in a hidden panel: measured when it is shown
      btn.hidden = !(c.scrollHeight > c.clientHeight + 1);
    });
  }
  document.addEventListener('click', function (e) {
    var btn = e.target.closest && e.target.closest('.clamp-btn');
    if (!btn) return;
    var id = btn.getAttribute('data-clamp');
    state().set(id, !state().get(id));
    refresh();
  });
  window.addEventListener('resize', refresh);
  window.goalzClamp = { refresh: refresh };

  // ---------------------------------------------------------------- issue popovers
  var pinned = null;
  function popOf(btn) { return document.getElementById(btn.getAttribute('aria-describedby')); }
  function show(btn) {
    var pop = popOf(btn);
    if (!pop) return;
    pop.classList.remove('flip');
    pop.classList.add('show');
    btn.setAttribute('aria-expanded', 'true');
    var r = pop.getBoundingClientRect();
    if (r.right > window.innerWidth - 8) pop.classList.add('flip');
  }
  function hide(btn) {
    var pop = popOf(btn);
    if (pop) pop.classList.remove('show', 'flip');
    btn.setAttribute('aria-expanded', 'false');
  }
  function badge(t) { return t && t.closest ? t.closest('button.iss') : null; }
  document.addEventListener('mouseover', function (e) { var b = badge(e.target); if (b) show(b); });
  document.addEventListener('mouseout', function (e) {
    var b = badge(e.target);
    if (b && b !== pinned && !b.contains(e.relatedTarget)) hide(b);
  });
  document.addEventListener('focusin', function (e) { var b = badge(e.target); if (b) show(b); });
  document.addEventListener('focusout', function (e) { var b = badge(e.target); if (b && b !== pinned) hide(b); });
  document.addEventListener('click', function (e) {
    var b = badge(e.target);
    if (b) {
      if (pinned && pinned !== b) hide(pinned);
      pinned = pinned === b ? null : b;
      if (pinned) show(b); else hide(b);
      return;
    }
    if (pinned && !(e.target.closest && e.target.closest('.iss-pop'))) { hide(pinned); pinned = null; }
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    all('button.iss[aria-expanded="true"]').forEach(hide);
    pinned = null;
  });
  window.goalzIssues = { close: function () { if (pinned) hide(pinned); pinned = null; } };

  // ---------------------------------------------------------------- version drop-downs
  function ddParts(dd) {
    return { sel: dd.querySelector('select'), btn: dd.querySelector('.vp-btn'), menu: dd.querySelector('.vp-menu') };
  }
  function shown(menu) { return all('.vp-item', menu).filter(function (li) { return !li.hidden; }); }
  function pickRefresh() {
    all('.vp-dd').forEach(function (dd) {
      var p = ddParts(dd);
      if (!p.sel || !p.btn) return;
      var opts = {};
      all('option', p.sel).forEach(function (o) { opts[o.value] = o; });
      var cur = null;
      all('.vp-item', p.menu).forEach(function (li) {
        var o = opts[li.getAttribute('data-value')];
        li.hidden = !o || o.disabled || o.hidden;
        var on = !!o && o.value === p.sel.value;
        li.setAttribute('aria-selected', String(on));
        li.classList.toggle('sel', on);
        if (on) cur = li;
      });
      var val = p.btn.querySelector('.vp-val');
      if (val) val.innerHTML = cur ? cur.querySelector('.vp-name').innerHTML : '';
      p.btn.disabled = !!p.sel.disabled;
    });
  }
  function closeMenu(dd, focusBtn) {
    var p = ddParts(dd);
    if (!p.menu || p.menu.hidden) return;
    p.menu.hidden = true;
    p.btn.setAttribute('aria-expanded', 'false');
    p.btn.classList.remove('open');
    if (focusBtn) p.btn.focus();
  }
  function closeAll(except) { all('.vp-dd').forEach(function (dd) { if (dd !== except) closeMenu(dd, false); }); }
  function openMenu(dd, where) {
    var p = ddParts(dd);
    if (p.btn.disabled) return;
    closeAll(dd);
    p.menu.hidden = false;
    p.btn.setAttribute('aria-expanded', 'true');
    p.btn.classList.add('open');
    var items = shown(p.menu);
    var cur = items.filter(function (li) { return li.classList.contains('sel'); })[0];
    var go = where === 'last' ? items[items.length - 1] : (cur || items[0]);
    if (go) go.focus();
  }
  function choose(dd, li) {
    var p = ddParts(dd);
    var v = li.getAttribute('data-value');
    closeMenu(dd, true);
    if (p.sel.value === v) return;
    p.sel.value = v;
    p.sel.dispatchEvent(new Event('change', { bubbles: true }));
  }
  document.addEventListener('click', function (e) {
    var t = e.target;
    var btn = t.closest && t.closest('.vp-btn');
    if (btn) {
      var dd = btn.closest('.vp-dd');
      if (ddParts(dd).menu.hidden) openMenu(dd); else closeMenu(dd, true);
      return;
    }
    var li = t.closest && t.closest('.vp-item');
    if (li) { choose(li.closest('.vp-dd'), li); return; }
    closeAll(null);
  });
  document.addEventListener('keydown', function (e) {
    var t = e.target;
    if (!t.closest) return;
    var dd = t.closest('.vp-dd');
    if (!dd) return;
    var p = ddParts(dd);
    if (t === p.btn) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        openMenu(dd, e.key === 'ArrowUp' ? 'last' : null);
      }
      return;
    }
    if (!t.classList.contains('vp-item')) return;
    var items = shown(p.menu);
    var i = items.indexOf(t);
    if (e.key === 'ArrowDown') { e.preventDefault(); (items[i + 1] || t).focus(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); (items[i - 1] || t).focus(); }
    else if (e.key === 'Home') { e.preventDefault(); items[0].focus(); }
    else if (e.key === 'End') { e.preventDefault(); items[items.length - 1].focus(); }
    else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(dd, t); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeMenu(dd, true); }
    else if (e.key === 'Tab') closeMenu(dd, false);
  });
  window.goalzPick = { refresh: pickRefresh };

  refresh();
  pickRefresh();
}());
