"""Split a multi-product company export into one file per product.

    python3 split_export.py <export.xlsx> <products.csv> [--out DIR]

products.csv has two columns, `code,product` (the value of 'Технический код участника' →
the product name used in workbook names). Rows whose code is not in products.csv are
listed and skipped, never guessed. Each output file keeps the header rows and the sheet name,
and is then parsed with skills/parse-plan.md (or parse-facts.md) into its own workbook.
"""
from __future__ import annotations

import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xlsx import Sheet, read_raw, safe_file_part, write_workbook  # noqa: E402

CODE_HEADER = "технический код участника"


def load_products(path: str) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    out = {}
    for r in rows:
        if len(r) >= 2 and r[0].strip() and r[0].strip().lower() != "code":
            out[r[0].strip()] = r[1].strip()
    return out


def split(export: str, products: dict, out_dir: str):
    """Returns ({product: path}, {unknown_code: row_count})."""
    target = None
    for sh in read_raw(export):
        for (r, c), v in sh.cells.items():
            if r < 30 and v.strip().lower() == CODE_HEADER:
                target = (sh, r, c)
                break
        if target:
            break
    if not target:
        raise SystemExit("no column '%s' found in %s" % (CODE_HEADER, export))
    sh, hdr_row, code_col = target
    by_row = {}
    for (r, c), v in sh.cells.items():
        by_row.setdefault(r, {})[c] = v
    by_product, unknown = {}, {}
    for r in sorted(x for x in by_row if x > hdr_row):
        code = sh.cells.get((r, code_col), "").strip()
        prod = products.get(code)
        if prod is None:
            unknown[code] = unknown.get(code, 0) + 1
            continue
        by_product.setdefault(prod, []).append(r)
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(export))[0]
    written = {}
    for prod, rows in by_product.items():
        path = os.path.join(out_dir, "%s__%s.xlsx" % (base, safe_file_part(prod)))
        # the header rows, then the product's rows; every cell as it was (a code stays text, a number a number)
        cells, nums = {}, set()
        for new_r, r in enumerate(list(range(hdr_row + 1)) + rows):
            for c, v in by_row.get(r, {}).items():
                cells[(new_r, c)] = v
                if (r, c) in sh.nums:
                    nums.add((new_r, c))
        write_workbook(path, [Sheet(sh.name, [], [], cells=cells, num_cells=nums)])
        written[prod] = path
    return written, unknown


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    out = "."
    if "--out" in argv:
        i = argv.index("--out")
        out = argv[i + 1]
        del argv[i:i + 2]
    if len(argv) != 2:
        print(__doc__)
        return 2
    written, unknown = split(argv[0], load_products(argv[1]), out)
    for prod, path in sorted(written.items()):
        print("%s → %s" % (prod, path))
    for code, n in sorted(unknown.items()):
        print("SKIPPED unknown code %r (%d rows): add it to products.csv if it is one of yours" % (code, n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
