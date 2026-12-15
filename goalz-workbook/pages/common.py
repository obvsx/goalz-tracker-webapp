"""Small shared pieces of the static pages: numbers (ru-RU, as the web app), labels in plain words,
version and period states, and workbook discovery in a folder."""
from __future__ import annotations

import datetime as _dt
import hashlib
import os
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import quote

from pages.shell import esc
from pages.symbols import BAND_SHAPE, BAND_WORD, SPARKLINE_SVG

PERIODS = ("Q1", "Q2", "Q3", "Q4", "FY")
WB_NAME = re.compile(r"^(.+)_(\d{4})\.xlsx$")
EMPTY = "—"  # an empty cell or figure, on every page


def safe_id(text) -> str:
    """Text as part of an HTML id: every character but A-Z a-z 0-9 _ - becomes _ (stable across runs)."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", text or "")


def wb_year(wb, default=None):
    """The workbook's year (About) as an int, or `default` when it is missing or not a number."""
    try:
        return int(wb.about().get("year", ""))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- numbers (as frontend/format.js)

def _group(int_part: str) -> str:
    out = []
    while len(int_part) > 3:
        out.insert(0, int_part[-3:])
        int_part = int_part[:-3]
    out.insert(0, int_part)
    return " ".join(out)


def fixed(v, decimals=2) -> str:
    """Half up, as the web app's toLocaleString (8,75 → 8,8; 6,25 → 6,3)."""
    if v is None or v == "":
        return EMPTY
    d = Decimal(str(v))
    q = abs(d).quantize(Decimal(1).scaleb(-decimals) if decimals else Decimal(1), rounding=ROUND_HALF_UP)
    s = format(q, "f")
    ip, _, fp = s.partition(".")
    out = _group(ip) + ("," + fp if fp else "")
    return ("-" if d < 0 and q != 0 else "") + out


def value(v) -> str:
    """A target or fact: at least 4 digits shown, at most 2 decimals (3,00 · 11,50 · 780,0 · 2 400), as
    the app (frontend/format.js fmtVal)."""
    if v is None or str(v).strip() == "":
        return ""
    try:
        d = Decimal(str(v))
    except Exception:  # noqa: BLE001
        return esc(str(v))  # a word in a number cell: shown, never as markup
    if not d.is_finite():
        return esc(str(v))
    digits = max(1, len(str(int(abs(d)))))
    return fixed(d, min(2, max(0, 4 - digits)))


def _dec_or_none(v):
    if v is None or str(v).strip() == "":
        return None
    try:
        d = Decimal(str(v))
    except Exception:  # noqa: BLE001
        return None
    return d if d.is_finite() else None


def set_decimals(values) -> int:
    """The decimals a set of weights or percentages shown together uses (parity №12): 1, unless rounding
    to 1 would make two different values read the same, then 2. As frontend/format.js setDecimals."""
    ds = {d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for d in map(_dec_or_none, values) if d is not None}
    one = {d.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) for d in ds}
    return 1 if len(one) == len(ds) else 2


def coef(fraction) -> str:
    """An attainment or a headline score as a coefficient, 2 decimals, no '%': 1.06 → '1,06' (the app's
    format.js fmtScore)."""
    if fraction is None:
        return EMPTY
    return fixed(Decimal(str(fraction)), 2)


def pct(fraction, decimals=2) -> str:
    """A share (0–1) of the weight: 0.9600 → '96,00 %' (decimals 2) or '96,0 %' (1). Never an attainment
    (coef)."""
    if fraction is None:
        return EMPTY
    return fixed(Decimal(str(fraction)) * 100, decimals) + " %"


def weight(w, decimals=1) -> str:
    """An effective weight already in percent of the total, with the decimals of its set (set_decimals)."""
    if w is None or w == "":
        return ""
    return fixed(Decimal(str(w)), decimals) + " %"


# ---------------------------------------------------------------- marks

def _light(cls: str, color: str) -> str:
    """A light's shape in a span of class `cls` (band-<color> / badge-<color> …) plus the hidden word
    screen readers hear (never colour alone)."""
    return ('<span class="%s" title="%s" aria-hidden="true">%s</span><span class="sr-only">светофор %s</span>') % (
        cls, esc(BAND_WORD[color]), BAND_SHAPE[color], esc(BAND_WORD[color]))


def band(att, scoring) -> str:
    """Semaforo band: its own shape plus a hidden word (never colour alone)."""
    if att is None:
        return ""
    color = scoring.semaforo_color(att)
    return _light("pg-band band-%s" % color, color) if color in BAND_SHAPE else ""


# ---------------------------------------------------------------- versions and periods

def newer_draft(wb):
    """(draft iteration, signed iteration it should be compared with) when a plan newer than the
    latest signed one exists and is not signed; else None."""
    plans = wb.plan_iterations()
    signed = [p["iteration_id"] for p in plans if p.get("signed") == "yes"]
    if not signed:
        return None
    last_signed = signed[-1]
    ids = [p["iteration_id"] for p in plans]
    newer = [p for p in plans[ids.index(last_signed) + 1:] if p.get("signed") != "yes"]
    if not newer:
        return None
    return newer[-1]["iteration_id"], last_signed


def ancestors(wb, iid: str) -> list:
    out = []
    cur = (wb.iteration(iid) or {}).get("based_on") or ""
    while cur and cur not in out and cur != iid:
        out.append(cur)
        cur = (wb.iteration(cur) or {}).get("based_on") or ""
    return out


def default_period(wb, today: _dt.date) -> str:
    from readiness import last_closed_period
    year = wb_year(wb, today.year)
    with_rows = [p for p in PERIODS if wb.plan_rows_in_force(p)[1]]
    cand = last_closed_period(today, year)
    if cand in with_rows:
        return cand
    if "FY" in with_rows:
        return "FY"
    return with_rows[0] if with_rows else "FY"


# ---------------------------------------------------------------- folders

def page_name(wb_path: str) -> str:
    """The file name of a workbook's page (<Product>_<Year>.html), as written to disk."""
    return os.path.splitext(os.path.basename(wb_path))[0] + ".html"


def page_href(wb_path: str) -> str:
    """The page's name in a link: URL-encoded, so a product name with # ? % or a space still opens it
    (pages/single.py link_views matches the encoded form)."""
    # ASCII is percent-encoded (# ? % space …); other letters stay readable (the browser encodes them)
    return "".join(c if ord(c) > 127 else quote(c, safe="") for c in page_name(wb_path))


def folder_tag(folder: str) -> str:
    """A short stable tag of a folder's absolute path, for localStorage keys: two folders of the same name
    (pages opened from file:// share one storage) never mix their saved views. Keys of older pages are
    simply no longer read."""
    return hashlib.sha1(os.path.realpath(folder).encode("utf-8")).hexdigest()[:8]


def folder_workbooks(folder: str) -> list:
    """[(product, year, path)] of <Product>_<Year>.xlsx in a folder, sorted by product then year."""
    out = []
    for name in os.listdir(folder):
        m = WB_NAME.match(name)
        if m and not name.startswith("~$"):
            out.append((unicodedata.normalize("NFC", m.group(1)), int(m.group(2)), os.path.join(folder, name)))
    return sorted(out, key=lambda x: (x[0].casefold(), x[1]))


# ---------------------------------------------------------------- one look with the app (parity 2026-12-15)
# The product page's pieces in the web app's markup (frontend/dashboard.js, attainment.js), so the shared
# stylesheet draws both the same.

def status_badge(color: str) -> str:
    """A KR's light: its shape in a tinted rounded square (.status-badge, as the app); an empty slot
    keeps the column aligned when there is no light."""
    if color not in BAND_SHAPE:
        return '<span class="status-badge badge-none" aria-hidden="true"></span>'
    return _light("status-badge badge-%s" % color, color)


def att_html(figure: str, color: str = "none") -> str:
    """«1,06» and its light in «Выполнение»: the figure right-aligned, the light after it at the column's right
    edge (parity №8; the app's attainmentRightHTML)."""
    return '<span class="att-wrap att-right"><span class="num att-pct">%s</span>%s</span>' % (esc(figure), status_badge(color))


def sema_mark(color: str) -> str:
    """The large light next to a headline figure (parity №6); nothing when there is no light."""
    if color not in BAND_SHAPE:
        return '<span class="sema-mark" aria-hidden="true"></span>'
    return _light("sema-mark band-%s" % color, color)


def goal_cell(name_html: str, weight_html: str = "", color: str = "", subtotal: str = "") -> str:
    """An objective's cell, as the app's goalCellHTML: the name, then its weight, light and the
    subtotal as a pill (parity №3, №7)."""
    score = ""
    if subtotal:
        dot = ('<span class="goal-dot dot-%s" title="Светофор цели: %s">%s</span>' % (
            color, esc(BAND_WORD[color]), BAND_SHAPE[color])) if color in BAND_SHAPE else ""
        score = dot + '<span class="goal-subtotal" title="Взвешенное выполнение цели">%s</span>' % esc(subtotal)
    stats = '<span class="goal-weight">%s</span>' % weight_html if weight_html else ""
    return '<div class="goal-name">%s</div><div class="goal-stats">%s%s</div>' % (name_html, stats, score)


def sparkline_svg(values, width: int = 84, height: int = 20) -> str:
    """«Динамика»: the facts of the last quarters as a line, the last one dotted (as the app's
    frontend/sparkline.js); fewer than two facts read «—»."""
    nums = [_dec_or_none(v) for v in values]
    have = [v for v in nums if v is not None]
    if len(have) < 2:
        return "—"
    pad = 2
    lo, hi = min(have), max(have)
    span = (hi - lo) or Decimal(1)
    n = len(nums)

    def x(i):
        return pad + i * (width - 2 * pad) / (n - 1)

    def y(v):
        return height - pad - float((v - lo) / span) * (height - 2 * pad)
    d, started, last = [], False, None
    for i, v in enumerate(nums):
        if v is None:
            started = False
            continue
        d.append("%s%.1f %.1f" % ("L" if started else "M", x(i), y(v)))
        started, last = True, i
    label = "Динамика: " + ", ".join(value(v) if v is not None else "нет" for v in nums)
    return SPARKLINE_SVG % {"w": width, "h": height, "label": esc(label), "d": " ".join(d),
                            "cx": x(last), "cy": y(nums[last])}


def quarter_window(year: int, quarter: int, count: int = 8) -> list:
    """The (year, quarter) slots «Динамика» shows, oldest first, ending at the shown quarter (as the
    app's backend/app/sparkline.py window)."""
    out, y, q = [], year, quarter
    for _ in range(count):
        out.append((y, q))
        q -= 1
        if q == 0:
            q, y = 4, y - 1
    return list(reversed(out))
