"""The legend footer of every kit page (spec 2026-12-10 piece 2): each mark and colour that occurs on
the page, shown as a live sample with the same classes as the page itself, plus its meaning.
The file travels without the app, so the page explains itself."""
from __future__ import annotations

from pages import diff as D
from pages.shell import esc
from pages.symbols import (BAND_SHAPE, CHANGE_ARROW, DATA_PROBLEM, LEGEND, MOVED, MOVED_ICON_SVG, NOTE_MARK, REMARK, STATE_MARK,
                           WARNING)
from pages.words import RU


def _item(sample: str, meaning: str) -> str:
    return '<div class="lg-item"><span class="lg-sample">%s</span><span>%s</span></div>' % (sample, esc(meaning))


def _group(title: str, items: list) -> str:
    return '<section class="lg-group"><h3>%s</h3><div class="lg-grid">%s</div></section>' % (esc(title), "".join(items))


def _row(kind: str, inner: str) -> str:
    return '<span class="lg-row lg-row-%s">%s</span>' % (kind, inner)


def _samples() -> dict:
    """Live sample per legend mark (keyed by mark, so reordering LEGEND cannot misalign them)."""
    rows = LEGEND["Строки целиком"]
    marks = {g: [m for m, _ in v] for g, v in LEGEND.items()}
    out = {}
    for c, m in zip(("green", "grey", "orange", "red"), marks["Светофор"]):
        out[m] = '<span class="pg-band band-%s">%s</span>' % (c, BAND_SHAPE[c])
    for m in marks["Чек-лист"]:
        out[m] = m
    out.update({
        "удалено": D.deleted("текст"),
        "было → стало": D.old("старое") + " " + D.new_text("новое"),
        CHANGE_ARROW["up"]: D.num_change("9", "12", str),
        CHANGE_ARROW["down"]: D.num_change("12", "9", str),
        "+": D.added("10"),
        MOVED: MOVED,
        "новая": _row("new", '<span class="badge badge-new">%s</span>KR' % esc(rows[0][0])),
        "удалена": _row("removed", '<span class="badge badge-removed">%s</span>' % esc(rows[1][0]) + D.deleted("KR")),
        "KR было": _row("moved-from", MOVED_ICON_SVG + ' <del class="tc tc-moved">KR</del>'),
        "KR стало": _row("moved-to", MOVED_ICON_SVG + " KR"),
        WARNING: WARNING,
        "?": '<span class="wb-q">?</span>',
        DATA_PROBLEM: '<span class="iss iss-problem">%s</span>' % DATA_PROBLEM,
        REMARK: '<span class="iss iss-remark">%s</span>' % REMARK,
        NOTE_MARK: '<span class="iss iss-note">%s</span>' % NOTE_MARK,
    })
    return out


def _present() -> dict:
    """When a mark occurs in a page body: mark -> test(body)."""
    bands = lambda b: any(g in b for g in BAND_SHAPE.values())  # noqa: E731
    states = lambda b: any(g in b for g in STATE_MARK.values())  # noqa: E731
    rows = lambda b: any(c in b for c in ("row-new", "row-removed", "row-moved", "badge-new", "badge-removed"))  # noqa: E731
    tc = lambda b: 'class="tc ' in b  # noqa: E731
    out = {}
    for m, _ in LEGEND["Светофор"]:
        out[m] = bands
    for m, _ in LEGEND["Чек-лист"]:
        out[m] = states
    for m, _ in LEGEND["Изменения между версиями"]:
        out[m] = tc
    out[MOVED] = lambda b: MOVED in b
    for m, _ in LEGEND["Строки целиком"]:
        out[m] = rows
    out[WARNING] = lambda b: WARNING in b
    out["?"] = lambda b: 'class="wb-q"' in b or "pg-low" in b
    issues = lambda b: any(c in b for c in ("iss-problem", "iss-remark", "iss-note", DATA_PROBLEM, REMARK))  # noqa: E731
    out[DATA_PROBLEM] = out[REMARK] = out[NOTE_MARK] = issues  # the two remark marks are explained together
    return out


def legend_html(body: str) -> str:
    """The legend footer for a page whose rendered body is `body`; empty when nothing needs explaining."""
    samples, present = _samples(), _present()
    groups = []
    for title, entries in LEGEND.items():
        items = [_item(samples[m], meaning) for m, meaning in entries if present[m](body)]
        if items:
            groups.append(_group(title, items))
    if not groups:
        return ""
    return '<footer class="pg-legend" id="legend" aria-label="%s"><h2>%s</h2>%s</footer>' % (RU["legend"], RU["legend"], "".join(groups))
