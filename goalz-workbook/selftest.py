"""Run first on a new machine: python3 selftest.py

Builds the fictional demo portfolio in a temporary folder, runs the scripts on it once (new
workbook, append, check, pages, scoring) and prints PASS or FAIL per step.
Uses only the standard library; touches nothing outside the temporary folder.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import sys
import tempfile
import traceback
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

results = []


class Failed(Exception):
    pass


def need(ok, what="") -> None:
    """An explicit check: `assert` is dropped under python3 -O, this is not."""
    if not ok:
        raise Failed(str(what))


def step(name):
    def deco(fn):
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                fn()
            results.append((name, True, ""))
        except Exception:
            results.append((name, False, traceback.format_exc(limit=3) + buf.getvalue()[-1500:]))
        return fn
    return deco


def main(extra_steps=None) -> int:
    tmp = tempfile.mkdtemp(prefix="goalz-selftest-")
    print("selftest in %s (Python %s)" % (tmp, sys.version.split()[0]))

    @step("python 3.9+")
    def _():
        need(sys.version_info >= (3, 9), sys.version)

    @step("probe.py")
    def _():
        import probe
        probe.main()

    @step("scoring.py and stylesheet found")
    def _():
        from shared import goalz_css, load_scoring
        S = load_scoring()
        need(hasattr(S, "grade") and hasattr(S, "attainment"), "scoring.py has no grade/attainment")
        need("--paper" in goalz_css(), "stylesheet has no --paper")

    @step("demo portfolio (fictional products: new workbook, append, check, pages)")
    def _():
        import datetime as dt
        import goalz
        import render
        from check import run_checks
        from demo import build_demo
        from workbook import Workbook
        folder = os.path.join(tmp, "demo")
        paths = build_demo(folder)
        need(goalz.cmd_portfolio(folder, dt.date(2026, 10, 20)) == 0, "portfolio failed")
        need(os.path.exists(os.path.join(folder, "goalz.html")), "goalz.html (every page as a tab) not written")
        for name in os.listdir(folder):
            if name.endswith(".html"):
                text = open(os.path.join(folder, name), encoding="utf-8").read()
                need(text.startswith('<meta charset="utf-8">'), name)
                need(not re.search(r'(src|href)="https?://', text), "page must not load anything from the network")
        for p in paths:
            bad = run_checks(Workbook.load(p), os.path.join(folder, "sources"), base_dir=folder)
            need(not bad, bad)
        d = render.score_period(Workbook.load(os.path.join(folder, "Доставка_2026.xlsx")), "F1", "Q1")
        # objectives 50 × 1,08 + 35 × 0,92 + 15 × 0,98 = 100,9 → 1,009 → 1,01 (2 decimals, half up)
        need(str(d["final"]) == "1.01", d["final"])

    if extra_steps is not None:
        extra_steps(step, tmp)

    @step("append rejects a broken file and leaves the workbook unchanged")
    def _():
        from append import append
        wb = os.path.join(tmp, "demo", "Доставка_2026.xlsx")
        before = open(wb, "rb").read()
        errs = append(wb, "[Iterations]\niteration_id,type,scope,form,origin,signed\nP9,plan,FY,deck,harness,maybe\n")
        need(errs and open(wb, "rb").read() == before, "a broken file changed the workbook")

    ok = all(r[1] for r in results)
    for name, passed, info in results:
        print("%s  %s" % ("PASS" if passed else "FAIL", name))
        if not passed:
            print("      " + info.replace("\n", "\n      "))
    print("\nSELFTEST %s" % ("PASSED" if ok else "FAILED"))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
