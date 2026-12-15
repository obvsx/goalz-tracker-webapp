"""Files shared with Goalz-tracker: scoring.py and the dashboard stylesheet.

There is only ever one scoring engine: `backend/app/scoring.py` of the Goalz-tracker repo. The kit
always uses its own byte-identical copy in `vendor/` (`scoring.py`, `styles.css`), so the skill
folder works on its own wherever it is copied. Keep it identical to the app's files when you update
either one.
"""
from __future__ import annotations

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
VENDOR = os.path.join(HERE, "vendor")


def scoring_path() -> str:
    return os.path.join(VENDOR, "scoring.py")


def css_path() -> str:
    return os.path.join(VENDOR, "styles.css")


def load_scoring():
    if "goalz_scoring" in sys.modules:
        return sys.modules["goalz_scoring"]
    spec = importlib.util.spec_from_file_location("goalz_scoring", scoring_path())
    mod = importlib.util.module_from_spec(spec)
    sys.modules["goalz_scoring"] = mod
    spec.loader.exec_module(mod)
    return mod


def goalz_css() -> str:
    with open(css_path(), encoding="utf-8") as f:
        return f.read()
