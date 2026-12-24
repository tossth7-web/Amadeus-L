"""Today-style structured user profile synthesized from local chat history
and Amadeus CharacterMemory (127.0.0.1:9870).

Stores the profile locally at backend/data/user_profile.json.
Never hardcodes credentials; uses the active provider configured in Settings.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

import requests

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
MEMORY_DB = DATA_DIR / "memory.db"
PROFILE_PATH = DATA_DIR / "user_profile.json"
CM_URL = os.getenv("CM_SIDECAR_URL", "http://127.0.0.1:9870").rstrip("/")
AUTO_REFRESH_DELTA = 10
AUTO_REFRESH_COOLDOWN_S = 180
_auto_lock_busy = False
_last_auto_attempt = 0.0


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig").strip()
    except OSError:
        return ""


def _load_messages(limit: int = 80) -> tuple[list[dict[str, str]], int]:
    if not MEMORY_DB.exists():
        return [], 0
    conn = sqlite3.connect(str(MEMORY_DB))
    try:
        cur = conn.cursor()
        total = cur.execute(
            "SELECT COUNT(*) FROM messages WHERE role IN ('user', 'assistant')"
        ).fetchone()[0]
        rows = cur.execute(
            """
            SELECT role, content, created_at
            FROM messages
            WHERE role IN ('user', 'assistant') AND content IS NOT NULL AND TRIM(content) != ''
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()
    rows.reverse()
    msgs = [
        {"role": r[0], "content": str(r[1])[:600], "created_at": str(r[2] or "")}
        for r in rows
    ]
    return msgs, int(total)


def _fetch_cm_memories() -> dict[str, Any]:
    try:
        r = requests.get(f"{CM_URL}/memories", timeout=4)
        if r.ok:
            return r.json()
    except Exception:
        pass
    return {}


def _trigger_cm_extract() -> bool:
    try:
        r = requests.post(f"{CM_URL}/extract", json={}, timeout=6)
        return r.ok
    except Exception:
        return False


def _load_active_llm() -> tuple[str, str, str]:
    import memory  # local backend module
    base = (memory.load_llm_server() or _read_text(DATA_DIR / "llm_server.txt") or "").strip().rstrip("/")
    model = (memory.load_llm_model() or _read_text(DATA_DIR / "llm_model.txt") or "").strip()
    key = _read_text(DATA_DIR / "api_key.txt")
    return base, model, key


def _extract_json_object(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start : end + 1])
    return json.loads(text)


def load_profile() -> dict[str, Any]:
    profile: dict[str, Any] = {}
    if PROFILE_PATH.exists():
        try:
            profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        except Exception:
            profile = {}
    _, total = _load_messages(limit=1)
    cm = _fetch_cm_memories()
    username = _read_text(DATA_DIR / "username.txt")
    return {
        "ok": True,
        "username": username,
        "message_count": total,
        "profile": profile or None,
        "character_memory": cm,
        "cm_online": bool(cm),
    }


def refresh_profile() -> dict[str, Any]:
    cm_triggered = _trigger_cm_extract()
    msgs, total = _load_messages(limit=80)
    if not msgs:
        raise ValueError("目前还没有足够的聊天记录，先和 Amadeus 聊几句再来生成吧。")

    base, model, key = _load_active_llm()
    if not base or not model:
        raise RuntimeError("尚未配置模型服务或模型名称，请先在 Settings → Connection 里设置。")
    if not key and "127.0.0.1" not in base and "localhost" not in base:
        raise RuntimeError("尚未填写 API Key，请先在 Settings → Connection 里填写。")

    username = _read_text(DATA_DIR / "username.txt") or "用户"
    transcript = "\n".join(
        f"[{m['created_at']}] {'我' if m['role'] == 'user' else 'Amadeus'}: {m['content']}"
        for m in msgs
    )

    system_prompt = (
        "你是 Amadeus（牧濑红莉栖）的后台记忆整理器。"
        "请根据下面的真实对话记录，客观、克制、不编造地整理一份关于用户的个人理解档案（风格类似 Today AI 的「她眼中的我」）。"
        "严格只输出 JSON 对象，不要包含任何多余文字，所有值使用简体中文。"
        "字段要求：\n"
        "{\n"
        '  "headline": "一句话印象（不超过25字）",\n'
        '  "summary": "2-4句话总结你目前对用户的了解、相处感觉与特点",\n'
        '  "basics": ["已知的基本信息标签，如称呼/作息/城市/设备等，未知不要编造"],\n'
        '  "preferences": ["已知的喜好、偏好、感兴趣的话题"],\n'
        '  "habits": ["说话方式、沟通习惯、性格倾向"],\n'
        '  "goals_and_concerns": ["最近在做的事、未完成的目标或值得主动关心的点"],\n'
        '  "shared_memories": ["你们对话中值得记住的具体共同片段"]\n'
        "}\n"
        "如果某个维度暂时没有足够信息，返回空数组 []，绝对不要凭空猜测。"
    )

    endpoint = f"{base}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": f"用户称呼：{username}\n\n以下是最近的聊天记录（共 {len(msgs)} 条）：\n{transcript}",
            },
        ],
        "temperature": 0.3,
        "max_tokens": 4096,
        "response_format": {"type": "json_object"},
    }

    resp = requests.post(endpoint, headers=headers, json=payload, timeout=60)
    if resp.status_code == 400:
        # Some OpenAI-compatible providers reject response_format
        payload.pop("response_format", None)
        resp = requests.post(endpoint, headers=headers, json=payload, timeout=60)
    if not resp.ok:
        raise RuntimeError(f"模型接口返回错误 ({resp.status_code}): {resp.text[:240]}")

    data = resp.json()
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    content = str(msg.get("content") or "").strip()
    if not content:
        # Fallback if a reasoning model put output in reasoning_content or got truncated
        reasoning = str(msg.get("reasoning_content") or "").strip()
        if "{" in reasoning and "}" in reasoning:
            content = reasoning
        else:
            finish = (data.get("choices") or [{}])[0].get("finish_reason")
            raise RuntimeError(f"模型返回了空内容（finish_reason={finish}），请稍后重试或检查模型是否耗尽了输出 token。")
    try:
        parsed = _extract_json_object(content)
    except Exception as exc:
        raise RuntimeError(f"模型返回的内容不是有效 JSON：{exc}") from exc

    def _str_list(val: Any) -> list[str]:
        if not isinstance(val, list):
            return []
        return [str(x).strip() for x in val if str(x).strip()][:12]

    existing_pinned: list[str] = []
    if PROFILE_PATH.exists():
        try:
            old = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
            existing_pinned = _str_list(old.get("pinned_notes"))
        except Exception:
            existing_pinned = []

    profile = {
        "headline": str(parsed.get("headline") or "").strip(),
        "summary": str(parsed.get("summary") or "").strip(),
        "basics": _str_list(parsed.get("basics")),
        "preferences": _str_list(parsed.get("preferences")),
        "habits": _str_list(parsed.get("habits")),
        "goals_and_concerns": _str_list(parsed.get("goals_and_concerns")),
        "shared_memories": _str_list(parsed.get("shared_memories")),
        "pinned_notes": existing_pinned,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "raw_message_count": total,
        "analyzed_messages": len(msgs),
        "model": model,
    }

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROFILE_PATH.write_text(
        json.dumps(profile, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    cm = _fetch_cm_memories()
    return {
        "ok": True,
        "username": username,
        "message_count": total,
        "profile": profile,
        "character_memory": cm,
        "cm_online": bool(cm),
        "cm_extract_triggered": cm_triggered,
    }


def save_profile(updates: dict[str, Any]) -> dict[str, Any]:
    """Manually save edits and pinned notes to user_profile.json."""
    current: dict[str, Any] = {}
    if PROFILE_PATH.exists():
        try:
            current = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        except Exception:
            current = {}

    def _clean_list(val: Any, limit: int = 20) -> list[str]:
        if isinstance(val, str):
            val = [line.strip() for line in val.splitlines()]
        if not isinstance(val, list):
            return []
        return [str(x).strip() for x in val if str(x).strip()][:limit]

    _, total = _load_messages(limit=1)
    profile = {
        "headline": str(updates.get("headline", current.get("headline", "")) or "").strip(),
        "summary": str(updates.get("summary", current.get("summary", "")) or "").strip(),
        "basics": _clean_list(updates.get("basics", current.get("basics", []))),
        "preferences": _clean_list(updates.get("preferences", current.get("preferences", []))),
        "habits": _clean_list(updates.get("habits", current.get("habits", []))),
        "goals_and_concerns": _clean_list(
            updates.get("goals_and_concerns", current.get("goals_and_concerns", []))
        ),
        "shared_memories": _clean_list(
            updates.get("shared_memories", current.get("shared_memories", []))
        ),
        "pinned_notes": _clean_list(
            updates.get("pinned_notes", current.get("pinned_notes", []))
        ),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "raw_message_count": current.get("raw_message_count", total),
        "analyzed_messages": current.get("analyzed_messages", total),
        "model": current.get("model", "manual"),
    }

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROFILE_PATH.write_text(
        json.dumps(profile, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "username": _read_text(DATA_DIR / "username.txt"),
        "message_count": total,
        "profile": profile,
        "character_memory": _fetch_cm_memories(),
        "cm_online": True,
    }


def maybe_auto_refresh() -> bool:
    """Spawn a quiet background refresh when enough new messages accumulate."""
    global _auto_lock_busy, _last_auto_attempt
    import threading

    if _auto_lock_busy or (time.monotonic() - _last_auto_attempt < AUTO_REFRESH_COOLDOWN_S):
        return False
    _, total = _load_messages(limit=1)
    if total < AUTO_REFRESH_DELTA:
        return False
    last_count = 0
    if PROFILE_PATH.exists():
        try:
            last_count = int(json.loads(PROFILE_PATH.read_text(encoding="utf-8")).get("raw_message_count") or 0)
        except Exception:
            last_count = 0
    if total - last_count < AUTO_REFRESH_DELTA:
        return False

    _last_auto_attempt = time.monotonic()
    _auto_lock_busy = True

    def _run():
        global _auto_lock_busy
        try:
            refresh_profile()
            print("[Profile] Auto-refreshed user_profile.json")
        except Exception as exc:
            print("[Profile] Auto-refresh skipped:", repr(exc))
        finally:
            _auto_lock_busy = False

    threading.Thread(target=_run, daemon=True, name="profile-auto-refresh").start()
    return True

