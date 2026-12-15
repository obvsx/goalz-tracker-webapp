"""The `--pages` separate files and the scoring every page shares.

    python3 render.py <workbook> --compare P1 P2     → <Product>_<Year>_compare_P1_P2.html
    python3 render.py <workbook> --facts F1          → <Product>_<Year>_facts_F1.html
    python3 render.py <workbook> --compare-latest    → the last two goals versions
    python3 render.py <workbook> --plan P1           → <Product>_<Year>_plan_P1.html
    [--out DIR]   (default: next to the workbook)

Each file is the product page (pages/product.py: the one bar, ЦЕЛИ and РЕЗУЛЬТАТЫ, Russian, versions by
their dates) opened on what its name says: a goals version, a compared pair on the ЦЕЛИ picker, or a
results file's period on РЕЗУЛЬТАТЫ (spec 2026-12-14 "Report pages folded"). It embeds the stylesheet and
needs no server and no network. score_period is the scoring the pages and the snapshot share.
"""
from __future__ import annotations

import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from schema import to_float  # noqa: E402
from shared import load_scoring  # noqa: E402
from workbook import Workbook  # noqa: E402


def display_name(item) -> str:
    """The name, or (for items the source left unnamed) the start of the formula/methodology."""
    return item.get("name") or item.get("formula") or item.get("methodology") or ""


# ---------------------------------------------------------------- the --pages files

def _plan_ids(wb, wb_path, *ids):
    for x in ids:
        if not wb.iteration(x) or wb.iteration(x)["type"] != "plan":
            raise SystemExit("в %s нет такой версии целей: %s" % (os.path.basename(wb_path), x))


def render_plan(wb_path: str, p: str, today=None, siblings=None) -> str:
    """One goals version: the product page on ЦЕЛИ with that version picked alone, every row shown."""
    from pages.product import plan_view, product_views
    wb = Workbook.load(wb_path)
    _plan_ids(wb, wb_path, p)
    return product_views(wb_path, {"plan_%s" % p: plan_view(p)}, today, siblings, wb=wb)["plan_%s" % p]


def render_compare(wb_path: str, a: str, b: str, today=None, siblings=None) -> str:
    """Two goals versions: the product page on ЦЕЛИ with b compared with a, «только изменения» on. The
    picker compares a version with the ones it came from (based_on), so a must be one of them."""
    from pages.common import ancestors
    from pages.product import plan_view, product_views
    if a == b:
        return render_plan(wb_path, b, today, siblings)
    wb = Workbook.load(wb_path)
    _plan_ids(wb, wb_path, a, b)
    if a not in ancestors(wb, b):
        from intake import labels_of
        names = labels_of(wb)
        raise SystemExit("в %s версия «%s» не предшествует версии «%s» (based_on): страница не сравнивает их"
                         % (os.path.basename(wb_path), names.get(a, ""), names.get(b, "")))
    name = "compare_%s_%s" % (a, b)
    return product_views(wb_path, {name: plan_view(b, a)}, today, siblings, wb=wb)[name]


def render_facts(wb_path: str, fact_it: str, today=None, siblings=None) -> str:
    """A results file: the product page on РЕЗУЛЬТАТЫ at the file's period. Results wait for approved
    goals there (stored, not scored, periods greyed), as on goalz.html."""
    from pages.product import facts_view, product_views
    wb = Workbook.load(wb_path)
    it = wb.iteration(fact_it)
    if not it or it["type"] != "fact":
        raise SystemExit("в %s нет такого файла результатов: %s" % (os.path.basename(wb_path), fact_it))
    name = "facts_%s" % fact_it
    return product_views(wb_path, {name: facts_view(wb, fact_it)}, today, siblings, wb=wb)[name]


def pages_of(wb_path: str, iterations, today=None, siblings=None) -> dict:
    """{file name part: page} of every --pages file of a workbook, the product page built once for all:
    plan_P# per goals version (alone), compare_<older>_<newer> per pair the picker can show (the older
    one is an ancestor of the newer, based_on), facts_F# per results file."""
    from pages.common import ancestors
    from pages.product import facts_view, plan_view, product_views
    wb = Workbook.load(wb_path)
    plans = [it["iteration_id"] for it in iterations if it["type"] == "plan"]
    views = {"plan_%s" % p: plan_view(p) for p in plans}
    views.update({"compare_%s_%s" % (a, b): plan_view(b, a) for i, b in enumerate(plans) for a in plans[:i]
                  if a in ancestors(wb, b)})
    views.update({"facts_%s" % it["iteration_id"]: facts_view(wb, it["iteration_id"])
                  for it in iterations if it["type"] != "plan"})
    return product_views(wb_path, views, today, siblings, wb=wb) if views else {}


# ---------------------------------------------------------------- scoring

def in_semaforo(it: dict) -> bool:
    """Items.in_semaforo when filled; otherwise by kind (kr/kpi count, others don't)."""
    v = (it.get("in_semaforo") or "").strip().lower()
    if v in ("yes", "no"):
        return v == "yes" and it.get("kind") in ("kr", "kpi")
    return it.get("kind") in ("kr", "kpi")


def line_in_semaforo(it: dict) -> bool:
    """in_semaforo as score_period counts a line: the корректирующий коэффициент is an ordinary RUN line,
    so it counts like a KPI (R7). The snapshot exports this, so the web app scores the same way."""
    return in_semaforo(dict(it, kind="kpi") if it.get("kind") == "correction" else it)


def kr_type_of(it: dict):
    """Items.kr_type as the scoring engine reads it: metric / binary / kpi, else None."""
    v = (it.get("kr_type") or "").strip().lower()
    return v if v in ("metric", "binary", "kpi") else None


def _num_or_none(x):
    """A workbook number cell as Decimal; a word there ("n/a") scores as empty, never a crash
    (check.py reports it as a finding) — review 2026-12-11 K6."""
    if x in (None, ""):
        return None
    f = to_float(str(x).strip())
    if f is None or f != f or f in (float("inf"), float("-inf")):
        return None
    return Decimal(str(x).strip())


def score_period(wb: Workbook, fact_it: str | None, period: str, *, at_fact: bool = True, latest: bool = False):
    """Everything the facts view shows for one period. Pure data, used by tests too.

    By default the facts are scored against the plan in force when `fact_it` arrived. With
    `at_fact=False` they are scored against today's plan in force (the snapshot and the product
    page); `latest=True` takes the newest plans even when unsigned (draft view). `fact_it=None`
    gives the plan with no facts."""
    S = load_scoring()
    ref, rows = wb.plan_rows_in_force(period, before=fact_it if at_fact else None, latest=latest)
    plan_it = ref.quarter or ref.fy
    rules = wb.rules_for(plan_it, ref.provisional)
    base_it = wb.iteration(ref.fy) if ref.fy else {}
    basis = (base_it or {}).get("weight_basis") or "of_total"
    scale = 100.0 if (base_it or {}).get("weight_scale") == "percent" else 1.0
    facts = wb.facts_in_force(period, upto=fact_it) if fact_it else {}
    D = _num_or_none
    formula = rules.get("formula") or None
    cap, floor = D(rules.get("cap")), D(rules.get("floor"))
    floor_mode = rules.get("floor_mode") or None
    obj_cap = D(rules.get("objective_cap"))
    grades = rules.get("grades") or None

    all_items = wb.items(ref.fy or "") + wb.items(ref.quarter or "")
    order = {r["item_id"]: i for i, r in enumerate(all_items)}
    plan = {i: p for i, (_it, p) in rows.items()}
    facts_ids = set(facts)

    def active(it):  # kr/kpi lines that carry weight in this period, or have a fact
        if it["kind"] not in ("kr", "kpi"):
            return True
        w = to_float(plan[it["item_id"]].get("weight", ""))
        return (w not in (None, 0)) or it["item_id"] in facts_ids
    items = [it for it, _p in rows.values() if active(it)]
    live_parents = {it.get("parent_id") for it in items if it["kind"] == "kr"}
    for o in all_items:  # objectives may have no plan row of their own (of_total forms)
        if o["kind"] == "objective" and o.get("change_kind") != "removed" and o["item_id"] in live_parents \
                and o["item_id"] not in {x["item_id"] for x in items}:
            items.append(o)
    items.sort(key=lambda r: order.get(r["item_id"], 999))
    obj_w = {i: to_float(p.get("weight", "")) for i, (it, p) in rows.items() if it["kind"] == "objective"}
    if period != "FY":  # an objective weighted only on FY lends that weight to its KRs (as weights.py does)
        _fy_ref, fy_rows = wb.plan_rows_in_force("FY", before=fact_it if at_fact else None, latest=latest)
        for i, (it, p) in fy_rows.items():
            if it["kind"] == "objective" and obj_w.get(i) is None:
                obj_w[i] = to_float(p.get("weight", ""))

    def eff_weight(it):
        w = to_float(plan[it["item_id"]].get("weight", ""))
        if w is None:
            return None
        if it["kind"] == "kr" and basis in ("within_objective", "mixed"):
            ow = obj_w.get(it.get("parent_id"))
            if ow is None:
                return None
            w = ow * w / scale
        # float noise off (30 × 40 / 300 = 4.000000000000001): an objective's weight must not tip a
        # rounded attainment or total (2 decimals) over a ,xx5 line
        return round(w * (100.0 / scale), 9)

    # the корректирующий коэффициент is an ordinary RUN line scored by its own weight (ruling R7):
    # weight 0 or none → no effect on the total; never a multiplier
    SCORED = ("kr", "kpi", "correction")
    out_rows = []
    for it in items:
        if it["kind"] == "objective":
            continue
        p = plan[it["item_id"]]
        f = facts.get(it["item_id"], {})
        w = eff_weight(it)
        pts = ((D(p.get("min_value")), D(p.get("min_coef"))), (D(p.get("target_value")), D(p.get("target_coef"))),
               (D(p.get("max_value")), D(p.get("max_coef"))))
        # the item's own KR type picks its formula, as the web app does (scoring.formula_for)
        it_formula, pts = S.formula_for(kr_type_of(it), formula, pts)
        agreed = D(f.get("agreed_attainment"))
        m = S.MetricScoreInput(
            weight=D(w) if w is not None and it["kind"] in SCORED else None,
            target=D(p.get("target_value")), result=D(f.get("fact_value")),
            direction=it.get("direction") if it.get("direction") in ("higher_better", "lower_better") else "higher_better",
            cap=D(it.get("threshold_max")) if it.get("threshold_max") else cap,
            floor=D(it.get("threshold_min")) if it.get("threshold_min") else floor,
            include_in_semaforo=line_in_semaforo(it),
            manual=(agreed / 100) if agreed is not None else None,
            formula=it_formula, floor_mode=floor_mode, points=pts)
        att = S.shown_attainment(m) if f.get("fact_value") not in (None, "") or it["kind"] in SCORED else None
        if it["kind"] == "monitoring":
            att = None
        elif it["kind"] == "correction" and not w and f.get("fact_value") in (None, "") \
                and not (f.get("agreed_attainment") or "").strip():
            att = None  # a weightless correction with no fact is shown as «—», not as a red 0 %
        out_rows.append({"item": it, "plan": p, "fact": f, "weight": w, "input": m, "att": att,
                         "raw": S.raw_attainment(m) if att is not None else None,
                         "agreed": agreed is not None and it["kind"] in SCORED,
                         "agreed_reason": f.get("agreed_reason", "") or ""})

    scored = [r for r in out_rows if r["item"]["kind"] in SCORED and r["weight"] not in (None, 0)]
    run = [r["input"] for r in scored if r["item"]["kind"] in ("kpi", "correction")]  # RUN: KPI lines, the correction last
    inputs = [r["input"] for r in scored]
    # objectives
    groups = []
    for oid in [it["item_id"] for it in items if it["kind"] == "objective"]:
        mem = [r for r in scored if r["item"].get("parent_id") == oid]
        groups.append((oid, mem))
    obj_stats = {}
    for oid, mem in groups:
        ins = [r["input"] for r in mem]
        wsum = sum((x.weight for x in S.semaforo_inputs(ins)), Decimal(0))
        sub = S.semaforo_result(ins)
        obj_stats[oid] = {"weight": wsum if ins else None, "subtotal": S.capped(sub, obj_cap),
                          "color": S.objective_color(ins)}
    # total: objectives (capped) + kpi lines, by weight — the shared engine's rule
    total = S.objective_weighted_total([[r["input"] for r in mem] for _oid, mem in groups],
                                       run, obj_cap)
    # Settings.correction_applies (older workbooks) may still be set; it is ignored: the total is never
    # multiplied (R7), so the final result is the total
    final = total
    sema_groups = [(oid, [r["input"] for r in mem]) for oid, mem in groups]
    sema_groups.append(("RUN", run))
    return {
        "ref": ref, "plan_iteration": plan_it, "rules": rules, "rows": out_rows, "objectives": obj_stats,
        "items": {r["item_id"]: r for r in items},
        "total": total, "final": final,
        "grade": S.grade(final * 100 if final is not None else None, grades),
        "weight_sum": sum((x.weight for x in inputs), Decimal(0)),
        "sema_kr": S.semaforo_result(inputs), "sema_kr_color": S.overall_semaforo_color(inputs),
        "sema_obj": S.objective_semaforo_result(sema_groups), "sema_obj_color": S.objective_semaforo_color(sema_groups),
        "unscored": S.unscored_weight(inputs), "defaults": not rules,
        # results entered for the weighted lines: (entered, expected); missing ones score 0 %
        "entered": (sum(1 for r in scored if (r["fact"].get("fact_value") or "").strip()
                        or (r["fact"].get("agreed_attainment") or "").strip()), len(scored)),
    }


# ---------------------------------------------------------------- cli

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 2
    wb_path = argv.pop(0)
    out_dir = os.path.dirname(os.path.abspath(wb_path))
    if "--out" in argv:
        i = argv.index("--out")
        out_dir = argv[i + 1]
        del argv[i:i + 2]
    if argv[:1] == ["--compare-latest"]:
        plans = [r["iteration_id"] for r in Workbook.load(wb_path).plan_iterations()]
        if len(plans) < 2:
            print("need two plan iterations to compare (have %s)" % (", ".join(plans) or "none"))
            return 1
        argv = ["--compare", plans[-2], plans[-1]]
    if argv[:1] == ["--compare"] and len(argv) == 3:
        a, b = argv[1].upper(), argv[2].upper()
        text = render_compare(wb_path, a, b)
        name = "compare_%s_%s.html" % (a, b)
    elif argv[:1] == ["--plan"] and len(argv) == 2:
        p = argv[1].upper()
        text = render_plan(wb_path, p)
        name = "plan_%s.html" % p
    elif argv[:1] == ["--facts"] and len(argv) == 2:
        f = argv[1].upper()
        text = render_facts(wb_path, f)
        name = "facts_%s.html" % f
    else:
        print(__doc__)
        return 2
    os.makedirs(out_dir, exist_ok=True)
    # the same names goalz.py gives these pages: <Product>_<Year>_compare_P1_P2.html …
    path = os.path.join(out_dir, "%s_%s" % (os.path.splitext(os.path.basename(wb_path))[0], name))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    print("wrote %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
