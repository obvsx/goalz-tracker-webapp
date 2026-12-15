"""goalz.html: every page of a folder in ONE self-contained file.

    Карта продуктов (index) · <Product>_<Year> · …      one page per workbook, reached from the bar

There are no page tabs: each page's own bar (pages/shell.py) is the navigation — «Карта продуктов» goes
back to the list, the product and year drop-downs go to another workbook's page. The per-version,
per-results-file and compare pages are not in this file (the version picker and the periods take
their place); `goalz.py portfolio --pages` still writes them as separate files. Each page is stored as
a <template>; the chosen one is put into the body and gets its own page script (pages/state.js),
exactly as when it was a file of its own. Switching pages is a link `#view=<page>` (plus the usual
`&tab=…&period=…` of a link view), so every link between pages (Карта продуктов → product,
readiness cells, the bar's drop-downs) keeps working. The address always carries view=<page> (a page's
own links too), so the browser's Back and Forward move between pages; a hash without view= (#it-…, the
moved-row anchors) stays inside the shown page. One localStorage key for the whole file holds
the chosen page and every page's own state (tabs, periods, filters, opened rows, scroll). The
stylesheet is in the file once.

Page ids are the old file names without .html (index, <Product>_<Year>), so they are stable names,
not positions.
"""
from __future__ import annotations

import datetime as _dt
import html
import os
import re
from urllib.parse import quote, unquote

from pages.shell import esc, kit_css

FILE_NAME = "goalz.html"

BOOT_JS = r"""
(function () {
  'use strict';
  var body = document.body;
  var FILE_KEY = body.getAttribute('data-file-key');
  function readAll() { try { return JSON.parse(localStorage.getItem(FILE_KEY)) || {}; } catch (e) { return {}; } }
  function writeAll(o) { try { localStorage.setItem(FILE_KEY, JSON.stringify(o)); } catch (e) { /* ignore */ } }
  // every page's own state lives inside this file's one key
  window.goalzStore = {
    get: function (k) { var v = (readAll().views || {})[k]; return v === undefined ? null : v; },
    set: function (k, v) { var o = readAll(); o.views = o.views || {}; o.views[k] = v; writeAll(o); },
    remove: function (k) { var o = readAll(); if (o.views) delete o.views[k]; writeAll(o); }
  };
  var tpls = {};
  Array.prototype.forEach.call(document.querySelectorAll('template[data-view]'), function (t) {
    tpls[t.getAttribute('data-view')] = t;
  });
  function parse(h) {  // "#view=X&tab=…" → {view: X, rest: "tab=…"}
    var view = null, rest = [];
    (h || '').replace(/^#/, '').split('&').forEach(function (kv) {
      if (!kv) return;
      if (kv.indexOf('view=') === 0) {
        try { view = decodeURIComponent(kv.slice(5)); } catch (e) { view = kv.slice(5); }
      } else rest.push(kv);
    });
    return { view: view, rest: rest.join('&') };
  }
  var p = parse(location.hash);
  var saved = readAll().view;
  var view = (p.view && tpls[p.view]) ? p.view : (tpls[saved] ? saved : body.getAttribute('data-default-view'));
  if (p.view) { var o = readAll(); o.view = view; writeAll(o); }
  // the address names the shown page (Back returns to it); the page's script reads only the rest
  // (tab, period, missing …) and keeps view= when it drops its own part (pages/state.js)
  if (p.view !== view && history.replaceState && (p.view || !p.rest)) {
    history.replaceState(null, '', location.pathname + location.search + '#view=' + encodeURIComponent(view) + (p.rest ? '&' + p.rest : ''));
  }
  var tpl = tpls[view];
  document.title = tpl.getAttribute('data-title');
  var cls = tpl.getAttribute('data-body-class');
  if (cls) cls.split(' ').forEach(function (c) { body.classList.add(c); });
  body.setAttribute('data-state-key', tpl.getAttribute('data-state-key'));
  function go(id, rest) {
    if (window.goalzState && window.goalzState.flush) window.goalzState.flush();
    location.hash = 'view=' + encodeURIComponent(id) + (rest ? '&' + rest : '');
  }
  window.goalzView = { current: view, go: go };
  // a link to another page (#view=…, also Back / Forward onto another page's entry): remember it and show
  // it. Registered before the page script, so that script never reads another page's link as its own;
  // the same page's link (or a hash without view=) is the page script's.
  window.addEventListener('hashchange', function (e) {
    var q = parse(location.hash);
    if (!q.view || q.view === view) return;
    e.stopImmediatePropagation();
    if (window.goalzState && window.goalzState.flush) window.goalzState.flush();
    location.reload();
  });
  var anchor = document.getElementById('gz-page');
  body.insertBefore(tpl.content.cloneNode(true), anchor);
  var js = document.getElementById('gz-js-' + tpl.getAttribute('data-js'));
  var sc = document.createElement('script');
  sc.text = js.textContent;
  body.insertBefore(sc, anchor);
}());
"""

_HREF = re.compile(r'href="([^"#:]+)\.html(#[^"]*)?"')


def link_views(inner: str, ids: set) -> str:
    """href="<page>.html#frag" of a page in this file → href="#view=<page>&frag". The page names in hrefs
    are URL-encoded (common.page_href), so a name with # ? % or a space matches too."""
    def sub(m):
        name = unquote(html.unescape(m.group(1)))
        if name not in ids:
            return m.group(0)
        frag = (m.group(2) or "")[1:]
        return 'href="#view=%s%s"' % (esc(quote(name, safe="")), ("&amp;" + frag) if frag else "")
    return _HREF.sub(sub, inner)


def collect(folder: str, today: _dt.date | None = None, log=None) -> list:
    """[{id, label, group, kind, page}] of every page of the folder, Карта продуктов first. A workbook
    that cannot be rendered is skipped (and reported through `log`), never stopping the rest."""
    from pages import common as C
    from pages.portfolio import render_portfolio
    from pages.product import folder_nav, render_product
    log = log or (lambda msg: None)
    views = [{"id": "index", "label": "Карта продуктов", "group": "index", "kind": "portfolio",
              "page": render_portfolio(folder, today)}]
    nav = folder_nav(folder, today)  # the bar's drop-downs, read once for every page
    for product, year, path in C.folder_workbooks(folder):
        stem = os.path.splitext(os.path.basename(path))[0]
        try:
            page = render_product(path, today, siblings=nav)
        except Exception as e:  # noqa: BLE001 - one broken workbook never stops the others
            log("skipped %s: %s" % (os.path.basename(path), e))
            continue
        views.append({"id": stem, "label": "%s %d" % (product, year), "group": stem, "kind": "product", "page": page})
    return views


def render_single(folder: str, today: _dt.date | None = None, log=None) -> str:
    from pages import common as C
    views = collect(folder, today, log)
    ids = {v["id"] for v in views}
    scripts, tpls = [], []
    for v in views:
        page = v["page"]
        if page.js not in scripts:
            scripts.append(page.js)
        tpls.append('<template data-view="%s" data-title="%s" data-body-class="%s" '
                    'data-state-key="%s" data-js="%d">%s</template>' % (
                        esc(v["id"]), esc(page.title), esc(page.body_class), esc(page.state_key),
                        scripts.index(page.js), link_views(page.inner, ids)))
    js_blocks = "".join('<script type="text/plain" id="gz-js-%d">\n%s\n</script>\n' % (i, js) for i, js in enumerate(scripts))
    key = "goalz:file:%s@%s" % (os.path.basename(os.path.abspath(folder)), C.folder_tag(folder))
    # The file starts with the charset line, like every kit page (Cyrillic shows correctly from disk).
    return ('<meta charset="utf-8">\n<html lang="ru">\n<head>\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>Цели и результаты</title>\n<style>\n%s\n</style>\n</head>\n'
            '<body data-file-key="%s" data-default-view="index">\n<div id="gz-page" hidden></div>\n'
            '%s\n%s<script>\n%s\n</script>\n</body>\n</html>\n') % (
        kit_css(), esc(key), "\n".join(tpls), js_blocks, BOOT_JS)


def write_single(folder: str, today: _dt.date | None = None, log=None) -> str:
    """Writes <folder>/goalz.html; returns its path."""
    path = os.path.join(folder, FILE_NAME)
    text = render_single(folder, today, log)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def view_html(text: str, view_id: str) -> str | None:
    """The content of one page inside a goalz.html text (tests and checks), or None."""
    m = re.search(r'<template data-view="%s" [^>]*>(.*?)</template>' % re.escape(esc(view_id)), text, re.S)
    return m.group(1) if m else None
