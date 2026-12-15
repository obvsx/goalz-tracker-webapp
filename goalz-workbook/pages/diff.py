"""Track changes of the ЦЕЛИ tab (spec piece 2; DESIGN.md "Track changes").

Whole words and codes change as one unit (a code like G01.KR2 is never split); the classes carry
the user's colours (views/changes.css): deleted only = tc-del, replaced = tc-old + tc-text,
number up / down = tc-up / tc-down with the change arrow, a value that appeared = tc-added.
Screen readers hear было / стало / добавлено / удалено, so colour never carries the meaning alone."""
from __future__ import annotations

import difflib
import re

import changes as CH
from pages.common import safe_id
from pages.shell import esc
from pages.symbols import CHANGE_ARROW

# a word or code keeps its inner - . : / ; trailing punctuation is its own token
_TOKEN = re.compile(r"\w[\w\-.:/]*\w|\w|[^\w\s]+|\s+", re.UNICODE)


# the hidden words screen readers hear
SR_RU = {"removed": "удалено", "was": "было", "now": "стало", "added": "добавлено"}


def _sr(word: str) -> str:
    return '<span class="sr-only">%s </span>' % word


def deleted(text: str, sr: dict = SR_RU) -> str:
    """Text that is gone with nothing in its place."""
    return '<del class="tc tc-del">%s%s</del>' % (_sr(sr["removed"]), esc(text))


def old(text: str, sr: dict = SR_RU) -> str:
    """Text that something replaced."""
    return '<del class="tc tc-old">%s%s</del>' % (_sr(sr["was"]), esc(text))


def new_text(text: str, word: str = "now", sr: dict = SR_RU) -> str:
    return '<ins class="tc tc-text">%s%s</ins>' % (_sr(sr.get(word, word)), esc(text))


def added(text: str, sr: dict = SR_RU) -> str:
    """A value that appeared (no value before)."""
    return '<ins class="tc tc-added">%s%s</ins>' % (_sr(sr["added"]), esc(text))


def arrow(up: bool) -> str:
    return '<span class="tc-arrow" aria-hidden="true">%s</span>' % CHANGE_ARROW["up" if up else "down"]


def _split_ws(s: str):
    """(leading whitespace, core, trailing whitespace)."""
    core = s.strip()
    if not core:
        return s, "", ""
    i = s.index(core[0])
    return s[:i], core, s[i + len(core):]


def text_diff(old_s: str, new_s: str, sr: dict = SR_RU) -> str:
    """Old text against new text, by whole words; reformatting alone is no change."""
    old_s, new_s = old_s or "", new_s or ""
    if CH.normalise_text(old_s) == CH.normalise_text(new_s):
        return esc(new_s)
    a, b = _TOKEN.findall(old_s), _TOKEN.findall(new_s)
    ka = [" " if t.isspace() else t.casefold() for t in a]
    kb = [" " if t.isspace() else t.casefold() for t in b]
    segs = []  # [equal?, old text, new text]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        segs.append([op == "equal", "".join(a[i1:i2]), "".join(b[j1:j2])])
    # spaces between two changes belong to one run: "~~ключевым драйвером~~ главным фактором"
    merged = []
    for i, s in enumerate(segs):
        between = (s[0] and not s[2].strip() and 0 < i < len(segs) - 1
                   and not segs[i - 1][0] and not segs[i + 1][0])
        if merged and not merged[-1][0] and (not s[0] or between):
            merged[-1][1] += s[1]
            merged[-1][2] += s[2]
        elif between:
            merged.append([False, s[1], s[2]])
        else:
            merged.append(list(s))
    out = []
    for eq, ta, tb in merged:
        if eq:
            out.append(esc(tb))
            continue
        lead_b, core_b, trail_b = _split_ws(tb)
        lead_a, core_a, trail_a = _split_ws(ta)
        if core_a and core_b:
            out.append(lead_b + old(core_a, sr) + " " + new_text(core_b, sr=sr) + trail_b)
        elif core_a:
            out.append(lead_a + deleted(core_a, sr) + trail_b)
        elif core_b:
            out.append(lead_b + new_text(core_b, "added", sr) + trail_b)
        else:
            out.append(esc(tb))
    return "".join(out)


def num_change(old_v: str, new_v: str, fmt, text_old: str = "", text_new: str = "", *, stacked: bool = False,
               sr: dict = SR_RU) -> str:
    """A value with its change. Numbers: ~~120~~ 90 with the down arrow (light red) or up arrow (light green);
    a value that appeared is light blue; text values are replaced like words. Equal → plain.
    stacked (the ЦЕЛИ tab): the old number on the first line, the new one with its arrow on the second,
    old struck, a line break, then the new value with its arrow inside the <ins>."""
    old_v, new_v = old_v or "", new_v or ""
    do, dn = CH._dec(old_v), CH._dec(new_v)
    show_o = fmt(old_v) if do is not None else (text_old or old_v)
    show_n = fmt(new_v) if dn is not None else (text_new or new_v)
    if do is not None and dn is not None:
        if do == dn:
            return esc(show_n)
        up = dn > do
        if stacked:
            return '%s<br><ins class="tc tc-%s">%s%s %s</ins>' % (
                old(show_o, sr), "up" if up else "down", _sr(sr["now"]), esc(show_n), arrow(up))
        return '%s <span class="nw"><ins class="tc tc-%s">%s%s</ins>%s</span>' % (  # the arrow stays with its value
            old(show_o, sr), "up" if up else "down", _sr(sr["now"]), esc(show_n), arrow(up))
    if CH.same_value(show_o, show_n):
        return esc(show_n)
    if not show_o.strip():
        return added(show_n, sr)
    if not show_n.strip():
        return deleted(show_o, sr)
    return "%s%s%s" % (old(show_o, sr), "<br>" if stacked else " ", new_text(show_n, sr=sr))


def anchor_id(period: str, item_id: str) -> str:
    """A valid, stable HTML id for an item row in one period's table."""
    return "it-%s-%s" % (period, safe_id(item_id))


def clamp_id(scope: str, item_id: str, kind: str) -> str:
    """The stable id of a clamped cell: clamp-<period>-<item>-<meth|…> (kept open across a refresh)."""
    return "clamp-%s-%s-%s" % (scope, safe_id(item_id), kind)


def clamped(html: str, cid: str, more: str = "показать всё", less: str = "свернуть") -> str:
    """Cell content cut to 3 lines on screen, with a «показать всё» button (pages/kit.js shows it on
    overflow); the button words travel in data-more / data-less."""
    if not html:
        return ""
    words = ' data-more="%s" data-less="%s"' % (esc(more), esc(less))
    return ('<div class="clamp" id="%s">%s</div>'
            '<button type="button" class="clamp-btn" data-clamp="%s"%s hidden>%s</button>') % (
        esc(cid), html, esc(cid), words, esc(more))


_ICON_LINK = re.compile(r'<a class="(mv-icon[^"]*)" href="#([^"]+)"( aria-label="[^"]*" title="[^"]*">)(.*?)</a>', re.S)


def drop_dead_links(html: str) -> str:
    """A moved icon whose other place is not in this table (e.g. the new item has no plan for this
    quarter) stays as an icon with its title, but is no link."""
    ids = set(re.findall(r'\sid="([^"]+)"', html))
    return _ICON_LINK.sub(lambda m: m.group(0) if m.group(2) in ids else
                          '<span class="%s" role="img"%s%s</span>' % (m.group(1), m.group(3), m.group(4)), html)
