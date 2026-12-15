"""The app's change log and its «изменено в приложении <дата>, было <значение>» marks (one-map Task 12).

Every edit made in the app writes one `ChangeLog` row per changed field: product-year, item (entity +
id), field (the column name), the value before and after as canonical text, and when. Successive
edits of one value each write a row; the mark reads them together:

- **было** is the value before the *first* app edit since the product-year's last import (the first
  row's old value), so it names the imported, approved value however many times it was edited since;
  **стало** and the date are the latest edit's.
- A mark clears when the value equals that imported value again, or when an import replaces it:
  an import runs inside `import_writes()`, which notes every field the import sets on an existing
  item (and the items it adds), and `clear_written` then clears only those keys — app edits to values
  the file did not touch keep their marks. Clearing never deletes: the rows get `cleared_at` (the
  history stays) and `active_marks` reads only the uncleared ones. `clear(..., keys=, keep=)` is the
  same by explicit keys (the re-import review, Task 13, passes the values the owner keeps as `keep`,
  and must not write them).
- Whole items: a KR or objective added in the app is a «created» row (field "created", new = its
  name); one deleted is a «deleted» row (field "deleted", old = a JSON snapshot of what it showed); a
  KR moved to another objective is an "arch_goal_id" value change. Added then deleted marks nothing.
  An import clears a «created» mark when the file contains that item (it has it now), a «deleted»
  one when the file contains an item of that kind with the same name (it brings it back; the
  re-import review asks first, Task 13 / R15).
- **Hand-typed goals** (no import, so no ProductYear row; they count as approved, R11): nothing to
  compare an app value with, so a value marks only once it had an earlier value («было» = the first
  value it had); whole-row looks are symmetric (R14): a KR added or deleted by hand is neither a NEW
  nor a «удалена» row. A KR added by hand to an *imported* product-year is a NEW row, one deleted is a
  «удалена» row, and a value typed where the import had none marks «было —».

`active_marks(db, product_id, year)` is the one reading of the log: the product page, Правка значений
and the re-import review (Task 13) all use it."""
from __future__ import annotations

import json
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field as dc_field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session

from app.models import (
    ArchGoal, ChangeLog, Metric, MetricHistoryPoint, MetricLink, MetricQuarter, ProductYear, SubMetric,
    SubMetricQuarter,
)

CREATED, DELETED = "created", "deleted"

# entity name per model (Product is not per year: renaming it carries no mark)
ENTITY = {Metric: "metric", MetricQuarter: "quarter", ArchGoal: "arch_goal", SubMetric: "submetric",
          SubMetricQuarter: "submetric_quarter", MetricHistoryPoint: "history_point", MetricLink: "link"}
MODEL = {v: k for k, v in ENTITY.items()}
# columns that say where an item sits, not what it says: never marked (a move is arch_goal_id)
_PLACE = {"id", "product_id", "year", "metric_id", "sub_metric_id", "quarter", "sort_order"}


@dataclass(frozen=True)
class Mark:
    """One value (or whole item) that differs from its imported one."""
    entity: str
    entity_id: int
    field: str
    old: str | None          # the value before the first app edit since the import (JSON for "deleted")
    new: str | None          # the value now
    changed_at: str          # the latest edit, ISO

    @property
    def date(self) -> str:
        """ДД.ММ.ГГГГ of the latest edit."""
        y, m, d = self.changed_at[:10].split("-")
        return f"{d}.{m}.{y}"

    def out(self) -> dict:
        return {"old": self.old, "new": self.new, "date": self.date, "changed_at": self.changed_at}


def canon(value) -> str | None:
    """A value as the log stores it: numbers without trailing zeros (Decimal("60.0000") == 60 → "60"),
    booleans "true" / "false", text stripped; empty → None. Equal values have equal text."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (float, Decimal)):
        try:
            d = Decimal(str(value)).normalize()
        except InvalidOperation:
            return str(value)
        return "0" if d == 0 else format(d, "f")
    s = str(value).strip()
    return s or None


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def record(db: Session, *, product_id: int, year: int, entity: str, entity_id: int, field: str,
           old, new) -> ChangeLog | None:
    """Log one edit (added to the session; the caller commits). Nothing when the value is unchanged."""
    o, n = canon(old), canon(new)
    if o == n and field not in (CREATED, DELETED):
        return None
    row = ChangeLog(product_id=product_id, year=year, entity=entity, entity_id=entity_id, field=field,
                    old_value=o, new_value=n, changed_at=_now())
    db.add(row)
    return row


# ---------------------------------------------------------------- helpers for the edit endpoints


def scope(db: Session, obj) -> tuple[int, int] | None:
    """(product_id, year) an item belongs to; None for items outside a product-year (Product)."""
    if isinstance(obj, (Metric, ArchGoal)):
        return obj.product_id, obj.year
    metric = None
    if isinstance(obj, (MetricQuarter, MetricHistoryPoint)):
        metric = db.get(Metric, obj.metric_id)
    elif isinstance(obj, SubMetric):
        metric = db.get(Metric, obj.metric_id)
    elif isinstance(obj, SubMetricQuarter):
        sub = db.get(SubMetric, obj.sub_metric_id)
        metric = sub and db.get(Metric, sub.metric_id)
    elif isinstance(obj, MetricLink):
        metric = db.get(Metric, obj.metric_a_id)
    return (metric.product_id, metric.year) if metric is not None else None


def _fields(obj) -> list[str]:
    return [a.key for a in inspect(type(obj)).column_attrs if a.key not in _PLACE]


def snapshot(obj) -> dict:
    """The item's markable fields as the log writes them (take it before an edit)."""
    return {f: canon(getattr(obj, f)) for f in _fields(obj)}


def record_changes(db: Session, obj, before: dict) -> None:
    """Log every field of `obj` that differs from `before` (a snapshot taken before the edit)."""
    where = scope(db, obj)
    if where is None or type(obj) not in ENTITY:
        return
    after = snapshot(obj)
    for f, old in before.items():
        if after.get(f) != old:
            record(db, product_id=where[0], year=where[1], entity=ENTITY[type(obj)], entity_id=obj.id,
                   field=f, old=old, new=after.get(f))


def record_created(db: Session, obj) -> None:
    """An item added in the app (flushed, so it has its id). Whole KRs / objectives / sub-metrics are
    one «created» row; a period row (quarter) logs the values it was created with."""
    where = scope(db, obj)
    if where is None or type(obj) not in ENTITY:
        return
    entity = ENTITY[type(obj)]
    if isinstance(obj, (MetricQuarter, SubMetricQuarter)):
        for f, v in snapshot(obj).items():
            if v is not None:
                record(db, product_id=where[0], year=where[1], entity=entity, entity_id=obj.id, field=f,
                       old=None, new=v)
        return
    record(db, product_id=where[0], year=where[1], entity=entity, entity_id=obj.id, field=CREATED,
           old=None, new=getattr(obj, "name", None) or entity)


def _metric_snapshot(db: Session, m: Metric) -> str:
    goal = db.get(ArchGoal, m.arch_goal_id)
    quarters = {str(q.quarter): {"weight": canon(q.weight), "target_value": canon(q.target_value),
                                 "result_value": canon(q.result_value)}
                for q in db.scalars(select(MetricQuarter).where(MetricQuarter.metric_id == m.id))}
    return json.dumps({"name": m.name, "unit": m.unit, "goal_id": m.arch_goal_id,
                       "goal": goal.name if goal else None, "year_weight": canon(m.year_weight),
                       "year_target": canon(m.year_target), "quarters": quarters}, ensure_ascii=False)


def record_deleted(db: Session, obj) -> None:
    """An item about to be deleted in the app: a «deleted» row with a snapshot of what it showed (an
    objective also logs each of its KRs, which go with it); a period row logs its values going."""
    where = scope(db, obj)
    if where is None or type(obj) not in ENTITY:
        return
    entity = ENTITY[type(obj)]
    if isinstance(obj, (MetricQuarter, SubMetricQuarter)):
        for f, v in snapshot(obj).items():
            if v is not None:
                record(db, product_id=where[0], year=where[1], entity=entity, entity_id=obj.id, field=f,
                       old=v, new=None)
        return
    if isinstance(obj, ArchGoal):
        for m in db.scalars(select(Metric).where(Metric.arch_goal_id == obj.id)):
            record_deleted(db, m)
        old = json.dumps({"name": obj.name}, ensure_ascii=False)
    elif isinstance(obj, Metric):
        old = _metric_snapshot(db, obj)
    elif isinstance(obj, SubMetric):
        old = json.dumps({"name": obj.name, "metric_id": obj.metric_id}, ensure_ascii=False)
    else:
        old = json.dumps({"name": getattr(obj, "name", None)}, ensure_ascii=False)
    record(db, product_id=where[0], year=where[1], entity=entity, entity_id=obj.id, field=DELETED,
           old=old, new=None)


# ---------------------------------------------------------------- an import replaces values


@dataclass
class Written:
    """What an import set: (entity, id, field) on items that existed, and the KRs / objectives the
    file itself contains (`note_contained`) — an item the import only touched (a KR the file lacks
    losing its weight) is not one the file brings."""
    keys: set = dc_field(default_factory=set)
    contained: list = dc_field(default_factory=list)
    _seen: set = dc_field(default_factory=set)  # id() of each object in `contained`

    def contained_ids(self) -> set[tuple[str, int]]:
        return {(ENTITY[type(o)], o.id) for o in self.contained if o.id is not None}

    def contained_names(self) -> set[tuple[str, str]]:
        return {(ENTITY[type(o)], (o.name or "").strip().casefold()) for o in self.contained}


_writes: ContextVar[Written | None] = ContextVar("change_log_import_writes", default=None)


@contextmanager
def import_writes():
    """Run an import inside this: every column it sets on a tracked item is noted (ORM set events)."""
    w = Written()
    token = _writes.set(w)
    try:
        yield w
    finally:
        _writes.reset(token)


def note_contained(obj) -> None:
    """The import path says: the file contains this KR / objective (inside import_writes)."""
    w = _writes.get()
    if w is not None and id(obj) not in w._seen:
        w._seen.add(id(obj))
        w.contained.append(obj)


def _on_set(target, value, oldvalue, initiator):
    w = _writes.get()
    if w is None:
        return
    entity = ENTITY.get(type(target))
    if entity is None:
        return
    identity = inspect(target).identity
    if identity is not None:
        w.keys.add((entity, identity[0], initiator.key))


for _model in ENTITY:
    for _attr in inspect(_model).column_attrs:
        event.listen(getattr(_model, _attr.key), "set", _on_set)


def _active_rows(db: Session, product_id: int, year: int) -> list[ChangeLog]:
    return db.scalars(select(ChangeLog).where(ChangeLog.product_id == product_id, ChangeLog.year == year,
                                              ChangeLog.cleared_at.is_(None))
                      .order_by(ChangeLog.id)).all()


def clear(db: Session, product_id: int, year: int, keys=None, keep=()) -> int:
    """Clear the marks of `keys` ((entity, id, field); None = every key of the product-year) except
    those in `keep`: their rows get cleared_at, nothing is deleted. The caller commits. Returns the
    number of keys cleared."""
    keep = set(keep)
    now, done = _now(), set()
    for r in _active_rows(db, product_id, year):
        key = (r.entity, r.entity_id, r.field)
        if key in keep or (keys is not None and key not in keys):
            continue
        r.cleared_at = now
        done.add(key)
    return len(done)


def clear_written(db: Session, product_id: int, year: int, written: Written, keep=()) -> int:
    """After an import (flushed): clear the marks of what it replaced — each value it wrote, a
    «created» item it wrote, a «deleted» item it brought back (same kind and name). Marks on values
    the file did not touch stay."""
    db.flush()
    contained = written.contained_ids()
    keys = set(brought_back(db, product_id, year, written))
    for r in _active_rows(db, product_id, year):
        key = (r.entity, r.entity_id, r.field)
        if r.field == CREATED:
            hit = (r.entity, r.entity_id) in contained
        elif r.field == DELETED:
            hit = False  # brought_back above
        else:
            hit = key in written.keys
        if hit:
            keys.add(key)
    return clear(db, product_id, year, keys=keys, keep=keep) if keys else 0


def deleted_name(old_value: str | None) -> str:
    return (json.loads(old_value or "{}").get("name") or "").strip().casefold()


def brought_back(db: Session, product_id: int, year: int, written: Written) -> list[tuple[str, int, str]]:
    """The «deleted» marks whose item the file brings back: it contains an item of that kind and
    name (flushed)."""
    names = written.contained_names()
    return [(r.entity, r.entity_id, r.field) for r in _active_rows(db, product_id, year)
            if r.field == DELETED and (r.entity, deleted_name(r.old_value)) in names]


# ---------------------------------------------------------------- reading the marks


def imported(db: Session, product_id: int, year: int) -> bool:
    """Was the product-year imported (a file's goals) rather than typed in the app (R11)?"""
    return db.scalar(select(ProductYear.id).where(ProductYear.product_id == product_id,
                                                  ProductYear.year == year)) is not None


def _existing(db: Session, keys) -> set[tuple[str, int]]:
    by_entity = defaultdict(set)
    for e, i in keys:
        by_entity[e].add(i)
    out = set()
    for e, ids in by_entity.items():
        model = MODEL.get(e)
        if model is not None:
            out |= {(e, i) for i in db.scalars(select(model.id).where(model.id.in_(ids)))}
    return out


def active_marks(db: Session, product_id: int, year: int) -> dict[tuple[str, int, str], Mark]:
    """Every value (and whole item) of the product-year that differs from its imported one, keyed by
    (entity, entity_id, field). Values of items that no longer exist are left out (their «deleted»
    mark stands for them)."""
    rows = _active_rows(db, product_id, year)  # in the order written (ids), never cleared ones
    if not rows:
        return {}
    was_imported = imported(db, product_id, year)
    by_key: dict[tuple[str, int, str], list[ChangeLog]] = defaultdict(list)
    for r in rows:
        by_key[(r.entity, r.entity_id, r.field)].append(r)
    created = {(e, i) for e, i, f in by_key if f == CREATED}
    deleted = {(e, i) for e, i, f in by_key if f == DELETED}
    alive = _existing(db, {(e, i) for e, i, f in by_key if f != DELETED})
    marks: dict[tuple[str, int, str], Mark] = {}
    for key, rs in by_key.items():
        e, i, f = key
        last = rs[-1]
        if f == CREATED:
            if was_imported and (e, i) not in deleted and (e, i) in alive:
                marks[key] = Mark(e, i, f, None, last.new_value, last.changed_at)
        elif f == DELETED:
            # R14: hand-typed goals have no imported reference — no «удалена» row, as no NEW one
            if was_imported and (e, i) not in created:
                marks[key] = Mark(e, i, f, rs[0].old_value, None, last.changed_at)
        elif (e, i) in alive:
            if was_imported:
                base = rs[0].old_value
            else:  # hand-typed: the first value it had
                earlier = [r.old_value for r in rs if r.old_value is not None]
                if not earlier:
                    continue
                base = earlier[0]
            if base != last.new_value:
                marks[key] = Mark(e, i, f, base, last.new_value, last.changed_at)
    return marks


# ---------------------------------------------------------------- the product page's reading

# display key -> (entity, column) of a key result's line, per period kind
_QUARTER_FIELDS = {"weight": "weight", "target": "target_value", "result": "result_value",
                   "attainment": "manual_attainment"}
_YEAR_FIELDS = {"weight": "year_weight", "target": "year_target", "result": "year_result",
                "attainment": "year_manual_attainment"}
_METRIC_FIELDS = {"year_target": "year_target", "name": "name", "unit": "unit", "methodology": "methodology",
                  "reference_comments": "reference_comments", "benchmark": "benchmark",
                  "include_in_semaforo": "include_in_semaforo", "inverted": "direction",
                  "has_submetrics": "has_submetrics", "attainment_cap": "attainment_cap",
                  "attainment_floor": "attainment_floor"}


def row_changes(marks: dict, m: Metric, mq: MetricQuarter | None, fy: bool) -> dict[str, dict]:
    """A line's marks by the page's field names (weight, target, result, attainment, year_target,
    name, methodology, benchmark …) for the shown period. A NEW line carries none: the row is new."""
    if ("metric", m.id, CREATED) in marks:
        return {}
    out = {}
    for key, col in _METRIC_FIELDS.items():
        mk = marks.get(("metric", m.id, col))
        if mk:
            out[key] = mk.out()
    for key, col in (_YEAR_FIELDS if fy else _QUARTER_FIELDS).items():
        mk = marks.get(("metric", m.id, col)) if fy else (mq and marks.get(("quarter", mq.id, col)))
        if mk:
            out[key] = mk.out()
    return out


def row_look(db: Session, marks: dict, m: Metric, anchor: str) -> dict | None:
    """The whole-row look of a line: NEW (added in the app) or moved here from another objective."""
    mk = marks.get(("metric", m.id, CREATED))
    if mk:
        return {"look": "new", "date": mk.date}
    mv = marks.get(("metric", m.id, "arch_goal_id"))
    if mv and mv.old:
        goal = db.get(ArchGoal, int(mv.old))
        return {"look": "moved-to", "date": mv.date, "from_goal": goal.name if goal else None,
                "from_anchor": "from-" + anchor}
    return None


def _num(v) -> float | None:
    return None if v is None else float(v)


def removed_rows(db: Session, marks: dict, quarter: int, anchors: dict[int, str],
                 goal_names: dict[int, str]) -> dict[int, list[dict]]:
    """The rows that are gone from their objective, by that objective's id: KRs deleted in the app
    (look "removed", their snapshot's values for the period) and KRs moved away ("moved-from", linking
    to the new place). `anchors` / `goal_names`: the shown lines' anchors and the objectives' names."""
    out: dict[int, list[dict]] = defaultdict(list)
    for (e, i, f), mk in marks.items():
        if e != "metric":
            continue
        if f == DELETED:
            snap = json.loads(mk.old or "{}")
            per = (snap.get("quarters") or {}).get(str(quarter)) or {}
            weight = snap.get("year_weight") if quarter == 0 else per.get("weight")
            target = snap.get("year_target") if quarter == 0 else per.get("target_value")
            out[snap.get("goal_id") or 0].append({
                "look": "removed", "id": i, "name": snap.get("name") or "", "unit": snap.get("unit"),
                "weight": _num(weight), "target": _num(target), "year_target": _num(snap.get("year_target")),
                "date": mk.date, "goal": snap.get("goal")})
        elif f == "arch_goal_id" and mk.old and i in anchors:
            m = db.get(Metric, i)
            out[int(mk.old)].append({
                "look": "moved-from", "id": i, "name": m.name, "unit": m.unit, "date": mk.date,
                "anchor": "from-" + anchors[i], "to_anchor": anchors[i],
                "to_goal": goal_names.get(m.arch_goal_id)})
    return out


def goal_changes(marks: dict, g: ArchGoal) -> tuple[dict, dict | None]:
    """An objective's marks: its name's, and its row look when it was added in the app."""
    changes = {}
    mk = marks.get(("arch_goal", g.id, "name"))
    if mk:
        changes["name"] = mk.out()
    new = marks.get(("arch_goal", g.id, CREATED))
    return changes, ({"look": "new", "date": new.date} if new else None)


def removed_goals(marks: dict, rows_by_goal: dict[int, list[dict]], live_goals: set[int]) -> list[dict]:
    """Objectives gone from the product-year, each with its removed KRs."""
    out = []
    goal_marks = {i: mk for (e, i, f), mk in marks.items() if e == "arch_goal" and f == DELETED}
    for gid in sorted(set(rows_by_goal) | set(goal_marks)):
        if gid in live_goals:
            continue
        rows = rows_by_goal.get(gid, [])
        mk = goal_marks.get(gid)
        name = json.loads(mk.old or "{}").get("name") if mk else next((r.get("goal") for r in rows), None)
        date = mk.date if mk else (rows[0]["date"] if rows else "")
        out.append({"id": gid, "name": name or "", "date": date, "rows": rows})
    return out


def sub_changes(marks: dict, s: SubMetric, sq: SubMetricQuarter | None) -> tuple[dict, dict | None]:
    """A sub-metric line's marks (name, and the period's value / target), or its look when added in
    the app ({"look": "new", "date"}, no value marks). A sub-metric of a NEW KR carries none."""
    if ("metric", s.metric_id, CREATED) in marks:
        return {}, None
    new = marks.get(("submetric", s.id, CREATED))
    if new:  # a NEW row carries no per-value marks
        return {}, {"look": "new", "date": new.date}
    changes = {}
    mk = marks.get(("submetric", s.id, "name"))
    if mk:
        changes["name"] = mk.out()
    for col in ("value", "target"):
        mk = sq is not None and marks.get(("submetric_quarter", sq.id, col))
        if mk:
            changes[col] = mk.out()
    return changes, None


def removed_subs(marks: dict) -> dict[int, list[dict]]:
    """Sub-metrics deleted in the app, by their KR's id: [{"id", "name", "date"}]."""
    out: dict[int, list[dict]] = defaultdict(list)
    for (e, i, f), mk in marks.items():
        if e == "submetric" and f == DELETED:
            snap = json.loads(mk.old or "{}")
            if snap.get("metric_id"):
                out[snap["metric_id"]].append({"id": i, "name": snap.get("name") or "", "date": mk.date})
    return out
