"""The page frame shared by the portfolio (Карта продуктов) and the product pages: one sticky bar
(Карта продуктов › product ▾ › year ▾ › periods ……… ЦЕЛИ | РЕЗУЛЬТАТЫ), the footer (legend and
«Сбросить вид»), inlined CSS and the state script. Pages are self-contained and work opened from disk."""
from __future__ import annotations

import html
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


class Page(str):
    """A whole page as text (what every caller writes to disk), that also keeps its parts so the
    single-file view (pages/single.py) can hold many pages under one stylesheet: the <title>, the
    <body> class and state key, the body's content and the page script."""
    title = body_class = state_key = inner = js = ""


def document(title: str, body_class: str, state_key: str, inner: str, js: str) -> Page:
    # The file starts with the charset line (so Cyrillic shows correctly from disk); pages.css
    # neutralises the quirks-mode table font rules that follow from not starting with a doctype.
    text = ('<meta charset="utf-8">\n<html lang="ru">\n<head>\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>%s</title>\n<style>\n%s\n</style>\n</head>\n'
            '<body%s data-state-key="%s">\n%s\n<script>\n%s\n</script>\n</body>\n</html>\n') % (
        esc(title), kit_css(), (' class="%s"' % esc(body_class)) if body_class else "", esc(state_key), inner, js)
    out = Page(text)
    out.title, out.body_class, out.state_key, out.inner, out.js = title, body_class, state_key, inner, js
    return out


def kit_css() -> str:
    """The Goalz-tracker stylesheet plus the kit's own views, inlined into every page."""
    from shared import goalz_css
    css = goalz_css()
    for name in ("workbook.css", "pages.css", "changes.css"):
        with open(os.path.join(ROOT, "views", name), encoding="utf-8") as f:
            css += "\n/* goal workbook: %s */\n%s" % (name, f.read())
    from pages.columns import CSS_BEGIN, columns_css
    if CSS_BEGIN in css:  # the shared stylesheet carries the column widths (pages/columns.py)
        return css
    return css + "\n/* goal workbook: column widths (pages/columns.py) */\n" + columns_css()


def state_js() -> str:
    """The page state script, then the shared clamp / issue-popover behaviour (kit.js)."""
    out = []
    for name in ("state.js", "kit.js"):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            out.append(f.read())
    return "\n".join(out)


PERIOD_KEYS = {"Q1": "1", "Q2": "2", "Q3": "3", "Q4": "4", "FY": "Y"}
SEP = '<span class="gz-sep" aria-hidden="true">›</span>'
PIPE = '<span class="gz-pipe" aria-hidden="true">|</span>'


def _light_word(state: str) -> str:
    """The checklist word of a results light (the legend's «Чек-лист» group)."""
    from pages.symbols import LEGEND, STATE_MARK
    words = {m: w for m, w in LEGEND["Чек-лист"]}
    return words.get(STATE_MARK.get(state, ""), "")


def _lights_html(lights: dict, periods: list) -> str:
    """One results light per period; the selected period's is shown (data-period-panel)."""
    from pages.symbols import STATE_MARK
    if not lights:
        return ""
    out = []
    for p in periods:
        st = (lights or {}).get(p, "none")
        out.append('<span class="gz-light st-%s" data-period-panel="%s" hidden><span aria-hidden="true">%s</span>'
                   '<span class="sr-only">результаты %s: %s</span></span>' % (
                       esc(st), esc(p), STATE_MARK.get(st, STATE_MARK["none"]), esc(p), esc(_light_word(st))))
    return "".join(out)


def _drop(kind: str, label_html: str, aria: str, items: list, search: str = "") -> str:
    """A drop-down crumb: a button showing the current value with ▾ and a floating list."""
    menu_id = "gz-drop-%s" % kind
    return ('<div class="gz-drop %s"><button type="button" class="gz-drop-btn" data-drop="%s" aria-haspopup="true" '
            'aria-expanded="false" aria-controls="%s" aria-label="%s">%s ▾</button>'
            '<div class="gz-drop-menu" id="%s" hidden>%s<ul class="gz-drop-list">%s</ul></div></div>') % (
        kind, kind, menu_id, esc(aria), label_html, menu_id, search, "".join(items))


def _product_drop(products: list, periods: list) -> str:
    """products: [{"name", "href" (None for this page), "lights": {period: state}}]."""
    items, current = [], ""
    for pr in products:
        inner = '%s<span class="gz-drop-name">%s</span>' % (_lights_html(pr.get("lights"), periods), esc(pr["name"]))
        if pr.get("href"):
            items.append('<li data-name="%s"><a href="%s" data-carry>%s</a></li>' % (
                esc(pr["name"]), esc(pr["href"]), inner))
        else:
            current = pr["name"]
            items.append('<li data-name="%s"><a aria-current="page">%s</a></li>' % (esc(pr["name"]), inner))
    search = ('<input type="search" class="gz-drop-search" data-drop-search="product" placeholder="Найти продукт" '
              'aria-label="Найти продукт" autocomplete="off">')
    return _drop("product", '<span class="gz-drop-cur">%s</span>' % esc(current), "Продукт", items, search)


def _year_drop(years: list, current: str) -> str:
    """years: [(year, href | None)]. A link goes to that year's page; without links (Карта продуктов)
    the years are buttons that choose the year on this page."""
    items = []
    for y, href in years:
        if href:
            items.append('<li data-name="%s"><a href="%s" data-carry>%s</a></li>' % (esc(y), esc(href), esc(y)))
        elif any(h for _y, h in years) or len(years) == 1:  # this page's year
            items.append('<li data-name="%s"><a aria-current="page">%s</a></li>' % (esc(y), esc(y)))
        else:
            items.append('<li data-name="%s"><button type="button" data-year="%s" aria-pressed="%s">%s</button></li>' % (
                esc(y), esc(y), "true" if str(y) == str(current) else "false", esc(y)))
    return _drop("year", '<span class="gz-drop-cur" data-year-label>%s</span>' % esc(current), "Год", items)


def bar_html(crumbs: list, products: list, years: list, year: str, periods: list, available: list,
             active_period: str, tabs: list | None, active_tab: str | None) -> str:
    from pages.words import RU
    chain = []
    for label, href in crumbs:
        if href:
            chain.append('<a class="gz-crumb" href="%s" data-carry>%s</a>' % (esc(href), esc(label)))
        else:
            chain.append('<span class="gz-crumb" aria-current="page">%s</span>' % esc(label))
    if products:
        chain.append(_product_drop(products, periods))
    if years:
        chain.append(_year_drop(years, year))
    btns = []
    for p in periods:
        off = p not in available
        btns.append('<button type="button" data-period="%s"%s aria-pressed="%s" aria-keyshortcuts="%s">%s</button>' % (
            esc(p), ' class="off" aria-disabled="true"' if off else "", "true" if p == active_period and not off else "false",
            PERIOD_KEYS.get(p, ""), esc(p)))
    pers = '<div class="gz-periods" role="group" aria-label="Период (клавиши 1–4, Y)">%s</div>' % PIPE.join(btns)
    tab_html = ""
    if tabs:
        tab_html = '<div class="gz-tabs" role="tablist" aria-label="Вкладки">%s</div>' % PIPE.join(
            '<button type="button" role="tab" data-tab="%s" aria-selected="%s">%s</button>' % (
                esc(t), "true" if t == active_tab else "false", esc(label)) for t, label in tabs)
    chip = ('<span class="pg-chip" id="pg-chip" hidden><span data-chip-text>отбор</span>'
            '<button type="button" data-action="close-chip" aria-label="Снять отбор">×</button></span>')
    return ('<header class="gz-bar"><div class="gz-bar-in"><nav class="gz-chain" aria-label="%s">%s</nav>%s%s%s%s</div></header>') % (
        esc(RU["map"]), SEP.join(chain), SEP if chain else "", pers, tab_html, chip)


def foot_html(legend: str, foot_links: list) -> str:
    """The page footer: the legend (when the page has marks to explain), then the footer links."""
    links = "".join('<a href="#" data-action="%s">%s</a>' % (esc(action), esc(label)) for label, action in foot_links)
    return '<div class="gz-foot">%s<p class="gz-foot-links">%s</p></div>' % (legend, links)


def page(title: str, crumbs: list, products: list, years: list, periods: list, available_periods: list,
         active_period: str, tabs: list | None, active_tab: str | None, inner: str, foot_links: list | None = None,
         *, state_key: str, config: dict | None = None, year: str = "") -> Page:
    """The one bar `Карта продуктов › <Продукт> ▾ › <год> ▾ › Q1 | … | FY ……… ЦЕЛИ | РЕЗУЛЬТАТЫ`, the
    page content `inner` and the footer (Легенда, «Сбросить вид»).

    crumbs: [(label, href | None on its own page)]; products: [{"name", "href" | None, "lights"}];
    years: [(year, href | None)] with `year` the current one; periods: ["Q1", …]; available_periods:
    the periods the shown goals version has (others are greyed, not clickable); tabs: [(id, label)] or
    None; foot_links: [(label, action)], «Сбросить вид» by default. `config` goes to the state script."""
    from pages.words import RU
    available = [p for p in periods if p in (available_periods or periods)] or list(periods)
    if active_period not in available:
        active_period = available[0]
    if tabs and active_tab not in [t for t, _l in tabs]:
        active_tab = tabs[0][0]
    cfg = dict(config or {})
    cfg.setdefault("periods", list(periods))
    cfg["available"] = available
    cfg.setdefault("defaults", {})
    cfg["defaults"]["period"] = active_period
    if tabs:
        cfg.setdefault("tabs", [t for t, _l in tabs])
        cfg["defaults"]["tab"] = active_tab
    if year:
        cfg["year"] = str(year)  # carried to the page a bar link opens
    if years and not any(h for _y, h in years) and len(years) > 1:
        cfg["years"] = [str(y) for y, _h in years]
        cfg["defaults"]["year"] = str(year)
    bar = bar_html(crumbs, products, years, str(year), list(periods), available, active_period, tabs, active_tab)
    from pages.symbols import legend_html
    legend = legend_html(inner + bar)
    links = [(RU["reset"], "reset")] if foot_links is None else foot_links
    text = '%s\n<main class="pg-main">\n%s\n%s\n</main>\n<script type="application/json" id="pg-config">%s</script>' % (
        bar, inner, foot_html(legend, links), json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/"))
    return document(title, "pg-shell", state_key, text, state_js())
