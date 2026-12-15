"""Карта продуктов: one row per product for the year and period picked in the bar.

Each row: the goals light («Цели <год>»), the results light of the period («Результаты <период>»),
the stage («утверждены 16.02.2026» / «черновик от 10.07.2026» / «нет целей»), the worst gap of the
period («Чего не хватает»), the periods the goals have and the readiness checklist (app/readiness.py,
the kit's rows). All words are Russian; no version codes.

Lights: state ok / partial / missing / none (✓ ◐ ✗ ○), plus the old colour ("green" done, "red"
started but incomplete, "grey" nothing there yet). FY is judged on the year's own fields, as the app
scores FY.

An imported year (kit or goals-system export) records its approval; goals typed in the app count as
approved (R11). The goals light is ✓ only when approved and the weights and targets hold, so it never
contradicts «Этап».
"""
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import readiness as R
from app.db import get_session
from app.models import ArchGoal, Metric, Product, ProductYear

router = APIRouter(prefix="/api")


def _today() -> date:
    return date.today()


def last_closed_period(today: date, year: int) -> int:
    """The last quarter of `year` that has ended by `today` (1 before the first one ends), as the kit."""
    if today.year > year:
        return 4
    if today.year < year:
        return 1
    return max(1, (today.month - 1) // 3)


def results_due(year: int, quarter: int, due_days: int | None) -> date | None:
    """The same rule as the kit: period end (FY: 31.12) + the workbook's results_due_days (0 when not stated)."""
    if quarter not in (0, 1, 2, 3, 4):
        return None
    return R.results_due(year, R.period_key(quarter), due_days)


_LIGHT_OF_STATE = {"ok": "green", "partial": "red", "missing": "red", "none": "grey"}


def _with_light(light: dict) -> dict:
    light.setdefault("light", _LIGHT_OF_STATE.get(light["state"], "grey"))
    return light


def results_light(metrics: list[Metric], quarter: int, due: date | None = None,
                  today: date | None = None) -> dict:
    """Every weighted key result of the period has a result; quarter 0 is FY (the year's own fields)."""
    period = R.period_key(quarter)
    return _with_light(R.results_light(R.lines(metrics, period), period, due, today))


def goals_light(metrics: list[Metric], year_row: ProductYear | None = None, goals: list[ArchGoal] = (),
                year: int | None = None) -> dict:
    """The year's goals light: the approval and the weights and targets of every period."""
    if not metrics and not goals:
        return _with_light({"state": "none", "note": "нет целей"})
    y = year if year is not None else ((metrics[0].year if metrics else goals[0].year) or _today().year)
    table = R.checklist(y, metrics, list(goals), year_row, _today())
    label = R.stage(year_row, True)[1]
    return _with_light(R.goals_light(table, R.plan_periods(metrics), year_row, label,
                                     0 if metrics else _objectives(goals)))


def _objectives(goals) -> int:
    return sum(1 for g in goals if g.name.strip().upper() not in R.NOT_OBJECTIVES) or len(goals)


def _has_goals(db: Session, year: int) -> bool:
    return db.scalar(select(Metric.id).where(Metric.year == year).limit(1)) is not None or \
        db.scalar(select(ProductYear.id).where(ProductYear.year == year).limit(1)) is not None


def default_goals_year(db: Session, today: date) -> int:
    """Next year's goals once any exist (metrics or a kit import); until then this year's, so a
    just-imported approval of the current year shows on the home page (B22)."""
    nxt = today.year + 1
    return nxt if _has_goals(db, nxt) else today.year


def opening_year(db: Session, today: date) -> int:
    """The year Карта продуктов opens on: the B22 year, or, while no year from this one on has
    goals yet (January, or a demo seeded last year), the latest year that has them."""
    year = default_goals_year(db, today)
    if _has_goals(db, year):
        return year
    earlier = max((y for model in (Metric, ProductYear)
                   for y in db.scalars(select(model.year).where(model.year < year).distinct())),
                  default=None)
    return earlier if earlier is not None else year


@router.get("/status")
def get_status(year: int | None = Query(None, ge=1900, le=2999),
               quarter: int | None = Query(None, ge=0, le=4),
               goals_year: int | None = Query(None, ge=1900, le=2999),
               db: Session = Depends(get_session)):
    today = _today()
    picked = year is not None and quarter is not None
    if not picked:
        # Карта продуктов opens on the B22 year (next year once it has goals) and its last closed quarter
        year = opening_year(db, today)
        quarter = last_closed_period(today, year)
        goals_year = goals_year if goals_year is not None else year
    if goals_year is None:
        # A period picked without a goals year judges the goals of its own year (or the next
        # year's once they exist), not the goals of today's year. The page sends its year.
        goals_year = default_goals_year(db, date(year, 1, 1))
    period = R.period_key(quarter)

    metrics = db.scalars(
        select(Metric).where(Metric.year.in_({year, goals_year}))
        .options(selectinload(Metric.quarters))
    ).all()
    by_key: dict[tuple[int, int], list[Metric]] = {}
    for m in metrics:
        by_key.setdefault((m.product_id, m.year), []).append(m)
    goals_by_key: dict[tuple[int, int], list[ArchGoal]] = {}
    for g in db.scalars(select(ArchGoal).where(ArchGoal.year.in_({year, goals_year}))
                        .order_by(ArchGoal.sort_order, ArchGoal.id)):
        goals_by_key.setdefault((g.product_id, g.year), []).append(g)

    products = db.scalars(select(Product).order_by(Product.sort_order, Product.name)).all()
    year_rows = {(r.product_id, r.year): r for r in db.scalars(
        select(ProductYear).where(ProductYear.year.in_({year, goals_year})))}

    from app.dashboard import goal_years, periods_available
    years = set().union(*goal_years(db).values(), {year})

    def row(p: Product) -> dict:
        ms, gs = by_key.get((p.id, year), []), goals_by_key.get((p.id, year), [])
        yr = year_rows.get((p.id, year))
        table = R.checklist(year, ms, gs, yr, today)
        st, label = R.stage(yr, bool(ms or gs))
        due = results_due(year, quarter, yr.results_due_days if yr is not None else None)
        if st == "none":
            missing, missing_state, missing_href = "цели %d не загружены" % year, "none", None
        else:
            w = R.worst(table, period)
            if w is None:
                missing, missing_state, missing_href = "ничего", "ok", None
            else:
                r, cell = w
                missing, missing_state = "%s: %s" % (R.SHORT[r], cell.text), cell.state
                missing_href = R.href(p.id, year, r, period, cell)
        g_ms = by_key.get((p.id, goals_year), [])
        g_yr = year_rows.get((p.id, goals_year))
        if goals_year == year:
            goals = _with_light({"state": "none", "note": "нет целей"} if st == "none" else
                                R.goals_light(table, R.plan_periods(ms), yr, label,
                                              0 if ms else _objectives(gs)))
        else:
            goals = goals_light(g_ms, g_yr, goals_by_key.get((p.id, goals_year), []), goals_year)
        return {
            "id": p.id,
            "name": p.name,
            "cpo_name": p.cpo_name,
            "results": results_light(ms, quarter, due, today),
            "goals": goals,
            "stage": st,
            "stage_label": label,
            "missing": missing,
            "missing_state": missing_state,
            "missing_href": missing_href,
            "has_gap": missing_state != "ok",
            # the same helper as /api/dashboard (R2): the periods the goals version names
            "periods_available": periods_available(db, p.id, year, {"periods": R.year_periods(yr)}),
            "checklist": R.as_json(table, p.id, year),
        }

    return {
        "year": year,
        "quarter": quarter,
        "period": period,
        "goals_year": goals_year,
        "years": sorted(years),
        "results_label": "Результаты %s" % period,
        "goals_label": "Цели %d" % goals_year,
        "products": [row(p) for p in products],
    }
