"""The readiness checklist, shown under a product's row on Карта продуктов.

Groups «Цели · Факт · Замечания и проблемы» (readiness.GROUPS), periods as columns (the chosen period
is highlighted through body.col-<period>). A ✓ cell is plain words; every other cell is a link to the
row it is about on the product page: the item's own row when one item is missing (…&open=<row id>,
the row anchors of pages/goals.py and pages/results.py), the rows missing that field when several are
(…&version=<in force>&missing=<check>), else the tab at that period (the new draft: its version)."""
from __future__ import annotations

from urllib.parse import quote

from pages.common import PERIODS, ancestors
from pages.shell import esc
from pages.symbols import STATE_MARK
from readiness import COUNT_ROWS, GROUPS, LABELS

MARK = dict(STATE_MARK, na=STATE_MARK["none"])  # ○ «пока нечего»; info cells are words only
WORD = {"ok": "готово", "partial": "частично", "missing": "нет", "none": "пока нечего", "na": "пока нечего",
        "info": "сведения"}


def _q(v: str) -> str:
    return quote(v or "", safe="")


def _goals_version(wb, b: str) -> str:
    """version=…&compare=… of goals version `b` as the product page shows it by default."""
    a = (ancestors(wb, b) or [""])[0]
    return "version=%s&compare=%s" % (_q(b), _q(a))


RESULT_ROWS = ("results", "on_time", "agreed")  # rows about the results: links go to РЕЗУЛЬТАТЫ


def version_in_force(wb, period: str) -> str | None:
    """The goals version whose table shows the period's rows (the quarter overlay when it sets the period)."""
    ref, _rows = wb.plan_rows_in_force(period)
    q = ref.quarter
    if q and any(p["period"] == period for p in wb.plan(q)):
        return q
    return ref.fy


def item_fragment(wb, row: str, period: str, item_id: str) -> str | None:
    """The link fragment that opens one item's row on the product page, or None."""
    from pages.goals import row_open_id as goals_row
    from pages.results import row_open_id as results_row
    if row == "results":
        return "tab=results&period=%s&open=%s" % (period, _q(results_row(period, item_id)))
    ref, rows = wb.plan_rows_in_force(period)
    if item_id not in rows:
        return None
    q = ref.quarter
    b = q if q and any(p["item_id"] == item_id and p["period"] == period for p in wb.plan(q)) else ref.fy
    if not b:
        return None
    a = (ancestors(wb, b) or [""])[0]
    return "tab=goals&period=%s&%s&open=%s" % (period, _goals_version(wb, b), _q(goals_row(b, a, period, item_id)))


def cell_link(product_file: str, row: str, period: str, cell=None, wb=None) -> str:
    """product_file: the page's href, already URL-encoded (common.page_href)."""
    if wb is not None and cell is not None and row in COUNT_ROWS and len(cell.missing_items) == 1:
        frag = item_fragment(wb, row, period, cell.missing_items[0])
        if frag:
            return "%s#%s" % (product_file, frag)
    if row in COUNT_ROWS and cell is not None and cell.missing_items:
        if row in RESULT_ROWS:
            return "%s#tab=results&period=%s&missing=%s" % (product_file, period, row)
        b = version_in_force(wb, period) if wb is not None else None
        return "%s#tab=goals&period=%s%s&missing=%s" % (
            product_file, period, ("&" + _goals_version(wb, b)) if b else "", row)
    if row == "draft" and wb is not None and cell is not None and cell.version:
        return "%s#tab=goals&period=%s&%s&changes=1" % (product_file, period, _goals_version(wb, cell.version))
    tab = "results" if row in RESULT_ROWS else "goals"
    return "%s#tab=%s&period=%s" % (product_file, tab, period)


def aria(row: str, period: str, cell) -> str:
    return "%s, %s: %s, %s" % (LABELS[row], period, WORD.get(cell.state, cell.state), cell.text)


def cell_html(cell) -> str:
    mark = MARK.get(cell.state, "")
    return '%s%s' % (('<span class="st-mark" aria-hidden="true">%s</span>' % mark) if mark else "", esc(cell.text))


def readiness_table(table: dict, product_file: str, wb=None, table_id: str = "") -> str:
    head = "".join('<th class="left" data-col="%s" scope="col">%s</th>' % (p, p) for p in PERIODS)
    body = []
    for group, rows in GROUPS:
        body.append('<tr class="gz-group"><th class="left" colspan="%d" scope="rowgroup">%s</th></tr>' % (
            len(PERIODS) + 1, esc(group)))
        for r in rows:
            tds = []
            for p in PERIODS:
                c = table[r][p]
                inner = cell_html(c)
                if c.state != "ok":
                    inner = '<a href="%s">%s</a>' % (esc(cell_link(product_file, r, p, c, wb)), inner)
                tds.append('<td class="cell-%s" data-col="%s" aria-label="%s">%s</td>' % (
                    esc(c.state), p, esc(aria(r, p, c)), inner))
            body.append('<tr data-row="%s"><th class="lbl left" scope="row">%s</th>%s</tr>' % (
                r, esc(LABELS[r]), "".join(tds)))
    return ('<table class="pg-table pg-check gz-checklist"%s><thead><tr><th class="left lbl" scope="col">Проверка</th>%s'
            '</tr></thead><tbody>%s</tbody></table>') % (
        (' id="%s"' % esc(table_id)) if table_id else "", head, "".join(body))
