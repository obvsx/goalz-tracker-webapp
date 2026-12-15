"""Minimal xlsx reader and writer, standard library only.

Writer: inline strings, a bold header row, frozen header, numbers for the
columns listed in ``Sheet.numeric``; a sheet read as raw cells (``Sheet.cells``,
the user's own sheets) is written back cell by cell. Reader: any valid xlsx,
Transitional or Strict (shared strings, rich text, inline strings, booleans,
errors, numbers), resolved through the workbook relationships rather than file
names. Every value comes back as text; cells with a percent number format are
listed apart (``Sheet.pct``), as Excel stores 95 % as 0.95.
"""
from __future__ import annotations

import os
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PNS = "http://schemas.openxmlformats.org/package/2006/relationships"
# Excel's "Strict Open XML Spreadsheet" names the same parts in other namespaces
RNS_STRICT = "http://purl.oclc.org/ooxml/officeDocument/relationships"


@dataclass
class Sheet:
    name: str
    header: list
    rows: list
    numeric: set = field(default_factory=set)
    state: str = "visible"      # or "hidden"
    pct: set = field(default_factory=set)    # (row in rows, col) of percent-formatted number cells
    cells: dict = None          # {(row, col): text}, 0-based: written as they are instead of header/rows
    num_cells: set = field(default_factory=set)  # the cells of `cells` that were numbers


# ---------------------------------------------------------------- writing

_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def safe_file_part(name: str) -> str:
    """A product name as part of a file name: no folder separators or characters Windows refuses."""
    return _UNSAFE.sub("_", name).strip(" .") or "_"

def _col_letter(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


_NUM_RE = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")
_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _cell(ref: str, value: str, numeric: bool, style: int) -> str:
    s = ' s="%d"' % style if style else ""
    if value == "" or value is None:
        return ""
    value = str(value)
    if numeric and _NUM_RE.match(value):
        return '<c r="%s"%s><v>%s</v></c>' % (ref, s, value)
    text = escape(_BAD_XML.sub("", value))
    return '<c r="%s"%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, s, text)


def _raw_sheet_xml(sh: Sheet) -> str:
    """A sheet kept as its cells: every cell where it was, numbers as numbers, nothing added."""
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="%s" xmlns:r="%s"><sheetData>' % (NS, RNS)]
    rows = {}
    for (r, c), v in sh.cells.items():
        rows.setdefault(r, []).append((c, v))
    for r in sorted(rows):
        cells = "".join(_cell(_col_letter(c) + str(r + 1), v, (r, c) in sh.num_cells, 0) for c, v in sorted(rows[r]))
        out.append('<row r="%d">%s</row>' % (r + 1, cells))
    out.append("</sheetData></worksheet>")
    return "".join(out)


def _sheet_xml(sh: Sheet) -> str:
    if sh.cells is not None:
        return _raw_sheet_xml(sh)
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="%s" xmlns:r="%s">' % (NS, RNS),
           '<sheetViews><sheetView workbookViewId="0">'
           '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
           '</sheetView></sheetViews><sheetData>']
    cells = "".join(_cell(_col_letter(i) + "1", h, False, 1) for i, h in enumerate(sh.header))
    out.append('<row r="1">%s</row>' % cells)
    numeric_idx = {i for i, h in enumerate(sh.header) if h in sh.numeric}
    for r, row in enumerate(sh.rows, start=2):
        cells = "".join(_cell(_col_letter(i) + str(r), v, i in numeric_idx, 0)
                        for i, v in enumerate(row))
        out.append('<row r="%d">%s</row>' % (r, cells))
    out.append("</sheetData></worksheet>")
    return "".join(out)


_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<styleSheet xmlns="%s">'
           '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
           '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
           '<fills count="2"><fill><patternFill patternType="none"/></fill>'
           '<fill><patternFill patternType="gray125"/></fill></fills>'
           '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
           '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
           '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
           '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
           '</styleSheet>') % NS


def write_workbook(path: str, sheets: list) -> None:
    tmp = path + ".tmp"
    n = len(sheets)
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>',
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
    for i in range(1, n + 1):
        ct.append('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % i)
    ct.append("</Types>")
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="%s"><Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>') % PNS
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<workbook xmlns="%s" xmlns:r="%s"><sheets>' % (NS, RNS)]
    wbrels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
              '<Relationships xmlns="%s">' % PNS]
    for i, sh in enumerate(sheets, start=1):
        st = ' state="hidden"' if sh.state == "hidden" else ""
        wb.append('<sheet name="%s" sheetId="%d"%s r:id="rId%d"/>' % (escape(sh.name, {'"': "&quot;"}), i, st, i))
        wbrels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i, i))
    wb.append("</sheets></workbook>")
    wbrels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' % (n + 1))
    wbrels.append("</Relationships>")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", "".join(ct))
            z.writestr("_rels/.rels", rels)
            z.writestr("xl/workbook.xml", "".join(wb))
            z.writestr("xl/_rels/workbook.xml.rels", "".join(wbrels))
            z.writestr("xl/styles.xml", _STYLES)
            for i, sh in enumerate(sheets, start=1):
                z.writestr("xl/worksheets/sheet%d.xml" % i, _sheet_xml(sh))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):  # a failed write leaves the workbook as it was and no .tmp behind
            os.remove(tmp)


# ---------------------------------------------------------------- reading

def _num_text(v: str) -> str:
    try:
        f = float(v)
    except ValueError:
        return v
    if f != f or f in (float("inf"), float("-inf")):
        return v
    if f.is_integer() and abs(f) < 1e16:
        return str(int(f))
    return repr(f)


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _text_of(el, q: str) -> str:
    # <si> or <is>: either <t> directly or rich-text runs <r><t>; skip phonetic <rPh>.
    parts = []
    for child in el:
        tag = child.tag.replace(q, "")
        if tag == "t":
            parts.append(child.text or "")
        elif tag == "r":
            for t in child.iter(q + "t"):
                parts.append(t.text or "")
    return "".join(parts)


def _q(root) -> str:
    """'{namespace}' of a part's root element: Transitional and Strict files alike."""
    return root.tag[:root.tag.index("}") + 1] if root.tag.startswith("{") else ""


def _resolve(base_dir: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    parts = (base_dir + "/" + target).split("/")
    out = []
    for p in parts:
        if p == "..":
            if out:
                out.pop()
        elif p and p != ".":
            out.append(p)
    return "/".join(out)


def _workbook_part(z: zipfile.ZipFile) -> str:
    root = ET.fromstring(z.read("_rels/.rels"))
    for rel in root:
        if rel.get("Type", "").endswith("/officeDocument"):
            return _resolve("", rel.get("Target"))
    return "xl/workbook.xml"


_PCT_BUILTIN = {9, 10}  # 0% and 0.00%


def _percent_styles(z: zipfile.ZipFile, part: str | None) -> set:
    """Indexes of cellXfs whose number format shows a percent (built-in 9/10 or a custom code with %)."""
    if not part or part not in z.namelist():
        return set()
    root = ET.fromstring(z.read(part))
    q = _q(root)
    custom = {}
    for nf in root.iter(q + "numFmt"):
        code = re.sub(r'"[^"]*"|\\.', "", nf.get("formatCode") or "")  # quoted text and \% are not a percent
        custom[nf.get("numFmtId")] = "%" in code
    out = set()
    xfs = root.find(q + "cellXfs")
    for i, xf in enumerate(xfs if xfs is not None else []):
        fid = xf.get("numFmtId") or "0"
        if (fid.isdigit() and int(fid) in _PCT_BUILTIN) or custom.get(fid):
            out.add(i)
    return out


@dataclass
class RawSheet:
    name: str
    state: str
    cells: dict                 # {(row, col): text}, 0-based
    pct: set                    # cells with a percent number format (numbers only)
    nums: set                   # cells stored as numbers


def read_raw(path: str) -> list:
    """[RawSheet] in workbook order."""
    with zipfile.ZipFile(path) as z:
        wb_part = _workbook_part(z)
        wb_dir = wb_part.rsplit("/", 1)[0] if "/" in wb_part else ""
        rels_part = (wb_dir + "/" if wb_dir else "") + "_rels/" + wb_part.rsplit("/", 1)[-1] + ".rels"
        rels = {}
        shared_part = styles_part = None
        for rel in ET.fromstring(z.read(rels_part)):
            target = _resolve(wb_dir, rel.get("Target"))
            rels[rel.get("Id")] = target
            if rel.get("Type", "").endswith("/sharedStrings"):
                shared_part = target
            elif rel.get("Type", "").endswith("/styles"):
                styles_part = target
        shared = []
        if shared_part and shared_part in z.namelist():
            root = ET.fromstring(z.read(shared_part))
            q = _q(root)
            for si in root.iter(q + "si"):
                shared.append(_text_of(si, q))
        pct_styles = _percent_styles(z, styles_part)
        wb = ET.fromstring(z.read(wb_part))
        out = []
        for sh in wb.iter(_q(wb) + "sheet"):
            rid = sh.get("{%s}id" % RNS) or sh.get("{%s}id" % RNS_STRICT)
            part = rels.get(rid)
            if not part or part not in z.namelist():
                continue
            cells, pct, nums = {}, set(), set()
            root = ET.fromstring(z.read(part))
            q = _q(root)
            auto_row = 0
            for row in root.iter(q + "row"):
                r_attr = row.get("r")
                r = int(r_attr) - 1 if r_attr else auto_row
                auto_row = r + 1
                auto_col = 0
                for c in row.iter(q + "c"):
                    ref = c.get("r")
                    col = _col_index(ref) if ref else auto_col
                    auto_col = col + 1
                    t = c.get("t", "n")
                    v = c.find(q + "v")
                    if t == "inlineStr":
                        is_ = c.find(q + "is")
                        val = _text_of(is_, q) if is_ is not None else ""
                    elif v is None:
                        val = ""
                    elif t == "s":
                        idx = int(v.text or 0)
                        val = shared[idx] if idx < len(shared) else ""
                    elif t == "b":
                        val = "TRUE" if (v.text or "") == "1" else "FALSE"
                    elif t in ("e", "str"):
                        val = v.text or ""
                    else:
                        val = _num_text(v.text or "")
                        nums.add((r, col))
                        s_attr = c.get("s")
                        if s_attr and s_attr.isdigit() and int(s_attr) in pct_styles:
                            pct.add((r, col))
                    if val != "":
                        cells[(r, col)] = val
            out.append(RawSheet(sh.get("name"), sh.get("state", "visible"), cells, pct & set(cells), nums & set(cells)))
        return out


def read_sheets_raw(path: str) -> list:
    """[(name, state, {(row, col): text})] in workbook order. Rows/cols are 0-based."""
    return [(s.name, s.state, s.cells) for s in read_raw(path)]


def table_of(raw: RawSheet) -> Sheet:
    """A raw sheet as a table: row 1 is the header, the rows below are as wide as the widest row."""
    cells = raw.cells
    if not cells:
        return Sheet(raw.name, [], [], state=raw.state)
    width = max(c for _, c in cells) + 1
    height = max(r for r, _ in cells) + 1
    header = [cells.get((0, c), "") for c in range(width)]
    while header and header[-1] == "":
        header.pop()
    rows = [[cells.get((r, c), "") for c in range(width)] for r in range(1, height)]
    while rows and not any(rows[-1]):
        rows.pop()
    pct = {(r - 1, c) for r, c in raw.pct if r >= 1}
    return Sheet(raw.name, header, rows, state=raw.state, pct=pct)


def read_workbook(path: str) -> list:
    """[Sheet], each as a table (table_of)."""
    return [table_of(raw) for raw in read_raw(path)]
