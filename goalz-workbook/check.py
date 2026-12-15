"""Consistency checks; rewrites the Checks sheet.

    python3 check.py <workbook> [--sources DIR]

DIR defaults to `sources/` next to the workbook. Exits 0; 1 when the workbook cannot be written.

Each finding has a rule (a stable English id, the key the scripts use) and a message in Russian: the
pages show it to the owner (the «Замечания» popovers), so fields are named in Russian (FIELD_RU) and
versions by their names («черновик от …», «утверждены …»), never by their codes. RULE_RU names each rule.
"""
from __future__ import annotations

import bisect
import os
import re
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from schema import load_spec, normalise, normalise_number, normalise_setting, to_float  # noqa: E402
from workbook import Workbook, WorkbookError  # noqa: E402

NUM_IN_TEXT = re.compile(r"(?<![\w.,\-])-?(?:\d{1,3}(?:[   ]\d{3})+|\d+)(?:[.,]\d+)?(?![\w])")
SRC_SPLIT = re.compile(r"\s*›\s*")

# every rule this module writes, in the owner's words (the badge on the pages, the Карта продуктов cell)
RULE_RU = {
    "agreed_without_reason": "согласованное выполнение без причины", "bad_code": "неверное значение",
    "bad_due_days": "неверный срок сдачи факта", "came_from_missing": "нет строки, из которой перестроено",
    "check_error": "ошибка проверки", "duplicate_item": "строка повторяется", "fact_without_plan": "факт без плана",
    "kr_without_parent": "KR без цели", "missing_item": "строка пропала",
    "objective_summary_mismatch": "итог цели не сходится", "prev_year_item_unknown": "нет строки прошлого года",
    "provisional": "цели не утверждены", "received_before_document": "получено раньше даты документа",
    "scale_mismatch": "шкала не совпадает", "sheet_missing": "нет листа",
    "source_problem": "проблема в исходном файле", "source_unavailable": "исходный файл недоступен",
    "stage_signed_mismatch": "этап не совпадает с утверждением",
    "target_text_mismatch": "план не совпадает с текстом", "value_not_at_source": "значения нет в указанном месте",
    "value_not_in_source": "значения нет в источнике",
    "weight_of_total_unknown": "неизвестна доля веса", "weights_sum": "веса не дают 100 %"}
# rules that are information, not a data problem (Карта: «Проблемы в данных» leaves them out; a draft is
# information, as in the app)
INFO_RULES = frozenset({"provisional"})
# workbook columns as the messages name them
FIELD_RU = {
    "target_value": "план (число)", "target_text": "план (текст)", "weight": "вес", "fact_value": "факт (число)",
    "fact_text": "факт (текст)", "agreed_attainment": "согласованное выполнение", "agreed_reason": "причина согласования",
    "received_date": "дата получения", "source_date": "дата документа", "signed_date": "дата утверждения",
    "stage": "этап", "signed": "утверждено", "prev_year_item": "строка прошлого года", "name": "название",
    "unit": "единица", "direction": "направление", "methodology": "методика", "benchmark": "бенчмарк",
    "formula": "формула", "source": "источник", "period": "период", "item_id": "код строки", "parent_id": "цель",
    "kind": "тип строки", "came_from": "откуда перенесено", "change_kind": "вид изменения", "scope": "периоды",
    "kr_type": "тип KR", "in_semaforo": "в светофоре", "aggregation": "агрегация", "min_value": "мин. порог",
    "max_value": "макс. порог", "threshold_min": "мин. порог", "threshold_max": "макс. порог",
    "weight_basis": "основа весов", "weight_scale": "шкала весов", "value": "значение", "key": "параметр",
    "verdict": "вердикт", "your_verdict": "ваш вердикт", "confidence": "уверенность", "category": "категория"}
SHEET_RU = {"Items": "Цели", "Plan": "План", "Facts": "Факт", "Iterations": "Версии", "Settings": "Настройки",
            "Issues": "Замечания", "Issue checks": "Проверка замечаний", "About": "О книге"}
STAGE_RU = {"draft": "черновик", "submitted": "на согласовании", "returned": "возвращено", "signed": "утверждено",
            "yes": "да", "no": "нет", "": "пусто"}
# the schema's (English, for the model) value errors, as the owner reads them
_ERR_RU = (("ambiguous number", "неоднозначное число (тысячи или дробь?)"), ("not a plain number", "не число"),
           ("not a date", "не дата (нужно ГГГГ-ММ-ДД)"), ("not a whole number", "не целое число"),
           ("is not allowed", "недопустимое значение"), ("is not a valid ID", "неверный код"),
           ("invalid ID", "неверный код"), ("unknown settings key", "неизвестный параметр"),
           ("empty value", "пустое значение"), ("grades must", "шкала оценок записана неверно"))


def field_ru(name: str) -> str:
    return FIELD_RU.get(name, name)


def err_ru(err: str, raw) -> str:
    """A schema error in Russian with the cell's value: «не число: 'abc'»."""
    for key, words in _ERR_RU:
        if key in (err or ""):
            return "%s: %r" % (words, raw)
    return err


def _vname(wb, iid: str) -> str:
    """«черновик от 10.07.2026»: a version by the name the pages give it (intake.labels_of), never its code."""
    names = getattr(wb, "_names_ru", None)
    if names is None:
        from intake import labels_of
        names = labels_of(wb)
        try:
            wb._names_ru = names
        except AttributeError:
            pass
    return "«%s»" % (names.get(iid) or "версия без названия")


def _date_ru(iso: str) -> str:
    from pages.words import _ru_date
    return _ru_date(iso)


@dataclass
class Finding:
    iteration_id: str
    item_id: str
    rule: str
    message: str


def numbers_in(text: str) -> list:
    out = []
    for m in NUM_IN_TEXT.finditer(text or ""):
        v, e = normalise_number(m.group(0))
        if not e:
            out.append(float(v))
        elif e.startswith("ambiguous number"):  # either reading may be the one the model chose
            g = m.group(0)
            out.extend((float(g.replace(",", "")), float(g.replace(",", "."))))
    return out


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def _weights(wb, it, out):
    iid = it["iteration_id"]
    basis = it.get("weight_basis") or "of_total"
    total = 100.0 if it.get("weight_scale") == "percent" else 1.0
    tol = 0.0015 * total
    items = {r["item_id"]: r for r in wb.items(iid) if r.get("change_kind") != "removed"}
    by_period = {}
    for p in wb.plan(iid):
        w = to_float(p.get("weight", ""))
        if w is None or p["item_id"] not in items:
            continue
        by_period.setdefault(p["period"], []).append((items[p["item_id"]], w))
    for period, rows in by_period.items():
        if basis == "of_total":
            # the correction is an ordinary RUN line: its weight counts like a KPI's (R7)
            s = sum(w for r, w in rows if r["kind"] in ("kr", "kpi", "correction"))
            if abs(s - total) > tol:
                out.append(Finding(iid, "", "weights_sum", "%s: веса KR, KPI и коэффициента в сумме %g, а должны давать %g" % (period, round(s, 6), total)))
        else:
            s = sum(w for r, w in rows if r["kind"] in ("objective", "kpi", "correction"))
            if abs(s - total) > tol:
                out.append(Finding(iid, "", "weights_sum", "%s: веса целей, KPI и коэффициента в сумме %g, а должны давать %g" % (period, round(s, 6), total)))
            for obj in [r for r, _ in rows if r["kind"] == "objective"]:
                krs = [w for r, w in rows if r["kind"] == "kr" and r.get("parent_id") == obj["item_id"]]
                if krs and abs(sum(krs) - total) > tol:
                    out.append(Finding(iid, obj["item_id"], "weights_sum", "%s: веса KR цели %s в сумме %g, а должны давать %g" % (period, obj["item_id"], round(sum(krs), 6), total)))


def _structure(wb, out):
    spec = load_spec()
    for it in wb.iterations():
        iid = it["iteration_id"]
        if it.get("type") != "plan":
            continue
        rows = wb.items(iid)
        seen = set()
        ids = {r["item_id"] for r in rows}
        for r in rows:
            if r["item_id"] in seen:
                out.append(Finding(iid, r["item_id"], "duplicate_item", "код строки встречается дважды"))
            seen.add(r["item_id"])
            if r.get("kind") == "kr" and (not r.get("parent_id") or r["parent_id"] not in ids):
                out.append(Finding(iid, r["item_id"], "kr_without_parent", "цели %s нет в версии %s" % (r.get("parent_id") or "(не указана)", _vname(wb, iid))))
        base = it.get("based_on")
        if base:
            prev = {r["item_id"]: r for r in wb.items(base)}
            covered = ids | {x for r in rows for x in (r.get("came_from") or "").split(";") if x}
            for r in rows:
                for x in (r.get("came_from") or "").split(";"):
                    if x and x not in prev:
                        out.append(Finding(iid, r["item_id"], "came_from_missing", "строки %s нет в версии %s" % (x, _vname(wb, base))))
            for pid, p in prev.items():
                if p.get("change_kind") == "removed" or (p.get("scope") or "FY") != (it.get("scope") or "FY"):
                    continue
                if pid not in covered:
                    out.append(Finding(iid, pid, "missing_item", "есть в версии %s, а в версии %s её нет (и она не отмечена как удалённая)" % (
                        _vname(wb, base), _vname(wb, iid))))
    # bad codes anywhere (hand edits)
    for sh in spec.sheets:
        if sh.written_by != "model":
            continue
        for r in wb.rows(sh.name):
            iid = r.get("iteration_id") or r.get("set_in") or r.get("raised_in") or r.get("checked_in") or ""
            for c in sh.columns:
                if sh.name == "Settings" and c.name == "value":
                    v, e = normalise_setting(spec, r.get("key", ""), r.get("value", ""))
                else:
                    v, e = normalise(c, r.get(c.name, ""))
                if e:
                    out.append(Finding(iid, r.get("item_id", ""), "bad_code", "лист %s, %s: %s" % (sh.name, field_ru(c.name), err_ru(e, r.get(c.name, "")))))


def _facts(wb, out):
    any_facts = False
    for it in wb.iterations():
        if it.get("type") != "fact":
            continue
        for f in wb.facts(it["iteration_id"]):
            any_facts = True
            _ref, rows = wb.plan_rows_in_force(f["period"], before=it["iteration_id"])
            if f["item_id"] not in rows:
                out.append(Finding(it["iteration_id"], f["item_id"], "fact_without_plan", "в действующих целях нет плана на %s" % f["period"]))
    if any_facts and not wb.latest_signed_plan():
        out.append(Finding("", "", "provisional", "результаты есть, но ни одна версия целей не утверждена: результаты не посчитаны"))


def _texts(wb, out):
    for it in wb.plan_iterations():
        iid = it["iteration_id"]
        items = {r["item_id"]: r for r in wb.items(iid)}
        plan = wb.plan(iid)
        for p in plan:
            tv = to_float(p.get("target_value", ""))
            nums = numbers_in(p.get("target_text", ""))
            if tv is not None and len(nums) == 1 and not _close(nums[0], tv):
                out.append(Finding(iid, p["item_id"], "target_text_mismatch", "%s: план текстом «%s», а числом %s" % (p["period"], p["target_text"], p["target_value"])))
        for oid, o in items.items():
            if o.get("kind") != "objective":
                continue
            for p in [x for x in plan if x["item_id"] == oid]:
                text = p.get("target_text", "")
                krs = sorted([r for r in items.values() if r.get("parent_id") == oid and r.get("kind") == "kr"],
                             key=_kr_number)
                kr_t = {}
                for k in krs:
                    for q in plan:
                        if q["item_id"] == k["item_id"] and q["period"] == p["period"]:
                            kr_t[k["item_id"]] = to_float(q.get("target_value", ""))
                for line in text.split("\n"):
                    m = re.match(r"^\s*(\d+)\)\s*(.*)$", line)
                    if not m or ":" not in m.group(2):
                        continue
                    n = int(m.group(1))
                    after = m.group(2).rsplit(":", 1)[1]
                    nums = numbers_in(after)
                    if not nums or n > len(krs):
                        continue
                    kt = kr_t.get(krs[n - 1]["item_id"])
                    if kt is not None and not _close(nums[0], kt):
                        out.append(Finding(iid, krs[n - 1]["item_id"], "objective_summary_mismatch",
                                           "%s: в итоге цели строка %d говорит %g, а план KR — %g" % (oid, n, nums[0], kt)))


def _kr_number(r) -> int:
    """G01.KR3 → 3; an id edited by hand into something else sorts last instead of stopping the check."""
    m = re.search(r"KR(\d+)$", r.get("item_id") or "")
    return int(m.group(1)) if m else 10 ** 6


def _problems(wb, out):
    for sheet in ("Items", "Plan", "Facts"):
        for r in wb.rows(sheet):
            if r.get("source_problem"):
                where = (" " + r["period"]) if r.get("period") else ""
                out.append(Finding(r["iteration_id"], r["item_id"], "source_problem", "%s%s: %s" % (SHEET_RU.get(sheet, sheet), where, r["source_problem"])))


class _Source:
    """A source file's numbers, read once: per sheet {row: [numbers]}, and every number sorted."""

    def __init__(self, sheets: dict):
        self.rows = {}
        every = []
        for name, cells in sheets.items():
            by_row = self.rows.setdefault(name, {})
            for (r, _c), v in cells.items():
                nums = _cell_numbers([v])
                by_row.setdefault(r, []).extend(nums)
                every.extend(nums)
        self.every = sorted(every)

    def anywhere(self, n: float) -> bool:
        tol = 2e-9 * max(1.0, abs(n))  # wider than _close's own tolerance; _close decides
        i = bisect.bisect_left(self.every, n - tol)
        while i < len(self.every) and self.every[i] <= n + tol:
            if _close(n, self.every[i]):
                return True
            i += 1
        return False


def _source_cells(path, cache):
    if path in cache:
        return cache[path]
    from xlsx import read_sheets_raw
    try:
        src = _Source({name: cells for name, _st, cells in read_sheets_raw(path)})
    except Exception:
        src = None
    cache[path] = src
    return src


def _cell_numbers(values) -> list:
    out = []
    for v in values:
        f = to_float(v)
        if f is not None:
            out.append(f)
        else:
            out.extend(numbers_in(v))
    return out


def _shown_dir(sources_dir: str, base_dir: str | None) -> str:
    """`sources_dir` as written into the workbook: relative to the workbook's folder, never absolute."""
    if base_dir:
        try:
            return os.path.relpath(sources_dir, base_dir)
        except ValueError:  # another drive on Windows
            pass
    if os.path.isabs(sources_dir):
        return os.path.basename(os.path.normpath(sources_dir))
    return sources_dir


def _provenance(wb, sources_dir, out, base_dir=None):
    cache = {}
    missing = set()
    shown = _shown_dir(sources_dir, base_dir)
    for sheet, vcol, tcol in (("Plan", "target_value", "target_text"), ("Facts", "fact_value", "fact_text")):
        for r in wb.rows(sheet):
            src = r.get("source", "")
            if not src or src.strip().lower() == "synthetic":
                continue
            parts = SRC_SPLIT.split(src.strip())
            if len(parts) < 3 or not parts[0].lower().endswith(".xlsx"):
                continue
            fname, sname, rowref = parts[0], parts[1], parts[2]
            path = os.path.join(sources_dir, fname)
            if not os.path.exists(path):
                if fname not in missing:
                    missing.add(fname)
                    out.append(Finding(r["iteration_id"], "", "source_unavailable", "%s не найден в папке %s: откуда взяты значения, не проверено" % (fname, shown)))
                continue
            source = _source_cells(path, cache)
            if source is None:
                continue
            m = re.match(r"^\D*(\d+)", rowref)
            if sname not in source.rows or not m:
                out.append(Finding(r["iteration_id"], r["item_id"], "value_not_at_source", "источник «%s»: нет такого листа или строки" % src))
                continue
            row_nums = source.rows[sname].get(int(m.group(1)) - 1, [])
            wanted = []
            for col in (vcol, "weight") if sheet == "Plan" else (vcol,):
                if to_float(r.get(col, "")) is not None:
                    wanted.append(("%s %s" % (field_ru(col), r[col]), float(r[col])))
            for n in numbers_in(r.get(tcol, "")):
                wanted.append(("%s, число %g" % (field_ru(tcol), n), n))
            for label, n in wanted:
                if any(_close(n, x) for x in row_nums):
                    continue
                anywhere = source.anywhere(n)
                rule = "value_not_at_source" if anywhere else "value_not_in_source"
                out.append(Finding(r["iteration_id"], r["item_id"], rule, "%s %s: %s — нет в %s" % (SHEET_RU.get(sheet, sheet), r.get("period", ""), label, src if anywhere else fname)))


def _stage(wb, out):
    for it in wb.plan_iterations():
        st = it.get("stage", "")
        signed = it.get("signed") == "yes"
        if (st == "signed") != signed and st:  # signed = yes with no stage is fine (set in Excel)
            out.append(Finding(it["iteration_id"], "", "stage_signed_mismatch",
                               "этап «%s», а отметка «утверждено» — «%s»: этап «утверждено» ставится вместе с отметкой «да»" % (
                                   STAGE_RU.get(st or "", st), STAGE_RU.get(it.get("signed", ""), it.get("signed", "")))))


def _agreed(wb, out):
    from readiness import coef_text  # the workbook holds it in percent; shown as the coefficient «1,06»
    for f in wb.rows("Facts"):
        if (f.get("agreed_attainment") or "").strip() and not (f.get("agreed_reason") or "").strip():
            out.append(Finding(f["iteration_id"], f["item_id"], "agreed_without_reason",
                               "%s: согласованное выполнение %s без причины согласования" % (
                                   f.get("period", ""), coef_text(f["agreed_attainment"]))))


def _dates(wb, out):
    for it in wb.iterations():
        rec, doc = it.get("received_date", ""), it.get("source_date", "")
        if rec and doc and re.match(r"^\d{4}-\d{2}-\d{2}$", rec) and re.match(r"^\d{4}-\d{2}-\d{2}$", doc) and rec < doc:
            out.append(Finding(it["iteration_id"], "", "received_before_document",
                               "дата получения %s раньше даты самого документа %s" % (_date_ru(rec), _date_ru(doc))))


def _about(wb, out):
    a = wb.about()
    days = (a.get("results_due_days") or "").strip()
    if days:
        v, e = normalise_number(days)
        if e or "." in v or not (0 <= int(v) <= 366):
            out.append(Finding("", "", "bad_due_days", "срок сдачи факта %r: нужно целое число дней, от 0 до 366" % days))
    due = (a.get("goals_due") or "").strip()
    if due:
        from schema import Column
        _v, e = normalise(Column("goals_due", "date"), due)
        if e:
            out.append(Finding("", "", "bad_code", "срок сдачи целей: %s" % err_ru(e, due)))


def prev_year_path(wb, base_dir: str | None) -> str | None:
    a = wb.about()
    try:
        year = int(a.get("year", ""))
    except ValueError:
        return None
    if not base_dir or not a.get("product"):
        return None
    p = os.path.join(base_dir, "%s_%d.xlsx" % (a["product"], year - 1))
    return p if os.path.exists(p) else None


def _prev_year(wb, base_dir, out):
    rows = [r for r in wb.rows("Items") if r.get("prev_year_item")]
    if not rows:
        return
    path = prev_year_path(wb, base_dir)
    if not path:
        return  # last year's workbook absent: nothing to check against
    known = {r["item_id"] for r in Workbook.load(path).rows("Items")}
    name = os.path.basename(path)
    for r in rows:
        if r["prev_year_item"] not in known:
            out.append(Finding(r["iteration_id"], r["item_id"], "prev_year_item_unknown",
                               "строки прошлого года %s нет в %s" % (r["prev_year_item"], name)))


def _sheets(wb, out):
    for name, like in wb.renamed_sheets().items():
        if like:
            out.append(Finding("", "", "sheet_missing", "нет листа %r; найден %r — верните ему имя %r "
                               "(до тех пор его строки не читаются)" % (name, like, name)))
        elif name not in ("Checks", "Fields"):
            out.append(Finding("", "", "sheet_missing", "нет листа %r: его строки пусты, пока лист не восстановлен "
                               "(не меняйте имена листов)" % name))


def _scale(wb, out):
    """A result about 100× its target (or 1/100) is a percent written as a fraction somewhere
    (0.45 in one file, 45 or "45%" in another)."""
    for f in wb.rows("Facts"):
        fv = to_float(f.get("fact_value", ""))
        if not fv:
            continue
        _ref, rows = wb.plan_rows_in_force(f.get("period", ""), before=f.get("iteration_id"))
        pair = rows.get(f.get("item_id"))
        tv = to_float(pair[1].get("target_value", "")) if pair else None
        if not tv:
            continue
        ratio = abs(fv / tv)
        if 30 <= ratio <= 300 or 1 / 300 <= ratio <= 1 / 30:
            out.append(Finding(f["iteration_id"], f["item_id"], "scale_mismatch",
                               "%s: факт %s и план %s различаются примерно в %s раз — процент записан как доля "
                               "(0.45 и 45)? Запишите оба в одном масштабе" % (
                                   f.get("period", ""), f.get("fact_value"), pair[1].get("target_value"),
                                   ("%.0f" % ratio) if ratio >= 1 else "1/%.0f" % (1 / ratio))))


def run_checks(wb: Workbook, sources_dir: str | None = None, base_dir: str | None = None) -> list:
    out = []
    steps = [lambda: _sheets(wb, out), lambda: _structure(wb, out), lambda: _facts(wb, out), lambda: _texts(wb, out),
             lambda: _problems(wb, out), lambda: _stage(wb, out), lambda: _agreed(wb, out),
             lambda: _dates(wb, out), lambda: _about(wb, out), lambda: _prev_year(wb, base_dir, out), lambda: _scale(wb, out)]
    for it in wb.plan_iterations():
        steps.append(lambda it=it: _weights(wb, it, out))
    if sources_dir is not None:
        steps.append(lambda: _provenance(wb, sources_dir, out, base_dir))
    for step in steps:
        try:
            step()
        except Exception as e:  # a broken row must never crash the checks
            out.append(Finding("", "", "check_error", "проверка не выполнилась: %s (%s)" % (e, type(e).__name__)))
    return out


def write_checks(path: str, sources_dir: str | None = None, wb=None) -> list:
    """Runs the checks and saves the workbook with its Checks sheet. `wb`: the workbook already loaded
    from `path` (it is saved, so it stays the file's content)."""
    wb = wb or Workbook.load(path)
    base_dir = os.path.dirname(os.path.abspath(path))
    if sources_dir is None:
        sources_dir = os.path.join(base_dir, "sources")
    import weights
    unconverted = weights.fill(wb)  # Plan.weight_of_total, the scorecard share the pages show
    findings = run_checks(wb, sources_dir, base_dir=base_dir)
    findings += [Finding(iid, item, "weight_of_total_unknown", "%s: %s, поэтому доля в итоге неизвестна" % (period, why))
                 for iid, item, period, why in unconverted]
    wb.replace_rows("Checks", [f.__dict__ for f in findings])
    wb.save(path)
    return findings


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 0
    path = argv[0]
    src = None
    if "--sources" in argv:
        src = argv[argv.index("--sources") + 1]
    try:
        findings = write_checks(path, src)
    except WorkbookError as e:
        print(e)
        return 1
    for f in findings:
        print("%s %s %s: %s" % (f.iteration_id or "-", f.rule, f.item_id or "-", f.message))
    print("%d findings" % len(findings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
