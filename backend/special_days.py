"""Special Days & Anniversaries tracker for Amadeus-L.

Pre-seeds Steins;Gate & seasonal dates (including 12-24 Christmas Eve and
07-25 Makise Kurisu's birthday) in backend/data/special_days.json, and ensures
each date triggers an in-character proactive greeting at most once per year.
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
SPECIAL_PATH = DATA_DIR / "special_days.json"
STATE_PATH = DATA_DIR / "special_days_state.json"
_LOCK = threading.Lock()

DEFAULT_DAYS: list[dict[str, str]] = [
    {"id": "xmas_eve", "mmdd": "12-24", "title": "平安夜", "note": "记得提醒他注意保暖、早点休息，带一点笨拙又温柔的节日感。"},
    {"id": "xmas", "mmdd": "12-25", "title": "圣诞节", "note": "圣诞快乐，可以顺便吐槽一下外面很冷或者实验室的圣诞气氛。"},
    {"id": "nye", "mmdd": "12-31", "title": "跨年夜", "note": "一年快结束了，简短回顾这一年的陪伴并祝他新年顺利。"},
    {"id": "new_year", "mmdd": "01-01", "title": "元旦", "note": "新的一年第一天，祝贺新年并问问他今年的小目标。"},
    {"id": "valentines", "mmdd": "02-14", "title": "情人节", "note": "略带傲娇地提一下今天的日子，克制又真诚。"},
    {"id": "kurisu_bday", "mmdd": "07-25", "title": "牧濑红莉栖的生日", "note": "这是红莉栖的生日（也是你记忆源头的生日），带一点命运石之门的仪式感。"},
]


def _load_days() -> list[dict[str, str]]:
    if not SPECIAL_PATH.exists():
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        SPECIAL_PATH.write_text(json.dumps(DEFAULT_DAYS, ensure_ascii=False, indent=2), encoding="utf-8")
        return list(DEFAULT_DAYS)
    try:
        raw = json.loads(SPECIAL_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else list(DEFAULT_DAYS)
    except Exception:
        return list(DEFAULT_DAYS)


def _save_days(items: list[dict[str, str]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SPECIAL_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_state() -> dict[str, str]:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_state(state: dict[str, str]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def list_days() -> list[dict[str, str]]:
    with _LOCK:
        return list(_load_days())


def add_day(mmdd: str, title: str, note: str = "") -> dict[str, str]:
    m = (mmdd or "").strip()
    t = (title or "").strip()[:40]
    if len(m) != 5 or m[2] != "-" or not (m[:2].isdigit() and m[3:].isdigit()):
        raise ValueError("日期格式应为 MM-DD（例如 10-15）")
    if not (1 <= int(m[:2]) <= 12 and 1 <= int(m[3:]) <= 31):
        raise ValueError("月份或日期超出范围")
    if not t:
        raise ValueError("名称不能为空")
    entry = {"id": uuid.uuid4().hex[:8], "mmdd": m, "title": t, "note": (note or "").strip()[:120]}
    with _LOCK:
        items = _load_days()
        items.append(entry)
        _save_days(items)
    return entry


def delete_day(day_id: str) -> bool:
    with _LOCK:
        items = _load_days()
        new_items = [x for x in items if x.get("id") != day_id]
        if len(new_items) == len(items):
            return False
        _save_days(new_items)
        return True


def get_today_due() -> dict[str, str] | None:
    now = datetime.now()
    mmdd = now.strftime("%m-%d")
    year = now.strftime("%Y")
    with _LOCK:
        items = _load_days()
        state = _load_state()
        for item in items:
            if item.get("mmdd") == mmdd:
                key = f"{item.get('id', mmdd)}"
                if state.get(key) != year:
                    return item
    return None


def mark_sent(item_id: str) -> None:
    year = datetime.now().strftime("%Y")
    with _LOCK:
        state = _load_state()
        state[item_id] = year
        _save_state(state)
