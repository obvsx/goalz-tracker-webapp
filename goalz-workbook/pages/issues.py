"""Remarks and data problems on the ЦЕЛИ tab. Since the parity decisions of 2026-12-15 (№24) there is no
«Замечания» column: a KR or objective with any gets one small mark (NOTE_MARK) after its name, and all
its texts show in one bubble on hover, focus or click (issues_mark, pages/kit.js).

Data problems to check come first (DATA_PROBLEM): each "field: text" part of a source_problem is named
after its field («название», «единица»; «источник» without a prefix), each check finding after its rule.
Reviewer remarks (REMARK) follow as «<категория> · <вердикт> — <текст>», category and verdict in Russian
(CATEGORY_RU, VERDICT_RU), never the issue's id. On paper the texts print under the name."""
from __future__ import annotations

import re

from pages.shell import esc
from pages.symbols import DATA_PROBLEM, NOTE_MARK, REMARK

_PREFIX = re.compile(r"\s*([^:;]{1,40}?)\s*:\s*(.+)", re.S)
# a reviewer remark's verdict as the page says it (the workbook keeps the English codes)
VERDICT_RU = {"open": "открыто", "unchecked": "не проверено", "fixed": "исправлено", "not fixed": "не исправлено",
              "partly": "частично", "obsolete": "неактуально"}
# a reviewer remark's category (spec/fields.json Issues.category) as the page says it
CATEGORY_RU = {"kr_set": "набор KR", "wording": "формулировка", "ambition": "амбициозность", "methodology": "методика",
               "consistency": "согласованность", "weight": "вес", "other": "другое"}


def category_word(code) -> str:
    """«набор KR» for kr_set; an unknown category reads «замечание», never the code."""
    return CATEGORY_RU.get((code or "").strip(), "замечание")


def problems_of(*rows) -> list:
    """The non-empty source_problem texts of the given rows, without repeats."""
    out = []
    for r in rows:
        t = ((r or {}).get("source_problem") or "").strip()
        if t and t not in out:
            out.append(t)
    return out


# the field a source_problem part is about ("unit: …"), as the badge's label says it
PART_RU = {"target": "план", "plan": "план", "fact": "факт", "result": "факт", "year": "год", "quarter": "квартал",
           "objective": "цель", "kr": "KR", "id": "код строки", "type": "тип"}


def part_label(prefix: str | None) -> str:
    """The badge label of a source_problem part: its field in Russian («единица»), «источник» without one."""
    from check import FIELD_RU
    if not prefix:
        return "источник"
    key = prefix.strip().lower().replace(" ", "_")
    return FIELD_RU.get(key) or PART_RU.get(key) or prefix


def problem_parts(text: str) -> list:
    """'name: A says x; unit: B says %' → [('название', 'name: A says x'), ('единица', 'unit: B says %')]."""
    out = []
    for part in [p.strip() for p in (text or "").split("; ") if p.strip()]:
        m = _PREFIX.match(part)
        out.append((part_label(m.group(1) if m else None), part))
    return out


def rule_label(rule: str) -> str:
    """A check rule as the badge says it: 'target_text_mismatch' → «план не совпадает с текстом» (check.RULE_RU)."""
    from check import RULE_RU
    return RULE_RU.get(rule or "", "проверка скрипта")


def _entries(problems: list, findings: list, remarks: list, verdict_word) -> list:
    """[(classes, badge label, full text)], one per label (repeated labels keep every text)."""
    entries = []  # (classes, badge label, full text)
    for t in problems:
        for label, full in problem_parts(t):
            entries.append(("iss-problem", label, full))
    for f in findings:
        if f.get("rule") == "source_problem":  # the same text as the problems above
            continue
        entries.append(("iss-problem", rule_label(f.get("rule", "")),
                        "%s: %s" % (rule_label(f.get("rule", "")), f.get("message", ""))))
    for r in remarks:
        v = verdict_word(r) or "open"
        word = VERDICT_RU.get(v, v)
        label = "%s · %s" % (category_word(r.get("category")), word)
        full = "%s — %s" % (label, r.get("text", ""))  # no issue id on screen (codes stay in the workbook)
        if r.get("evidence"):
            full += " (основание: %s)" % r["evidence"]
        entries.append(("iss-remark iss-v-%s" % v.replace(" ", "_"), label, full))
    if not entries:
        return ""
    merged = []  # one badge per label; repeated labels keep every text in one popover
    for cls, label, full in entries:
        for i, (c2, l2, f2) in enumerate(merged):
            if l2 == label and c2 == cls:
                merged[i] = (c2, l2, f2 + "\n" + full)
                break
        else:
            merged.append((cls, label, full))
    return merged


def issues_mark(problems: list, findings: list, remarks: list, verdict_word, uid: str = "iss") -> str:
    """One small mark after a name (parity №24): a button whose bubble (role tooltip) lists every data
    problem (DATA_PROBLEM) and reviewer remark (REMARK) of the row; hover, focus or click shows it (pages/kit.js), Esc
    closes it. On paper the texts print under the name. Empty when the row has none."""
    entries = _entries(problems, findings, remarks, verdict_word)
    if not entries:
        return ""
    lines = []
    for cls, label, full in entries:
        icon = REMARK if cls.startswith("iss-remark") else DATA_PROBLEM
        lines += ["%s %s" % (icon, x) for x in full.split("\n")]
    n_rem = sum(1 for c, _l, _f in entries if c.startswith("iss-remark"))
    n_prob = len(entries) - n_rem
    said = ", ".join(x for x in (("проблем в данных: %d" % n_prob) if n_prob else "",
                                 ("замечаний: %d" % n_rem) if n_rem else "") if x)
    pid = "%s-note" % uid
    return ('<span class="iss-wrap iss-note-wrap"><button type="button" class="iss iss-note%s" aria-expanded="false" '
            'aria-describedby="%s" aria-label="%s">%s</button><span class="iss-pop" id="%s" role="tooltip">%s</span>'
            '<span class="iss-print">%s</span></span>') % (
        " iss-has-problem" if n_prob else "", esc(pid), esc("Замечания (%s)" % said), NOTE_MARK, esc(pid),
        esc("\n".join(lines)), "".join("<p>%s</p>" % esc(x) for x in lines))
