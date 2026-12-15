"""Russian words for the report and version names built from dates, never from codes."""
from __future__ import annotations

import re

RU = {
    "map": "Карта продуктов",
    "goals_tab": "ЦЕЛИ",
    "results_tab": "РЕЗУЛЬТАТЫ",
    "weighted": "Взвешенный",
    "light_obj": "Светофор по целям",
    "light_kr": "Светофор по KR",
    "legend": "Легенда",
    "reset": "Сбросить вид",
    "data": "Данные",
    "draft": "черновик",
    "approved": "утверждены",
}


def _ru_date(raw) -> str:
    from schema import _date
    iso, err = _date(str(raw or "").strip())
    if err or not re.match(r"^\d{4}-\d{2}-\d{2}$", iso):
        return str(raw or "").strip()
    y, m, d = iso.split("-")
    return "%s.%s.%s" % (d, m, y)


def version_label(it: dict) -> str:
    """«черновик от ДД.ММ.ГГГГ», «утверждены ДД.ММ.ГГГГ» (goals) or «файл от ДД.ММ.ГГГГ» (results)."""
    file_date = it.get("source_date") or it.get("received_date") or ""
    if (it.get("type") or "") != "plan":
        return "файл от " + _ru_date(file_date)
    if (it.get("signed") or "").strip().lower() == "yes":
        return "%s %s" % (RU["approved"], _ru_date(it.get("signed_date")))
    return "%s от %s" % (RU["draft"], _ru_date(file_date))
