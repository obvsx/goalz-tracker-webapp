from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import change_log, readiness, scoring, snapshot_import, sparkline
from app.models import (
    ArchGoal, Metric, MetricHistoryPoint, MetricLink, MetricQuarter, Product, ProductYear, SubMetric,
)
from app.schemas import (
    ArchGoalGroup, DashboardOut, LinkOut, MetricRow, ProductOut, SparkPointOut,
    SubMetricRow, TimelineMetric, TimelineOut, TimelinePeriod,
)


_Q4 = Decimal("0.0001")


def round4(value) -> float | None:
    """4 decimals, half up, like the kit (round(float) can land 0.0001 lower)."""
    if value is None:
        return None
    return float(Decimal(str(value)).quantize(_Q4, rounding=ROUND_HALF_UP))


def _f(v: Decimal | None) -> float | None:
    return None if v is None else float(v)


def group_rank(name: str) -> int:
    """Arch-goal display order, shared by every page: named goals first in their
    source order (sort_order, then id; Python's sort is stable), then RUN, then
    MONITORING pinned last."""
    u = name.strip().upper()
    return 2 if u == "MONITORING" else 1 if u == "RUN" else 0


GROUP_KIND = {0: "objective", 1: "run", 2: "monitoring"}
KINDS = ("kr", "kpi", "correction", "monitoring")


def line_kind(m: Metric, group_kind: str) -> str:
    """The kit's line kind when the metric came from a kit, else what its section implies."""
    if m.kit_kind in KINDS:
        return m.kit_kind
    return {"run": "kpi", "monitoring": "monitoring"}.get(group_kind, "kr")


def row_anchor(period: str, m: Metric) -> str:
    """The id part of a product-page row (res-<this>, gl-<this>): the kit's item id like the report's
    anchors (R3), else the metric's own id."""
    if m.source_item_id:
        return "%s-%s" % (period, re.sub(r"[^A-Za-z0-9_-]", "_", m.source_item_id))
    return "%s-m%d" % (period, m.id)


def _rule_dec(rules: dict, key: str) -> Decimal | None:
    """A stored rule number; one that does not parse counts as not set."""
    v = (rules or {}).get(key)
    try:
        d = Decimal(str(v)) if v not in (None, "") and not isinstance(v, bool) else None
    except InvalidOperation:
        return None
    return d if d is not None and d.is_finite() else None


def _rule_kwargs(rules: dict | None, m: Metric, points: tuple | None) -> dict:
    """The product's stored scoring rules (kit products) as MetricScoreInput fields.

    Without rules (every product not imported from a kit) this is exactly the old
    input: the metric's own cap and floor, the default formula."""
    if not rules:
        out = {"cap": m.attainment_cap, "floor": m.attainment_floor}
        formula = None
    else:
        formula = rules.get("formula") if rules.get("formula") in snapshot_import.FORMULAS else None
        out = {
            "cap": m.attainment_cap if m.attainment_cap is not None else _rule_dec(rules, "cap"),
            "floor": m.attainment_floor if m.attainment_floor is not None else _rule_dec(rules, "floor"),
            "floor_mode": rules.get("floor_mode") if rules.get("floor_mode") in snapshot_import.FLOOR_MODES else None,
        }
    # The key result's own type (goals-system export) decides its formula; the rule is
    # shared with the goal-workbook kit (scoring.formula_for).
    out["formula"], out["points"] = scoring.formula_for(m.kr_type, formula, points)
    return out


def _source_progress(g: ArchGoal, quarter: int) -> float | None:
    """The goals system's manual goal progress for this period (percent), if any."""
    if not g.source_progress_json:
        return None
    value = json.loads(g.source_progress_json).get(str(quarter))
    return None if value is None else float(value)


def _points(min_v, min_c, target, target_c, max_v, max_c) -> tuple:
    return ((min_v, min_c), (target, target_c), (max_v, max_c))


def _score_input(m: Metric, mq: MetricQuarter | None, rules: dict | None = None) -> scoring.MetricScoreInput:
    pts = _points(mq.min_value, mq.min_coef, mq.target_value, mq.target_coef, mq.max_value, mq.max_coef) if mq else None
    return scoring.MetricScoreInput(
        weight=mq.weight if mq else None,
        target=mq.target_value if mq else None,
        result=mq.result_value if mq else None,
        direction=m.direction,
        include_in_semaforo=m.include_in_semaforo,
        manual=mq.manual_attainment if mq else None,
        **_rule_kwargs(rules, m, pts),
    )


class _Loaded:
    """Everything a product page reads beyond its own metrics, fetched in a few batched queries
    (not one per line): history points, last year's quarters, linked metrics."""

    def __init__(self, db: Session, metrics: list[Metric]):
        ids = [m.id for m in metrics]
        self.history: dict[int, list[MetricHistoryPoint]] = {}
        self.links: dict[int, list[MetricLink]] = {}
        self.other: dict[int, Metric] = {}
        self.products: dict[int, Product] = {}
        prev_ids = {m.prev_year_metric_id for m in metrics if m.prev_year_metric_id is not None}
        self.prev = {}
        if not ids:
            return
        for h in db.scalars(select(MetricHistoryPoint).where(MetricHistoryPoint.metric_id.in_(ids))):
            self.history.setdefault(h.metric_id, []).append(h)
        links = db.scalars(select(MetricLink).where(
            MetricLink.metric_a_id.in_(ids) | MetricLink.metric_b_id.in_(ids)).order_by(MetricLink.id)).all()
        for link in links:
            for mid in {link.metric_a_id, link.metric_b_id} & set(ids):
                self.links.setdefault(mid, []).append(link)
        wanted = {i for link in links for i in (link.metric_a_id, link.metric_b_id)} | prev_ids
        if wanted:
            self.other = {o.id: o for o in db.scalars(
                select(Metric).where(Metric.id.in_(wanted)).options(selectinload(Metric.quarters))
                .execution_options(populate_existing=True))}
            pids = {o.product_id for o in self.other.values()}
            self.products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(pids)))}
        self.prev = {i: self.other[i] for i in prev_ids if i in self.other}


def _qmap(m: Metric | None) -> dict[int, MetricQuarter]:
    return {} if m is None else {r.quarter: r for r in m.quarters}


def _submetrics_for(m: Metric, quarter: int, marks: dict | None = None) -> list[SubMetricRow]:
    out: list[SubMetricRow] = []
    for s in sorted(m.submetrics, key=lambda s: (s.sort_order, s.id)):
        sq = next((q for q in s.quarters if q.quarter == quarter), None)
        changes, look = change_log.sub_changes(marks or {}, s, sq)
        out.append(SubMetricRow(
            id=s.id, quarter_id=sq.id if sq else None, name=s.name,
            value=_f(sq.value) if sq else None, target=_f(sq.target) if sq else None,
            app_changes=changes, app_row=look,
        ))
    return out


def _sparkline_for(
    loaded: _Loaded, m: Metric, year: int, quarter: int, own_qmap: dict[int, MetricQuarter]
) -> list[SparkPointOut]:
    own = {q: mq.result_value for q, mq in own_qmap.items()}
    history = {(h.year, h.quarter): h.value for h in loaded.history.get(m.id, [])}
    prev = {q: mq.result_value for q, mq in _qmap(loaded.prev.get(m.prev_year_metric_id)).items()}
    pts = sparkline.resolve(year, quarter, own, history, prev)
    return [SparkPointOut(year=p.year, quarter=p.quarter, value=_f(p.value)) for p in pts]


def _links_for(loaded: _Loaded, m: Metric, quarter: int, own_target: Decimal | None) -> list[LinkOut]:
    out: list[LinkOut] = []
    for link in loaded.links.get(m.id, []):
        other_id = link.metric_b_id if link.metric_a_id == m.id else link.metric_a_id
        other = loaded.other.get(other_id)
        if other is None:
            continue
        other_product = loaded.products.get(other.product_id)
        other_q = _qmap(other).get(quarter)
        other_target = other_q.target_value if other_q else None
        conflict = (
            own_target is not None and other_target is not None and own_target != other_target
        )
        out.append(LinkOut(
            metric_id=other.id,
            product_name=other_product.name if other_product else "",
            metric_name=other.name,
            target=_f(other_target),
            conflict=conflict,
        ))
    return out


def build_timeline(db: Session, product_id: int, year: int) -> TimelineOut:
    """Every metric across every period at once (Q1–Q4 + Year), read-only.

    Each period reports both numbers plus which one leads: the fact (result) once
    it is filled in, the plan (target) until then. No weights and no arch-goal
    spine here — this view is about how the year is actually tracking.

    The rows keep the ordering the other pages use (goals ranked, then by weight
    inside a goal) even though the goals themselves are not shown.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise ValueError("Продукт не найден.")

    goals = db.scalars(
        select(ArchGoal).where(ArchGoal.product_id == product_id, ArchGoal.year == year)
        .order_by(ArchGoal.sort_order, ArchGoal.id)
    ).all()

    def _period(target: Decimal | None, result: Decimal | None) -> TimelinePeriod:
        return TimelinePeriod(
            target=_f(target), result=_f(result), is_fact=result is not None
        )

    by_goal: dict[int, list[Metric]] = {g.id: [] for g in goals}
    if goals:
        for m in db.scalars(
            select(Metric).where(Metric.arch_goal_id.in_(by_goal), Metric.year == year)
            .order_by(Metric.sort_order, Metric.id).options(selectinload(Metric.quarters))
            .execution_options(populate_existing=True)
        ):
            by_goal[m.arch_goal_id].append(m)
    out: list[TimelineMetric] = []
    for g in sorted(goals, key=lambda gg: group_rank(gg.name)):
        rows: list[tuple[float | None, TimelineMetric]] = []
        for m in by_goal[g.id]:
            qmap = _qmap(m)
            year_target = m.year_target
            if m.year_target_mirrors_q4:
                q4 = qmap.get(4)
                year_target = q4.target_value if q4 else None
            quarters = [
                _period(qmap[q].target_value if q in qmap else None,
                        qmap[q].result_value if q in qmap else None)
                for q in (1, 2, 3, 4)
            ]
            # Rank by the metric's largest period weight, mirroring the setup grid:
            # weight varies by period, and unweighted metrics sort last.
            ws = [float(w) for w in
                  [*(mq.weight for mq in qmap.values()), m.year_weight] if w is not None]
            rows.append((max(ws) if ws else None, TimelineMetric(
                id=m.id, name=m.name, unit=m.unit, quarters=quarters,
                year=_period(year_target, m.year_result),
                benchmark=m.benchmark, inverted=(m.direction == "lower_better"),
            )))
        rows.sort(key=lambda r: (r[0] is None, -(r[0] or 0.0)))
        out.extend(tm for _, tm in rows)

    return TimelineOut(
        product=ProductOut(id=product.id, name=product.name, cpo_name=product.cpo_name),
        year=year, metrics=out,
    )


PERIODS = ["Q1", "Q2", "Q3", "Q4", "FY"]


def periods_available(db: Session, product_id: int, year: int, kit: dict | None) -> list[str]:
    """The periods the shown goals version has (the bar greys the others). An imported version (kit
    or goals-system export) names them; otherwise the quarters that have key results, and FY with any
    of them or with a year-level weight. Nothing set at all: every period (nothing to grey)."""
    if kit is not None:
        named = [p for p in PERIODS if ((kit.get("periods") or {}).get(p) or {}).get("plan")]
        if named:
            return named
    quarters = set(db.scalars(
        select(MetricQuarter.quarter).join(Metric, MetricQuarter.metric_id == Metric.id)
        .where(Metric.product_id == product_id, Metric.year == year)).all())
    out = ["Q%d" % q for q in (1, 2, 3, 4) if q in quarters]
    if out or db.scalar(select(Metric.id).where(Metric.product_id == product_id, Metric.year == year,
                                                 Metric.year_weight.is_not(None)).limit(1)) is not None:
        out.append("FY")
    return out or list(PERIODS)


def goal_years(db: Session, product_id: int | None = None) -> dict[int, set[int]]:
    """{product id: the years it has goals in}: key results, objectives (a year started with «+ Add goal»)
    or an import. One product with `product_id`, else all."""
    out: dict[int, set[int]] = {}
    for model in (Metric, ArchGoal, ProductYear):
        q = select(model.product_id, model.year).distinct()
        if product_id is not None:
            q = q.where(model.product_id == product_id)
        for pid, y in db.execute(q).all():
            out.setdefault(pid, set()).add(y)
    return out


def product_years(db: Session, product_id: int, year: int) -> list[int]:
    """The years the product has goals in, and the shown year."""
    return sorted(goal_years(db, product_id).get(product_id, set()) | {year})


def build_dashboard(db: Session, product_id: int, year: int, quarter: int) -> DashboardOut:
    return build_dashboards(db, product_id, year, [quarter])[quarter]


def build_dashboards(db: Session, product_id: int, year: int, quarters) -> dict[int, DashboardOut]:
    """The product page of each period in `quarters` (0 = FY). What the periods share (the
    goals, their lines, marks, history, links) is read once, so the Excel export's five
    periods per product cost one set of queries."""
    product = db.get(Product, product_id)
    if product is None:
        raise ValueError("Продукт не найден.")

    goals = db.scalars(
        select(ArchGoal).where(ArchGoal.product_id == product_id, ArchGoal.year == year)
        .order_by(ArchGoal.sort_order, ArchGoal.id)
    ).all()
    # Kit products carry the year's approval and their own scoring rules.
    kit = snapshot_import.year_info(db, product_id, year)
    rules = (kit or {}).get("rules") or {}
    # A goals-system export stores only its approval (shown as DRAFT / approved);
    # it scores exactly like any product that was not imported from a kit.
    scored_as_kit = kit is not None and kit.get("source") == "kit"
    year_row = db.scalar(select(ProductYear).where(ProductYear.product_id == product_id, ProductYear.year == year))
    marks = change_log.active_marks(db, product_id, year)  # «изменено в приложении …» (app edits)
    gone_subs = change_log.removed_subs(marks) if marks else {}
    by_goal: dict[int, list[Metric]] = {g.id: [] for g in goals}
    if goals:
        for m in db.scalars(
            select(Metric).where(Metric.arch_goal_id.in_(by_goal), Metric.year == year)
            .order_by(Metric.sort_order, Metric.id)
            .options(selectinload(Metric.quarters),
                     selectinload(Metric.submetrics).selectinload(SubMetric.quarters))
            .execution_options(populate_existing=True)
        ):
            by_goal[m.arch_goal_id].append(m)
    loaded = _Loaded(db, [m for ms in by_goal.values() for m in ms])
    available = periods_available(db, product_id, year, kit)
    years = product_years(db, product_id, year)

    def board(quarter: int) -> DashboardOut:
        all_inputs: list[scoring.MetricScoreInput] = []
        goal_rows: dict[int, list[MetricRow]] = {g.id: [] for g in goals}
        goal_inputs: dict[int, list[scoring.MetricScoreInput]] = {g.id: [] for g in goals}
        period_key = "FY" if quarter == 0 else f"Q{quarter}"
        anchors: dict[int, str] = {}
        rule_lines: list[tuple] = []  # the weighted key results, for the kit's rules note
        for g in goals:
            group_kind = GROUP_KIND[group_rank(g.name)]
            for m in by_goal[g.id]:
                kind = line_kind(m, group_kind)
                qmap = _qmap(m)
                is_fy = quarter == 0
                # The annual target may mirror Q4's; resolve it once (used as the "Year"
                # column everywhere, and as the FY period's own target).
                year_target = m.year_target
                if m.year_target_mirrors_q4:
                    q4 = qmap.get(4)
                    year_target = q4.target_value if q4 else None

                if is_fy:
                    # Full-Year period: weight/target/result come from the metric's
                    # annual fields, not a quarter row. No manual override, sparkline,
                    # or link comparison at the annual grain (kept quarter-scoped).
                    mq = None
                    si = scoring.MetricScoreInput(
                        weight=m.year_weight, target=year_target, result=m.year_result,
                        direction=m.direction,
                        include_in_semaforo=m.include_in_semaforo,
                        # An annual agreed attainment (kit import, or typed on the editing page).
                        manual=m.year_manual_attainment,
                        **_rule_kwargs(rules, m, _points(
                            m.year_min_value, m.year_min_coef, year_target, m.year_target_coef,
                            m.year_max_value, m.year_max_coef)),
                    )
                    weight_val, target_val, result_val = m.year_weight, year_target, m.year_result
                    imported_att = m.year_imported_attainment
                    quarter_id, manual_flag = None, m.year_manual_attainment is not None
                    submetrics, sparkline_pts, links = [], [], []
                    manual_val, min_val, max_val = m.year_manual_attainment, m.year_min_value, m.year_max_value
                    result_date = m.year_result_date
                else:
                    mq = qmap.get(quarter)
                    si = _score_input(m, mq, rules)
                    weight_val = mq.weight if mq else None
                    target_val = mq.target_value if mq else None
                    result_val = mq.result_value if mq else None
                    imported_att = mq.imported_attainment if mq else None
                    quarter_id = mq.id if mq else None
                    manual_flag = mq.manual_attainment is not None if mq else False
                    submetrics = _submetrics_for(m, quarter, marks)
                    sparkline_pts = _sparkline_for(loaded, m, year, quarter, qmap)
                    links = _links_for(loaded, m, quarter, mq.target_value if mq else None)
                    manual_val = mq.manual_attainment if mq else None
                    min_val = mq.min_value if mq else None
                    max_val = mq.max_value if mq else None
                    result_date = mq.result_date if mq else None

                if kind != "monitoring":  # Мониторинг is watched, never scored or weighed (the kit's rule)
                    all_inputs.append(si)
                    goal_inputs[g.id].append(si)
                # shown_attainment: a blank, unweighted binary milestone shows "—", not red 0 %
                att = scoring.shown_attainment(si)
                if kind == "monitoring":
                    att = None  # Мониторинг is watched, never scored (the kit's rule)
                elif kind == "correction" and not weight_val and result_val is None and manual_val is None:
                    att = None  # a weightless correction with no fact shows «—», not a red 0 % (R7)
                if scored_as_kit and kind in ("kr", "kpi", "correction") and weight_val is not None and weight_val != 0:
                    rule_lines.append(readiness.metric_rule_line(m, period_key))
                weighted_line = weight_val is not None and weight_val > 0 and kind != "monitoring"
                gaps = readiness.line_gaps(readiness.Line(m, weight_val, target_val, result_val, manual_val,
                                                          result_date), year_row) if weighted_line else []
                # Everything is on the 0–1 attainment scale with 4 decimals (the kit's
                # snapshot precision): the page shows it as a percent with 2 decimals
                # ("95,67 %"), and the color band and off-target flag read the same number.
                att_norm = round4(att)
                computed = scoring.computed_attainment(si) if att is not None else None
                computed_norm = round4(computed)
                raw = scoring.raw_attainment(si) if att is not None else None
                raw_norm = round4(raw)
                row = MetricRow(
                    id=m.id,
                    quarter_id=quarter_id,
                    name=m.name,
                    unit=m.unit,
                    weight=_f(weight_val),
                    target=_f(target_val),
                    result=_f(result_val),
                    attainment=att_norm,
                    attainment_manual=manual_flag,
                    attainment_computed=computed_norm,
                    attainment_raw=raw_norm,
                    attainment_imported=_f(imported_att),
                    attainment_color=scoring.semaforo_color(
                        None if att_norm is None else Decimal(str(att_norm))
                    ),
                    attainment_cap=_f(m.attainment_cap),
                    attainment_floor=_f(m.attainment_floor),
                    year_target=_f(year_target),
                    year_target_mirrors_q4=m.year_target_mirrors_q4,
                    benchmark=m.benchmark,
                    include_in_semaforo=m.include_in_semaforo,
                    has_submetrics=m.has_submetrics,
                    inverted=(m.direction == "lower_better"),
                    is_fy=is_fy,
                    submetrics=submetrics,
                    off_target=att_norm is not None and att_norm <= 0.85,
                    sparkline=sparkline_pts,
                    links=links,
                    methodology=m.methodology,
                    reference_comments=m.reference_comments,
                    kr_type=m.kr_type,
                    start_value=_f(m.start_value),
                    result_date=result_date,
                    kind=kind,
                    min_value=_f(min_val),
                    max_value=_f(max_val),
                    formula=si.formula,
                    missing=gaps,
                    anchor=row_anchor(period_key, m),
                    app_changes=change_log.row_changes(marks, m, mq, is_fy),
                    app_row=change_log.row_look(db, marks, m, row_anchor(period_key, m)),
                    app_sub_removed=gone_subs.get(m.id, []),
                )
                anchors[m.id] = row.anchor
                goal_rows[g.id].append(row)

        gone = change_log.removed_rows(db, marks, quarter, anchors, {g.id: g.name for g in goals}) if marks else {}
        groups: list[ArchGoalGroup] = []
        obj_cap = _rule_dec(rules, "objective_cap") if scored_as_kit else None
        for g in goals:
            rows = goal_rows[g.id]
            is_run = g.name.strip().upper() == scoring.RUN_GOAL
            # The objective's figure: as the kit shows it (render.obj_stats) — the key results that
            # count, under the product's objective cap — for a kit product; else every scored KR.
            # An objective with no key result that counts has no kit figure: it keeps the plain one.
            sub = (scoring.capped(scoring.semaforo_result(goal_inputs[g.id]), obj_cap)
                   if scored_as_kit and not is_run else None)
            if sub is None:
                sub = scoring.subtotal(goal_inputs[g.id])
            g_changes, g_look = change_log.goal_changes(marks, g)
            # Within a goal, order metrics by weight (biggest first); unweighted last. The correction is
            # always the last RUN line, whatever its weight (the report's order).
            rows.sort(key=lambda r: (r.kind == "correction", r.weight is None, -(r.weight or 0.0)))
            groups.append(ArchGoalGroup(
                id=g.id, name=g.name,
                weight=float(scoring.weight_sum(goal_inputs[g.id])),
                subtotal=round4(sub),
                # The objective's own band, for the goal spine. RUN reports "none":
                # Semaforo-O counts its key results individually rather than banding
                # RUN as a whole, so showing a band here would assert a colour the
                # headline distribution never uses.
                semaforo_color=(
                    "none" if is_run
                    else scoring.objective_color(goal_inputs[g.id])
                ),
                metrics=rows,
                description=g.description,
                source_progress=_source_progress(g, quarter),
                kind=GROUP_KIND[group_rank(g.name)],
                app_changes=g_changes, app_row=g_look, app_rows=gone.get(g.id, []),
            ))

        # Display order: the source's order (the query's), but "RUN" is pinned near the
        # bottom and "MONITORING" below RUN (always last). The sort is stable.
        groups.sort(key=lambda grp: group_rank(grp.name))

        # Semaforo-O reads the same key results grouped by objective: Σ objective weight ×
        # objective attainment (each rounded to 2 decimals) / Σ weight. That rounding can move
        # it off Semaforo-KR by a few hundredths, so each figure is shown from its own function.
        named_groups = [(g.name, goal_inputs[g.id]) for g in goals]
        semaforo = scoring.semaforo_result(all_inputs)
        semaforo_obj = scoring.objective_semaforo_result(named_groups)
        unscored_count, unscored_share = scoring.unscored_weight(all_inputs)
        if scored_as_kit:
            # The kit's "Weighted": objectives (under the objective cap) plus RUN lines,
            # the same shared function the static pages score with.
            objectives = [goal_inputs[g.id] for g in goals if g.name.strip().upper() != scoring.RUN_GOAL]
            run_lines = [si for g in goals if g.name.strip().upper() == scoring.RUN_GOAL
                         for si in goal_inputs[g.id]]
            weighted = scoring.objective_weighted_total(
                objectives, run_lines, _rule_dec(rules, "objective_cap")) or Decimal("0")
        else:
            weighted = scoring.weighted_result(all_inputs)
        has_goals = any(goal_rows[g.id] for g in goals)
        if not has_goals:
            weighted = None  # no key results: no figure, not a red 0 %
        v_state, v_label = readiness.period_stage(year_row, period_key, has_goals)
        approval = None
        if kit is not None:
            p = (kit.get("periods") or {}).get(period_key) or {}
            approval = {
                "source": kit["source"],
                "approved": kit["approved"], "plan": kit["plan"], "signed_date": kit["signed_date"],
                "period": {"plan": p.get("plan"), "draft": bool(p.get("draft")),
                           "signed_date": p.get("signed_date"), "stage": p.get("stage"),
                           "results_confirmed": p.get("results_confirmed")},
                "periods": {k: {"plan": v.get("plan"), "draft": bool(v.get("draft"))}
                            for k, v in (kit.get("periods") or {}).items()},
            }
        return DashboardOut(
            product=ProductOut(id=product.id, name=product.name, cpo_name=product.cpo_name),
            year=year, quarter=quarter,
            weighted_result=round4(weighted),
            # the light next to «Взвешенный» (parity №6), banded on the figure as the kit's results page
            weighted_color=scoring.semaforo_color(weighted),
            semaforo_result=round4(semaforo),
            # Headline color follows the weighted distribution of per-metric colors
            # (20% share rule), not the aggregate semáforo value.
            semaforo_color=scoring.overall_semaforo_color(all_inputs),
            semaforo_result_obj=round4(semaforo_obj),
            semaforo_color_obj=scoring.objective_semaforo_color(named_groups),
            # Weighted key results that carry no target: a setup gap, not a result.
            # Surfaced so a score they depress is legible as missing setup.
            unscored_count=unscored_count,
            unscored_weight_share=float(unscored_share),
            weight_sum=float(scoring.weight_sum(all_inputs)),
            weights_valid=scoring.weights_valid(all_inputs),
            groups=groups,
            source=(kit or {}).get("source"),
            approval=approval,
            # the kit's rules in Russian, as the report and Карта say them (no word on a correction: R7)
            # word for word: the cap or floor the workbook sets, its scale points, «свои пороги у N KR»
            rules_note=readiness.rules_note(rules, rule_lines) if scored_as_kit else None,
            grade=scoring.grade(weighted * 100, rules.get("grades")) if scored_as_kit and weighted is not None else None,
            periods_available=available,
            years=years,
            version={"state": v_state, "label": v_label},
            missing_labels={r: readiness.LABELS[r] for r in readiness.COUNT_ROWS},
            app_removed_goals=change_log.removed_goals(marks, gone, {g.id for g in goals}),
        )

    return {q: board(q) for q in quarters}
