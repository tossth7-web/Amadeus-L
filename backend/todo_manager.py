"""Local Todo & Reminder Manager for Amadeus-L.

Stores tasks in backend/data/todo.json, parses common Chinese reminder phrases
from chat messages, and feeds due reminders into Amadeus's incoming call system.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
TODO_PATH = DATA_DIR / "todo.json"


def _now() -> datetime:
    return datetime.now()


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M")


def _load_raw() -> list[dict[str, Any]]:
    try:
        data = json.loads(TODO_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
    except Exception:
        pass
    return []


def _save_raw(items: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    TODO_PATH.write_text(
        json.dumps(items, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def list_todos() -> list[dict[str, Any]]:
    items = _load_raw()
    # Pending first (soonest due first), then completed
    return sorted(
        items,
        key=lambda x: (
            1 if x.get("done") else 0,
            str(x.get("due_at") or "9999-99-99 99:99"),
            str(x.get("created_at") or ""),
        ),
    )


def add_todo(title: str, due_at: str = "") -> dict[str, Any]:
    clean_title = str(title or "").strip()
    if not clean_title:
        raise ValueError("待办内容不能为空。")
    clean_due = str(due_at or "").strip()
    if clean_due:
        # Accept "YYYY-MM-DD HH:MM" or "YYYY-MM-DDTHH:MM"
        clean_due = clean_due.replace("T", " ")[:16]
    item = {
        "id": uuid.uuid4().hex[:8],
        "title": clean_title[:160],
        "due_at": clean_due,
        "done": False,
        "notified": False,
        "created_at": _fmt(_now()),
    }
    items = _load_raw()
    items.append(item)
    _save_raw(items)
    return item


def toggle_todo(todo_id: str, done: bool | None = None) -> dict[str, Any]:
    tid = str(todo_id or "").strip()
    items = _load_raw()
    for item in items:
        if item.get("id") == tid:
            item["done"] = (not bool(item.get("done"))) if done is None else bool(done)
            if item["done"]:
                item["notified"] = True
            _save_raw(items)
            return item
    raise KeyError("未找到该待办事项。")


def delete_todo(todo_id: str) -> bool:
    tid = str(todo_id or "").strip()
    items = _load_raw()
    kept = [item for item in items if item.get("id") != tid]
    if len(kept) == len(items):
        raise KeyError("未找到该待办事项。")
    _save_raw(kept)
    return True


def pop_due_todos() -> list[dict[str, Any]]:
    """Return un-notified pending todos whose due_at <= now, marking them notified."""
    now_str = _fmt(_now())
    items = _load_raw()
    due: list[dict[str, Any]] = []
    changed = False
    for item in items:
        if item.get("done") or item.get("notified"):
            continue
        due_at = str(item.get("due_at") or "").strip()
        if due_at and due_at <= now_str:
            item["notified"] = True
            due.append(dict(item))
            changed = True
    if changed:
        _save_raw(items)
    return due


_CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _parse_int(s: str) -> int:
    s = s.strip()
    if s.isdigit():
        return int(s)
    if s == "半":
        return 30
    if s in _CN_NUM:
        return _CN_NUM[s]
    if s.startswith("十") and len(s) == 2 and s[1] in _CN_NUM:
        return 10 + _CN_NUM[s[1]]
    if "十" in s:
        a, _, b = s.partition("十")
        return _CN_NUM.get(a, 1) * 10 + (_CN_NUM.get(b, 0) if b else 0)
    return 0


_REMIND_RE = re.compile(
    r"(?:提醒我|帮我记(?:一下|一个)?|记一下待办|添加待办|加个待办|待办[:：])\s*(.+)$"
)
_REL_MIN_RE = re.compile(r"([0-9零一二两三四五六七八九十]+)\s*分钟后")
_REL_HR_RE = re.compile(r"([0-9零一二两三四五六七八九十半]+)\s*(?:个)?小时后")
_ABS_TIME_RE = re.compile(
    r"(今天|今晚|今夜|明天|明早|明晚|后天)?\s*(?:(早上|上午|中午|下午|晚上|凌晨)\s*)?(\d{1,2}|[零一二两三四五六七八九十]{1,3})\s*(?:[:：点时])\s*(\d{1,2}|半)?"
)


def _parse_due_from_text(text: str) -> str:
    now = _now()
    m_min = _REL_MIN_RE.search(text)
    if m_min:
        mins = _parse_int(m_min.group(1))
        if 0 < mins <= 1440:
            return _fmt(now + timedelta(minutes=mins))
    m_hr = _REL_HR_RE.search(text)
    if m_hr:
        raw = m_hr.group(1).strip()
        if raw == "半":
            return _fmt(now + timedelta(minutes=30))
        hrs = _parse_int(raw)
        if 0 < hrs <= 72:
            return _fmt(now + timedelta(hours=hrs))

    m_abs = _ABS_TIME_RE.search(text)
    if m_abs:
        day_word = m_abs.group(1) or ""
        period = m_abs.group(2) or ""
        hour = _parse_int(m_abs.group(3))
        min_raw = m_abs.group(4) or ""
        minute = 30 if min_raw == "半" else (_parse_int(min_raw) if min_raw else 0)
        if period in ("下午", "晚上") or day_word in ("今晚", "今夜", "明晚"):
            if 1 <= hour <= 11:
                hour += 12
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if day_word in ("明天", "明早", "明晚"):
                target += timedelta(days=1)
            elif day_word == "后天":
                target += timedelta(days=2)
            elif target <= now:
                target += timedelta(days=1)
            return _fmt(target)
    return ""


_CUE_RE = re.compile(
    r"(提醒|叫我|喊我|闹钟|待办|日程|清单|备忘|别忘|记住|记一下|帮我记|"
    r"完成|做完|取消|删掉|去掉|划掉|"
    r"\d{1,2}\s*[:：点时]|[一二两三四五六七八九十]{1,3}\s*点|"
    r"分钟后|小时后|今晚|今夜|明早|明晚|明天|后天|下周|周[一二三四五六日天]|星期)"
)


def _llm_parse_actions(text: str) -> list[dict[str, Any]]:
    """Use the active LLM to decide if a chat message creates/updates/deletes todos."""
    try:
        import requests
        import user_profile

        base, model, key = user_profile._load_active_llm()
        if not base or not model:
            return []
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"

        now = _now()
        now_str = now.strftime("%Y-%m-%d %H:%M (%A)")
        pending = list_todos()
        pending_str = json.dumps(
            [{"id": x.get("id"), "title": x.get("title"), "due_at": x.get("due_at"), "done": x.get("done")} for x in pending[:15]],
            ensure_ascii=False,
        )

        system_prompt = (
            "你是待办与提醒意图解析器。根据当前时间和用户消息，判断用户是否想新增提醒/待办、标记完成或删除现有待办。\n"
            "只输出严格的 JSON 对象：\n"
            '{"actions": [{"op": "add"|"done"|"delete", "title": "简短任务名", "due_at": "YYYY-MM-DD HH:MM 或空字符串", "id": "done/delete时填现有id"}]}\n'
            "规则：\n"
            "1. 如果用户只是闲聊、回顾过去（如'昨晚10点我睡了'）或提问（如'明天天气怎么样'），返回 {\"actions\": []}。\n"
            "2. 如果用户明确要求在某时间提醒/叫他/记任务，解析出准确的 YYYY-MM-DD HH:MM。\n"
            "3. 如果是'几点提醒我做什么'、'待会X点开会叫我'、'X分钟后叫我'、'记住明天要…'，都属于 op='add'。\n"
            "4. 没有具体时间但明确要记待办时，due_at 留空字符串。\n"
            "5. 任务名要简洁自然，不要带'提醒我''帮我记'等冗余词。"
        )
        user_prompt = f"当前时间：{now_str}\n现有待办：{pending_str}\n用户消息：{text}"

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
            "max_tokens": 512,
            "response_format": {"type": "json_object"},
        }
        r = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=15)
        if r.status_code == 400:
            payload.pop("response_format", None)
            r = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=15)
        if not r.ok:
            return []
        msg = ((r.json().get("choices") or [{}])[0]).get("message") or {}
        raw = str(msg.get("content") or "").strip()
        parsed = user_profile._extract_json_object(raw)
        actions = parsed.get("actions")
        return actions if isinstance(actions, list) else []
    except Exception:
        return []


def maybe_extract_from_chat(text: str) -> str:
    """Understand natural reminder/todo requests in chat and apply them.

    Returns a short Chinese note describing any actions taken (for prompt injection),
    or an empty string when no todo action was taken.
    """
    t = str(text or "").strip()
    if not t or len(t) > 240:
        return ""
    if not _CUE_RE.search(t):
        return ""

    applied: list[str] = []
    actions = _llm_parse_actions(t)

    # Fallback to lightweight regex if LLM didn't return anything for explicit "提醒我"
    if not actions and re.search(r"提醒我|记一下待办|添加待办|加个待办", t):
        due_at = _parse_due_from_text(t)
        m = _REMIND_RE.search(t)
        title = (m.group(1) if m else t).strip()
        title = re.sub(r"^(去|要|记得|别忘了|一下)\s*", "", title).strip("。！？!?,.， ")
        if title:
            actions = [{"op": "add", "title": title, "due_at": due_at}]

    for act in actions[:5]:
        if not isinstance(act, dict):
            continue
        op = str(act.get("op") or "").strip().lower()
        if op == "add":
            title = str(act.get("title") or "").strip()
            due_at = str(act.get("due_at") or "").strip()
            if title:
                item = add_todo(title, due_at=due_at)
                due_txt = f"（时间：{item['due_at']}，到点你会主动来电提醒）" if item.get("due_at") else "（无定时）"
                applied.append(f"已新增待办：{item['title']}{due_txt}")
        elif op == "done":
            tid = str(act.get("id") or "").strip()
            if tid:
                try:
                    item = toggle_todo(tid, done=True)
                    applied.append(f"已标记完成：{item['title']}")
                except KeyError:
                    pass
        elif op == "delete":
            tid = str(act.get("id") or "").strip()
            if tid:
                try:
                    delete_todo(tid)
                    applied.append(f"已删除待办：{act.get('title') or tid}")
                except KeyError:
                    pass

    return "；".join(applied)


def prompt_summary(limit: int = 4) -> str:
    pending = [x for x in list_todos() if not x.get("done")]
    if not pending:
        return "待办列表为空。"
    parts = []
    for item in pending[:limit]:
        due = f"（{item['due_at']}）" if item.get("due_at") else ""
        parts.append(f"{item['title']}{due}")
    suffix = f" 等共 {len(pending)} 项" if len(pending) > limit else f"（共 {len(pending)} 项）"
    return "待办：" + "；".join(parts) + suffix
