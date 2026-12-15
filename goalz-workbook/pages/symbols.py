"""One glyph, one meaning (DESIGN.md "Symbol registry"; spec §7.2a). Shared by every static page."""
from __future__ import annotations

# semaforo bands (attainment coefficients): ≥1,15 · 0,98–1,15 · 0,85–0,98 · ≤0,85, each band its own shape
BAND_SHAPE = {"green": "★", "grey": "●", "orange": "◆", "red": "■"}
BAND_WORD = {"green": "от 1,15", "grey": "0,98–1,15", "orange": "0,85–0,98", "red": "до 0,85"}
# checklist cells and lights
STATE_MARK = {"ok": "✓", "partial": "◐", "missing": "✗", "none": "○"}
# a value went up / down between versions (ink colour)
CHANGE_ARROW = {"up": "▲", "down": "▼"}
WARNING = "⚠"
# a data problem to check (source problem, check finding, linked-target conflict)
DATA_PROBLEM = "⚑"
# a reviewer remark (Issues sheet)
REMARK = "\U0001F4AC"
# the mark after a KR or objective name that has remarks or data problems; its bubble lists them (parity №24)
NOTE_MARK = "✱"
# restructured between versions (compare step by step)
MOVED = "↳"
# moved / split / merged: a right arrow in a circle, drawn here (pages work offline, no icon files);
# it is the link to the other place of the item
MOVED_ICON_SVG = ('<svg class="mv-svg" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false">'
                  '<circle cx="8" cy="8" r="6.75" fill="none" stroke="currentColor" stroke-width="1.5"/>'
                  '<path d="M4.75 8H11M8.5 5.5 11 8 8.5 10.5" fill="none" stroke="currentColor" stroke-width="1.5" '
                  'stroke-linecap="round" stroke-linejoin="round"/></svg>')

# The legend: one Russian source for the kit pages and the app (frontend/shell.js mirrors it, a test compares).
# Each entry is (mark, meaning); group and entry order are fixed (legend.py draws a live sample per entry).
LEGEND = {
    "Светофор": [(BAND_SHAPE["green"], "от 1,15"), (BAND_SHAPE["grey"], "0,98–1,15"),
                 (BAND_SHAPE["orange"], "0,85–0,98"), (BAND_SHAPE["red"], "до 0,85")],
    "Чек-лист": [(STATE_MARK["ok"], "готово"), (STATE_MARK["partial"], "частично"),
                 (STATE_MARK["missing"], "нет"), (STATE_MARK["none"], "пока нечего")],
    "Изменения между версиями": [("удалено", "удалено, ничего взамен"), ("было → стало", "текст заменён"),
                                 (CHANGE_ARROW["up"], "значение выросло"),
                                 (CHANGE_ARROW["down"], "значение снизилось"), ("+", "значение появилось"),
                                 (MOVED, "перестроено между версиями — сравните пошагово")],
    "Строки целиком": [("новая", "новая строка"), ("удалена", "удалённая строка"),
                       ("KR было", "KR перенесён отсюда (значок ведёт на новое место)"),
                       ("KR стало", "KR перенесён сюда")],
    "Требует внимания": [(WARNING, "план стал легче, изменилась методика или единица"),
                         ("?", "сопоставлено по похожей формулировке — проверьте, что это та же цель")],
    "Замечания": [(NOTE_MARK, "есть замечания: наведите или нажмите, чтобы прочитать"),
                  (DATA_PROBLEM, "проблема в данных"), (REMARK, "замечание согласующего")],
}


def legend_html(body: str) -> str:
    """The legend footer of a page (pages/legend.py): every mark and colour that occurs in `body`."""
    from pages.legend import legend_html as build
    return build(body)

# «Динамика» (parity №10): the facts of the last quarters as a line, its last point dotted, as the app's
# frontend/sparkline.js; pages/common.py sparkline_svg fills it
SPARKLINE_SVG = ('<svg class="spark-svg" width="%(w)d" height="%(h)d" viewBox="0 0 %(w)d %(h)d" role="img" aria-label="%(label)s">'
                 '<path d="%(d)s" fill="none" stroke="var(--ink)" stroke-width="1.25"></path>'
                 '<circle cx="%(cx).1f" cy="%(cy).1f" r="2" fill="var(--accent)"></circle></svg>')
