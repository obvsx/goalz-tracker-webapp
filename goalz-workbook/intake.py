"""The guided intake: what a new goals or results file is, and where it goes. Pure decisions, no writes.

    python3 goalz.py status <folder|workbook> --source <file> [--plan|--facts] [--product NAME] [--year YYYY]

prints `intake(...)` as JSON. The skill shows the proposals to the person to confirm or correct
(it never asks open questions it can answer from the file), then runs `goalz.py start`.

What it reads from the file (each value with the dump reference it came from):
  title, organisation, reporting period, year, goals-or-results guess, signed-or-draft guess.
What it decides from the folder:
  the workbook <Product>_<Year>.xlsx, whether it is new or gets the next version (P2, F1 …),
  the same file already imported (same content, any workbook here), other years of the product,
  workbook names that resemble the product (a typo, another alphabet), and one plain message
  saying which of these it is. A new workbook is never created without that message.
"""
from __future__ import annotations

import difflib
import hashlib
import os
import re
import unicodedata

from pages.common import WB_NAME, folder_workbooks

YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")
PERIOD_LABELS = ("отчетный период", "отчётный период", "период", "reporting period", "period")
DATE_LABELS = ("дата", "дата документа", "дата составления", "дата утверждения", "дата формирования",
               "date", "document date")
# 10.07.2026 · 2026-07-10 (a date cell reads as 2026-07-10 or 2026-07-10 00:00:00)
DATE_DMY = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(20\d\d)(?!\d)")
DATE_ISO = re.compile(r"(?<!\d)(20\d\d)-(\d\d)-(\d\d)(?!\d)")
ORG_LABELS = ("организация", "наименование дзо", "компания", "organisation", "organization", "company")
FACT_WORDS = ("факт", "fact", "результат", "result", "исполнени", "выполнени")
# a file name with one of these is a results file («Avto_facts_Q1.xlsx»); the weaker ones only when the
# name says nothing of goals («Листва итоги 9 месяцев 2026.xlsx», but «План-график выполнения» is goals)
FACT_NAME_WORDS = ("факт", "fact", "result", "результ")
FACT_NAME_WEAK = ("итоги", "итогов", "выполнени", "исполнени")
PLAN_NAME_WORDS = ("цел", "goal", "plan", "план")
FACT_HEADER = re.compile(r"(?i)^(?:факт|fact|actual)(?:\s+(?:за\s+)?\S+)?\s*[:.]?$")
AS_OF = re.compile(r"(?i)по\s+состоянию\s+на|as\s+of\s+\d")
PLAN_WORDS = ("цел", "goal", "план", "plan", "карта", "форма", "form", "okr", "kpi")
# approval evidence (SKILL.md: record approval only with evidence) — never the word inside running text
# («Комплекс мер …, утверждённый на год» is a methodology, not an approval):
# a stamp or field cell: the word alone on its first line, or with a colon or a date («УТВЕРЖДАЮ»,
# «Утверждено: Иванов И.И.», «Согласовано 16.02.2026», «Approved by …», «Дата утверждения | 16.02.2026»;
# a goal «Утверждена стратегия развития» is not one), or a title, sheet or file name that says so
# («Цели 2026 утверждены»)
_APPROVED = r"(?:утверждаю|утверждено|утверждены|утверждена|утверждён|утвержден|согласовано|подписано|подписан[аы]?|approved|signed)"
SIGNED_STAMP = re.compile(r"(?i)^\s*%s(?![а-яёa-z])\s*(?:[.!]?\s*$|:|(?:by|on)\b)" % _APPROVED)
SIGNED_DATED = re.compile(r"(?i)^\s*%s(?![а-яёa-z])" % _APPROVED)  # … with a date in the same cell
SIGNED_TITLE = re.compile(r"(?i)(?<![а-яёa-z])%s(?![а-яёa-z])" % _APPROVED)
SIGNED_DATE_LABEL = re.compile(r"(?i)^\s*(?:дата\s+(?:утверждения|подписания)|approval date|date (?:approved|signed))\b")
STAMP_MAX = 80  # a stamp or label is short; a longer cell is running text
TITLE_MAX = 120
DRAFT_WORDS = ("проект", "черновик", "draft", "на утвержд", "к утвержд", "для утвержд")  # checked first
# words in a file name that are not the product's name
NOISE = re.compile(r"(?i)^(цели|цель|goals?|plan|план|факт|facts?|results?|результаты?|итоги|форма\d*|form\d*|"
                   r"q[1-4]|кв\d?|[1-4]кв|20\d\d|v\d+|версия|final|draft|черновик|проект|итог|копия|copy|"
                   r"\d+)$")

# a header cell naming one period: «Q1», «1 кв.», «I квартал 2026», «План Q2», «Год», «2026 год», «FY» …
_PREFIX = r"(?:(?:план|цель|факт|plan|target|fact|итого|значение)\s+)?(?:(?:на|за)\s+)?"
_YEAR_TAIL = r"(?:\s*20\d\d)?(?:\s*(?:г\.?|года?))?"
_ROMAN = {"i": "1", "ii": "2", "iii": "3", "iv": "4"}
QUARTER_CELL = re.compile(r"(?i)^%s(?:q([1-4])|([1-4]|iv|i{1,3})[\s-]*(?:й\s*)?(?:кв\.?|квартал[а-я]*))%s$"
                          % (_PREFIX, _YEAR_TAIL))
YEAR_CELL = re.compile(r"(?i)^%s(?:fy|full year|year|год|годовой план|(?:20\d\d\s*)(?:г\.?|год))(?:\s*20\d\d)?$" % _PREFIX)
PERIOD_ORDER = ("FY", "Q1", "Q2", "Q3", "Q4")


def period_of_cell(value: str) -> str | None:
    """'1 кв.' → 'Q1', 'План на год' → 'FY'; None when the cell does not name exactly one period."""
    v = " ".join(value.replace(" ⏎ ", " ").split()).strip(" :")
    m = QUARTER_CELL.match(v)
    if m:
        n = m.group(1) or m.group(2).lower()
        return "Q" + _ROMAN.get(n, n)
    return "FY" if YEAR_CELL.match(v) else None


def periods_question(periods: list) -> str | None:
    """«В файле есть: FY и Q1 (лист Кварталы, столбцы D–E); Q2–Q4 нет. Верно?»"""
    if not periods:
        return None
    names = [p["period"] for p in periods]
    have = names[0] if len(names) == 1 else "%s и %s" % (", ".join(names[:-1]), names[-1])
    where = []
    for sheet in dict.fromkeys(p["ref"].split(" › ")[0] for p in periods):
        cols = sorted({re.match(r"[A-Z]+", p["ref"].split(" › ")[-1]).group(0) for p in periods
                       if p["ref"].split(" › ")[0] == sheet}, key=lambda c: (len(c), c))
        span = cols[0] if len(cols) == 1 else "%s–%s" % (cols[0], cols[-1])
        where.append("лист %s, %s %s" % (sheet, "столбец" if len(cols) == 1 else "столбцы", span))
    missing = [q for q in ("Q1", "Q2", "Q3", "Q4") if q not in names] + ([] if "FY" in names else ["FY"])
    runs, run = [], []
    for q in missing:  # Q2, Q3, Q4 → «Q2–Q4»
        if run and q.startswith("Q") and run[-1].startswith("Q") and int(q[1]) == int(run[-1][1]) + 1:
            run.append(q)
        else:
            if run:
                runs.append(run)
            run = [q]
    if run:
        runs.append(run)
    gone = ", ".join(r[0] if len(r) == 1 else "%s–%s" % (r[0], r[-1]) for r in runs)
    return "В файле есть: %s (%s)%s. Верно?" % (have, "; ".join(where), ("; %s нет" % gone) if gone else "")


_LAT = dict(zip("абвгдеёзийклмнопрстуфхцыэ", "abvgdeeziiklmnoprstufhcye"))
_LAT.update({"ж": "zh", "ч": "ch", "ш": "sh", "щ": "sch", "ю": "yu", "я": "ya", "ь": "", "ъ": ""})


def latin(name: str) -> str:
    """A name in plain lower-case Latin letters, so События and Sobytiya compare equal."""
    s = "".join(_LAT.get(c, c) for c in name.casefold())
    return re.sub(r"[^a-z0-9]", "", s)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def _cells(line: str):
    """'file › sheet › 6: B=Отчетный период | D=2026 год' → (ref, ['Отчетный период', '2026 год'])."""
    ref, _sep, rest = line.partition(": ")
    vals = [c.split("=", 1)[1].strip() for c in rest.split(" | ") if "=" in c]
    return ref, [v for v in vals if v]


def _found(value, ref):
    return {"value": value, "from": ref} if value else None


def iso_of(text: str) -> str | None:
    """«10.07.2026» / «2026-07-10» → '2026-07-10'; None when the text holds no valid date."""
    import datetime as dt
    m = DATE_DMY.search(text or "")
    parts = (m.group(3), m.group(2), m.group(1)) if m else None
    if parts is None:
        m = DATE_ISO.search(text or "")
        parts = m.groups() if m else None
    if parts is None:
        return None
    try:
        return dt.date(int(parts[0]), int(parts[1]), int(parts[2])).isoformat()
    except ValueError:
        return None


def dmy(iso: str) -> str:
    """'2026-07-10' → '10.07.2026'."""
    y, m, d = iso.split("-")
    return "%s.%s.%s" % (d, m, y)


def read_source(path: str, max_lines: int = 40) -> dict:
    """The facts the skill proposes for confirmation, read from the first lines of every sheet."""
    import dump
    out = {"title": None, "organisation": None, "period": None, "year": None, "date": None,
           "kind_guess": None, "signed_guess": None, "sheets": [], "periods": []}
    seen = {}
    try:
        blocks = dump.source_blocks(path)
    except (SystemExit, Exception) as e:  # noqa: BLE001 - an unreadable file is reported, not raised
        out["error"] = "cannot read %s: %s" % (os.path.basename(path), e)
        return out
    words = os.path.basename(path).casefold()
    for name, lines in blocks:
        out["sheets"].append(name.lstrip("= ").split(" › ")[-1])
        words += " " + name.casefold()
        sheet = out["sheets"][-1]
        for line in lines[:max_lines]:
            ref, vals = _cells(line)
            row = ref.rsplit(" › ", 1)[-1]
            for cell in line.partition(": ")[2].split(" | "):
                col, _eq, value = cell.partition("=")
                period = period_of_cell(value) if _eq else None
                if period and period not in seen:
                    seen[period] = "%s › %s%s" % (sheet, col.strip(), row)
            words += " " + " ".join(vals).casefold()
            if not vals:
                continue
            if out["title"] is None and len(vals) == 1 and len(vals[0]) > 12:
                out["title"] = _found(vals[0].replace(" ⏎ ", " ")[:160], ref)
            label = vals[0].casefold().rstrip(":")
            # a "label | value" line (a header row has many cells and is skipped)
            if len(vals) == 2 and out["period"] is None and label in PERIOD_LABELS:
                out["period"] = _found(vals[1], ref)
            if len(vals) == 2 and out["organisation"] is None and label in ORG_LABELS:
                out["organisation"] = _found(vals[1], ref)
            if len(vals) == 2 and out["date"] is None and label in DATE_LABELS:
                out["date"] = _found(iso_of(vals[1]), ref)
    if out["date"] is None and out["title"]:  # «Карта целей … от 10.07.2026»
        m = re.search(r"(?i)\bот\s+(\S+)", out["title"]["value"])
        out["date"] = _found(iso_of(m.group(1)) if m else None, out["title"]["from"])
    for src in (out["period"], out["title"]):
        m = src and YEAR.search(src["value"])
        if m:
            out["year"] = _found(m.group(1), src["from"])
            break
    if out["year"] is None:
        m = YEAR.search(os.path.basename(path)) or YEAR.search(" ".join(out["sheets"]))
        if m:
            out["year"] = _found(m.group(1), os.path.basename(path))
    out["periods"] = [{"period": p, "ref": seen[p]} for p in PERIOD_ORDER if p in seen]
    fact = sum(words.count(w) for w in FACT_WORDS)
    plan = sum(words.count(w) for w in PLAN_WORDS)
    name = os.path.basename(path).casefold()
    as_of = any(AS_OF.search((src or {}).get("value") or "") for src in (out["period"], out["title"]))
    if any(w in name for w in FACT_NAME_WORDS):
        out["kind_guess"] = "facts"
    elif any(w in name for w in PLAN_NAME_WORDS):
        out["kind_guess"] = "plan"
    elif any(w in name for w in FACT_NAME_WEAK):
        out["kind_guess"] = "facts"
    elif _fact_column_filled(blocks) or as_of:
        # a «Факт» column with numbers, or a period «2026 год (по состоянию на 30.09.2026)»: results,
        # though a results file repeats every goal (and so says «цель», «план» more often than «факт»)
        out["kind_guess"] = "facts"
    else:
        out["kind_guess"] = "facts" if fact > plan else "plan"
    if any(w in words for w in DRAFT_WORDS):  # «на утверждение» is a draft, though it says «утвержд»
        out["signed_guess"] = "draft"
    elif _approval_evidence(path, blocks):
        out["signed_guess"] = "signed"
    return out


def _number(text: str) -> bool:
    t = text.replace(" ", "").replace(" ", "").replace(",", ".").rstrip("%")
    try:
        float(t)
    except ValueError:
        return False
    return True


def _fact_column_filled(blocks, at_least: int = 3) -> bool:
    """True when a header cell «Факт» (also «Факт 2026», «Факт за Q1», «Fact») has numbers under it in
    at least `at_least` rows. A goals form often has the column empty («-») for the results to come."""
    for _name, lines in blocks:
        cols, filled = set(), 0
        for line in lines:
            for cell in line.partition(": ")[2].split(" | "):
                col, eq, value = cell.partition("=")
                if not eq:
                    continue
                col, value = col.strip(), value.strip()
                if FACT_HEADER.match(value):
                    cols.add(col)
                elif col in cols and _number(value):
                    filled += 1
            if filled >= at_least:
                return True
    return False


def _approval_evidence(path: str, blocks) -> bool:
    """True when the file shows an approval: a stamp or field cell, or a title / sheet / file name that
    says approved. The word inside running text (a methodology, a goal's description) is no evidence."""
    names = [os.path.splitext(os.path.basename(path))[0]] + [n.lstrip("= ").split(" › ")[-1] for n, _l in blocks]
    if any(SIGNED_TITLE.search(n) for n in names):
        return True
    for _name, lines in blocks:
        for line in lines:
            _ref, vals = _cells(line)
            heads = [v.split(" ⏎ ")[0].strip() for v in vals]
            if len(vals) == 1 and len(vals[0]) <= TITLE_MAX and SIGNED_TITLE.search(vals[0]):
                return True  # a title row
            for n, (val, head) in enumerate(zip(vals, heads)):
                if len(head) > STAMP_MAX:
                    continue
                if SIGNED_STAMP.match(head) or (SIGNED_DATED.match(head) and iso_of(head)):
                    return True
                # «Дата утверждения | 16.02.2026»: the field counts only with a date filled in
                if SIGNED_DATE_LABEL.match(head) and any(iso_of(v) for v in [val] + vals[n + 1:n + 2]):
                    return True
    return False


def product_from_name(path: str) -> str | None:
    """'Доставка_цели_2026.xlsx' → 'Доставка'; None when the name is only noise ('goals_v2.xlsx')."""
    stem = os.path.splitext(os.path.basename(path))[0]
    parts = [p for p in re.split(r"[\s_\-.()]+", stem) if p and not NOISE.match(p)]
    return " ".join(parts) if parts else None


def _imported(folder: str, digest: str, loaded: dict | None = None) -> list:
    """Iterations (in any workbook of the folder) whose kept source has this exact content.
    `loaded`: {path: Workbook or None} read once and shared with the caller."""
    out = []
    if not os.path.isdir(folder):
        return out
    src_dir = os.path.join(folder, "sources")
    for product, year, path in folder_workbooks(folder):
        wb = _load(path, loaded)
        if wb is None:
            continue
        for it in wb.iterations():
            f = os.path.join(src_dir, it.get("source_file") or "")
            if it.get("source_file") and os.path.isfile(f) and sha256(f) == digest:
                out.append({"workbook": os.path.basename(path), "iteration_id": it["iteration_id"], "type": it["type"],
                            "label": labels_of(wb).get(it["iteration_id"], "")})
    return out


def _load(path: str, loaded: dict | None = None):
    from workbook import Workbook
    if loaded is not None and path in loaded:
        return loaded[path]
    try:
        wb = Workbook.load(path)
    except Exception:  # noqa: BLE001 - a broken workbook is reported by status, not here
        wb = None
    if loaded is not None:
        loaded[path] = wb
    return wb


def _versions(path: str, loaded: dict | None = None) -> list:
    wb = _load(path, loaded)
    return [it["iteration_id"] for it in wb.iterations()] if wb else []


def as_what(label: str) -> str:
    """The phrase after «… уже есть в <книге> как …»: «цели, утверждённые 14.02.2026», «черновик от …»,
    «файл от …»."""
    if label.startswith("утверждены"):
        return "цели, утверждённые" + label[len("утверждены"):]
    return label or "одна из версий"


def labels_of(wb) -> dict:
    """{iteration id: the name the person sees}: goals as on the pages (never a code), results
    «файл от ДД.ММ.ГГГГ» (an undated one «файл результатов №N»)."""
    from pages.goals import version_names
    from pages.words import version_label
    out = {}
    for n, it in enumerate(wb.fact_iterations(), 1):
        dated = (it.get("source_date") or it.get("received_date") or "").strip()
        out[it["iteration_id"]] = version_label(it) if dated else "файл результатов №%d" % n
    out.update(version_names(wb))
    return out


def similar(product: str, books: list) -> list:
    """Workbooks whose product name resembles `product` but is not it (typo, case, other alphabet)."""
    out = []
    product = unicodedata.normalize("NFC", product)  # a macOS file name is decomposed (е + ̈ for ё)
    want = latin(product)
    for p, y, path in books:
        p = unicodedata.normalize("NFC", p)
        if p == product:
            continue
        have = latin(p)
        ratio = difflib.SequenceMatcher(None, want, have).ratio() if want and have else 0
        if p.casefold() == product.casefold() or have == want or ratio >= 0.75 \
                or (min(len(want), len(have)) >= 4 and (want in have or have in want)):
            out.append({"workbook": os.path.basename(path), "product": p, "year": y,
                        "why": "same name in other letters" if have == want else "similar name"})
    return out


def intake(folder: str, source: str, kind: str | None = None, product: str | None = None,
           year: int | None = None) -> dict:
    """Everything the guided start needs, as plain data. `kind` is plan | facts (None = guess)."""
    kind = "facts" if kind == "fact" else kind
    folder = os.path.abspath(folder)
    found = read_source(source)
    books = [b for b in (folder_workbooks(folder) if os.path.isdir(folder) else [])
             if os.path.abspath(b[2]) != os.path.abspath(source)]  # a source named like a workbook is not one
    loaded = {}  # every workbook of the folder read once
    proposed = {
        "product": product or product_from_name(source) or (found["organisation"] or {}).get("value"),
        "product_from": "given" if product else ("file name" if product_from_name(source) else
                                                 ("organisation" if found["organisation"] else None)),
        "year": year or (int(found["year"]["value"]) if found["year"] else None),
        "kind": kind or found["kind_guess"],
        "kind_from": "given" if kind else "guess from the file",
        "signed": found["signed_guess"] or "ask",
    }
    out = {"source": os.path.basename(source), "folder": folder, "read_from_file": found, "proposed": proposed,
           "workbooks_here": [{"workbook": os.path.basename(p), "product": pr, "year": y, "versions": _versions(p, loaded)}
                              for pr, y, p in books]}
    digest = sha256(source)
    out["already_imported"] = _imported(folder, digest, loaded)
    pr, yr = proposed["product"], proposed["year"]
    ask = [k for k, v in (("product", pr), ("year", yr)) if not v]
    out["same_product_other_years"] = [os.path.basename(p) for q, y, p in books if pr and q == pr and y != yr]
    out["similar_names"] = similar(pr, books) if pr else []
    target = "%s_%s.xlsx" % (pr, yr) if not ask else None
    out["workbook"] = target
    exists = bool(target) and os.path.exists(os.path.join(folder, target))
    wb = _load(os.path.join(folder, target), loaded) if exists else None
    vers = [it["iteration_id"] for it in wb.iterations()] if wb else []
    plans = [v for v in vers if v.startswith("P")]
    names = labels_of(wb) if wb else {}
    nums = lambda pre: max([int(v[1:]) for v in vers if v.startswith(pre) and v[1:].isdigit()] or [0]) + 1
    out["next_version"] = ("P%d" % nums("P")) if proposed["kind"] == "plan" else ("F%d" % nums("F"))
    out["periods"] = found["periods"]
    out["periods_question"] = periods_question(found["periods"])
    # the goals versions to compare with (journey step 2), by the names the person sees
    out["versions"] = [{"label": names[v], "id": v} for v in plans]
    # the draft's date when the file states one («черновик от 10.07.2026»); else the dateless wording
    dated = (" от %s" % dmy(found["date"]["value"])) if found.get("date") else ""
    if out["already_imported"]:
        hit = out["already_imported"][0]
        out["action"] = "already_imported"
        out["message"] = ("%s уже есть в %s как %s (то же содержимое): добавлять нечего."
                          % (out["source"], hit["workbook"], as_what(hit["label"])))
    elif ask:
        out["action"] = "ask"
        out["message"] = "Не удалось прочитать из файла %s: подскажите, пожалуйста." % " и ".join(
            {"product": "продукт", "year": "год"}[k] for k in ask)
    elif exists:
        out["action"] = "new_version"
        if proposed["kind"] != "plan" and not plans:
            out["action"] = "needs_goals_first"
            out["message"] = ("%s есть, но целей в ней ещё нет, а результаты считаются по целям. "
                              "Сначала дайте файл целей для %s %s." % (target, pr, yr))
        else:
            out["message"] = "%s уже есть (%s); этот файл станет %s." % (
                target, ", ".join(names[v] for v in vers) or "версий пока нет",
                ("новым черновиком" + dated) if proposed["kind"] == "plan" else "новым файлом результатов")
    else:
        out["action"] = "new_workbook"
        if proposed["kind"] != "plan":
            out["action"] = "needs_goals_first"
            out["message"] = ("Книги для %s %s в этой папке ещё нет, а результаты считаются по целям. "
                              "Сначала дайте файл целей для %s %s." % (pr, yr, pr, yr))
        else:
            out["message"] = ("Книги для %s %s в этой папке ещё нет — создам новый файл %s%s."
                              % (pr, yr, target, ("; этот файл станет черновиком" + dated) if dated else ""))
    if out["similar_names"] and out["action"] in ("new_workbook", "needs_goals_first"):
        out["confirm_first"] = ("Здесь есть книга с похожим названием: %s. Это тот же продукт? Если да — возьмём её "
                                "название; если нет — подтвердите новое название %s." % (
                                    ", ".join(s["workbook"] for s in out["similar_names"]), pr))
    elif out["same_product_other_years"] and out["action"] == "new_workbook":
        out["confirm_first"] = ("У %s есть книга за другой год (%s); этот файл начнёт %s. Подтвердите год %s."
                                % (pr, ", ".join(out["same_product_other_years"]), target, yr))
    if proposed["kind"] == "plan" and out["action"] == "new_version" and plans:
        out["later_version_of"] = plans[-1]
    return out


def workbook_target(wb_path: str):
    """(product, year) from a workbook path, or None when the name is not <Product>_<Year>.xlsx."""
    m = WB_NAME.match(unicodedata.normalize("NFC", os.path.basename(wb_path)))
    return (m.group(1), int(m.group(2))) if m else None
