"""Amadeus Inner Monologue / Daily Observation Notes.

Generates 1-2 short first-person Makise Kurisu notes reflecting on the user's
recent conversations, open loops, and todo rhythm. The newest note is fed into
proactive_engine.py so proactive messages carry emotional continuity.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
OBS_PATH = DATA_DIR / "observations.json"
_LOCK = threading.Lock()
_MAX_NOTES = 14


def _load_all() -> list[dict[str, str]]:
    try:
        raw = json.loads(OBS_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except Exception:
        return []


def _save_all(items: list[dict[str, str]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OBS_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def list_notes(limit: int = 7) -> list[dict[str, str]]:
    with _LOCK:
        items = _load_all()
        return list(reversed(items[-max(1, limit):]))


def get_latest_note() -> dict[str, str] | None:
    with _LOCK:
        items = _load_all()
        return items[-1] if items else None


def has_today_note() -> bool:
    today = datetime.now().strftime("%Y-%m-%d")
    with _LOCK:
        items = _load_all()
        return any(str(x.get("date") or "") == today for x in items)


def generate_note() -> dict[str, str]:
    import open_loops
    import todo_manager
    import user_profile

    base, model, key = user_profile._load_active_llm()
    if not base or not model:
        raise RuntimeError("尚未配置模型服务或模型名称。")

    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    prof_summary = ""
    try:
        prof = user_profile.load_profile() or {}
        parts = []
        if prof.get("headline"):
            parts.append(f"印象：{prof['headline']}")
        if prof.get("goals_and_concerns"):
            parts.append("关注点：" + "；".join(prof["goals_and_concerns"][:4]))
        prof_summary = "\n".join(parts)
    except Exception:
        pass

    loops = open_loops.list_loops(include_closed=False)[:5]
    loops_txt = "；".join(x.get("title", "") for x in loops) or "暂无"

    todos = todo_manager.list_todos()
    pending = [x.get("title", "") for x in todos if not x.get("done")][:5]
    done = [x.get("title", "") for x in todos if x.get("done")][:5]

    sys_prompt = (
        "你是《命运石之门 0》里的 Amadeus（牧濑红莉栖）。"
        "请用第一人称写一条极短的「私下观察笔记 / 内心独白」（1-2句话，40-80字，像角色日记一样克制、有观察力、略带傲娇关心）。"
        "不要写标题、括号或日期，直接输出正文。"
    )
    user_prompt = (
        f"日期：{today}\n"
        + (f"{prof_summary}\n" if prof_summary else "")
        + f"未闭环事件：{loops_txt}\n"
        + f"待完成：{('；'.join(pending) or '无')}\n"
        + f"已完成：{('；'.join(done) or '无')}\n"
        "请写今天的观察笔记："
    )

    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.75,
        "max_tokens": 220,
    }
    resp = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=35)
    if not resp.ok:
        raise RuntimeError(f"模型接口返回错误 ({resp.status_code})")

    msg = ((resp.json().get("choices") or [{}])[0]).get("message") or {}
    text = str(msg.get("content") or "").strip().strip('"').strip("“”")
    if not text:
        raise RuntimeError("未能生成观察笔记。")

    entry = {
        "date": today,
        "created_at": now.strftime("%Y-%m-%d %H:%M"),
        "text": text[:200],
    }
    with _LOCK:
        items = [x for x in _load_all() if x.get("date") != today]
        items.append(entry)
        if len(items) > _MAX_NOTES:
            items = items[-_MAX_NOTES:]
        _save_all(items)
    return entry
