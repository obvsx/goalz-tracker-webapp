"""The scoring rules, shared with the goal-workbook kit: this module runs the kit's own
vendor/scoring.py (goalz-workbook/ next to backend/, or GOALZ_KIT_DIR, as kit_workbook.kit_dir)
in its place, so there is one copy and the app and the kit's pages cannot score differently.
`from app.scoring import X` and `app.scoring.X` work as with any module."""
import os

_KIT = os.environ.get("GOALZ_KIT_DIR") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "goalz-workbook")
_PATH = os.path.join(_KIT, "vendor", "scoring.py")
if not os.path.isfile(_PATH):
    raise RuntimeError(
        f"goalz: the scoring rules come from the Excel kit, and {_PATH} is missing. Keep the "
        f"goalz-workbook/ folder next to backend/ (or set GOALZ_KIT_DIR to the kit folder).")
with open(_PATH, encoding="utf-8") as _f:
    exec(compile(_f.read(), _PATH, "exec"), globals())
