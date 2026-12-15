"""Import an exported goal/KR file into Goalz-tracker data.

Three steps, all driven from the browser, which holds the parsed payload between
them (the same stateless shape /evaluate uses):

    analyze  — multipart upload -> books, with a suggested product per book
    preview  — books + decisions -> per-book diff. Reads only.
    apply    — books + decisions -> writes, and reports what it wrote.

The module is named import_data because `import` is a keyword.

Write rules, in one place:

* Upsert only. Nothing is ever deleted, and a metric the file omits is left
  exactly as it is (the diff reports it as an orphan so the omission is visible).
* A blank value in the file never overwrites a value in the database, so
  hand-written methodology, benchmarks and manual overrides survive a re-import.
* An existing product is never renamed. Its name and CPO came from a human; the
  file only supplies goals, metrics and values.
* A goal workbook itself (`<Product>_<Year>.xlsx` with the kit's sheets) is turned into
  its snapshot by the kit (app/kit_workbook.py, `export --draft`), then imported as one.
* A goal workbook (kit) snapshot (`*.snapshot.json`) takes the same three steps
  through app/snapshot_import.py: it matches by the kit's item id, re-points
  moved items, stores the year's approval and scoring rules, and is authoritative
  for the plan of the periods it covers. A draft needs `accept_draft`.
* A value changed in the app (a change-log mark) is the owner's call: preview lists every
  app-changed value the import would write (`app_changes`, found by running the apply's own
  writes in a savepoint), and apply keeps the app value and its mark for the keys in
  `keep_app`; every other value the file writes replaces the app's and its mark clears.
  The first import of a year typed by hand clears the hand-typed era's marks (the file is
  the reference from then on), except the kept ones.
* Matching is by name within (product, year) and by quarter within a metric.
  None of those has a unique constraint, so every lookup is query-then-insert
  and a same-name duplicate inside one file resolves first-wins.
"""

from __future__ import annotations

import difflib
import hashlib
import hmac
import json
import os
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import change_log, importing, kit_workbook, snapshot_import
from app.db import get_session
from app.limits import read_upload
from app.exportfmt import ExtractionNotConfigured
from app.importing import ANNUAL
from app.models import ArchGoal, Metric, MetricQuarter, Product, ProductSourceKey, ProductYear, SubMetric

router = APIRouter(prefix="/api")

_ALLOWED_SUFFIXES = (".csv", ".xlsx", ".json")


# Kit books carry the approval (signed / draft) the server derived from the snapshot.
# The browser holds the book between steps, so analyze seals it and preview/apply
# refuse a book whose content changed: a client cannot flip a draft to "approved" or
# edit a number between analyze and apply. A restart changes the key; the user then
# uploads the file again.
_SEAL_KEY = (os.environ.get("GOALZ_IMPORT_KEY") or "").encode() or os.urandom(32)
_UNSEALED = ("seal", "suggestion")


def _canonical(value):
    """Numbers as a browser keeps them: JSON.parse/JSON.stringify turn 50.0 into 50,
    so whole floats are hashed as integers and a round trip keeps the seal."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_canonical(v) for v in value]
    return value


def _seal(book: dict) -> str:
    body = _canonical({k: v for k, v in book.items() if k not in _UNSEALED})
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hmac.new(_SEAL_KEY, raw.encode("utf-8"), hashlib.sha256).hexdigest()


def _check_seal(book: dict) -> None:
    if not hmac.compare_digest(str(book.get("seal") or ""), _seal(book)):
        raise HTTPException(
            status_code=400,
            detail=("Разобранный файл изменился после загрузки (или сервер перезапускался). "
                    "Загрузите файл ещё раз."))


class Decision(BaseModel):
    """What the user chose for one book on the mapping step."""
    group_key: str
    action: str            # "create" | "map" | "skip"
    product_id: int | None = None
    year: int
    name: str = ""         # only used when action == "create"
    cpo_name: str = ""     # only used when action == "create"
    accept_draft: bool = False  # kit snapshots whose goals are not (all) signed
    # When the product already has values for the file's periods: "merge" updates and
    # adds (blanks and key results the file omits are kept); "replace" makes the
    # file the only source for those periods (the omitted ones are removed).
    mode: str = "merge"


class ImportRequest(BaseModel):
    books: list[dict]
    decisions: list[Decision]
    # Apply: the app-changed values (preview's app_changes keys, "entity:id:field") whose app value
    # the owner keeps; every other value the file writes replaces the app's (default: none kept).
    keep_app: list[str] = []
    # Apply: the keys the review listed (preview's app_changes). When given, an apply that would
    # write over an app change the owner was not asked about (made after the preview) is refused.
    app_changes_seen: list[str] | None = None


@router.post("/import/analyze")
def analyze(file: UploadFile = File(...),
                  db: Session = Depends(get_session)):
    name = (file.filename or "").lower()
    if not name.endswith(_ALLOWED_SUFFIXES):
        raise HTTPException(status_code=400,
                            detail="Нужен файл .csv, .xlsx или .snapshot.json.")
    payload = read_upload(file)
    try:
        if name.endswith(".json"):
            books = snapshot_import.parse_snapshot(payload)
        elif name.endswith(".xlsx") and kit_workbook.is_kit_workbook(payload):
            # A goal workbook: the kit exports its snapshot (as `export --draft`), then the
            # snapshot takes the same path as an uploaded .snapshot.json.
            books = snapshot_import.parse_snapshot(
                kit_workbook.snapshot_from_workbook(payload, file.filename or name))
            for book in books:
                book["warnings"].insert(0, "Прочитано из книги целей %s набором "
                                           "(goalz.py export --draft)." % (file.filename or name))
        else:
            books = importing.parse(payload, name)
    except (ExtractionNotConfigured, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    products = list(db.scalars(select(Product).order_by(Product.sort_order)))
    known = {
        k.source_key: k.product_id
        for k in db.scalars(select(ProductSourceKey))
    }
    for book in books:
        book["seal"] = _seal(book)
        book["suggestion"] = _suggest(book, products, known)
    years = {int(b["year"]) for b in books if b.get("year")}
    cov = importing.coverage(db, [p.id for p in products], years)
    return {
        "books": books,
        "products": [{"id": p.id, "name": p.name, "cpo_name": p.cpo_name}
                     for p in products],
        # what each product already holds for the file's years, per period, so the
        # page can say "Nimbus already has Q3 2026" for whichever product is chosen
        "coverage": {str(pid): {str(y): {str(q): c for q, c in per.items()}
                                for y, per in years_.items()}
                     for pid, years_ in cov.items()},
    }


def _suggest(book: dict, products: list[Product], known: dict[str, int]) -> dict:
    """Which product this book should land on, and how confident that is.

    A remembered source key is exact and needs no decision. Otherwise a name
    match is offered as a suggestion the user still has to confirm.
    """
    def out(basis, product_id=None, candidate=None):
        return {"product_id": product_id, "basis": basis,
                "candidate_id": candidate.id if candidate else None,
                "candidate_name": candidate.name if candidate else None}

    for key in (book.get("source_key"), book.get("group_key"), _code_key(book)):
        key = key or ""
        if key and key in known:
            return out("remembered", known[key])
    wanted = _fold(book.get("suggested_name"))
    if wanted:
        for p in products:
            if _fold(p.name) == wanted:
                return out("name", p.id)
    cpo = _fold(book.get("cpo_name")) if book.get("grouped_by") == "person" else ""
    if cpo:
        for p in products:
            if _fold(p.cpo_name) == cpo:
                return out("cpo", p.id)
    best, best_ratio = None, 0.0
    for p in products:
        for text in (p.name, p.cpo_name):
            ratio = difflib.SequenceMatcher(None, wanted, _fold(text)).ratio() if wanted else 0.0
            if ratio > best_ratio:
                best, best_ratio = p, ratio
    if best is not None and best_ratio >= SIMILAR_CUTOFF:
        return out("similar", None, best)
    return out(None)


def _code_key(book: dict) -> str | None:
    """The participant code as a second remembered key, for person groups only:
    one person can own several products, so for a product group it identifies
    nothing."""
    return book.get("owner_code") if book.get("grouped_by") == "person" else None


# A similar name is offered (never pre-selected) from this SequenceMatcher ratio.
SIMILAR_CUTOFF = 0.8


def _fold(text) -> str:
    return " ".join(str(text or "").split()).casefold()


@router.post("/import/preview")
def preview(body: ImportRequest, db: Session = Depends(get_session)):
    out = []
    for book, decision in _pairs(body):
        if decision.action == "skip":
            continue
        product_id = decision.product_id if decision.action == "map" else None
        if product_id is not None and db.get(Product, product_id) is None:
            raise HTTPException(status_code=404,
                                detail=f"Продукта {product_id} больше нет.")
        if snapshot_import.is_kit(book):
            result = snapshot_import.diff_kit(db, book, product_id, decision.year)
        else:
            result = importing.diff(db, book, product_id, decision.year)
        replace = _replaces(book, decision)
        out.append({
            "group_key": decision.group_key,
            "action": decision.action,
            "mode": "replace" if replace else "merge",
            "product_id": product_id,
            "year": decision.year,
            "repoint": _repoint_warning(db, book, decision),
            **dict(zip(("app_changes", "app_dropped"), _app_changes(db, book, decision))),
            **result,
        })
    return {"books": out}


def _replaces(book: dict, decision: Decision) -> bool:
    """Replace mode applies to a goals-system export mapped onto an existing product;
    a goal workbook is authoritative for its periods anyway, a new product is empty."""
    if decision.mode not in ("merge", "replace"):
        raise HTTPException(status_code=422, detail=f"Неизвестный режим «{decision.mode}».")
    return (decision.mode == "replace" and decision.action == "map"
            and not snapshot_import.is_kit(book))


def _repoint_warning(db: Session, book: dict, decision: Decision) -> str | None:
    """Flag a mapping that moves a remembered source key to another product —
    it silently redirects every future import of this book."""
    source_key = book.get("source_key")
    if not source_key or decision.action != "map":
        return None
    existing = db.scalar(
        select(ProductSourceKey).where(ProductSourceKey.source_key == source_key))
    if existing is None or existing.product_id == decision.product_id:
        return None
    old = db.get(Product, existing.product_id)
    return (f"Эта группа сейчас связана с продуктом «{old.name if old else '?'}». "
            f"После загрузки она будет связана с выбранным, и следующие загрузки пойдут туда.")


@router.post("/import/apply")
def apply(body: ImportRequest, db: Session = Depends(get_session)):
    pairs = [(b, d) for b, d in _pairs(body) if d.action != "skip"]
    # Refuse an unticked draft before anything is written, not halfway through.
    for book, decision in pairs:
        if (snapshot_import.is_kit(book) and snapshot_import.needs_tick(book)
                and not decision.accept_draft):
            raise HTTPException(status_code=422, detail=_draft_detail(book, decision))
        if snapshot_import.is_kit(book) and decision.action == "map":
            older = snapshot_import._older_approval(db, book, decision.product_id, decision.year)
            if older:
                # Applying would overwrite the newer plan with this file's older targets.
                raise HTTPException(status_code=422, detail=older + " Загрузите более новую книгу целей.")
        if (not snapshot_import.is_kit(book) and book.get("draft")
                and not decision.accept_draft):
            raise HTTPException(
                status_code=422,
                detail=(f"{book.get('suggested_name')} {decision.year}: цели не согласованы в системе "
                        f"целей; чтобы загрузить их, отметьте «загрузить черновик»."))
    if body.app_changes_seen is not None:
        seen = set(body.app_changes_seen)
        for book, decision in pairs:
            if any(c["key"] not in seen for c in _app_changes(db, book, decision)[0]):
                raise HTTPException(
                    status_code=409,
                    detail=("Пока шла проверка, в приложении изменились значения, которые этот файл "
                            "перепишет. Проверьте изменения заново."))
    # One transaction for the whole file: a book that fails leaves none of the others written.
    try:
        results = [_apply_book(db, book, decision, body.keep_app) for book, decision in pairs]
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return {"books": results}


def _draft_detail(book: dict, decision: Decision) -> str:
    return (f"{book.get('suggested_name')} {decision.year}: цели — черновик (не утверждены). "
            f"Чтобы всё же загрузить их, отметьте «загрузить черновик».")


def _pairs(body: ImportRequest):
    """Zip books to their decisions, erroring on a decision with no book."""
    by_key = {b.get("group_key"): b for b in body.books}
    for decision in body.decisions:
        book = by_key.get(decision.group_key)
        if book is None:
            raise HTTPException(
                status_code=400,
                detail=f"В разобранном файле нет группы «{decision.group_key}».")
        _check_seal(book)
        yield book, decision


def _write_kit_book(db: Session, book: dict, decision: Decision) -> dict:
    product = _resolve_product(db, book, decision)
    _remember_source_key(db, book, product)
    counts = snapshot_import.apply_kit(db, book, product, decision.year)
    return {
        "group_key": book.get("group_key"),
        "product_id": product.id,
        "product_name": product.name,
        "year": decision.year,
        "created_product": decision.action == "create",
        **counts,
    }


def _write_book(db: Session, book: dict, decision: Decision):
    """Everything the import writes for one book, inside `import_writes()` and without a commit:
    apply runs it for real, the preview in a savepoint it rolls back (so the review's list of
    app-changed values comes from the very writes the apply makes). Returns (result, written)."""
    with change_log.import_writes() as written:
        if snapshot_import.is_kit(book):
            result = _write_kit_book(db, book, decision)
        else:
            result = _apply_export_book(db, book, decision)
    db.flush()
    return result, written


def _apply_book(db: Session, book: dict, decision: Decision, keep_app=()) -> dict:
    if snapshot_import.is_kit(book) and snapshot_import.needs_tick(book) and not decision.accept_draft:
        raise HTTPException(status_code=422, detail=_draft_detail(book, decision))
    pid, year = (decision.product_id if decision.action == "map" else None), decision.year
    was_imported = pid is not None and change_log.imported(db, pid, year)
    marks = _asked_marks(db, pid, year)
    wanted = {k for k in (_parse_key(t) for t in keep_app or ()) if k in marks}
    held = _held_app_values(db, wanted)
    before = _items_now(db, pid, year)
    result, written = _write_book(db, book, decision)
    touched = _touched(db, pid, year, written, marks) if marks else {}
    kept = _put_back(db, held, touched)
    for key in sorted(k for k in wanted if k in touched and k[2] == change_log.DELETED):
        kept |= _keep_deleted(db, pid, year, key, marks, before)
    if pid is not None and not was_imported and change_log.imported(db, pid, year):
        # The first import of a year typed by hand: the file is the reference from now on, so the
        # marks of the hand-typed era clear (a KR deleted back then is no «удалена» row against the
        # file); only the values the owner kept keep theirs.
        change_log.clear(db, pid, year, keep=kept)
    else:
        # the values the file wrote replace the app's edits: their marks clear, the others stay
        change_log.clear_written(db, result["product_id"], year, written, keep=kept)
    _rebase_kept(db, pid, year, kept, held, touched, marks)
    db.flush()  # committed by apply, with every other book of the file
    return result


# ---------------------------------------------------------------- app-changed values (Task 13)
#
# The review asks about (a) every app-changed value the import writes over and (b) every KR or
# objective deleted in the app that the file brings back (R15: «оставить удалённой» / «вернуть из
# файла»). Both come from the apply's own writes (`_touched`), in a savepoint for the preview.

_ASKED_DELETED = ("metric", "arch_goal")


def _asked_marks(db: Session, product_id: int | None, year: int) -> dict:
    """The marks the review can ask about: values, and deleted KRs / objectives (a KR added in the
    app is not the file's to undo)."""
    if product_id is None:
        return {}
    return {k: m for k, m in change_log.active_marks(db, product_id, year).items()
            if k[2] != change_log.CREATED and (k[2] != change_log.DELETED or k[0] in _ASKED_DELETED)}


def _touched(db: Session, product_id: int, year: int, written, marks: dict) -> dict:
    """{key: the file's value (canonical)} for the asked marks this import's writes touch; a deleted
    item the file brings back maps to None. A value set to what the app already holds is left out."""
    back = set(change_log.brought_back(db, product_id, year, written))
    out = {}
    for key, mark in marks.items():
        e, i, f = key
        if f == change_log.DELETED:
            if key in back:
                out[key] = None
            continue
        if key not in written.keys:
            continue
        obj = db.get(change_log.MODEL[e], i)
        if obj is None:
            continue
        file_value = change_log.canon(getattr(obj, f))
        if file_value != mark.new:
            out[key] = file_value
    return out


def _key_text(key) -> str:
    return "%s:%s:%s" % key


def _parse_key(text: str):
    try:
        e, i, f = str(text).split(":")
        return e, int(i), f
    except ValueError:
        return None


def _held_app_values(db: Session, keys) -> dict:
    """{key: the app's value now} for the kept values."""
    held = {}
    for key in keys:
        if key[2] == change_log.DELETED:
            continue
        obj = db.get(change_log.MODEL[key[0]], key[1])
        if obj is not None:
            held[key] = getattr(obj, key[2])
    return held


def _put_back(db: Session, held: dict, touched: dict) -> set:
    """Set the kept values back over what the import wrote (outside import_writes, so they are no
    import's writes). A value whose item the import removed cannot be kept; it is dropped."""
    kept = set()
    for (e, i, f), value in held.items():
        if (e, i, f) not in touched:
            continue
        obj = db.get(change_log.MODEL[e], i)
        if obj is None or (f == "arch_goal_id" and value is not None and db.get(ArchGoal, value) is None):
            continue
        setattr(obj, f, value)
        kept.add((e, i, f))
    db.flush()
    return kept


def _items_now(db: Session, product_id: int | None, year: int) -> set:
    if product_id is None:
        return set()
    out = {("metric", i) for i in db.scalars(select(Metric.id).where(Metric.product_id == product_id,
                                                                     Metric.year == year))}
    return out | {("arch_goal", i) for i in db.scalars(select(ArchGoal.id).where(
        ArchGoal.product_id == product_id, ArchGoal.year == year))}


def _recreated(db: Session, product_id: int, year: int, key, marks: dict, before: set) -> list:
    """The items the file brought back for a «deleted» mark: new in this import, same kind and name."""
    e, _i, _f = key
    name = change_log.deleted_name(marks[key].old)
    model = Metric if e == "metric" else ArchGoal
    return [o for o in db.scalars(select(model).where(model.product_id == product_id, model.year == year))
            if (e, o.id) not in before and (o.name or "").strip().casefold() == name]


def _held_before(db: Session, key, new: list, before: set) -> list[str]:
    """The names of KRs that existed before the import and that the file puts under the objective it
    brings back: they make «оставить удалённой» impossible (the objective cannot go without them)."""
    if key[0] != "arch_goal":
        return []
    return [m.name for g in new for m in db.scalars(select(Metric).where(Metric.arch_goal_id == g.id))
            if ("metric", m.id) in before]


def _keep_deleted(db: Session, product_id: int, year: int, key, marks: dict, before: set) -> set:
    """«оставить удалённой»: the item the file brought back (new in this import, same kind and name)
    is not created after all. A kept objective takes the KRs the file put under it along (and their
    «deleted» marks stay too). Returns the keys kept ({} when it cannot be: the recreated objective
    also holds KRs that existed before the import — the review does not offer it then)."""
    e, gid, _f = key
    new = _recreated(db, product_id, year, key, marks, before)
    kept = {key}
    if e == "metric":
        for m in new:
            db.delete(m)
        db.flush()
        return kept
    if _held_before(db, key, new, before):
        return set()
    for g in new:
        held = list(db.scalars(select(Metric).where(Metric.arch_goal_id == g.id)))
        for m in held:
            db.delete(m)
        db.flush()
        db.delete(g)
        kept |= {k for k, mk in marks.items() if k[0] == "metric" and k[2] == change_log.DELETED
                 and json.loads(mk.old or "{}").get("goal_id") == gid}
    db.flush()
    return kept


def _rebase_kept(db: Session, product_id: int | None, year: int, kept: set, held: dict, touched: dict,
                 marks: dict) -> None:
    """A kept value is now marked against the file's value: «было» is what this import brought, so
    setting it back to the file's value clears the mark. The edit's date stays."""
    for key in kept:
        if key not in held:
            continue
        e, i, f = key
        file_value, app_value = touched.get(key), change_log.canon(held[key])
        change_log.clear(db, product_id, year, keys={key})
        if file_value != app_value:
            row = change_log.record(db, product_id=product_id, year=year, entity=e, entity_id=i, field=f,
                                    old=file_value, new=app_value)
            if row is not None:
                row.changed_at = marks[key].changed_at
    db.flush()


def _app_changes(db: Session, book: dict, decision: Decision) -> tuple[list[dict], list[dict]]:
    """What the review asks per value: the app-changed values this import would write, each with the
    app's and the file's value, and the deleted KRs / objectives it would bring back (kind
    "deleted"); plus the app-changed values it would drop without writing them (their row is not in
    the file: replace mode removes it), which the review lists as a warning. Found by running the
    apply's own writes in a savepoint and rolling it back.

    A deleted objective is «keepable» unless the objective the file brings back also holds KRs the
    app had before (then apply cannot keep it deleted, and the review says why); a deleted KR whose
    objective is listed and keepable is «under» it: keeping the objective deleted keeps the KR
    deleted too, whatever is chosen for the KR."""
    if decision.action != "map":
        return [], []
    pid, year = decision.product_id, decision.year
    marks = _asked_marks(db, pid, year)
    if not marks:
        return [], []
    labels = {key: _label(db, key, mark) for key, mark in marks.items()}
    before = _items_now(db, pid, year)
    savepoint = db.begin_nested()
    try:
        _result, written = _write_book(db, book, decision)
        touched = _touched(db, pid, year, written, marks)
        held = {key: _held_before(db, key, _recreated(db, pid, year, key, marks, before), before)
                for key in touched if key[0] == "arch_goal" and key[2] == change_log.DELETED}
        lost = [key for key, mark in marks.items() if key not in touched
                and mark.field not in (change_log.CREATED, change_log.DELETED)
                and db.get(change_log.MODEL[key[0]], key[1]) is None]
    finally:
        savepoint.rollback()
    out = []
    for key, mark in marks.items():
        if key not in touched:
            continue
        if key[2] == change_log.DELETED:
            c = {"key": _key_text(key), "kind": "deleted", "label": labels[key], "date": mark.date,
                 "app_value": "удалена в приложении", "file_value": "есть в файле", "was": "—",
                 "keepable": not held.get(key)}
            if held.get(key):
                c["why"] = ("оставить удалённой нельзя: в эту цель файл ставит KR, которые есть в "
                            "приложении (%s)" % ", ".join("«%s»" % n for n in held[key]))
            goal = ("arch_goal", json.loads(mark.old or "{}").get("goal_id"), change_log.DELETED)
            if key[0] == "metric" and goal in touched and not held.get(goal):
                c["under"] = _key_text(goal)
                c["under_name"] = json.loads(marks[goal].old or "{}").get("name") or ""
            out.append(c)
            continue
        out.append({"key": _key_text(key), "kind": "value", "label": labels[key], "date": mark.date,
                    "app_value": _shown(db, key[2], mark.new),
                    "file_value": _shown(db, key[2], touched[key]),
                    "was": _shown(db, key[2], mark.old)})
    dropped = [{"key": _key_text(key), "label": labels[key], "date": marks[key].date,
                "app_value": _shown(db, key[2], marks[key].new)} for key in lost]
    return out, dropped


# column -> the Russian word the review shows (year_* columns are the FY line's)
FIELD_WORDS = {
    "weight": "вес", "target_value": "план", "result_value": "факт", "manual_attainment": "выполнение вручную",
    "imported_attainment": "выполнение из файла", "agreed_reason": "причина согласованного выполнения",
    "min_value": "минимум шкалы", "max_value": "максимум шкалы", "min_coef": "коэффициент минимума",
    "target_coef": "коэффициент плана", "max_coef": "коэффициент максимума", "result_date": "дата факта",
    "source_kr_id": "ID KR", "name": "название", "unit": "единица", "methodology": "методика",
    "reference_comments": "комментарий", "benchmark": "бенчмарк", "direction": "направление",
    "include_in_semaforo": "в светофоре", "has_submetrics": "есть подметрики", "arch_goal_id": "цель",
    "attainment_cap": "потолок выполнения", "attainment_floor": "порог выполнения", "kr_type": "тип KR",
    "start_value": "начальное значение", "description": "описание", "value": "значение", "target": "план",
    "year_target_mirrors_q4": "план года = план Q4", "kit_kind": "вид строки",
}


def _field_word(column: str) -> str:
    if column in FIELD_WORDS:
        return FIELD_WORDS[column]
    if column.startswith("year_") and column[5:] in FIELD_WORDS:
        return FIELD_WORDS[column[5:]]
    return "значение"


def _period(q) -> str:
    return "FY" if int(q) == ANNUAL else "Q%d" % int(q)


def _label(db: Session, key, mark=None) -> str:
    """«<цель> › <KR> · Q2 · план» — where the value sits, in the page's words; a deleted KR reads
    «<цель> › <KR> · ключевой результат удалён», an objective «<цель> · цель удалена»."""
    e, i, f = key
    if f == change_log.DELETED:
        snap = json.loads((mark.old if mark else None) or "{}")
        if e == "arch_goal":
            return "%s · цель удалена" % (snap.get("name") or "")
        return "%s › %s · ключевой результат удалён" % (snap.get("goal") or "", snap.get("name") or "")
    obj = db.get(change_log.MODEL[e], i)

    def kr_path(metric: Metric | None) -> str:
        if metric is None:
            return ""
        goal = db.get(ArchGoal, metric.arch_goal_id)
        return "%s › %s" % (goal.name if goal else "", metric.name)

    word = _field_word(f)
    if e == "metric":
        if f.startswith("year_") and f not in FIELD_WORDS:
            return "%s · FY · %s" % (kr_path(obj), word)
        return "%s · %s" % (kr_path(obj), word)
    if e == "quarter":
        return "%s · %s · %s" % (kr_path(db.get(Metric, obj.metric_id)), _period(obj.quarter), word)
    if e == "arch_goal":
        return "%s · %s" % (obj.name, word)
    if e == "submetric":
        return "%s › %s · %s" % (kr_path(db.get(Metric, obj.metric_id)), obj.name, word)
    if e == "submetric_quarter":
        sub = db.get(SubMetric, obj.sub_metric_id)
        metric = db.get(Metric, sub.metric_id) if sub else None
        return "%s › %s · %s · %s" % (kr_path(metric), sub.name if sub else "", _period(obj.quarter), word)
    if e == "history_point":
        return "%s · %s %s · %s" % (kr_path(db.get(Metric, obj.metric_id)), _period(obj.quarter), obj.year, word)
    return word


DIRECTION_WORDS = {"higher_better": "больше — лучше", "lower_better": "меньше — лучше"}


def _shown(db: Session, column: str, value: str | None) -> str:
    """A logged (canonical) value as the review shows it: «—» for none, «да» / «нет», the goal's
    name for a move, numbers with a decimal comma."""
    if value is None:
        return "—"
    if column == "arch_goal_id":
        goal = db.get(ArchGoal, int(value)) if value.isdigit() else None
        return goal.name if goal else value
    if column == "direction":
        return DIRECTION_WORDS.get(value, value)
    if value in ("true", "false"):
        return "да" if value == "true" else "нет"
    try:
        Decimal(value)
    except Exception:
        return value
    return value.replace(".", ",")


def _apply_export_book(db: Session, book: dict, decision: Decision) -> dict:
    year = decision.year
    counts = {"goals_created": 0, "metrics_created": 0, "metrics_updated": 0,
              "quarters_written": 0}

    product = _resolve_product(db, book, decision)
    _remember_source_key(db, book, product)
    replace = _replaces(book, decision)
    touched, emptied = (importing.clear_periods(db, product.id, year, book.get("periods") or [])
                        if replace else (set(), set()))
    written: set[int] = set()
    rewritten: set[int] = set()  # period rows the file wrote

    for goal_index, goal in enumerate(book["goals"]):
        db_goal = _find_goal(db, product.id, year, goal["name"])
        if db_goal is None:
            db_goal = ArchGoal(product_id=product.id, year=year,
                               name=goal["name"], sort_order=goal_index)
            db.add(db_goal)
            db.flush()
            counts["goals_created"] += 1
        db_goal.sort_order = goal_index  # the source's order, also for goals made earlier
        change_log.note_contained(db_goal)

        _write_goal(db_goal, goal)
        for metric_index, metric in enumerate(goal["metrics"]):
            db_metric = importing.metric_by_source_ids(db, product.id, year, metric)
            if db_metric is not None:
                # Matched by the goals system's KR id: follow a rename or a move.
                db_metric.name = metric["name"]
                db_metric.arch_goal_id = db_goal.id
            else:
                db_metric = _find_metric(db, db_goal.id, year, metric["name"])
            if db_metric is None:
                db_metric = Metric(product_id=product.id, arch_goal_id=db_goal.id,
                                   year=year, name=metric["name"],
                                   sort_order=metric_index)
                db.add(db_metric)
                db.flush()
                counts["metrics_created"] += 1
            else:
                counts["metrics_updated"] += 1
            change_log.note_contained(db_metric)
            _write_metric(db, db_metric, metric, counts, rewritten)
            written.add(db_metric.id)

    if replace:
        importing.drop_unwritten(db, emptied, rewritten)
        db.flush()
        counts["metrics_removed"] = importing.drop_emptied(db, product.id, year, touched, written)
        # not in the file: lost the replaced periods' values but kept other periods
        counts["metrics_cleared"] = len(touched - written) - counts["metrics_removed"]
    # Every export import records the product-year (it is an import: the app's edits are marked
    # against it); a file without the status column states no approval (R11: approved).
    _upsert_export_year(db, book, product.id, year,
                        has_status="goal_status" in (book.get("resolved_columns") or {}))
    db.flush()  # committed by apply, with the cleared marks
    return {
        "group_key": book.get("group_key"),
        "product_id": product.id,
        "product_name": product.name,
        "year": year,
        "created_product": decision.action == "create",
        "mode": "replace" if replace else "merge",
        **counts,
    }


def _resolve_product(db: Session, book: dict, decision: Decision) -> Product:
    if decision.action == "map":
        product = db.get(Product, decision.product_id)
        if product is None:
            raise HTTPException(status_code=404,
                                detail=f"Продукт {decision.product_id} не найден.")
        # Deliberately not touching name/cpo_name: the user named this product.
        return product

    name = (decision.name or book.get("suggested_name") or "—").strip()
    cpo = (decision.cpo_name or book.get("cpo_name") or "").strip()
    highest = db.scalar(select(Product.sort_order)
                        .order_by(Product.sort_order.desc()).limit(1))
    product = Product(name=name, cpo_name=cpo, sort_order=(highest or 0) + 1)
    db.add(product)
    db.flush()
    return product


def _remember_source_key(db: Session, book: dict, product: Product) -> None:
    """Persist код участника -> product so the next import maps itself."""
    label = book.get("label") or None
    keys = []
    for key in (book.get("source_key"), _code_key(book)):
        key = key or ""
        if key and key not in keys:
            keys.append(key)
    for source_key in keys:
        row = db.scalar(select(ProductSourceKey)
                        .where(ProductSourceKey.source_key == source_key))
        if row is None:
            db.add(ProductSourceKey(product_id=product.id,
                                    source_key=source_key, label=label))
            db.flush()
        else:
            row.product_id = product.id
            if label:
                row.label = label


def _find_goal(db: Session, product_id: int, year: int, name: str) -> ArchGoal | None:
    wanted = name.strip().casefold()
    for g in db.scalars(select(ArchGoal).where(
            ArchGoal.product_id == product_id, ArchGoal.year == year)
            .order_by(ArchGoal.id)):
        if g.name.strip().casefold() == wanted:
            return g
    return None


def _find_metric(db: Session, goal_id: int, year: int, name: str) -> Metric | None:
    wanted = name.strip().casefold()
    for m in db.scalars(select(Metric).where(
            Metric.arch_goal_id == goal_id, Metric.year == year)
            .order_by(Metric.id)):
        if m.name.strip().casefold() == wanted:
            return m
    return None


def _write_goal(db_goal: ArchGoal, goal: dict) -> None:
    """Goal description and the goals system's manual progress (blanks keep old values)."""
    if goal.get("description"):
        db_goal.description = goal["description"]
    progress = goal.get("source_progress") or {}
    if progress:
        stored = json.loads(db_goal.source_progress_json) if db_goal.source_progress_json else {}
        stored.update(progress)
        db_goal.source_progress_json = json.dumps(stored, sort_keys=True)


def _upsert_export_year(db: Session, book: dict, product_id: int, year: int,
                        has_status: bool = True) -> None:
    """The year's approval as the goals system states it ("Статус согласования цели").

    A file without that column states no approval: it still records the product-year as imported
    (change marks and the re-import review work against it), as approved (R11) when nothing is
    recorded yet; an approval or draft recorded by an earlier file stays as it was."""
    row = db.scalar(select(ProductYear).where(ProductYear.product_id == product_id,
                                              ProductYear.year == year))
    if row is not None and row.source == "kit":
        return  # a kit approval is the stronger record; the export does not replace it
    if row is not None and not has_status:
        stored = json.loads(row.periods_json) if row.periods_json else {}
        for p in book.get("periods") or []:
            stored.setdefault("FY" if int(p) == ANNUAL else f"Q{int(p)}", {"plan": "export", "draft": False})
        row.periods_json = json.dumps(stored, sort_keys=True)
        db.flush()
        return
    if row is None:
        row = ProductYear(product_id=product_id, year=year)
        db.add(row)
    draft = has_status and bool(book.get("draft"))
    row.source = "export"
    row.approved = not draft
    row.plan_iteration = "export"
    row.signed_date = None
    row.rules_json = "{}"
    row.owner = (book.get("cpo_name") or None)
    row.imported_at = datetime.now().replace(microsecond=0).isoformat()
    periods = {("FY" if int(p) == ANNUAL else f"Q{int(p)}"): {"plan": "export", "draft": draft}
               for p in book.get("periods") or []}
    stored = json.loads(row.periods_json) if row.periods_json else {}
    stored.update(periods)
    row.periods_json = json.dumps(stored, sort_keys=True)
    db.flush()


def _write_metric(db: Session, db_metric: Metric, metric: dict,
                  counts: dict, rewritten: set | None = None) -> None:
    # Metric-level fields: a blank in the file leaves the stored value alone.
    for field in ("unit", "methodology", "reference_comments", "kr_type"):
        value = metric.get(field)
        if value:
            setattr(db_metric, field, value)
    _set(db_metric, "start_value", metric.get("start_value"))
    points_by_period = metric.get("kpi_points") or {}
    # Direction is only trusted when the file's wording was actually recognized;
    # a guess must not silently flip an existing metric's scoring.
    if metric.get("direction_recognized"):
        db_metric.direction = metric["direction"]
    elif not db_metric.direction:
        db_metric.direction = metric["direction"]

    quarters = importing.existing_quarters(db, db_metric.id)
    for period_key, values in metric["periods"].items():
        period = int(period_key)
        if period == ANNUAL:
            _set(db_metric, "year_weight", values.get("weight"))
            _set(db_metric, "year_target", values.get("target"))
            _set(db_metric, "year_result", values.get("result"))
            _set(db_metric, "year_imported_attainment",
                 values.get("imported_attainment"))
            _set_text(db_metric, "year_source_kr_id", values.get("source_kr_id"))
            _set_text(db_metric, "year_result_date", values.get("result_date"))
            _set_points(db_metric, points_by_period.get(period_key), prefix="year_")
            counts["quarters_written"] += 1
            continue
        mq = quarters.get(period)
        if mq is None:
            mq = MetricQuarter(metric_id=db_metric.id, quarter=period)
            db.add(mq)
            db.flush()
            quarters[period] = mq
        _set(mq, "weight", values.get("weight"))
        _set(mq, "target_value", values.get("target"))
        _set(mq, "result_value", values.get("result"))
        _set(mq, "imported_attainment", values.get("imported_attainment"))
        _set_text(mq, "source_kr_id", values.get("source_kr_id"))
        _set_text(mq, "result_date", values.get("result_date"))
        _set_points(mq, points_by_period.get(period_key))
        if rewritten is not None:
            rewritten.add(mq.id)
        counts["quarters_written"] += 1


def _set_text(obj, field: str, value: str | None) -> None:
    if value:
        setattr(obj, field, str(value))


def _set_points(obj, points: dict | None, prefix: str = "") -> None:
    """KPI scale points: min/max value and coefficient; the target scores 100 %."""
    if not points:
        return
    for side in ("min", "max"):
        if side in points:
            _set(obj, f"{prefix}{side}_value", points[side])
            _set(obj, f"{prefix}{side}_coef", points[f"{side}_coef"])
    _set(obj, f"{prefix}target_coef", 1)


def _set(obj, field: str, value: float | None) -> None:
    """Write only when the file actually supplied a value."""
    if value is None:
        return
    setattr(obj, field, Decimal(str(value)))
