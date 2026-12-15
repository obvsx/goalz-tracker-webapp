"""Карта продуктов (index.html, the first view of goalz.html): one table row per product and year —
Продукт · CPO · Цели <год> · Результаты <период> · Этап · Чего не хватает · открыть → — and,
under each row (▸), the product's readiness checklist (pages/readiness_tab.py). Only two states of
goals are named on screen, «черновик» and «утверждены»; dates in the cells are ДД.ММ."""
from __future__ import annotations

import datetime as _dt
import os

from pages import common as C
from pages.shell import esc, page
from pages.words import RU
from pages.symbols import STATE_MARK

HEAD = ("Продукт", "CPO", "Цели", "Результаты", "Этап", "Чего не хватает")


def _mark(state: str, text: str) -> str:
    mark = STATE_MARK.get(state, STATE_MARK["none"])
    return '<span class="pf-light"><span class="st-mark" aria-hidden="true">%s</span>%s</span>' % (mark, esc(text))


def product_row(path: str, today: _dt.date, year: int | None = None) -> str:
    """The list row of one workbook and, right after it, its checklist row (hidden until ▸ opens it)."""
    from workbook import Workbook
    import readiness as R
    from pages.readiness_tab import cell_link, readiness_table
    name = os.path.basename(path)
    stem = os.path.splitext(name)[0]
    rid = "prod:%s" % stem  # opened rows are remembered by name (one localStorage key per page)
    yr = (' data-year-row="%s"' % year) if year is not None else ""  # the bar's year crumb shows one year
    href = C.page_href(path)
    try:
        wb = Workbook.load(path)
    except Exception:  # noqa: BLE001 - one broken file never hides the others; the page stays in Russian
        return ('<tr class="gz-list-row" data-row-id="%s" data-gaps="%s"%s><td class="gz-tw"></td>'
                '<td class="pf-name">%s</td><td colspan="6">%s не удалось прочитать файл: он повреждён или это не книга '
                'целей.</td></tr>') % (
            esc(rid), " ".join(C.PERIODS), yr, esc(name), STATE_MARK["missing"])
    a = wb.about()
    product, year_s = a.get("product") or stem, a.get("year", "")
    plans = wb.plan_iterations()
    table = R.readiness(wb, today)
    g_state, _note = R.goals_light(wb)
    if plans:
        shown = wb.iteration(wb.latest_signed_plan()) if wb.latest_signed_plan() else plans[-1]
        goals = _mark(g_state, R.short_label(shown))
        stage = esc(R.short_label(plans[-1]))
    else:
        goals = _mark("none", "нет целей")
        stage = "нет целей"
    res, worst, gaps = [], [], []
    for p in C.PERIODS:
        st, note = R.results_light(wb, p, today)
        res.append('<span data-period-panel="%s" hidden>%s</span>' % (p, _mark(st, note)))
        w = R.worst(table, p)
        if not plans:
            gaps.append(p)
            text = _mark("none", "цели %s не загружены" % year_s)
        elif w:
            gaps.append(p)
            row, cell = w
            text = '<a href="%s">%s</a>' % (esc(cell_link(href, row, p, cell, wb)),
                                            _mark(cell.state, "%s: %s" % (R.SHORT[row], cell.text)))
        else:
            text = _mark("ok", "всё на месте")
        worst.append('<span class="pf-worst" data-period-panel="%s" hidden>%s</span>' % (p, text))
    chk_id = "chk-%s" % stem
    row = ('<tr class="gz-list-row" data-row-id="%s" data-gaps="%s"%s>'
           '<td class="gz-tw"><button type="button" class="gz-tw-btn" aria-expanded="false" aria-controls="%s" '
           'data-open-id="%s" aria-label="Чек-лист: %s %s"></button></td>'
           '<td class="pf-name">%s</td><td class="pf-owner">%s</td><td class="gz-goals">%s</td>'
           '<td class="gz-results">%s</td><td class="gz-stage">%s</td><td class="gz-missing">%s</td>'
           '<td class="gz-open"><a class="pf-open" href="%s">открыть →</a></td></tr>') % (
        esc(rid), " ".join(gaps), yr, esc(chk_id), esc(rid), esc(product), esc(year_s),
        esc(product), esc(a.get("owner") or ""), goals, "".join(res), stage, "".join(worst), esc(href))
    checklist = '<tr class="gz-checklist-row" id="%s" hidden><td colspan="8">%s</td></tr>' % (
        esc(chk_id), readiness_table(table, href, wb))
    return row + checklist


def default_year(books: list, today: _dt.date) -> int:
    """The year Карта продуктов opens on: the newest year with workbooks not after today's, else the
    earliest one (every workbook is for a later year), else today's year."""
    years = sorted({y for _p, y, _path in books})
    past = [y for y in years if y <= today.year]
    return past[-1] if past else (years[0] if years else today.year)


def default_period(books: list, today: _dt.date) -> str:
    """The last closed quarter of the year the map opens on (default_year): in January 2027 the 2026
    workbooks open on Q4; a year still ahead opens on Q1."""
    import readiness as R
    return R.last_closed_period(today, default_year(books, today))


def render_portfolio(folder: str, today: _dt.date | None = None) -> str:
    today = today or _dt.date.today()
    books = C.folder_workbooks(folder)
    period = default_period(books, today)
    year = default_year(books, today)
    years = sorted({y for _p, y, _path in books}) or [year]
    rows = [product_row(path, today, y) for _p, y, path in books]
    tools = ('<div class="pf-tools"><button type="button" class="pg-link-btn" data-action="expand-all">развернуть все</button>'
             '<button type="button" class="pg-link-btn" data-action="collapse-all">свернуть все</button>'
             '<label class="pg-ctl"><input type="checkbox" data-toggle="gaps-only"> только с пробелами в '
             '<span data-period-label>%s</span></label></div>') % esc(period)
    head = ('<th class="gz-tw" scope="col"></th><th scope="col">%s</th><th scope="col">%s</th>'
            '<th scope="col">%s <span data-year-label>%s</span></th><th scope="col">%s <span data-period-label>%s</span></th>'
            '<th scope="col">%s</th><th scope="col">%s</th><th scope="col"></th>') % (
        HEAD[0], HEAD[1], HEAD[2], esc(year), HEAD[3], esc(period), HEAD[4], HEAD[5])
    body = '<h1 class="wb-product">%s</h1>' % RU["map"]
    if rows:
        body += ('<p class="pg-note">▸ открывает чек-лист продукта по периодам; каждая отметка, кроме готовой, '
                 'ведёт на строку страницы продукта, к которой относится.</p>%s'
                 '<div class="gz-list-wrap"><table class="pg-table gz-list">\n<thead><tr>%s</tr></thead>'
                 '<tbody>%s</tbody></table>\n</div>') % (tools, head, "".join(rows))
    else:
        body += ('<div class="pg-empty"><p><b>В этой папке нет файлов целей.</b></p><p>Файлы называются '
                 '<code>&lt;Продукт&gt;_&lt;Год&gt;.xlsx</code>. Начните с навыка <b>parse-plan</b>: '
                 '<code>python3 goalz.py start &lt;Продукт&gt;_&lt;Год&gt;.xlsx &lt;файл целей&gt; --plan</code>.</p></div>')
    body += ('<p class="pg-foot">Записано %s. Статичная страница: после изменений снова запустите '
             '<code>goalz.py portfolio</code>.</p>') % esc(today.strftime("%d.%m.%Y"))
    config = {"defaults": {"toggles": {"gaps-only": False}}}
    key = "goalz:portfolio:%s@%s" % (os.path.basename(os.path.abspath(folder)), C.folder_tag(folder))
    return page("%s · цели и результаты" % RU["map"], [(RU["map"], None)], [], [(y, None) for y in years],
                list(C.PERIODS), list(C.PERIODS), period, None, None, body, state_key=key, config=config, year=year)


def write_portfolio(folder: str, today: _dt.date | None = None) -> str:
    path = os.path.join(folder, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(render_portfolio(folder, today))
    return path
