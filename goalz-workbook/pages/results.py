"""РЕЗУЛЬТАТЫ tab (spec 2026-12-14 "РЕЗУЛЬТАТЫ tab", mockup product-results-ru): per period, the goals in
force with their facts, attainment and the three headline figures.

Version line «Цели утверждены <дата> · факт за <период>: N из M внесены, файл от <дата>»; masthead
«Взвешенный · Светофор по целям · Светофор по KR · Σ вес 100 % ✓» with one line on the 20 % rule; table
Цель · Динамика · Вес · Метрика · План · Факт · Выполнение · Год (a quarter only) · Бенчмарк · (i);
objectives, then RUN (the correction last, an ordinary line) and Мониторинг. The look is the web app's
(the same markup and the shared stylesheet; parity decisions 2026-12-15, build/parity/decisions.md).

Numbers come from render.score_period (the snapshot uses the same call), so the page, the snapshot
and the web app agree."""
from __future__ import annotations

import os
from decimal import Decimal

from pages import common as C
from pages.columns import RESULTS_COLS, RESULTS_FY_COLS, colgroup
from pages.issues import category_word
from pages.shell import esc
from pages.symbols import DATA_PROBLEM

GROUP_LABEL = {"run": "RUN", "monitoring": "Мониторинг"}
AGGREGATION_RU = {"ytd": "нарастающим итогом", "period": "за период"}  # spec/fields.json Items.aggregation
EXPLAIN = ("Две оценки: «по KR» — средневзвешенное выполнение ключевых результатов, «по целям» — "
           "средневзвешенное выполнение целей (каждая округлена до 0,01); цвет отметки — по доле веса в каждой зоне "
           "(правило 20 %).")
EMPTY = C.EMPTY
CHECK_FIELDS = (("targets", lambda it, p, f: (p.get("target_value") or p.get("target_text") or "").strip()),
                ("units", lambda it, p, f: (it.get("unit") or "").strip()),
                ("baseline", lambda it, p, f: (it.get("baseline") or it.get("baseline_text") or "").strip()),
                ("methodology", lambda it, p, f: (it.get("methodology") or "").strip()),
                ("direction", lambda it, p, f: (it.get("direction") or "unknown") != "unknown"),
                ("source_owner", lambda it, p, f: (it.get("data_source") or "").strip() and (it.get("responsible_unit") or "").strip()),
                ("direction_units", lambda it, p, f: (it.get("unit") or "").strip()
                 and (it.get("direction") or "unknown") != "unknown"),
                ("results", lambda it, p, f: (f.get("fact_value") or f.get("fact_text") or f.get("agreed_attainment") or "").strip()))


def row_open_id(period: str, item_id: str) -> str:
    """The id an item row of a period's results opens by (Карта продуктов links #tab=results&open=…).
    Its form never changes (R3)."""
    return "res-%s-%s" % (period, C.safe_id(item_id))


def missing_of(it, p, f) -> str:
    """Readiness rows this item fails, for #missing=… filters."""
    return " ".join(name for name, ok in CHECK_FIELDS if not ok(it, p or {}, f or {}))


class PrevYear:
    """Facts of last year's workbook (<Product>_<Year-1>.xlsx next to this one), for the trend."""

    def __init__(self, wb, wb_path):
        self.wb = None
        self.year = None
        try:
            from check import prev_year_path
            path = prev_year_path(wb, os.path.dirname(os.path.abspath(wb_path)))
            if path:
                from workbook import Workbook
                self.wb = Workbook.load(path)
                self.year = C.wb_year(self.wb, 0)
        except Exception:  # noqa: BLE001 - a broken neighbour never breaks this page
            self.wb = None

    def fact(self, item_id, period):
        if not self.wb or not item_id:
            return None
        f = self.wb.facts_in_force(period).get(item_id)
        return (f.get("fact_value") or f.get("fact_text") or None) if f else None


def _score(label, value_frac, color):
    """One headline figure, as the app's masthead: the label, a large light, the figure as a coefficient
    «1,06» (parity №6, №19)."""
    shown = C.coef(value_frac) if value_frac is not None else EMPTY
    return ('<div class="pg-score"><div class="score-label">%s</div><div class="score-value">%s'
            '<span class="sema-figure">%s</span></div></div>') % (
        esc(label), C.sema_mark(color if value_frac is not None else ""), esc(shown))


def _pct_as_coef(text) -> str:
    """An attainment the workbook holds in percent («106») shown as the coefficient «1,06»."""
    try:
        return C.coef(Decimal(str(text).strip().replace(",", ".")) / 100)
    except Exception:  # noqa: BLE001 - not a number: shown as written
        return str(text or "")


def _details(item, p, f, r, issues):
    """The (i) of a row: methodology, formula, data source, agreed attainment, comments, problems."""
    bits = []
    if item.get("methodology"):
        bits.append("<p><b>Методика</b> %s</p>" % esc(item["methodology"]))
    if item.get("formula"):
        bits.append("<p><b>Формула</b> %s</p>" % esc(item["formula"]))
    if item.get("aggregation") and item["aggregation"] != "unknown":
        bits.append("<p>Агрегация: %s%s</p>" % (esc(AGGREGATION_RU.get(item["aggregation"], item["aggregation"])), (" — " + esc(item["aggregation_detail"])) if item.get("aggregation_detail") else ""))
    if item.get("data_source") or item.get("responsible_unit"):
        bits.append("<p>Источник данных: %s · ответственный: %s</p>" % (
            esc(item.get("data_source") or "не указан"), esc(item.get("responsible_unit") or "не указан")))
    if r and r.get("agreed"):
        bits.append("<p><b>Согласованное выполнение</b> %s — %s</p>" % (
            esc(_pct_as_coef(f.get("agreed_attainment"))), esc(r.get("agreed_reason") or "причина не указана")))
    if r and r.get("raw") is not None and r.get("att") is not None and r["raw"] != r["att"]:
        bits.append("<p>До потолка и порога: %s</p>" % esc(C.coef(r["raw"])))
    if f.get("reported_attainment"):
        bits.append("<p>В источнике указано %s</p>" % esc(_pct_as_coef(f["reported_attainment"])))
    if f.get("comment"):
        bits.append("<p>Комментарий: %s</p>" % esc(f["comment"]))
    probs = "; ".join(x for x in (item.get("source_problem"), (p or {}).get("source_problem"), f.get("source_problem")) if x)
    if probs:
        bits.append('<p>%s Проблема в источнике: %s</p>' % (DATA_PROBLEM, esc(probs)))
    for iss in issues:
        bits.append("<p>Замечание (%s): %s</p>" % (esc(category_word(iss.get("category"))), esc(iss.get("text", ""))))
    src = f.get("source") or (p or {}).get("source")
    if src:
        bits.append("<p>Источник: %s</p>" % esc(src))
    return "".join(bits) or "<p>Методика не записана.</p>"


def version_line(wb, d, fid, period, names) -> str:
    """«Цели утверждены 16.02.2026 · факт за Q3: 5 из 5 внесены, файл от 05.10.2026»; a draft reads
    «Цели: черновик от …»; no results yet «… · факта за Q3 ещё нет»."""
    from pages.words import RU, version_label
    name = names.get(d["plan_iteration"], "")
    goals = ("Цели " + name) if name.startswith(RU["approved"]) else ("Цели: " + name)
    if not fid:
        return "%s · факта за %s ещё нет" % (goals, period)
    entered, expected = d["entered"]
    out = "%s · факт за %s: %d из %d внесены" % (goals, period, entered, expected)
    file_name = version_label(wb.iteration(fid) or {"type": "fact"}).strip()
    if not file_name.endswith(" от"):
        out += ", " + file_name
    return out


def _weight_sum(ws, dec=1) -> str:
    """«Σ вес 100 % ✓» at the masthead's right edge (parity №18, the app's validator); another sum shows in
    red with its value."""
    if ws is not None and abs(Decimal(str(ws)) - 100) < Decimal("0.005"):
        return '<div class="validator pg-wsum">Σ вес 100 % ✓</div>'
    return '<div class="validator invalid pg-wsum pg-wsum-bad" title="веса целей и RUN в сумме должны давать 100 %%">Σ вес %s</div>' % esc(
        C.weight(ws, dec) or "0 %")


def trend_values(wb, prev, item, period, facts_by_period) -> list:
    """The facts «Динамика» draws for an item: the last 8 quarters up to the shown one, this year's from
    the workbook, last year's from last year's workbook (prev_year_item); FY has none (as the app)."""
    if period not in ("Q1", "Q2", "Q3", "Q4"):
        return []
    year = C.wb_year(wb)
    if year is None:
        return []
    out = []
    for y, q in C.quarter_window(year, int(period[1])):
        v = None
        if y == year:
            f = facts_by_period.get("Q%d" % q, {}).get(item["item_id"]) or {}
            v = f.get("fact_value") or None
        elif y == year - 1 and prev.year == y:
            v = prev.fact(item.get("prev_year_item"), "Q%d" % q)
        out.append(v)
    return out


def _head_class(name: str) -> str:
    """A header cell's class, as the app's RESULTS_COLS (frontend/dashboard.js)."""
    return {"goal": "goal-col left", "metric": "left", "trend": "trend-col", "attain": "attain-col",
            "year": "year-col", "benchmark": "benchmark-col"}.get(name, "")


def period_panel(wb, wb_path, period, prev: PrevYear, issues_for, names=None) -> str:
    import render
    from pages.goals import _group_order, version_names
    from readiness import scale_text
    from shared import load_scoring
    S = load_scoring()
    names = names if names is not None else version_names(wb)
    ref, rows = wb.plan_rows_in_force(period)
    if not rows:
        return '<div data-period-panel="%s" hidden><p class="pg-note">Для %s в действующих целях плана нет.</p></div><!--/rs-period-->' % (
            period, period)
    fid = wb.fact_iteration_for(period)
    d = render.score_period(wb, fid, period, at_fact=False)
    quarter = period != "FY"
    entered, expected = d["entered"]
    partial = bool(fid) and entered < expected
    # one number of decimals per set shown together (parity №12): the weights; attainments are
    # coefficients, always 2 decimals («1,06»)
    run_total = sum((Decimal(str(r["weight"])) for r in d["rows"]
                     if r["item"]["kind"] in ("kpi", "correction") and r["weight"]), Decimal(0))
    wdec = C.set_decimals([r["weight"] for r in d["rows"] if r["item"]["kind"] != "monitoring"]
                          + [st.get("weight") for st in d["objectives"].values()] + [run_total, d["weight_sum"]])
    # a large light next to each headline figure (parity №6), also on an incomplete period (owner,
    # 2026-12-15, over review B7): the red line under the figures says the total is not final
    scores = "".join((
        _score("Взвешенный", d["final"] if fid else None,
               S.semaforo_color(d["final"]) if d["final"] is not None else None),
        _score("Светофор по целям", d["sema_obj"] if fid else None, d["sema_obj_color"]),
        _score("Светофор по KR", d["sema_kr"] if fid else None, d["sema_kr_color"]),
        ('<div class="pg-score"><div class="score-label">Оценка</div><div class="score-value">%s</div></div>' % esc(d["grade"])) if fid and d["grade"] else "",
        _weight_sum(d["weight_sum"], wdec),
    ))
    notes = []
    if partial:
        notes.append("Внесено %d из %d; недостающие считаются как 0,00, поэтому итог не окончательный." % (entered, expected))
    n, share = d["unscored"]
    if n and fid:
        notes.append("⚠ KR с весом, которые нельзя оценить: %d (%s веса)." % (n, C.pct(share, wdec)))
    rules = '<p class="validator pg-rules">Правила расчёта: %s</p>' % esc(scale_text(wb, period, ru=True))
    # the year's plan next to a quarter («Год»)
    fy_plan = {}
    if quarter:
        _fy_ref, fy_rows = wb.plan_rows_in_force("FY")
        fy_plan = {i: p for i, (_it, p) in fy_rows.items()}
    facts_by_period = {q: wb.facts_in_force(q) for q in ("Q1", "Q2", "Q3", "Q4")} if quarter else {}
    cols = RESULTS_COLS if quarter else RESULTS_FY_COLS
    ncol = len(cols)
    by_id = {r["item"]["item_id"]: r for r in d["rows"]}
    rank = list(d["items"])
    items = sorted([r["item"] for r in d["rows"]] + [x for x in d["items"].values() if x["kind"] == "objective"],
                   key=lambda x: rank.index(x["item_id"]) if x["item_id"] in rank else len(rank))
    body = []
    if not fid:
        body.append('<tbody class="rs-empty"><tr class="pg-empty-row"><td colspan="%d">Факта за %s ещё нет</td></tr></tbody>' % (
            ncol, esc(period)))
    for gkey, oentry, members in _group_order([(x, None) for x in items]):
        trs = []
        for it_row, _c in members:
            r = by_id.get(it_row["item_id"])
            if r is None:
                continue
            item, p, f = r["item"], r["plan"], r["fact"]
            iid, kind = item["item_id"], item["kind"]
            scored = kind in ("kr", "kpi", "correction")
            tgt = C.value(p.get("target_value")) or (
                '<span class="tgt-text">%s</span>' % esc(p["target_text"]) if (p.get("target_text") or "").strip() else EMPTY)
            fact = C.value(f.get("fact_value")) or esc(f.get("fact_text") or "") or (EMPTY if fid else "")
            if scored and fid and r["att"] is not None:
                att = C.att_html(C.coef(r["att"]), S.semaforo_color(r["att"]))
                if r.get("agreed"):
                    att += '<span class="pg-tag pg-agreed" title="%s">согласовано</span>' % esc(r.get("agreed_reason") or "причина не указана")
            else:
                att = C.att_html(EMPTY) if fid else ""
            if scored and fid and r["att"] is not None and r["input"].formula == "binary" and not r.get("agreed"):
                done = r["att"] > 0
                att += ('<span class="pg-tag" title="Бинарный KR: результат 1 — выполнено, иначе — не выполнено">%s</span>'
                        % ("выполнено" if done else "не выполнено"))
            elif scored and fid and r["input"].formula == "scale_points" and render.kr_type_of(item) == "kpi":
                att += '<span class="pg-tag" title="KPI: считается по своим точкам мин. / цель / макс.">баллы KPI</span>'
            if scored and not r["input"].include_in_semaforo and r["weight"]:
                att += '<span class="pg-tag">не в светофоре</span>'
            if kind in ("kr", "kpi") and item.get("direction") not in ("higher_better", "lower_better"):
                att += ('<span class="pg-tag" title="Направление не задано; считается как «больше — лучше»">'
                        'направление не задано</span>')
            if kind == "monitoring":
                w = EMPTY
            elif kind == "correction" and not r["weight"]:
                w = esc(C.weight(0, wdec))  # no weight is 0 %: the line counts for nothing in the total
            else:
                w = esc(C.weight(r["weight"], wdec)) if r["weight"] is not None else EMPTY
            year = ""
            if quarter:
                fp = fy_plan.get(iid) or {}
                year = '<td class="num year-col">%s</td>' % (C.value(fp.get("target_value")) or esc(fp.get("target_text") or "") or EMPTY)
            trend = C.sparkline_svg(trend_values(wb, prev, item, period, facts_by_period))
            name = item.get("name") or render.display_name(item)[:90] or "(нет названия в источнике)"
            det_id = row_open_id(period, iid)
            unit = (' <span class="pg-unit">%s</span>' % esc(item["unit"])) if item.get("unit") else ""
            trs.append((
                '<tr data-item="%s" data-kind="%s" data-missing="%s">' % (esc(iid), esc(kind), esc(missing_of(item, p, f))),
                '<td class="spark trend-col">%s</td><td class="num">%s</td><td class="left metric-name">%s%s</td>'
                '<td class="num">%s</td><td class="num result-cell">%s</td><td class="num attain">%s</td>%s'
                '<td class="benchmark-col">%s</td>'
                '<td><button type="button" class="pg-det-btn" aria-expanded="false" aria-controls="%s" data-open-id="%s" '
                'title="Подробнее"><span aria-hidden="true">(i)</span><span class="sr-only">Подробнее</span></button></td>' % (
                    trend, w, esc(name), unit, tgt, fact, att, year,
                    esc(item.get("benchmark") or "") or EMPTY, esc(det_id), esc(det_id)),
                '<tr class="pg-details" id="%s" data-open-id="%s" hidden><td colspan="%d">%s</td></tr>' % (
                    esc(det_id), esc(det_id), ncol - 1, _details(item, p, f, r, issues_for(iid)))))
        if not trs:
            continue
        if oentry is not None:
            obj = oentry[0]
            st = d["objectives"].get(obj["item_id"], {})
            sub = st.get("subtotal") if fid else None
            goal = C.goal_cell(esc(obj.get("name") or "(цель без названия)"),
                               esc(C.weight(st.get("weight"), wdec)) if st.get("weight") is not None else "",
                               st.get("color") or "", C.coef(sub) if sub is not None else "")
        elif gkey == "run":
            goal = C.goal_cell(GROUP_LABEL["run"], esc(C.weight(run_total, wdec)))
        elif gkey == "monitoring":
            goal = C.goal_cell(GROUP_LABEL["monitoring"], "не входит в итог")
        else:
            goal = C.goal_cell(esc(gkey))
        rows_html = []
        for k, (open_tr, cells, det) in enumerate(trs):
            lead = '<td class="left goal-col" rowspan="%d">%s</td>' % (len(trs), goal) if k == 0 else ""
            rows_html.append(open_tr + lead + cells + "</tr>" + det)
        body.append('<tbody data-group="%s">%s</tbody>' % (esc(gkey), "".join(rows_html)))
    if fid:
        # «Итого» as the app (parity №21): the weight sum, the word, the weighted total in the rows' slots
        body.append('<tbody class="rs-total"><tr class="total-row"><td class="goal-col"></td><td class="trend-col"></td>'
                    '<td class="num">%s</td><td class="left">Итого</td><td colspan="2"></td><td class="num attain">%s</td>'
                    '<td colspan="%d"></td></tr></tbody>' % (
                        esc(C.weight(d["weight_sum"], wdec)), C.att_html(C.coef(d["total"])), 3 if quarter else 2))
    head_cells = "".join('<th class="%s">%s</th>' % (
        _head_class(n), '<span class="sr-only">%s</span>' % esc(label) if n == "info" else esc(label)) for n, label, _w in cols)
    table = '<table class="pg-table rs-table" data-cols="%s">%s<thead><tr>%s</tr></thead>%s</table>' % (
        "results" if quarter else "results-fy", colgroup(cols), head_cells, "".join(body))
    masthead = ('<div class="scores-header"><hr class="masthead-rule"><div class="scores pg-scores">%s</div>'
                '<p class="score-label edit-hint pg-expl">%s</p>%s%s<hr class="masthead-rule"></div>') % (
        scores, esc(EXPLAIN), "".join('<p class="validator invalid pg-note-line">%s</p>' % esc(n) for n in notes), rules)
    return ('<div data-period-panel="%s" hidden><p class="pg-ver score-label">%s</p>%s%s</div><!--/rs-period-->') % (
        period, esc(version_line(wb, d, fid, period, names)), masthead, table)


WAITING_FOR_APPROVAL = ("Цели ещё не утверждены. Результаты сохранены в книге и будут посчитаны, когда одна из "
                        "версий целей будет отмечена как утверждённая.")
NO_RESULTS_YET = ("Результатов пока нет: цели ещё не утверждены. Результаты считаются по утверждённым целям.")


def results_tab(wb, wb_path, issues_for) -> str:
    """A panel per period, scored against the approved goals in force. No approved goals: results are
    stored only, so no panel (every period greyed on РЕЗУЛЬТАТЫ, pages/product.py) and one note: results
    stored and waiting, or none yet."""
    from pages.goals import version_names
    if not wb.latest_signed_plan():
        return '<p class="pg-note">%s</p>' % esc(WAITING_FOR_APPROVAL if wb.fact_iterations() else NO_RESULTS_YET)
    prev = PrevYear(wb, wb_path)
    names = version_names(wb)
    return "".join(period_panel(wb, wb_path, p, prev, issues_for, names) for p in C.PERIODS)
