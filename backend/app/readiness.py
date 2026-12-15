"""Карта продуктов: one product-year's readiness checklist, from what the app stores.

The rows, their labels and their order are the kit's (goalz-workbook/readiness.py GROUPS / LABELS /
SHORT), without the rows about drafts («Новый черновик») and reviewer remarks («Открытые замечания
согласующего»), which exist only in the skill. Where the app holds no data for a kit row (objective
weights, data source and owner, baselines outside a goals-system export) the row stays, with the
neutral mark ○ and words saying why. Cell states: ok ✓ · partial ◐ · missing ✗ · none ○ · info (words).

    checklist(...)  -> {row: {period: Cell}}
    worst(table, period) -> (row, Cell) | None
    lines(metrics, period) -> [Line]   weighted key results of a period (FY: the year's own fields)
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from app import scoring
from app.models import ArchGoal, Metric, ProductYear

PERIODS = ("Q1", "Q2", "Q3", "Q4", "FY")
GROUPS = (("Цели", ("signed", "weights_objectives", "weights_krs", "no_empty_objectives", "targets",
                    "baseline", "methodology", "direction_units", "source_owner", "scale")),
          ("Факт", ("results", "on_time", "agreed")),
          ("Замечания и проблемы", ("findings",)))
ROWS = tuple(r for _g, rows in GROUPS for r in rows)
LABELS = {"signed": "Цели утверждены", "weights_objectives": "Веса целей дают 100 %",
          "weights_krs": "Веса KR внутри целей дают 100 %", "no_empty_objectives": "У каждой цели есть KR",
          "targets": "Плановые значения заданы", "baseline": "Базовые значения заданы",
          "methodology": "Методика заполнена", "direction_units": "Направление и единицы заданы",
          "source_owner": "Источник данных и ответственный заданы", "scale": "Правила расчёта",
          "results": "Факт внесён", "on_time": "Факт пришёл в срок", "agreed": "Согласованное выполнение отмечено",
          "findings": "Проблемы в данных"}
SHORT = {"signed": "цели", "weights_objectives": "веса целей", "weights_krs": "веса KR",
         "no_empty_objectives": "цели без KR", "targets": "плановые значения", "baseline": "базовые значения",
         "methodology": "методика", "direction_units": "направление и единицы",
         "source_owner": "источник и ответственный", "scale": "правила расчёта", "results": "факт",
         "on_time": "срок факта", "agreed": "согласованное выполнение", "findings": "проблемы в данных"}
MARK = {"ok": "✓", "partial": "◐", "missing": "✗", "none": "○", "info": ""}
DATA_PROBLEM = "⚑"  # the legend's «Замечания» group (goalz-workbook/pages/symbols.py)
# rows whose missing items can filter the product page (…&missing=<row>)
COUNT_ROWS = ("targets", "baseline", "methodology", "direction_units", "results")
RESULT_ROWS = ("results", "on_time", "agreed")  # their links open РЕЗУЛЬТАТЫ, the others ЦЕЛИ
QUARTER_END = {"Q1": (3, 31), "Q2": (6, 30), "Q3": (9, 30), "Q4": (12, 31), "FY": (12, 31)}
NOT_OBJECTIVES = ("RUN", "MONITORING")  # sections of key results, not objectives


@dataclass
class Cell:
    state: str
    text: str
    missing: tuple = ()


@dataclass
class Line:
    """One weighted key result of a period."""
    metric: Metric
    weight: Decimal
    target: Decimal | None
    result: Decimal | None
    manual: Decimal | None
    result_date: str | None

    @property
    def has_result(self) -> bool:
        return self.result is not None or self.manual is not None


# What a weighted key result needs for each counting row (COUNT_ROWS): the checklist counts with these,
# and the product page marks each row's gaps with them (…&missing=<row> filters the rows).
GAP_CHECKS = {"targets": lambda x: x.target is not None,
              "baseline": lambda x: x.metric.start_value is not None,
              "methodology": lambda x: bool((x.metric.methodology or "").strip()),
              "direction_units": lambda x: bool((x.metric.unit or "").strip()),
              "results": lambda x: x.has_result}


def line_gaps(x: Line, year_row: ProductYear | None) -> list[str]:
    """The counting rows this weighted key result fails, in checklist order. Baselines count only for a
    goals-system export (the only source that brings them into the app)."""
    export = year_row is not None and year_row.source == "export"
    return [r for r in COUNT_ROWS if (r != "baseline" or export) and not GAP_CHECKS[r](x)]


def period_key(quarter: int) -> str:
    return "FY" if quarter == 0 else "Q%d" % quarter


def lines(metrics: list[Metric], period: str) -> list[Line]:
    """The key results with a weight in the period. FY reads the metric's year fields, as the app
    scores FY (dashboard.build_dashboard)."""
    out = []
    for m in metrics:
        if period == "FY":
            target = m.year_target
            if m.year_target_mirrors_q4:
                q4 = next((q for q in m.quarters if q.quarter == 4), None)
                target = q4.target_value if q4 else None
            w = m.year_weight
            if w is not None and w > 0:
                out.append(Line(m, w, target, m.year_result, m.year_manual_attainment, m.year_result_date))
            continue
        q = next((q for q in m.quarters if q.quarter == int(period[1])), None)
        if q is not None and q.weight is not None and q.weight > 0:
            out.append(Line(m, q.weight, q.target_value, q.result_value, q.manual_attainment, q.result_date))
    return out


def ddmm(d: date) -> str:
    """ДД.ММ: the one date form of Карта продуктов cells (the year is the bar's crumb)."""
    return d.strftime("%d.%m")


def iso_date(raw) -> date | None:
    try:
        return date.fromisoformat(str(raw or "").strip()[:10])
    except ValueError:
        return None


def period_end(year: int, period: str) -> date:
    m, d = QUARTER_END[period]
    return date(year, m, d)


def results_due(year: int, period: str, due_days: int | None) -> date:
    """The kit's rule: the period end + results_due_days (0 when not stated)."""
    return period_end(year, period) + timedelta(days=due_days or 0)


def _name(m: Metric, width: int = 40) -> str:
    text = " ".join((m.name or "").split())
    return "«%s»" % (text if len(text) <= width else text[: width - 1].rstrip() + "…")


def _fmt(d: Decimal) -> str:
    s = format(d.quantize(Decimal("0.01")).normalize(), "f")
    return s.replace(".", ",")


def _gap_text(n: int, m: int, missing: list) -> str:
    if not missing:
        return "%d/%d" % (n, m)
    return "%d/%d — нет %s" % (n, m, _name(missing[0]) if len(missing) == 1 else "%d KR" % len(missing))


def _count(ls: list[Line], has) -> Cell:
    m = len(ls)
    if m == 0:
        return Cell("none", "нет KR с весом")
    miss = [x.metric for x in ls if not has(x)]
    n = m - len(miss)
    state = "ok" if n == m else ("missing" if n == 0 else "partial")
    return Cell(state, _gap_text(n, m, miss), tuple(x.id for x in miss))


def _days_word(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return "%d день" % n
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "%d дня" % n
    return "%d дней" % n


RULE_WORDS = {"scale_points": "шкала баллов", "deviation": "формула отклонения", "ratio": "формула отношения",
              "cap": "потолок", "floor": "порог", "objective_cap": "потолок цели",
              "clamp": "ниже порога считается как порог", "grades": "оценки", "default": "правила по умолчанию"}


def coef_text(pct) -> str:
    """A rule stored in percent shown as the attainment coefficient it limits: 150 → «1,50», 124.9 →
    «1,249» (at least 2 decimals, more only when the value has them). As the kit's readiness.coef_text."""
    try:
        d = Decimal(str(pct).strip().replace(",", ".")) / 100
    except (ArithmeticError, ValueError):
        return str(pct)[:20]
    if not d.is_finite() or abs(d.adjusted()) > 6:  # 1e999999 would print a million digits
        return str(pct)[:20]
    s = format(d.normalize(), "f")
    whole, _, frac = s.partition(".")
    return "%s,%s" % (whole, frac.ljust(2, "0"))


def grades_text(grades: str) -> str:
    """«A:125-150;B:111-124.9» (percents) → «A:1,25-1,50 · B:1,11-1,249»."""
    out = []
    for part in str(grades).split(";"):
        letter, sep, rng = part.partition(":")
        lo, dash, hi = rng.partition("-")
        out.append(letter + sep + (coef_text(lo) + dash + (coef_text(hi) if dash else "")) if sep else part)
    return " · ".join(out)


def rules_note(rules: dict | None, lines=()) -> str:
    """The kit's rules note in Russian (readiness.rules_note, ru=True); caps, floors and grade bands as
    attainment coefficients («потолок 1,50»). correction_applies is ignored: the correction is an ordinary
    RUN line, never a multiplier (R7).

    With `lines` — the period's weighted key results as `rule_line` gives them — it is the kit's product-page
    note (readiness._scale_text): the scale points when every line has the same ones («шкала баллов
    0,75 / 1,00 / 1,40») and «свои пороги у N KR»."""
    rules = rules or {}
    parts = []
    f = rules.get("formula")
    if f in ("scale_points", "deviation", "ratio"):
        parts.append(RULE_WORDS[f])
    for key in ("cap", "floor", "objective_cap"):
        if rules.get(key) not in (None, ""):
            parts.append("%s %s" % (RULE_WORDS[key], coef_text(rules[key])))
    if rules.get("floor_mode") == "clamp":
        parts.append(RULE_WORDS["clamp"])
    if rules.get("grades"):
        parts.append(RULE_WORDS["grades"] + " " + grades_text(rules["grades"]))
    text = " · ".join(parts) if parts else RULE_WORDS["default"]
    lines = list(lines)
    if f == "scale_points":
        pts = {" / ".join(_point_text(v) for v in coefs if v not in (None, ""))
               for coefs, _own in lines if any(v not in (None, "") for v in coefs)}
        if len(pts) == 1:
            word = RULE_WORDS["scale_points"]
            text = text.replace(word, word + " " + pts.pop(), 1)
    own = sum(1 for _coefs, has_own in lines if has_own)
    if own:
        text += " · свои пороги у %d KR" % own
    return text


def _point_text(v) -> str:
    """A scale point as the kit says it: a coefficient (≤ 5: 0.75) or a percent written as such (75), both
    «0,75»; text shown as written."""
    try:
        d = Decimal(str(v).strip().replace(",", "."))
    except (ArithmeticError, ValueError):
        return str(v)
    if not d.is_finite():
        return str(v)
    return coef_text(d * 100 if d <= 5 else d)


def rule_line(coefs, cap, floor) -> tuple:
    """One weighted key result for `rules_note`: its scale points (min, target, max coefficient) and
    whether it has its own threshold (the kit's threshold_min / threshold_max)."""
    return tuple(coefs), cap not in (None, "") or floor not in (None, "")


def metric_rule_line(m: Metric, period: str) -> tuple:
    """`rule_line` of a stored key result in a period (FY: its year fields)."""
    if period == "FY":
        coefs = (m.year_min_coef, m.year_target_coef, m.year_max_coef)
    else:
        q = next((q for q in m.quarters if q.quarter == int(period[1])), None)
        coefs = (q.min_coef, q.target_coef, q.max_coef) if q is not None else ()
    return rule_line(coefs, m.attainment_cap, m.attainment_floor)


def year_periods(year_row: ProductYear | None) -> dict:
    if year_row is None or not year_row.periods_json:
        return {}
    try:
        return json.loads(year_row.periods_json) or {}
    except ValueError:
        return {}


def imported(year_row: ProductYear | None) -> bool:
    """A year that came from the kit or a goals-system export (it records its approval)."""
    return year_row is not None and year_row.source in ("kit", "export")


def approved(year_row: ProductYear | None) -> bool:
    """The app holds approved goals (R11): goals typed in the app count as approved; an imported year
    is approved when its import says so (a draft enters only with the explicit tick)."""
    return bool(year_row.approved) if imported(year_row) else True


def plan_periods(metrics: list[Metric]) -> list[str]:
    """The periods with weighted key results."""
    return [p for p in PERIODS if lines(metrics, p)]


# ---------------------------------------------------------------- stage


def _dmy(iso: str | None) -> str:
    d = iso_date(iso)
    return d.strftime("%d.%m.%Y") if d else ""


def stage(year_row: ProductYear | None, has_goals: bool) -> tuple[str, str]:
    """("approved" | "draft" | "none", «утверждены 16.02.2026» | «черновик от 10.07.2026» | «нет целей»).
    Only two states are named on screen. An imported draft is dated by the day it came into the app
    (the app keeps no date of the draft itself, R12); goals typed in the app count as approved (R11),
    with no date — like an approved goals-system export."""
    if imported(year_row):
        if year_row.approved:
            d = _dmy(year_row.signed_date)
            return "approved", ("утверждены %s" % d) if d else "утверждены"
        d = _dmy(year_row.imported_at)
        return "draft", ("черновик от %s" % d) if d else "черновик"
    if has_goals:
        return "approved", "утверждены"
    return "none", "нет целей"


def period_stage(year_row: ProductYear | None, period: str, has_goals: bool) -> tuple[str, str]:
    """stage() for one period: an imported year records each period's version, so a period still in
    draft reads «черновик от …» and an approved period carries its own approval date."""
    state, label = stage(year_row, has_goals)
    if state != "approved" or not imported(year_row):
        return state, label
    info = year_periods(year_row).get(period) or {}
    if info.get("draft"):
        d = _dmy(year_row.imported_at)
        return "draft", ("черновик от %s" % d) if d else "черновик"
    d = _dmy(info.get("signed_date"))
    return ("approved", "утверждены %s" % d) if d else (state, label)


# ---------------------------------------------------------------- the checklist


def _period_cells(period: str, year: int, metrics: list[Metric], goals: list[ArchGoal],
                  year_row: ProductYear | None, today: date) -> dict:
    out = {}
    ls = lines(metrics, period)
    has_plan = bool(ls)
    info = year_periods(year_row).get(period) or {}
    # Цели утверждены: the approval recorded for the period (kit / goals-system export); goals typed
    # in the app count as approved (R11)
    if not has_plan:
        out["signed"] = Cell("none", "нет целей")
    elif not imported(year_row):
        out["signed"] = Cell("ok", "утверждены")
    elif info.get("plan") and not info.get("draft") and year_row.approved:
        d = iso_date(info.get("signed_date") or year_row.signed_date)
        out["signed"] = Cell("ok", ("утверждены %s" % ddmm(d)) if d else "утверждены")
    else:
        out["signed"] = Cell("none", "не утверждены")  # information, not a gap
    if not has_plan:
        for r in ("weights_objectives", "weights_krs", "no_empty_objectives", "targets", "baseline",
                  "methodology", "direction_units", "source_owner", "scale"):
            out[r] = Cell("none", "нет целей")
    else:
        total = sum((x.weight for x in ls), Decimal(0))
        ok = abs(total - 100) <= scoring.WEIGHT_SUM_TOLERANCE  # the dashboard's tolerance (33,33 × 3)
        out["weights_objectives"] = Cell("ok" if ok else "missing", "%s %%" % _fmt(total))
        out["weights_krs"] = Cell("none", "в приложении у целей нет своих весов")
        objectives = [g for g in goals if g.name.strip().upper() not in NOT_OBJECTIVES]
        with_kr = {x.metric.arch_goal_id for x in ls}
        empty = [g for g in objectives if g.id not in with_kr]
        mo, n = len(objectives), len(objectives) - len(empty)
        if mo == 0:
            out["no_empty_objectives"] = Cell("none", "нет целей")
        else:
            text = "%d/%d" % (n, mo)
            if empty:
                text += " — нет KR у %s" % (("«%s»" % " ".join(empty[0].name.split())) if len(empty) == 1
                                            else "%d целей" % len(empty))
            out["no_empty_objectives"] = Cell("ok" if not empty else ("missing" if n == 0 else "partial"), text)
        out["targets"] = _count(ls, GAP_CHECKS["targets"])
        if year_row is not None and year_row.source == "export":
            out["baseline"] = _count(ls, GAP_CHECKS["baseline"])
        else:
            out["baseline"] = Cell("none", "в приложение базовые значения не загружаются")
        out["methodology"] = _count(ls, GAP_CHECKS["methodology"])
        out["direction_units"] = _units(ls)
        out["source_owner"] = Cell("none", "в приложении источник и ответственный не хранятся")
        rules, kit_lines = {}, []
        if year_row is not None and year_row.source == "kit":
            # the kit's note for the period, word for word (its scale points, «свои пороги у N KR»)
            kit_lines = [metric_rule_line(x.metric, period) for x in ls]
            try:
                rules = json.loads(year_row.rules_json or "{}") or {}
            except ValueError:
                rules = {}
        out["scale"] = Cell("info", rules_note(rules, kit_lines))
    due_days = year_row.results_due_days if year_row is not None else None
    out["results"] = _results_cell(ls, year, period, today, due_days)
    out["on_time"] = _on_time_cell(ls, year, period, due_days)
    out["agreed"] = _agreed_cell(ls, info)
    out["findings"] = _findings_cell(ls)
    return out


def _units(ls: list[Line]) -> Cell:
    """One row for both, as the kit; the app always stores a direction (higher or lower is better),
    so only a missing unit can be named."""
    m = len(ls)
    miss = [x.metric for x in ls if not GAP_CHECKS["direction_units"](x)]
    n = m - len(miss)
    text = "%d/%d" % (n, m)
    if miss:
        text += " — нет единиц у %s" % (_name(miss[0]) if len(miss) == 1 else "%d KR" % len(miss))
    return Cell("ok" if not miss else ("missing" if n == 0 else "partial"), text, tuple(x.id for x in miss))


def _results_cell(ls, year, period, today, due_days) -> Cell:
    if not ls:
        return Cell("none", "нет KR с весом")
    c = _count(ls, GAP_CHECKS["results"])
    n, m = len(ls) - len(c.missing), len(ls)
    end = period_end(year, period)
    due = results_due(year, period, due_days)
    if n == m:
        return Cell("ok", c.text)
    if today <= due:
        if n == 0:
            return Cell("none", ("срок до %s" % ddmm(due)) if due_days is not None else "срок не наступил", c.missing)
        if today <= end:
            return Cell("none", "%s, срок не наступил" % c.text, c.missing)
        return Cell("partial", "%s, срок до %s" % (c.text, ddmm(due)), c.missing)
    if due_days is not None:  # past the stated due date: a gap
        return Cell("missing", c.text, c.missing)
    return Cell("missing" if n == 0 else "partial", c.text, c.missing)


def _on_time_cell(ls, year, period, due_days) -> Cell:
    """The kit compares the results file's date with the due date; the app keeps a date per result
    (a goals-system export's fact date): the latest one decides."""
    if not ls:
        return Cell("none", "нет KR с весом")
    done = [x for x in ls if x.has_result]
    if not done:
        return Cell("none", "факта пока нет")
    dates = [d for d in (iso_date(x.result_date) for x in done) if d]
    if not dates:
        return Cell("none", "в приложении нет даты факта")
    got, due = max(dates), results_due(year, period, due_days)
    if got <= due:
        return Cell("ok", "в срок, %s" % ddmm(got))
    return Cell("partial", "позже на %s" % _days_word((got - due).days))


def _agreed_cell(ls, info: dict) -> Cell:
    if not ls:
        return Cell("none", "нет KR с весом")
    done = [x for x in ls if x.has_result]
    if not done:
        return Cell("none", "факта пока нет")
    if info.get("results_confirmed") is True:
        return Cell("ok", "подтверждено")
    if all(x.manual is not None for x in done):
        return Cell("ok", "отмечено")
    return Cell("none", "нет")


def _findings_cell(ls) -> Cell:
    """Problems in the data the app can see: a result for a key result without a plan (it cannot be
    scored). Approval is never one: a draft is information, not a data problem."""
    bad = [x.metric for x in ls if x.result is not None and x.target is None and x.manual is None]
    if not bad:
        return Cell("ok", "0")
    what = "факт без плана (%s)" % (_name(bad[0]) if len(bad) == 1 else "%d KR" % len(bad))
    return Cell("missing", "%s %d — %s" % (DATA_PROBLEM, len(bad), what), tuple(m.id for m in bad))


def checklist(year: int, metrics: list[Metric], goals: list[ArchGoal], year_row: ProductYear | None,
              today: date) -> dict:
    table = {r: {} for r in ROWS}
    for p in PERIODS:
        cells = _period_cells(p, year, metrics, goals, year_row, today)
        for r in ROWS:
            table[r][p] = cells[r]
    return table


_RANK = {"missing": 0, "partial": 1}


def worst(table: dict, period: str):
    """The worst cell of a period: missing before partial; ties go to the earlier row."""
    best = None
    for r in ROWS:
        c = table[r][period]
        if c.state not in _RANK:
            continue
        if best is None or _RANK[c.state] < _RANK[best[1].state]:
            best = (r, c)
    return best


def href(product_id: int, year: int, row: str, period: str, cell: Cell) -> str:
    """The product page at the period, on the tab the row is about; filtered to the gap
    (…&missing=<row>) when the row counts items and some are missing."""
    q = {} if row in RESULT_ROWS else {"tab": "goals"}
    q["period"] = period
    if row in COUNT_ROWS and cell.missing:
        q["missing"] = row
    return "/product/%d/%d?%s" % (product_id, year, urlencode(q))


def as_json(table: dict, product_id: int, year: int) -> list[dict]:
    out = []
    for group, rows in GROUPS:
        for r in rows:
            out.append({"group": group, "row": r, "check": LABELS[r], "cells": {
                p: {"state": c.state, "mark": MARK[c.state], "text": c.text,
                    "href": None if c.state == "ok" else href(product_id, year, r, p, c)}
                for p, c in table[r].items()}})
    return out


# ---------------------------------------------------------------- lights


def goals_light(table: dict, with_plan: list[str], year_row: ProductYear | None, stage_label: str,
                objectives_without_krs: int = 0) -> dict:
    """The kit's goals light (readiness.goals_light): ✓ only when approved and the weights and targets
    hold in every period with goals; approved with a gap is ◐; «не утверждены» alone is ◐, never ✗.
    Goals typed in the app count as approved (R11), so the light never contradicts «Этап».
    `objectives_without_krs`: the year has objectives but no key results yet (R13)."""
    ok_approved = approved(year_row)
    problems = []
    if not ok_approved:
        problems.append("не утверждены")
    if not with_plan:
        if objectives_without_krs:
            problems.append("у цели нет KR" if objectives_without_krs == 1
                            else "у %d целей нет KR" % objectives_without_krs)
        else:
            problems.append("нет KR с весом")
    seen = set()
    for p in with_plan:
        wo, tg = table["weights_objectives"][p], table["targets"][p]
        if wo.state != "ok" and "w" not in seen:
            problems.append("%s веса целей %s" % (p, wo.text))
            seen.add("w")
        if tg.state != "ok" and "t" not in seen:
            problems.append("%s плановые значения %s" % (p, tg.text))
            seen.add("t")
    if not problems:
        return {"state": "ok", "note": short_label(stage_label)}
    if ok_approved or problems == ["не утверждены"]:
        return {"state": "partial", "note": ", ".join(problems)}
    return {"state": "missing", "note": ", ".join(problems)}


def short_label(label: str) -> str:
    """«утверждены 16.02.2026» → «утверждены 16.02» (dates in Карта cells are ДД.ММ)."""
    return re.sub(r"\b(\d\d\.\d\d)\.\d{4}\b", r"\1", label)


def results_light(ls: list[Line], period: str, due: date | None, today: date | None) -> dict:
    """The kit's results light: every weighted key result of the period has a result (a value or an
    agreed attainment); nothing in before the due date is not a gap yet."""
    if not ls:
        return {"state": "none", "note": "нет целей на %s" % period}
    done = sum(1 for x in ls if x.has_result)
    if done == len(ls):
        return {"state": "ok", "note": "%d из %d внесены" % (done, len(ls))}
    if done == 0 and due is not None and today is not None and today <= due:
        return {"state": "none", "note": "срок до %s" % ddmm(due)}
    return {"state": "missing" if done == 0 else "partial", "note": "%d из %d внесены" % (done, len(ls))}
