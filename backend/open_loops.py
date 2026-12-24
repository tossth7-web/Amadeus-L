"""Open Loops tracker for Amadeus-L proactive follow-ups.

Extracts unfinished user events/intentions ("明天答辩", "这周在调 bug", "昨晚没睡好")
from normal chat turns via a lightweight regex pre-filter + async LLM JSON call,
and persists them in backend/data/open_loops.json.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import requests

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
LOOPS_PATH = DATA_DIR / "open_loops.json"
_LOCK = threading.Lock()
_MAX_ACTIVE = 30

# Lightweight pre-filter so casual greetings / short replies cost 0 LLM tokens.
_CUE_RE = re.compile(
    r"(明天|后天|明早|今晚|待会|一会|这周|下周|周末|月底|等会儿|"
    r"打算|准备|计划|要去|马上要|得去|要开始|正在做|在弄|在调|卡住|搞定|完成了|结束了|解决了|"
    r"答辩|考试|面试|作业|实验|报告|开会|汇报|体检|医院|比赛|写完|提交|上线|部署|复习|出发|出差|"
    r"睡不好|没睡好|失眠|熬夜|好累|头疼|感冒|发烧|不舒服|焦虑|心情不好|烦死)"
)


def _load_all() -> list[dict[str, Any]]:
    try:
        raw = json.loads(LOOPS_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except Exception:
        return []


def _save_all(items: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOOPS_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").strip().lower())


def list_loops(include_closed: bool = False) -> list[dict[str, Any]]:
    with _LOCK:
        items = _load_all()
        if not include_closed:
            items = [x for x in items if x.get("status") != "closed"]
        return list(items)


def add_loop(
    title: str,
    context: str = "",
    follow_up_after: str = "",
    priority: str = "normal",
) -> dict[str, Any]:
    clean_title = (title or "").strip()[:80]
    if not clean_title:
        raise ValueError("title 不能为空")
    now = datetime.now()
    if not follow_up_after:
        follow_up_after = (now + timedelta(hours=10)).strftime("%Y-%m-%d %H:%M")
    prio = "high" if str(priority).lower() == "high" else "normal"

    with _LOCK:
        items = _load_all()
        key = _norm(clean_title)
        for existing in items:
            if existing.get("status") != "closed" and _norm(existing.get("title", "")) == key:
                existing["context"] = (context or existing.get("context") or "").strip()[:160]
                existing["follow_up_after"] = follow_up_after
                existing["priority"] = prio
                existing["updated_at"] = now.strftime("%Y-%m-%d %H:%M")
                _save_all(items)
                return existing

        entry = {
            "id": uuid.uuid4().hex[:8],
            "title": clean_title,
            "context": (context or "").strip()[:160],
            "follow_up_after": follow_up_after,
            "priority": prio,
            "status": "open",
            "created_at": now.strftime("%Y-%m-%d %H:%M"),
            "asked_at": "",
            "closed_at": "",
        }
        items.append(entry)
        # Keep history bounded
        active = [x for x in items if x.get("status") != "closed"]
        closed = [x for x in items if x.get("status") == "closed"][-20:]
        if len(active) > _MAX_ACTIVE:
            active = active[-_MAX_ACTIVE:]
        _save_all(closed + active)
        return entry


def close_loop(loop_id_or_title: str) -> bool:
    needle = _norm(loop_id_or_title)
    if not needle:
        return False
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    changed = False
    with _LOCK:
        items = _load_all()
        for x in items:
            if x.get("status") == "closed":
                continue
            if x.get("id") == loop_id_or_title or needle in _norm(x.get("title", "")) or _norm(x.get("title", "")) in needle:
                x["status"] = "closed"
                x["closed_at"] = now_str
                changed = True
        if changed:
            _save_all(items)
    return changed


def delete_loop(loop_id: str) -> bool:
    with _LOCK:
        items = _load_all()
        new_items = [x for x in items if x.get("id") != loop_id]
        if len(new_items) == len(items):
            return False
        _save_all(new_items)
        return True


def mark_asked(loop_id: str) -> bool:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _LOCK:
        items = _load_all()
        for x in items:
            if x.get("id") == loop_id:
                x["status"] = "asked"
                x["asked_at"] = now_str
                _save_all(items)
                return True
    return False


def get_due_loop() -> dict[str, Any] | None:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _LOCK:
        items = _load_all()
        candidates = [
            x for x in items
            if x.get("status") == "open" and str(x.get("follow_up_after") or "") <= now_str
        ]
    if not candidates:
        return None
    candidates.sort(key=lambda x: (0 if x.get("priority") == "high" else 1, x.get("follow_up_after") or ""))
    return candidates[0]


def _extract_sync(user_text: str) -> None:
    import user_profile

    base, model, key = user_profile._load_active_llm()
    if not base or not model:
        return

    active = [x for x in list_loops(include_closed=False)]
    active_brief = "\n".join(f"- [{x['id']}] {x['title']} (status={x['status']})" for x in active[:15]) or "（无）"
    now = datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M")

    sys_prompt = (
        "你是对话未闭环事件（Open Loops）提取器。分析用户刚发的一句话：\n"
        "1. 若提到「尚未结束、值得过几小时或次日主动追问结果」的事（如答辩、考试、修 bug、面试、身体不适、计划去做的事），输出 add；\n"
        "2. 若明确说明已有记录中的某件事已完成/结束/解决了，输出 close；\n"
        "3. 如果是普通闲聊、情绪感叹但无具体可追问事件、或已设为明确闹钟的简单提醒，输出空 actions。\n"
        "严格只输出 JSON 对象：\n"
        '{"actions":[{"op":"add","title":"简短标题","context":"一句话背景","follow_up_hours":10,"priority":"normal|high"},'
        '{"op":"close","id":"已有id"}]}'
    )
    user_prompt = f"当前时间：{now_str}\n现有未闭环事件：\n{active_brief}\n\n用户消息：{user_text}"

    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.1,
        "max_tokens": 400,
        "response_format": {"type": "json_object"},
    }
    try:
        resp = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=25)
        if resp.status_code == 400:
            payload.pop("response_format", None)
            resp = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=25)
        if not resp.ok:
            return
        msg = ((resp.json().get("choices") or [{}])[0]).get("message") or {}
        parsed = user_profile._extract_json_object(str(msg.get("content") or "").strip())
        actions = parsed.get("actions") or []
        if not isinstance(actions, list):
            return
        for act in actions[:3]:
            if not isinstance(act, dict):
                continue
            op = str(act.get("op") or "").lower()
            if op == "add":
                title = str(act.get("title") or "").strip()
                if not title:
                    continue
                try:
                    hrs = float(act.get("follow_up_hours", 10))
                except Exception:
                    hrs = 10.0
                hrs = max(1.0, min(hrs, 168.0))
                follow_at = (now + timedelta(hours=hrs)).strftime("%Y-%m-%d %H:%M")
                add_loop(
                    title=title,
                    context=str(act.get("context") or ""),
                    follow_up_after=follow_at,
                    priority=str(act.get("priority") or "normal"),
                )
            elif op == "close":
                target = str(act.get("id") or act.get("title") or "").strip()
                if target:
                    close_loop(target)
    except Exception as exc:
        print("[OpenLoops] extract error:", repr(exc))


def maybe_extract_async(user_text: str) -> bool:
    text = (user_text or "").strip()
    if len(text) < 4 or not _CUE_RE.search(text):
        return False
    t = threading.Thread(target=_extract_sync, args=(text,), name="amadeus-open-loops", daemon=True)
    t.start()
    return True
