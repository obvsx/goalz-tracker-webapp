"""The readiness checklist (spec §7.3) as data: one cell per row and period.

    readiness(wb, today) -> {row: {period: Cell}}
    worst(table, period) -> (row, Cell) | None
    goals_light(wb) -> (state, note)            yearly
    results_light(wb, period, today) -> (state, note)

Counts (n/m) cover the weighted kr/kpi items of the version in force for the period. Pure data.
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

PERIODS = ("Q1", "Q2", "Q3", "Q4", "FY")
# The checklist in three groups (Карта продуктов); ROWS is their rows in order.
GROUPS = (("Цели", ("signed", "draft", "weights_objectives", "weights_krs", "no_empty_objectives", "targets",
                    "baseline", "methodology", "direction_units", "source_owner", "scale")),
          ("Факт", ("results", "on_time", "agreed")),
          ("Замечания и проблемы", ("issues", "findings")))
ROWS = tuple(r for _g, rows in GROUPS for r in rows)
LABELS = {"signed": "Цели утверждены", "draft": "Новый черновик", "weights_objectives": "Веса целей дают 100 %",
          "weights_krs": "Веса KR внутри целей дают 100 %", "no_empty_objectives": "У каждой цели есть KR",
          "targets": "Плановые значения заданы", "baseline": "Базовые значения заданы",
          "methodology": "Методика заполнена", "direction_units": "Направление и единицы заданы",
          "source_owner": "Источник данных и ответственный заданы", "scale": "Правила расчёта",
          "results": "Факт внесён", "on_time": "Факт пришёл в срок", "agreed": "Согласованное выполнение отмечено",
          "issues": "Открытые замечания согласующего", "findings": "Проблемы в данных",
          # filter keys of the product page (#missing=…) that are not rows of their own
          "units": "Единицы заданы", "direction": "Направление задано"}
# the same checks in a few words, for «Чего не хватает» on Карта продуктов
SHORT = {"signed": "цели", "draft": "новый черновик", "weights_objectives": "веса целей", "weights_krs": "веса KR",
         "no_empty_objectives": "цели без KR", "targets": "плановые значения", "baseline": "базовые значения",
         "methodology": "методика", "direction_units": "направление и единицы",
         "source_owner": "источник и ответственный", "scale": "правила расчёта", "results": "факт",
         "on_time": "срок факта", "agreed": "согласованное выполнение", "issues": "замечания",
         "findings": "проблемы в данных"}
# rows whose missing items can filter the product page (pages/results.py CHECK_FIELDS keys)
COUNT_ROWS = ("targets", "baseline", "methodology", "direction_units", "source_owner", "results")
# a script check finding in a few Russian words (check.py rules), for «Проблемы в данных»
QUARTER_END = {"Q1": (3, 31), "Q2": (6, 30), "Q3": (9, 30), "Q4": (12, 31), "FY": (12, 31)}


@dataclass
class Cell:
    state: str            # "ok" | "partial" | "missing" | "na" | "info"
    text: str
    n: int | None = None
    m: int | None = None
    missing_items: tuple = ()
    version: str = ""     # the goals version the cell is about (the new draft), for links


def _name(it: dict, width: int = 40) -> str:
    """«Выручка»: an item's name for a cell, shortened to `width` characters."""
    text = " ".join((it.get("name") or it.get("item_id") or "").split())
    return "«%s»" % (text if len(text) <= width else text[: width - 1].rstrip() + "…")


def _gap_text(n: int, m: int, missing: list) -> str:
    """«5/5», «4/5 — нет «Выручка»», «4/7 — нет 3 KR»: the count and what is missing."""
    if not missing:
        return "%d/%d" % (n, m)
    return "%d/%d — нет %s" % (n, m, _name(missing[0]) if len(missing) == 1 else "%d KR" % len(missing))


def _dm(d: _dt.date) -> str:
    """ДД.ММ: the one date form of Карта продуктов cells (the year is the bar's crumb)."""
    return d.strftime("%d.%m")


def short_label(it: dict) -> str:
    """A version's name with the short date: «утверждены 16.02», «черновик от 10.07» (pages/words.py)."""
    from pages.words import version_label
    text = re.sub(r"\b(\d\d\.\d\d)\.\d{4}\b", r"\1", version_label(it)).strip()
    return text[:-3] if text.endswith(" от") else text


def _num(v):
    v = (v or "").strip()
    if not v:
        return None
    try:
        return Decimal(v)
    except InvalidOperation:
        return None


def _fmt(d: Decimal) -> str:
    s = format(d.quantize(Decimal("0.01")).normalize(), "f")
    return s.replace(".", ",")


def period_end(wb, period: str) -> _dt.date | None:
    try:
        year = int(wb.about().get("year", ""))
    except ValueError:
        return None
    m, d = QUARTER_END[period]
    return _dt.date(year, m, d)


def results_due(wb, period: str) -> _dt.date | None:
    """Quarter end + results_due_days; the quarter end when the days are not stated."""
    end = period_end(wb, period)
    if end is None:
        return None
    try:
        days = int((wb.about().get("results_due_days") or "").strip())
    except ValueError:
        return end
    return end + _dt.timedelta(days=days)


# ---------------------------------------------------------------- the version in force

def _covers(it, period):
    return it.get("scope") in ("FY", period)


def _in_force(wb, period):
    """(ref, {item_id: (item, plan_row)}, weighted kr/kpi/correction [(item, plan_row)], objectives [item], scale).
    A correction with a weight is an ordinary RUN line (R7)."""
    ref, rows = wb.plan_rows_in_force(period)
    weighted = []
    for iid, (it, p) in rows.items():
        if it.get("kind") in ("kr", "kpi", "correction") and _num(p.get("weight")) not in (None, Decimal(0)):
            weighted.append((it, p))
    order = {}
    for it_id in (ref.fy, ref.quarter):
        for i, r in enumerate(wb.items(it_id or "")):
            order.setdefault(r["item_id"], i)
    weighted.sort(key=lambda x: order.get(x[0]["item_id"], 999))
    objectives = []
    seen = set()
    for it_id in (ref.fy, ref.quarter):
        for r in wb.items(it_id or ""):
            if r.get("kind") == "objective" and r.get("change_kind") != "removed" and r["item_id"] not in seen:
                seen.add(r["item_id"])
                objectives.append(r)
    base = wb.iteration(ref.fy) if ref.fy else (wb.iteration(ref.quarter) if ref.quarter else None)
    scale = Decimal(100) if (base or {}).get("weight_scale") == "percent" else Decimal(1)
    basis = (base or {}).get("weight_basis") or "of_total"
    return ref, rows, weighted, objectives, scale, basis


def _count(weighted, has) -> Cell:
    m = len(weighted)
    if m == 0:
        return Cell("na", "нет KR с весом", 0, 0)
    miss = [it for it, p in weighted if not has(it, p)]
    n = m - len(miss)
    state = "ok" if n == m else ("missing" if n == 0 else "partial")
    return Cell(state, _gap_text(n, m, miss), n, m, tuple(it["item_id"] for it in miss))


RULE_WORDS = {False: {"scale_points": "scale points", "deviation": "deviation formula", "ratio": "ratio formula",
                      "cap": "cap", "floor": "floor", "objective_cap": "objective cap",
                      "clamp": "below floor counts as the floor",
                      "grades": "grades", "default": "default rules"},
              True: {"scale_points": "шкала баллов", "deviation": "формула отклонения", "ratio": "формула отношения",
                     "cap": "потолок", "floor": "порог", "objective_cap": "потолок цели",
                     "clamp": "ниже порога считается как порог",
                     "grades": "оценки", "default": "правила по умолчанию"}}


def coef_text(pct) -> str:
    """A rule stored in percent shown as the attainment coefficient it limits: 150 → «1,50», 124.9 →
    «1,249» (at least 2 decimals, more only when the value has them). As the app's readiness.coef_text."""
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


def rules_note(rules: dict, items=(), ru: bool = False) -> str:
    """'scale points 0,75 / 1,00 / 1,40 · cap 1,40 · objective cap 1,20' or 'default rules' (in Russian
    with `ru`, for the checklist on Карта продуктов); caps, floors and grade bands as attainment
    coefficients."""
    w = RULE_WORDS[ru]
    parts = []
    f = rules.get("formula")
    if f in ("scale_points", "deviation", "ratio"):
        parts.append(w[f])
    for key in ("cap", "floor", "objective_cap"):
        if rules.get(key) not in (None, ""):
            parts.append("%s %s" % (w[key], coef_text(rules[key])))
    if rules.get("floor_mode") == "clamp":
        parts.append(w["clamp"])
    # correction_applies is ignored: the correction is an ordinary RUN line, never a multiplier (R7)
    if rules.get("grades"):
        parts.append(w["grades"] + " " + grades_text(rules["grades"]))
    return " · ".join(parts) if parts else w["default"]


def scale_text(wb, period: str, ru: bool = False) -> str:
    """The scoring-rules note of the version in force for a period (in Russian with `ru`)."""
    ref, _rows, weighted, _o, _s, _b = _in_force(wb, period)
    return _scale_text(wb, ref, weighted, ru=ru)


def _scale_text(wb, ref, weighted, ru: bool = False) -> str:
    plan_it = ref.quarter or ref.fy
    rules = wb.rules_for(plan_it, ref.provisional) if plan_it else {}
    text = rules_note(rules, ru=ru)
    if rules.get("formula") == "scale_points":
        pts = set()
        for it, p in weighted:
            vals = [p.get(c) for c in ("min_coef", "target_coef", "max_coef") if (p.get(c) or "").strip()]
            if vals:
                # a coefficient (≤ 5: 0.75) or a percent written as such (75): both shown as «0,75»
                pts.add(" / ".join(v if _num(v) is None else coef_text(_num(v) * 100 if _num(v) <= 5 else _num(v))
                                   for v in vals))
        if len(pts) == 1:
            word = RULE_WORDS[ru]["scale_points"]
            text = text.replace(word, word + " " + pts.pop(), 1)
    own = sum(1 for it, _p in weighted if any((it.get(c) or "").strip() for c in ("threshold_min", "threshold_max")))
    if own:
        text += (" · свои пороги у %d KR" % own) if ru else (" · %d item%s with own thresholds" % (own, "s" if own > 1 else ""))
    return text


# ---------------------------------------------------------------- rows

def _period_cells(wb, period, today) -> dict:
    out = {}
    plans = [p for p in wb.plan_iterations() if _covers(p, period)
             and any(r.get("period") == period for r in wb.plan(p["iteration_id"]))]
    ref, rows, weighted, objectives, scale, basis = _in_force(wb, period)
    has_plan = bool(rows)
    # signed + draft
    signed_ids = [p["iteration_id"] for p in plans if p.get("signed") == "yes"]
    last_signed = signed_ids[-1] if signed_ids else None
    if not ref.provisional and has_plan:
        out["signed"] = Cell("ok", short_label(wb.iteration(ref.quarter or ref.fy) or {}))
    elif plans:
        out["signed"] = Cell("na", "не утверждены")  # a draft is in progress: ○, not a gap
    else:
        out["signed"] = Cell("na", "нет целей")
    newer = [p for p in plans if p.get("signed") != "yes" and
             (last_signed is None or [x["iteration_id"] for x in plans].index(p["iteration_id"]) >
              [x["iteration_id"] for x in plans].index(last_signed))]
    if newer:
        out["draft"] = Cell("partial", short_label(newer[-1]), version=newer[-1]["iteration_id"])
    else:
        out["draft"] = Cell("ok", "нет")
    if not has_plan:
        for r in ("weights_objectives", "weights_krs", "targets", "no_empty_objectives", "baseline",
                  "methodology", "scale", "direction_units", "source_owner"):
            out[r] = Cell("na", "нет целей")
    else:
        # weights
        total = Decimal(0)
        obj_w = {}
        kr_w = {}
        for iid, (it, p) in rows.items():
            w = _num(p.get("weight"))
            if w is None:
                continue
            if it.get("kind") == "objective":
                obj_w[iid] = w
            elif it.get("kind") == "kr":
                kr_w.setdefault(it.get("parent_id"), []).append(w)
            elif it.get("kind") in ("kpi", "correction"):  # RUN lines, the correction included (R7)
                total += w
        for o in objectives:
            oid = o["item_id"]
            if oid in obj_w:
                total += obj_w[oid]
            elif basis == "of_total":
                total += sum(kr_w.get(oid, []), Decimal(0))
        pct = total * (Decimal(100) / scale)
        ok = abs(pct - 100) <= Decimal("0.15")
        out["weights_objectives"] = Cell("ok" if ok else "missing", "%s %%" % _fmt(pct))
        tol = Decimal("0.0015") * scale
        passing = 0
        live_obj = [o for o in objectives if o["item_id"] in kr_w or o["item_id"] in obj_w]
        for o in live_obj:
            oid = o["item_id"]
            s = sum(kr_w.get(oid, []), Decimal(0))
            if basis == "of_total":
                want = obj_w.get(oid)
                good = want is None or abs(s - want) <= tol
            else:
                good = not kr_w.get(oid) or abs(s - scale) <= tol
            passing += good
        mo = len(live_obj)
        out["weights_krs"] = (Cell("na", "нет KR с весом", 0, 0) if mo == 0 else
                              Cell("ok" if passing == mo else ("missing" if passing == 0 else "partial"),
                                   "%d из %d целей" % (passing, mo), passing, mo))
        out["targets"] = _count(weighted, lambda it, p: bool((p.get("target_value") or "").strip() or (p.get("target_text") or "").strip()))
        nonempty = [o for o in objectives if any(it.get("parent_id") == o["item_id"] and it.get("kind") == "kr" for it, _p in weighted)]
        mo = len(objectives)
        n = len(nonempty)
        out["no_empty_objectives"] = (Cell("na", "нет целей", 0, 0) if mo == 0 else
                                      Cell("ok" if n == mo else ("missing" if n == 0 else "partial"), "%d/%d" % (n, mo) + ("" if n == mo else " — нет KR у %s" % (
                                               _name(next(o for o in objectives if o not in nonempty))
                                               if mo - n == 1 else "%d целей" % (mo - n))), n, mo,
                                           tuple(o["item_id"] for o in objectives if o not in nonempty)))
        out["baseline"] = _count(weighted, lambda it, p: bool((it.get("baseline") or "").strip() or (it.get("baseline_text") or "").strip()))
        out["methodology"] = _count(weighted, lambda it, p: bool((it.get("methodology") or "").strip()))
        out["scale"] = Cell("info", _scale_text(wb, ref, weighted, ru=True))
        out["direction_units"] = _direction_units(weighted)
        out["source_owner"] = _count(weighted, lambda it, p: bool((it.get("data_source") or "").strip() and (it.get("responsible_unit") or "").strip()))
    # results: entered, on time, agreed (one fact per row)
    out["results"] = _results_cell(wb, period, today, weighted)
    out["on_time"] = _on_time_cell(wb, period, weighted)
    out["agreed"] = _agreed_cell(wb, period, weighted)
    # issues (not per period: the open review issues of the product)
    from pages.symbols import DATA_PROBLEM, REMARK
    open_n = len(wb.open_issues())
    out["issues"] = Cell("ok" if open_n == 0 else "partial", "0" if open_n == 0 else "%s %d открыто" % (REMARK, open_n),
                         open_n, None)
    # findings for the iterations behind this period: the count and the first one in words
    ids = {x for x in (ref.fy, ref.quarter, wb.fact_iteration_for(period)) if x}
    from check import INFO_RULES, RULE_RU
    found = [f for f in wb.rows("Checks") if (not f.get("iteration_id") or f.get("iteration_id") in ids)
             and f.get("rule") not in INFO_RULES]  # «цели не утверждены» is information, not a problem
    if found:
        f = found[0]
        what = RULE_RU.get(f.get("rule", ""), "проверка скрипта")
        if f.get("item_id"):
            what += " (%s)" % f["item_id"]
        if len(what) > 60:
            what = what[:59].rstrip() + "…"
        out["findings"] = Cell("missing", "%s %d — %s" % (DATA_PROBLEM, len(found), what), len(found), None)
    else:
        out["findings"] = Cell("ok", "0", 0, None)
    return out


def _direction_units(weighted) -> Cell:
    """One row for both: ✓ only when every weighted item has a unit and a known direction; the cell
    names what is missing («нет единиц у «Выручка»; нет направления у 2 KR»)."""
    m = len(weighted)
    if m == 0:
        return Cell("na", "нет KR с весом", 0, 0)
    no_unit = [it for it, _p in weighted if not (it.get("unit") or "").strip()]
    no_dir = [it for it, _p in weighted if (it.get("direction") or "unknown") == "unknown"]
    miss = [it for it, _p in weighted if it in no_unit or it in no_dir]
    n = m - len(miss)
    parts = ["нет %s у %s" % (word, _name(items[0]) if len(items) == 1 else "%d KR" % len(items))
             for word, items in (("единиц", no_unit), ("направления", no_dir)) if items]
    state = "ok" if not miss else ("missing" if n == 0 else "partial")
    return Cell(state, "%d/%d" % (n, m) + (" — " + "; ".join(parts) if parts else ""), n, m,
                tuple(it["item_id"] for it in miss))


def _iso_date(raw) -> _dt.date | None:
    try:
        return _dt.date.fromisoformat(str(raw or "").strip()[:10])
    except ValueError:
        return None


def _days_word(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return "%d день" % n
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "%d дня" % n
    return "%d дней" % n


def _has_result(f: dict) -> bool:
    return bool((f.get("fact_value") or "").strip() or (f.get("fact_text") or "").strip()
                or (f.get("agreed_attainment") or "").strip())


def _on_time_cell(wb, period, weighted) -> Cell:
    """✓ when the first results file for the period is dated (source_date, else received_date) on or
    before the due date (results_due); ◐ «позже на N дней» when later; ○ while there are no results."""
    if not weighted:
        return Cell("na", "нет KR с весом")
    with_rows = {f["iteration_id"] for f in wb.rows("Facts") if f.get("period") == period and _has_result(f)}
    first = next((it for it in wb.fact_iterations() if it["iteration_id"] in with_rows), None)
    if first is None:
        return Cell("na", "факта пока нет")
    due = results_due(wb, period)
    got = _iso_date(first.get("source_date")) or _iso_date(first.get("received_date"))
    if due is None or got is None:
        return Cell("na", "дата файла не указана" if got is None else "срок не задан")
    if got <= due:
        return Cell("ok", "в срок, %s" % _dm(got))
    return Cell("partial", "позже на %s" % _days_word((got - due).days))


def _agreed_cell(wb, period, weighted) -> Cell:
    """✓ when every KR with a result in the period has it confirmed (the results file is signed) or an
    agreed attainment recorded; ○ «нет» otherwise."""
    if not weighted:
        return Cell("na", "нет KR с весом")
    fid, facts = _facts_for(wb, period)
    done = [it for it, _p in weighted if _has_result(facts.get(it["item_id"], {}))]
    if not done:
        return Cell("na", "факта пока нет")
    if (wb.iteration(fid) or {}).get("signed") == "yes":
        return Cell("ok", "подтверждено")
    if all((facts.get(it["item_id"], {}).get("agreed_attainment") or "").strip() for it in done):
        return Cell("ok", "отмечено")
    return Cell("na", "нет")


def _facts_for(wb, period):
    fid = wb.fact_iteration_for(period)
    return fid, (wb.facts_in_force(period) if fid else {})


def _results_cell(wb, period, today, weighted) -> Cell:
    if not weighted:
        return Cell("na", "нет KR с весом", 0, 0)
    fid, facts = _facts_for(wb, period)

    c = _count(weighted, lambda it, p: _has_result(facts.get(it["item_id"], {})))
    end = period_end(wb, period)
    due = results_due(wb, period)
    days_stated = (wb.about().get("results_due_days") or "").strip() != ""
    if c.n == c.m:  # confirmed or not: «Согласованное выполнение отмечено»; on time: «Факт пришёл в срок»
        return Cell("ok", c.text, c.n, c.m, ())
    if today is not None and due is not None and today <= due:
        if c.n == 0:
            if days_stated:
                return Cell("na", "срок до %s" % _dm(due), c.n, c.m, c.missing_items)
            return Cell("na", "срок не наступил", c.n, c.m, c.missing_items)
        if today <= (end or due):
            return Cell("na", "%s, срок не наступил" % c.text, c.n, c.m, c.missing_items)
        return Cell("partial", "%s, срок до %s" % (c.text, _dm(due)), c.n, c.m, c.missing_items)
    if days_stated and due is not None:  # past the due date: a gap (how late is «Факт пришёл в срок»)
        return Cell("missing", c.text, c.n, c.m, c.missing_items)
    return Cell("missing" if c.n == 0 else "partial", c.text, c.n, c.m, c.missing_items)


def readiness(wb, today: _dt.date) -> dict:
    table = {r: {} for r in ROWS}
    for period in PERIODS:
        cells = _period_cells(wb, period, today)
        for r in ROWS:
            table[r][period] = cells[r]
    return table


_RANK = {"missing": 0, "partial": 1}


def worst(table: dict, period: str):
    """The worst cell of a period: missing before partial; ties go to the earlier row."""
    best = None
    for r in ROWS:
        c = table.get(r, {}).get(period)
        if c is None or c.state not in _RANK:
            continue
        if best is None or _RANK[c.state] < _RANK[best[1].state]:
            best = (r, c)
    return best


# ---------------------------------------------------------------- lights

def periods_with_plan(wb) -> list:
    out = []
    for p in PERIODS:
        _ref, rows = wb.plan_rows_in_force(p)
        if rows:
            out.append(p)
    return out


def goals_light(wb) -> tuple:
    """('ok'|'partial'|'missing'|'none', note) for the year's goals (spec §7.3)."""
    if not wb.plan_iterations():
        return "none", "нет целей"
    ref = wb.plan_in_force("FY")
    signed = bool(ref.fy) and not ref.provisional
    problems = []
    if not signed:
        problems.append("не утверждены")
    seen = set()
    for p in periods_with_plan(wb):
        cells = _period_cells(wb, p, None)
        wo, wk, tg = cells["weights_objectives"], cells["weights_krs"], cells["targets"]
        if wo.state != "ok" and "weights" not in seen:
            problems.append("%s веса целей %s" % (p, wo.text))
            seen.add("weights")
        if wk.state not in ("ok", "na") and "krs" not in seen:
            problems.append("%s веса KR %s" % (p, wk.text))
            seen.add("krs")
        if tg.state not in ("ok",) and "targets" not in seen:
            problems.append("%s плановые значения %s" % (p, tg.text))
            seen.add("targets")
    if not problems:
        return "ok", short_label(wb.iteration(ref.fy) or {})
    if signed or problems == ["не утверждены"]:
        return "partial", ", ".join(problems)
    return "missing", ", ".join(problems)


def results_light(wb, period: str, today: _dt.date) -> tuple:
    """Same rule as the web app's results light: every weighted item of the period has a result."""
    _ref, _rows, weighted, _o, _s, _b = _in_force(wb, period)
    if not weighted:
        return "none", "нет целей на %s" % period
    _fid, facts = _facts_for(wb, period)
    done = sum(1 for it, _p in weighted  # the checklist's rule: a value, a text result or an agreed attainment
               if any((facts.get(it["item_id"], {}).get(k) or "").strip()
                      for k in ("fact_value", "fact_text", "agreed_attainment")))
    due = results_due(wb, period)
    if done == len(weighted):
        return "ok", "%d из %d внесены" % (done, len(weighted))
    # One due rule for the light, the checklist and the web app: quarter end + results_due_days.
    if done == 0 and due is not None and today is not None and today <= due:
        return "none", "срок до %s" % _dm(due)
    return ("missing" if done == 0 else "partial"), "%d из %d внесены" % (done, len(weighted))


def last_closed_period(today: _dt.date, year: int) -> str:
    """The last quarter of `year` that has ended by `today` (Q1 before the first quarter ends)."""
    if today.year > year:
        return "Q4"
    if today.year < year:
        return "Q1"
    q = (today.month - 1) // 3
    return "Q%d" % max(1, q)
