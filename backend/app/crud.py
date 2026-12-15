from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

_DECIMAL_FIELDS = {
    "weight", "target_value", "result_value", "value", "target",
    "year_target", "attainment_cap", "attainment_floor",
}


def _coerce(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    for k in _DECIMAL_FIELDS:
        if k in out and out[k] is not None:
            out[k] = Decimal(str(out[k]))
    return out


def create(db: Session, model, data: dict[str, Any], *, created=None):
    """created(obj): called once the new row has its id, before the commit (the change log)."""
    obj = model(**_coerce(data))
    db.add(obj)
    if created is not None:
        db.flush()
        created(obj)
    db.commit()
    db.refresh(obj)
    return obj


def delete(db: Session, model, obj_id: int, *, deleting=None) -> bool:
    """deleting(obj): called before the row goes, in the same commit (the change log)."""
    obj = db.get(model, obj_id)
    if obj is None:
        return False
    if deleting is not None:
        deleting(obj)
    db.delete(obj)
    db.commit()
    return True
