"""ЦЕЛИ tab: one goals version, with track changes against an earlier one (spec 2026-12-14 "ЦЕЛИ tab",
mockup product-goals-ru-v8b).

Columns: Цель (name + its weight) · Вес в итоге · Метрика · План <квартал> · План на год · Методика (i) ·
Бенчмарк; with FY selected the quarter column is left out. No «Замечания» column (parity №24): a row with
remarks or data problems gets a mark after its name, the texts in a bubble (pages/issues.py issues_mark). Objectives come in source order,
then RUN (its last line is the корректирующий коэффициент, an ordinary line with its own weight) and
Мониторинг («не входит в итог»).

Matching comes from the workbook (change_kind, came_from) through changes.py; nothing is re-matched
here. Every (version, compared-with) pair is rendered once; the state script shows the chosen one, so
the page works from disk without a server."""
from __future__ import annotations

import changes as CH
from pages import common as C
from pages import diff as D
from pages.issues import issues_mark, problems_of
from pages.columns import GOALS_COLS, GOALS_FY_COLS, colgroup
from pages.results import missing_of
from pages.shell import esc
from pages.symbols import MOVED, MOVED_ICON_SVG, STATE_MARK, WARNING
from pages.words import RU, version_label

SR = D.SR_RU  # the words screen readers hear for struck / new values
DIRECTION_WORDS = {"higher_better": "больше — лучше", "lower_better": "меньше — лучше",
                   "fixed": "фиксированная цель", "unknown": "не указано", "": "не указано"}
FROM_WORD = {"moved": "перенесено из", "split": "выделено из", "merged": "объединено из"}
TO_WORD = {"moved": "перенесено в", "split": "разделено на", "merged": "объединено в"}
BADGE_WORD = {"new": "новая", "removed": "удалена"}  # the legend's «Строки целиком» words
KIND_WORD = {CH.RESTRUCTURED: "перестроено"}
LOW_CONFIDENCE = "сопоставлено по похожей формулировке — проверьте, что это та же цель"
FIRST_DRAFT = "первый черновик — сравнивать не с чем"
FIRST_APPROVED = "первая версия — сравнивать не с чем"  # the first version is already approved
MORE, LESS = "показать всё", "свернуть"  # a long methodology: 3 lines, these open / close it (pages/kit.js)
EMPTY = C.EMPTY


def row_open_id(b: str, a: str | None, period: str, item_id: str) -> str:
    """The id an item row of version `b` (compared with `a`) in a period's table opens by: what
    Карта продуктов links to (#tab=goals&version=…&compare=…&open=…). Its form never changes (R3)."""
    return "gl-" + D.anchor_id("%s%s-%s" % (b, a or "", period), item_id)[3:]


def version_names(wb) -> dict:
    """{plan id: «черновик от ДД.ММ.ГГГГ» / «утверждены ДД.ММ.ГГГГ»}; a version without a date is
    «черновик №N» (N its place in the workbook), and equal names get «(1)», «(2)»: never a code."""
    out = {}
    for n, p in enumerate(wb.plan_iterations(), 1):
        lab = version_label(p).rstrip()
        if lab.endswith(" от") or lab in (RU["draft"], RU["approved"]):
            lab = "%s №%d" % (RU["approved"] if (p.get("signed") or "").strip().lower() == "yes" else RU["draft"], n)
        out[p["iteration_id"]] = lab
    same = {}
    for iid, lab in out.items():
        same.setdefault(lab, []).append(iid)
    for lab, iids in same.items():
        if len(iids) > 1:
            for k, iid in enumerate(iids, 1):
                out[iid] = "%s (%d)" % (lab, k)
    return out


# ---------------------------------------------------------------- pieces

def num_cell(old: str, new: str, fmt, compared: bool = True) -> str:
    """A number with its change, old above new (pages/diff.py); equal values show plainly, none as «—»."""
    if not compared:
        old = new
    out = D.num_change(old, new, fmt, stacked=True, sr=SR)
    if out and "<" not in out and CH._dec(new) is None:
        out = '<span class="tgt-text">%s</span>' % out  # a worded target wraps between words
    return out or EMPTY


def text_diff(old: str, new: str) -> str:
    return D.text_diff(old, new, sr=SR)


def _links(word: str, ids, scope: str, prefix: str = "") -> str:
    """The moved icon(s) at the start of the metric cell, each a link to the other place («перенесено в G04.KR4»)."""
    return "".join('<a class="mv-icon chg-only" href="#%s" aria-label="%s" title="%s">%s</a>' % (
        esc(D.anchor_id(scope, prefix + i)), esc("%s %s" % (word, i)), esc("%s %s" % (word, i)), MOVED_ICON_SVG) for i in ids)


def _badge(kind: str) -> str:
    return '<span class="badge badge-%s">%s</span>' % (kind, esc(BADGE_WORD.get(kind, kind)))


def _wfmt(v, dec=2):
    """A weight, already percent of the whole scorecard (weights.shown_plan), with the decimals of the
    table's weights (C.set_decimals, parity №12): «8,8 %», «0,0 %» or «8,75 %», «0,00 %»."""
    d = CH._dec(v)
    if d is None:
        return v or ""
    return C.weight(d, dec)


def _vfmt(v):
    return C.value(v) if CH._dec(v) is not None else (v or "")


def _target(r: dict) -> str:
    return (r or {}).get("target_value") or (r or {}).get("target_text", "")


def _warn(text: str, eased: bool = False) -> str:
    """⚠ with its words in the title and for screen readers; `eased` marks a target or minimum that got
    easier (class pg-warn-eased: one per eased item, the summary line's «легче» count)."""
    return '<span class="pg-warn%s chg-only" title="%s">%s<span class="sr-only"> %s</span></span>' % (
        " pg-warn-eased" if eased else "", esc(text), WARNING, esc(text))


def _reason(item: dict) -> str:
    return (item or {}).get("change_note") or "причина не указана"


def _eased_target(chg: CH.ItemChange | None, period: str, item: dict) -> str:
    """⚠ after the plan of `period` when its target got easier, with the reason given."""
    for fc in (chg.changes if chg else ()):
        if fc.period == period and fc.field == "target_value" and "eased" in fc.flags:
            return _warn("план стал легче: %s → %s — %s" % (_vfmt(fc.old), _vfmt(fc.new), _reason(item)), eased=True)
    return ""


def _eased_minimum(chg: CH.ItemChange | None, period: str | None, item: dict) -> str:
    """⚠ texts for a minimum that got easier: the plan's min_value in the shown period, or the item's
    threshold_min (no period). Shown on the «Мин. порог» line of the (i) pop-up and on the (i) itself."""
    out = []
    for fc in (chg.changes if chg else ()):
        if "eased" not in fc.flags:
            continue
        if (fc.field == "min_value" and fc.period == period) or (fc.field == "threshold_min" and fc.period is None):
            out.append("мин. порог стал легче: %s → %s — %s" % (_vfmt(fc.old), _vfmt(fc.new), _reason(item)))
    return "; ".join(out)


def instrumental(name: str) -> str:
    """A version name after «с»: «утверждены 16.02.2026» → «утверждёнными 16.02.2026», «черновик от …» →
    «черновиком от …», «черновик №2» → «черновиком №2»."""
    for nom, ins in ((RU["approved"], "утверждёнными"), (RU["draft"], "черновиком")):
        if name.startswith(nom):
            return ins + name[len(nom):]
    return name


def _moves(chg: CH.ItemChange, wb, a: str, b: str, names: dict) -> str:
    if chg.kind != CH.RESTRUCTURED:
        return ""
    adj = (wb.iteration(b) or {}).get("based_on") or ""
    btn = ""
    if adj and adj != a:
        btn = ' <button type="button" class="pg-link-btn" data-action="compare" data-compare="%s">сравнить с %s</button>' % (
            esc(adj), esc(instrumental(names.get(adj, ""))))
    return '<span class="pg-move chg-only">%s перестроено по сравнению с %s — сравните пошагово%s</span>' % (
        MOVED, esc(instrumental(names.get(a, ""))), btn)


def _popover(open_id: str, prow: dict, oprow: dict, item: dict, prev: dict | None, chg=None, period=None) -> str:
    """The (i) of the methodology cell: Мин. порог, Цель, Макс. порог, Направление, Формула, one per line;
    «Причина» when the version gives one for its changes. An eased minimum puts ⚠ on its line and on the (i)."""
    cmp = prev is not None
    min_warn = _eased_minimum(chg, period, item) if cmp else ""
    vals = [("Мин. порог", num_cell(oprow.get("min_value", ""), prow.get("min_value", ""), _vfmt, cmp)
             + (_warn(min_warn) if min_warn else "")),
            ("Цель", num_cell(_target(oprow), _target(prow), _vfmt, cmp)),
            ("Макс. порог", num_cell(oprow.get("max_value", ""), prow.get("max_value", ""), _vfmt, cmp))]
    d_new = DIRECTION_WORDS.get(item.get("direction", ""), item.get("direction", ""))
    d_old = DIRECTION_WORDS.get((prev or item).get("direction", ""), "")
    vals.append(("Направление", esc(d_new) if d_old == d_new else text_diff(d_old, d_new)))
    vals.append(("Формула", (text_diff(prev.get("formula", ""), item.get("formula", "")) if cmp
                             else esc(item.get("formula", ""))) or EMPTY))
    if cmp and chg is not None and chg.kind != "same" and item.get("change_note"):
        vals.append(("Причина", esc(item["change_note"])))
    return ('<details class="mi" data-open-id="%s"><summary title="Порог, цель, направление и формула">'
            '<span aria-hidden="true">(i)</span><span class="sr-only">Порог, цель, направление и формула</span>%s</summary>'
            '<dl class="mi-pop">%s</dl></details>') % (
        esc(open_id), _warn(min_warn, eased=True) if min_warn else "",
        "".join("<dt>%s</dt><dd>%s</dd>" % (k, v) for k, v in vals))


def _group_order(entries):
    """entries: [(item dict, ItemChange)] → [(key, objective entry | None, [entries])]: objectives in
    source order, then RUN (KPI lines, the correction line last), then Мониторинг."""
    objs, by_obj, others = [], {}, {}
    for e in entries:
        it = e[0]
        if it["kind"] == "objective":
            g = [it["item_id"], e, []]
            objs.append(g)
            by_obj[it["item_id"]] = g
    for e in entries:
        it = e[0]
        if it["kind"] == "kr":
            g = by_obj.get(it.get("parent_id"))
            if g is None:
                g = [it.get("parent_id") or "?", None, []]
                objs.append(g)
                by_obj[g[0]] = g
            g[2].append(e)
        elif it["kind"] in ("kpi", "correction", "monitoring"):
            others.setdefault(it["kind"], []).append(e)
    run = others.get("kpi", []) + others.get("correction", [])
    tail = ([("run", None, run)] if run else []) + ([("monitoring", None, others["monitoring"])] if "monitoring" in others else [])
    return [tuple(g) for g in objs] + tail


# ---------------------------------------------------------------- one table

def version_table(wb, a: str | None, b: str, period: str, issues_for, issue_word, names: dict | None = None) -> str:
    """Version `b` (compared with `a`, or alone) for one period: a quarter shows its plan and the year's."""
    import weights  # every weight as a share of the whole scorecard (the workbook keeps the source's too)
    names = names if names is not None else version_names(wb)
    quarter = period != "FY"
    pb = {(r["item_id"], r["period"]): r for r in weights.shown_plan(wb, b)}
    pa = {(r["item_id"], r["period"]): r for r in weights.shown_plan(wb, a)} if a else {}
    chs = CH.item_changes(wb, a, b) if a else CH.item_changes(wb, b, b)
    entries = [(c.item if c.item is not None else c.prev, c) for c in chs]
    scope = "%s%s-%s" % (b, a or "", period)  # ids are unique per (version, compared-with, period) table
    items_a = {r["item_id"]: r for r in wb.items(a)} if a else {}
    outgoing = {}  # old id -> [old item, kind, [new ids]]
    for c in (chs if a else []):
        if c.kind in TO_WORD:
            for cid in c.came_from:
                if cid in items_a:
                    outgoing.setdefault(cid, [items_a[cid], c.kind, []])[2].append(c.item_id)
    moved_out = {}
    for cid, (old, k, news) in outgoing.items():
        kind = old["kind"]
        key = old.get("parent_id") or ("run" if kind in ("kpi", "correction") else kind if kind == "monitoring" else old["item_id"])
        moved_out.setdefault(key, []).append((old, k, news))

    findings_b = [f for f in wb.rows("Checks") if f.get("iteration_id") == b]

    def iss_of(it, prow):
        return issues_mark(problems_of(it, prow), [f for f in findings_b if f.get("item_id") == it["item_id"]],
                           issues_for(it["item_id"]), issue_word, uid="pop-" + D.anchor_id(scope, it["item_id"])[3:])

    def prow(pmap, iid, per=None):
        """The plan row the table reads for an item: the period's, else the year's."""
        per = per or period
        return pmap.get((iid, per)) or pmap.get((iid, "FY")) or {}

    def weight_of(pmap, iid):
        w = (pmap.get((iid, period)) or {}).get("weight", "")
        return w or (pmap.get((iid, "FY")) or {}).get("weight", "")

    def has_plan(pmap, iid):
        return bool(iid) and ((iid, period) in pmap or (iid, "FY") in pmap)

    def run_total(pmap, ids):
        ws = [CH._dec(weight_of(pmap, i)) for i in ids]
        ws = [w for w in ws if w is not None]
        return str(sum(ws)) if ws else ""

    # one number of decimals for every weight in the table, this version's and the compared one's (№12)
    def weights_shown(pmap, items):
        ids = [i["item_id"] for i in items if i["kind"] != "monitoring"]
        run = [i["item_id"] for i in items if i["kind"] in ("kpi", "correction")]
        return [weight_of(pmap, i) for i in ids] + [run_total(pmap, run)]
    wdec = C.set_decimals(weights_shown(pb, wb.items(b)) + (weights_shown(pa, wb.items(a)) if a else []))

    def wfmt(v):
        return _wfmt(v, wdec)

    def plan_cells(chg, it, old_id, cmp, moved_from=False):
        """(План <квартал>,) План на год."""
        out = []
        for per in ((period, "FY") if quarter else ("FY",)):
            new_t = _target(pb.get((it["item_id"], per))) if not moved_from else ""
            old_t = _target(pa.get((old_id, per))) if old_id else ""
            if moved_from:
                out.append('<del class="tc tc-moved">%s</del>' % esc(_vfmt(old_t)) if old_t else EMPTY)
                continue
            out.append(num_cell(old_t, new_t, _vfmt, cmp) + (_eased_target(chg, per, it) if cmp else ""))
        return out

    def weight_cell(kind, old_w, new_w, cmp):
        if kind == "monitoring":
            return EMPTY
        if kind == "correction":  # no weight is 0 %: the line counts for nothing in the total unless the source says so
            old_w, new_w = old_w or "0", new_w or "0"
        return num_cell(old_w, new_w, wfmt, cmp)

    def moved_from_row(old, k, news):
        op = prow(pa, old["item_id"])
        w = op.get("weight", "")
        cells = ['<td class="num">%s</td>' % (('<del class="tc tc-moved">%s</del>' % esc(wfmt(w))) if w else EMPTY),
                 '<td class="left metric-name">%s<del class="tc tc-moved"><span class="sr-only">было здесь </span>%s</del>'
                 ' <span class="pg-unit">%s</span></td>' % (
                     _links(TO_WORD[k], news, scope), esc(old.get("name") or "(без названия)"), esc(old.get("unit", "")))]
        cells += ['<td class="num">%s</td>' % c for c in plan_cells(None, old, old["item_id"], True, moved_from=True)]
        cells += ['<td class="left"><div class="mcell"><span class="meth">%s</span></div></td>' % esc(old.get("methodology", "")),
                  '<td class="num">%s</td>' % (esc(old.get("benchmark", "")) or EMPTY)]
        return ('<tr class="row-moved-from chg-only" id="%s" data-item="%s" data-kind="%s" data-flags="%s">' % (
            esc(D.anchor_id(scope, "from-" + old["item_id"])), esc(old["item_id"]), esc(k), esc(k)), "".join(cells))

    body = []
    for key, oentry, members in _group_order(entries):
        trs = []  # (opening <tr …>, its cells)
        for it, c in members:
            prev = c.prev if a else None
            cmp = prev is not None
            pid = prev["item_id"] if prev else None
            if c.kind != "removed" and not has_plan(pb, it["item_id"]) and not has_plan(pa, pid):
                continue
            if c.kind == "removed" and not has_plan(pa, pid):
                continue
            flags = [c.kind] + sorted(c.flags)
            open_id = row_open_id(b, a, period, it["item_id"])
            low = ""
            if a and c.low_confidence and c.kind != "new":
                low = '<span class="pg-low chg-only"><span class="wb-q">?</span> %s</span>' % LOW_CONFIDENCE
            kind = it["kind"]
            if c.kind == "removed":
                op = prow(pa, pid)
                cells = ['<td class="num">%s</td>' % (D.deleted(wfmt(op.get("weight", "")), SR)
                                                      if op.get("weight") and kind != "monitoring" else EMPTY),
                         '<td class="left metric-name">%s%s%s <span class="pg-unit">%s</span></td>' % (
                             _badge("removed"), D.deleted(it.get("name") or "(без названия)", SR), iss_of(it, op),
                             esc(it.get("unit", "")))]
                for per in ((period, "FY") if quarter else ("FY",)):
                    t = _target(pa.get((pid, per)))
                    cells.append('<td class="num">%s</td>' % (D.deleted(_vfmt(t), SR) if t else EMPTY))
                cells += ['<td class="left"><div class="mcell"><span class="meth">%s</span></div></td>' % (
                    D.deleted(it["methodology"], SR) if it.get("methodology") else ""),
                    '<td class="num">%s</td>' % EMPTY]
                trs.append(('<tr class="row-removed chg-only" id="%s" data-item="%s" data-kind="removed" data-flags="removed">' % (
                    esc(D.anchor_id(scope, it["item_id"])), esc(it["item_id"])), "".join(cells)))
                continue
            new_p, old_p = prow(pb, it["item_id"]), (prow(pa, pid) if pid else {})
            name = text_diff(prev.get("name", ""), it.get("name", "")) if cmp else esc(it.get("name") or "")
            if not (it.get("name") or "").strip():
                name = '<span class="wb-noname">%s</span>' % esc((it.get("formula") or it.get("methodology") or "(нет названия в источнике)")[:90])
            unit = text_diff(prev.get("unit", ""), it.get("unit", "")) if cmp else esc(it.get("unit", ""))
            if cmp and "unit" in c.flags:
                unit += _warn("единица изменилась — сравнивайте осторожно")
            lead, tag = "", ""  # the row-kind badge or the moved icon comes first in the metric cell
            if a and c.kind in FROM_WORD:
                lead = _links(FROM_WORD[c.kind], list(c.came_from), scope, "from-")
            elif a and c.kind == "new":
                lead = _badge("new")
            elif a and c.kind in KIND_WORD:
                tag = '<span class="pg-tag chg-only">%s</span>' % esc(KIND_WORD[c.kind])
            meth = text_diff(prev.get("methodology", ""), it.get("methodology", "")) if cmp else esc(it.get("methodology", ""))
            if cmp and "methodology" in c.flags:
                meth += _warn("методика изменилась — %s" % _reason(it))
            bench = text_diff(prev.get("benchmark", ""), it.get("benchmark", "")) if cmp else esc(it.get("benchmark", ""))
            cells = ['<td class="num">%s</td>' % weight_cell(kind, weight_of(pa, pid) if pid else "", weight_of(pb, it["item_id"]), cmp),
                     '<td class="left metric-name">%s%s%s <span class="pg-unit">%s</span>%s%s%s</td>' % (
                         lead, name, iss_of(it, new_p), unit, tag, _moves(c, wb, a, b, names) if a else "", low)]
            cells += ['<td class="num">%s</td>' % x for x in plan_cells(c, it, pid, cmp)]
            shown_per = period if (it["item_id"], period) in pb else "FY"
            cells += ['<td class="left"><div class="mcell"><div class="meth">%s</div>%s</div></td>' % (
                          D.clamped(meth or EMPTY, D.clamp_id(scope, it["item_id"], "meth"), MORE, LESS),
                          _popover("mi-" + open_id, new_p, old_p, it, prev if cmp else None, c, shown_per)),
                      '<td class="num">%s</td>' % (bench or EMPTY)]
            cls = {"new": "row-new", "moved": "row-moved-to", "split": "row-moved-to", "merged": "row-moved-to"}.get(c.kind, "") if a else ""
            trs.append(('<tr%s id="%s" data-item="%s" data-kind="%s" data-flags="%s" data-missing="%s" data-open-id="%s">' % (
                ' class="%s"' % cls if cls else "", esc(D.anchor_id(scope, it["item_id"])), esc(it["item_id"]),
                esc(c.kind if a else "same"), esc(" ".join(flags)),
                esc(" ".join(x for x in missing_of(it, prow(pb, it["item_id"], period), {}).split() if x != "results")),
                esc(open_id)), "".join(cells)))
        for old, k, news in moved_out.pop(key, []):
            trs.append(moved_from_row(old, k, news))
        if not trs:
            continue
        keep = False
        if oentry is not None:
            o, oc = oentry
            oprev = oc.prev if a else None
            gname = text_diff(oprev.get("name", ""), o.get("name", "")) if oprev else esc(o.get("name") or "(цель без названия)")
            if a and oc.kind == "removed":
                gname = _badge("removed") + D.deleted(o.get("name", ""), SR)
            elif a and oc.kind == "new":
                gname = _badge("new") + gname
            ow = num_cell(weight_of(pa, oprev["item_id"]) if oprev else "", weight_of(pb, o["item_id"]), wfmt, oprev is not None)
            goal = C.goal_cell(gname + iss_of(o, prow(pb, o["item_id"])), ow)
            keep = bool(a) and oc.kind != "same"
        elif key == "run":
            new_ids = [m[0]["item_id"] for m in members if m[1].kind != "removed"]
            old_ids = [m[1].prev["item_id"] for m in members if a and m[1].prev]
            goal = C.goal_cell("RUN", num_cell(run_total(pa, old_ids), run_total(pb, new_ids), wfmt, bool(a)))
        elif key == "monitoring":
            goal = C.goal_cell("Мониторинг", "не входит в итог")
        else:
            goal = C.goal_cell(esc(key))
        first_open, first_cells = trs[0]
        if keep:
            first_open = first_open[:-1] + " data-keep>"
        rows = [first_open + '<td class="left goal-col" rowspan="%d">%s</td>' % (len(trs), goal) + first_cells + "</tr>"]
        rows += [o + c + "</tr>" for o, c in trs[1:]]
        body.append('<tbody data-group="%s">%s</tbody>' % (esc(key), "".join(rows)))
    left = [moved_from_row(old, k, news) for v in moved_out.values() for old, k, news in v]
    if left:
        rows = [left[0][0] + '<td class="left goal-col" rowspan="%d">%s</td>' % (len(left), C.goal_cell("прежнее место")) + left[0][1] + "</tr>"]
        rows += [o + c + "</tr>" for o, c in left[1:]]
        body.append('<tbody data-group="earlier" class="chg-only">%s</tbody>' % "".join(rows))
    if not body:
        return '<p class="pg-note">В этой версии нет целей на %s.</p>' % esc(period)
    cols = GOALS_COLS if quarter else GOALS_FY_COLS
    head = "".join('<th class="%s">%s</th>' % ({"goal": "goal-col left", "metric": "left", "meth": "left"}.get(n, "num"),
                                                 esc("План %s" % period if n == "plan_q" else label)) for n, label, _w in cols)
    return D.drop_dead_links('<table class="pg-table gl-table" data-cols="%s">%s<thead><tr>%s</tr></thead>%s</table>' % (
        "goals" if quarter else "goals-fy", colgroup(cols), head, "".join(body)))


def summary_strip(wb, a: str, b: str, names: dict | None = None) -> str:
    """«По сравнению с черновиком от …: легче — N плана, амбициознее — N, перенесено KR — N, новые формулировки — N»."""
    names = names if names is not None else version_names(wb)
    s = CH.summarise(wb, a, b)
    return ('<p class="pg-summary">По сравнению с %s: легче — <b>%d</b> плана, амбициознее — <b>%d</b>, '
            'перенесено KR — <b>%d</b>, новые формулировки — <b>%d</b></p>') % (
        esc(instrumental(names.get(a, ""))), s["eased"], s["tightened"], s["moved"], s["reworded"])


def _version_date(it: dict, name: str) -> str:
    """The date on the right of a version in the drop-down: its file's date, unless the name says it."""
    from pages.words import _ru_date
    raw = it.get("source_date") or it.get("received_date") or ""
    shown = _ru_date(raw) if raw else ""
    return "" if not shown or shown in name else shown


def picker(key: str, label: str, aria: str, options_html: str, items) -> str:
    """One drop-down of the ЦЕЛИ picker (parity №22, build/parity/version-picker-approved.html): a rounded
    field with a chevron that opens a card of versions, dates on the right, the chosen one highlighted.
    The <select> underneath stays the state's source (pages/state.js); pages/kit.js keeps the two in step
    and gives the list its keys (arrows, Home, End, Enter, Esc). items: [(value, name, date)]."""
    lis = "".join(
        '<li role="option" class="vp-item" id="vp-o-%s-%s" data-value="%s" aria-selected="false" tabindex="-1">'
        '<span class="vp-name">%s%s</span><small class="vp-date">%s</small></li>' % (
            key, esc(v or "none"), esc(v),
            '<span class="vp-ok" aria-hidden="true">%s</span> ' % STATE_MARK["ok"] if name.startswith(RU["approved"]) else "",
            esc(name), esc(date)) for v, name, date in items)
    return ('<span class="vp-lbl" id="vp-l-%s">%s</span><div class="vp-dd" data-dd="%s">'
            '<select data-select="%s" aria-label="%s" hidden>%s</select>'
            '<button type="button" class="vp-btn" id="vp-b-%s" aria-haspopup="listbox" aria-expanded="false" '
            'aria-labelledby="vp-l-%s vp-b-%s"><span class="vp-val"></span><span class="vp-chev" aria-hidden="true"></span></button>'
            '<ul class="vp-menu" role="listbox" aria-labelledby="vp-l-%s" hidden>%s</ul></div>') % (
        key, esc(label), key, key, esc(aria), options_html, key, key, key, key, lis)


def available_by_version(wb) -> dict:
    """{plan id: the periods it sets goals for}: the bar greys the others while that version is picked."""
    out = {}
    for p in wb.plan_iterations():
        have = {r["period"] for r in wb.plan(p["iteration_id"])}
        out[p["iteration_id"]] = [x for x in C.PERIODS if x in have] or list(C.PERIODS)
    return out


def goals_tab(wb, issues_for, issue_word, alone: bool = False):
    """(html, config) for the tab. config: versions, ancestors, availableBy, defaults (version, compare,
    toggles). The default pair is the latest version against the one before it. `alone` (the plan_P#
    files of `--pages`) also builds each later version on its own, with «ни с чем» in the compare picker
    (config alone: state.js keeps a version alone instead of comparing it)."""
    plans = wb.plan_iterations()
    ids = [p["iteration_id"] for p in plans]
    anc = {i: C.ancestors(wb, i) for i in ids}
    names = version_names(wb)
    avail = available_by_version(wb)
    default_v = wb.latest_plan()
    default_c = (anc.get(default_v) or [None])[0]
    cfg = {"versions": ids, "ancestors": anc, "availableBy": avail,
           "defaults": {"version": default_v, "compare": default_c,
                        "toggles": {"changes": bool(default_c), "only-changed": True}}}
    if alone:
        cfg["alone"] = True
    opts = "".join('<option value="%s">%s</option>' % (esc(i), esc(names[i])) for i in reversed(ids))
    cmp_opts = ('<option value="">ни с чем</option>' if alone else "") + opts
    items = [(i, names[i], _version_date(wb.iteration(i) or {}, names[i])) for i in reversed(ids)]
    cmp_items = ([("", "ни с чем", "")] if alone else []) + items
    controls = ('<div class="pg-pick vp">%s<div class="vp-part" data-compare-part>%s'
                '<label class="vp-toggle"><input type="checkbox" role="switch" class="vp-switch" data-toggle="only-changed" '
                'aria-keyshortcuts="C"><span>только изменения</span></label></div>%s</div>') % (
        picker("version", "Версия", "Версия целей", opts, items),
        picker("compare", "сравнить с", "Сравнить с", cmp_opts, cmp_items), "".join(
                    '<span class="pg-note" data-single-note="%s" hidden>%s</span>' % (
                        esc(i), FIRST_APPROVED if (wb.iteration(i) or {}).get("signed") == "yes" else FIRST_DRAFT)
                    for i in ids if not anc.get(i)))
    panels = []
    for b in ids:
        for a in ([None] if alone else []) + (anc.get(b) or ([] if alone else [None])):
            inner = []
            if a:  # an ancestor of b (anc), so the summary never fails on the chain
                inner.append(summary_strip(wb, a, b, names))
            for period in C.PERIODS:
                if period in avail[b]:
                    tbl = version_table(wb, a, b, period, issues_for, issue_word, names)
                else:
                    tbl = '<p class="pg-note">В этой версии нет целей на %s.</p>' % esc(period)
                inner.append('<div data-period-panel="%s" hidden>%s</div><!--/period-->' % (period, tbl))
            panels.append('<div data-goals="%s|%s" hidden>%s</div>' % (esc(b), esc(a or ""), "".join(inner)))
    return controls + "".join(panels), cfg
