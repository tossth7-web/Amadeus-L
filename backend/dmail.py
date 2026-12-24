"""D-Mail / Time Capsule manager for Amadeus-L.

Seals short messages for a future date/time in backend/data/dmail.json.
When deliver_at <= now, Amadeus calls the user with voice + Windows Toast
to read the sealed message from the past worldline.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
DMAIL_PATH = DATA_DIR / "dmail.json"


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _load_raw() -> list[dict[str, Any]]:
    try:
        data = json.loads(DMAIL_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
    except Exception:
        pass
    return []


def _save_raw(items: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DMAIL_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def list_dmails() -> list[dict[str, Any]]:
    items = _load_raw()
    return sorted(
        items,
        key=lambda x: (1 if x.get("sent") else 0, str(x.get("deliver_at") or "9999-99-99 99:99")),
    )


def add_dmail(message: str, deliver_at: str) -> dict[str, Any]:
    msg = str(message or "").strip()
    due = str(deliver_at or "").strip().replace("T", " ")[:16]
    if not msg:
        raise ValueError("D-Mail 内容不能为空。")
    if not due or len(due) < 10:
        raise ValueError("请选择有效的送达时间。")
    item = {
        "id": uuid.uuid4().hex[:8],
        "message": msg[:600],
        "deliver_at": due,
        "sent": False,
        "created_at": _now_str(),
    }
    items = _load_raw()
    items.append(item)
    _save_raw(items)
    return item


def delete_dmail(dmail_id: str) -> bool:
    did = str(dmail_id or "").strip()
    items = _load_raw()
    kept = [x for x in items if x.get("id") != did]
    if len(kept) == len(items):
        raise KeyError("未找到该 D-Mail。")
    _save_raw(kept)
    return True


def pop_due_dmails() -> list[dict[str, Any]]:
    now_str = _now_str()
    items = _load_raw()
    due: list[dict[str, Any]] = []
    changed = False
    for item in items:
        if item.get("sent"):
            continue
        deliver_at = str(item.get("deliver_at") or "").strip()
        if deliver_at and deliver_at <= now_str:
            item["sent"] = True
            due.append(dict(item))
            changed = True
    if changed:
        _save_raw(items)
    return due
