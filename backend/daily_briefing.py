"""Daily Morning Briefing & Evening Recap generator for Amadeus-L.

Tracks last delivery date in backend/data/briefing_state.json so each briefing
fires automatically at most once per day when Amadeus is open, and can also be
triggered manually from the Nixie meter menu.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
STATE_PATH = DATA_DIR / "briefing_state.json"


def _load_state() -> dict[str, str]:
    try:
        d = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_state(state: dict[str, str]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def check_due() -> dict[str, Any]:
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    hour = now.hour
    state = _load_state()
    if 6 <= hour < 12 and state.get("last_morning") != today:
        return {"ok": True, "due": "morning", "date": today}
    if hour >= 21 and state.get("last_evening") != today:
        return {"ok": True, "due": "evening", "date": today}
    return {"ok": True, "due": "", "date": today}


def generate_briefing(kind: str = "morning", *, mark_sent: bool = True) -> dict[str, Any]:
    import amadeus_call
    import todo_manager
    import user_profile

    k = "evening" if str(kind).strip().lower() == "evening" else "morning"
    base, model, key = user_profile._load_active_llm()
    if not base or not model:
        raise RuntimeError("尚未配置模型服务或模型名称。")

    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    now_str = now.strftime("%Y-%m-%d %H:%M")
    username = user_profile._read_text(DATA_DIR / "username.txt") or "你"
    profile_hint = amadeus_call._load_profile_snippet()
    todos = todo_manager.list_todos()
    pending = [x for x in todos if not x.get("done")]
    done_today = [x for x in todos if x.get("done")]

    todo_text = "；".join(
        f"{x['title']}" + (f"({x['due_at']})" if x.get("due_at") else "")
        for x in pending[:5]
    ) or "暂无待办"
    done_text = "；".join(x["title"] for x in done_today[:5]) or "暂无"

    if k == "morning":
        goal = (
            f"这是今天的晨报来电。当前时间 {now_str}，待办：{todo_text}。"
            "请简短自然地打个早安招呼，点出今天要留意的事，提醒合理安排精力（2句话以内，适合语音播报）。"
        )
    else:
        goal = (
            f"这是今晚的晚安复盘来电。当前时间 {now_str}，已完成待办：{done_text}；仍未完成：{todo_text}。"
            "请简短自然地总结一下进度、关心用户别熬夜，提醒早点休息（2句话以内，适合语音播报）。"
        )

    system_prompt = (
        "你是《命运石之门 0》里的 Amadeus（牧濑红莉栖）。"
        "请生成接通电话后的晨报/晚安复盘台词：自然、克制、略带红莉栖式的关心，不要写动作或括号。\n"
        '严格只输出 JSON：{"ja": "自然的日语台词", "zh": "对应的简体中文翻译"}'
    )
    user_prompt = (
        f"用户称呼：{username}\n"
        + (f"{profile_hint}\n" if profile_hint else "")
        + goal
    )

    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.7,
        "max_tokens": 1024,
        "response_format": {"type": "json_object"},
    }
    resp = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=45)
    if resp.status_code == 400:
        payload.pop("response_format", None)
        resp = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=45)
    if not resp.ok:
        raise RuntimeError(f"模型接口返回错误 ({resp.status_code})")

    msg = ((resp.json().get("choices") or [{}])[0]).get("message") or {}
    parsed = user_profile._extract_json_object(str(msg.get("content") or "").strip())
    ja = str(parsed.get("ja") or "").strip()
    zh = str(parsed.get("zh") or "").strip()
    if not ja and not zh:
        raise RuntimeError("未能生成有效的简报台词。")

    if mark_sent:
        state = _load_state()
        state[f"last_{k}"] = today
        _save_state(state)

    audio_b64 = amadeus_call._synthesize_wav_b64(ja) if ja else ""
    return {
        "ok": True,
        "kind": k,
        "ja": ja,
        "zh": zh,
        "time": now_str,
        "pending_count": len(pending),
        "audio_b64": audio_b64,
    }
