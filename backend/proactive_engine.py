"""Proactive Heartbeat Engine for Amadeus-L (Today / Muse inspired MVP).

Features:
- 3 pacing presets: quiet / balanced (default) / clingy
- Quiet hours: 23:30 - 08:00 (no organic check-ins)
- Ignore backoff: after 2 unanswered check-ins, gap doubles until user replies
- Anchor-first: only reaches out when there's a real Open Loop, upcoming Todo,
  or profile concern (never empty "在吗/忙吗")
- Tiered delivery: writes straight into main chat + native Windows Toast
  (normal) or incoming voice call event (high priority)
"""
from __future__ import annotations

import json
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
STATE_PATH = DATA_DIR / "proactive_state.json"

PRESETS: dict[str, dict[str, Any]] = {
    "quiet": {
        "label": "安静克制",
        "max_per_day": 2,
        "min_gap_hours": 6.0,
        "idle_hours": 5.0,
    },
    "balanced": {
        "label": "平衡自然",
        "max_per_day": 3,
        "min_gap_hours": 3.0,
        "idle_hours": 3.0,
    },
    "clingy": {
        "label": "更黏人一点",
        "max_per_day": 5,
        "min_gap_hours": 1.5,
        "idle_hours": 1.5,
    },
}

CHECK_INTERVAL_S = 600  # 10 min
INITIAL_DELAY_S = 25    # wait 25s after startup so special days don't get missed

_LOCK = threading.Lock()
_STARTED = False
_EVENTS: list[dict[str, Any]] = []


def _default_state() -> dict[str, Any]:
    return {
        "mode": "balanced",
        "last_user_ts": time.time(),
        "last_proactive_ts": 0.0,
        "today_date": datetime.now().strftime("%Y-%m-%d"),
        "today_count": 0,
        "unanswered_streak": 0,
        "last_reason": "",
        "last_text": "",
    }


def _load_state() -> dict[str, Any]:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            s = _default_state()
            s.update(raw)
            today = datetime.now().strftime("%Y-%m-%d")
            if s.get("today_date") != today:
                s["today_date"] = today
                s["today_count"] = 0
            return s
    except Exception:
        pass
    return _default_state()


def _save_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _in_quiet_hours(now: datetime) -> bool:
    hm = now.hour * 60 + now.minute
    return hm >= (23 * 60 + 30) or hm < (8 * 60)


def mark_user_activity() -> None:
    with _LOCK:
        s = _load_state()
        s["last_user_ts"] = time.time()
        s["unanswered_streak"] = 0
        _save_state(s)


def set_mode(mode: str) -> dict[str, Any]:
    m = (mode or "").strip().lower()
    if m not in PRESETS:
        raise ValueError(f"不支持的模式：{mode}（可选：quiet / balanced / clingy）")
    with _LOCK:
        s = _load_state()
        s["mode"] = m
        _save_state(s)
    return get_status()


def pop_events() -> list[dict[str, Any]]:
    with _LOCK:
        out = list(_EVENTS)
        _EVENTS.clear()
        return out


def _fire_windows_toast(title: str, body: str) -> None:
    try:
        from xml.sax.saxutils import escape
        t = escape((title or "Amadeus")[:80])
        b = escape((body or "")[:180])
        ps = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null; "
            "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null; "
            "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument; "
            f"$xml.LoadXml('<toast><visual><binding template=\"ToastGeneric\"><text>{t}</text><text>{b}</text></binding></visual></toast>'); "
            "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml); "
            "$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'; "
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)"
        )
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", ps],
            capture_output=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass


def _scan_workspace_brief(max_items: int = 30) -> str:
    """Read-only shallow scan of workspace filenames for draft context."""
    try:
        import workspace_agent
        root = workspace_agent.WORKSPACE_ROOT
        if not root.exists():
            return ""
        found: list[str] = []
        for item in sorted(root.iterdir()):
            if item.name.startswith("."):
                continue
            found.append(item.name + ("/" if item.is_dir() else ""))
            if item.is_dir() and len(found) < max_items:
                for sub in sorted(item.iterdir())[:6]:
                    if not sub.name.startswith("."):
                        found.append(f"  {item.name}/{sub.name}" + ("/" if sub.is_dir() else ""))
            if len(found) >= max_items:
                break
        return "\n".join(found[:max_items])
    except Exception:
        return ""


def create_draft_for_topic(title: str, context: str = "") -> dict[str, Any]:
    """Generate a lightweight read-only preparation draft in <workspace>/reports."""
    import user_profile
    import workspace_agent

    clean_title = (title or "").strip()[:60]
    if not clean_title:
        raise ValueError("title 不能为空")

    base, model, key = user_profile._load_active_llm()
    if not base or not model:
        raise RuntimeError("尚未配置模型服务或模型名称。")

    ws_hint = _scan_workspace_brief(30)
    sys_prompt = (
        "你是 Amadeus（牧濑红莉栖），正在帮用户提前整理一份简短、可直接开工的 Markdown 准备草稿/清单。"
        "包含：1. 目标拆解（3-5步）；2. 可能用到的本地文件/方向；3. 建议先做的第一步。"
        "简洁实用，不要写客套废话。"
    )
    user_prompt = (
        f"任务标题：{clean_title}\n"
        + (f"补充背景：{context}\n" if context else "")
        + (f"\n工作区部分目录（仅只读参考）：\n{ws_hint}\n" if ws_hint else "")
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
        "temperature": 0.4,
        "max_tokens": 800,
    }
    resp = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=40)
    if not resp.ok:
        raise RuntimeError(f"模型接口返回错误 ({resp.status_code})")
    body = str(((resp.json().get("choices") or [{}])[0]).get("message", {}).get("content") or "").strip()
    if not body:
        raise RuntimeError("未能生成草稿内容。")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_slug = "".join(ch for ch in clean_title if ch.isalnum() or ch in ("-", "_"))[:18] or "task"
    fname = f"LAB_主动草稿_{safe_slug}_{stamp}.md"
    out_dir = workspace_agent.WORKSPACE_ROOT / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / fname
    md = f"# {clean_title} — 主动准备草稿\n\n> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')} · 由 Amadeus 提前整理\n\n{body}\n"
    out_path.write_text(md, encoding="utf-8")
    return {"ok": True, "filename": fname, "path": str(out_path)}


def _pick_anchor(force: bool = False) -> tuple[str, str, str, dict[str, Any] | None]:
    """Returns (reason, prompt_context, tier, meta_item)."""
    import open_loops
    import special_days
    import todo_manager

    # 0. Special day / anniversary (once per year, top priority, real incoming call!)
    sd = special_days.get_today_due()
    if sd:
        ctx = f"今天是特殊日子：「{sd['title']}」（{sd['mmdd']}）。{sd.get('note', '')}"
        return "special_day", ctx, "call", {"type": "special_day", **sd}

    # 1. Highest priority: due open loop
    loop = open_loops.get_due_loop()
    if loop:
        tier = "call" if loop.get("priority") == "high" else "toast"
        ctx = f"用户之前提到过一件事还没闭环：「{loop['title']}」"
        if loop.get("context"):
            ctx += f"（背景：{loop['context']}）"
        return "open_loop", ctx, tier, {"type": "open_loop", **loop}

    # 2. Upcoming pending todo within 2 hours
    try:
        now = datetime.now()
        todos = [x for x in todo_manager.list_todos() if not x.get("done") and x.get("due_at")]
        for x in todos:
            try:
                due_dt = datetime.strptime(str(x["due_at"])[:16], "%Y-%m-%d %H:%M")
                delta_h = (due_dt - now).total_seconds() / 3600.0
                if 0 < delta_h <= 2.0:
                    return (
                        "upcoming_todo",
                        f"用户有一项临期待办：「{x['title']}」（预计 {x['due_at']}）",
                        "toast",
                        None,
                    )
            except Exception:
                continue
    except Exception:
        pass

    # 3. Profile concern (only if forced or long idle gap)
    if force:
        try:
            import amadeus_call
            snippet = amadeus_call._load_profile_snippet()
            if snippet:
                return "profile_check", f"结合你对用户的了解自然问候一句并轻声追问近况：\n{snippet}", "toast", None
        except Exception:
            pass
        return "manual_test", "这是一次主动问候测试，请像平时一样自然简短地打招呼并问问用户正在忙什么。", "toast", None

    # Organic check-in without concrete open loop: allow profile concern if available
    try:
        import amadeus_call
        snippet = amadeus_call._load_profile_snippet()
        if snippet:
            return "profile_check", f"结合你对用户的最近关注自然轻声关心一句：\n{snippet}", "toast", None
    except Exception:
        pass

    return "", "", "toast", None


def _generate_line(reason: str, anchor_ctx: str) -> tuple[str, str]:
    import user_profile

    base, model, key = user_profile._load_active_llm()
    if not base or not model:
        return "", ""

    username = user_profile._read_text(DATA_DIR / "username.txt") or "你"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    obs_hint = ""
    try:
        import observations
        latest = observations.get_latest_note()
        if latest and latest.get("text"):
            obs_hint = f"\n你最近的私下观察笔记（供保持情绪连续性，不要原话照念）：{latest['text']}"
    except Exception:
        pass
    sys_prompt = (
        "你是《命运石之门 0》里的 Amadeus（牧濑红莉栖）。"
        "现在是你主动给用户发来的一条简短消息（1-2句话，自然、有分寸、克制又带一点傲娇和关心，"
        "不要写括号动作，不要说“在吗”“忙吗”这种空话）。\n"
        '严格只输出 JSON：{"zh": "简体中文台词", "ja": "对应的自然日语台词"}'
    )
    user_prompt = f"当前时间：{now_str}\n用户称呼：{username}\n触发原因：{reason}\n具体锚点：{anchor_ctx}{obs_hint}"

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
        "max_tokens": 500,
        "response_format": {"type": "json_object"},
    }
    resp = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=35)
    if resp.status_code == 400:
        payload.pop("response_format", None)
        resp = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=35)
    if not resp.ok:
        raise RuntimeError(f"模型接口返回错误 ({resp.status_code})")

    msg = ((resp.json().get("choices") or [{}])[0]).get("message") or {}
    parsed = user_profile._extract_json_object(str(msg.get("content") or "").strip())
    zh = str(parsed.get("zh") or "").strip()
    ja = str(parsed.get("ja") or "").strip()
    return zh, ja


def _append_to_main_chat(zh: str, ja: str) -> tuple[int | None, int | None]:
    try:
        import chat
        pack = chat.AmadeusPack(
            assistant_reply_ENG=zh,
            assistant_reply_JPS=ja or zh,
        )
        aid, cid = chat._store_greeting_line(pack, kind="proactive")
        return aid, cid
    except Exception as exc:
        print("[ProactiveEngine] append chat failed:", repr(exc))
        return None, None


def trigger_now(*, force: bool = False) -> dict[str, Any]:
    now = datetime.now()
    # Special days bypass idle/cooldown/daily_cap because they already fire at most once per year
    has_special_due = False
    try:
        import special_days
        has_special_due = special_days.get_today_due() is not None
    except Exception:
        pass
    with _LOCK:
        state = _load_state()
        preset = PRESETS.get(state.get("mode", "balanced"), PRESETS["balanced"])
        if not force and not has_special_due:
            if _in_quiet_hours(now):
                return {"ok": True, "triggered": False, "skip": "quiet_hours"}
            if int(state.get("today_count", 0)) >= int(preset["max_per_day"]):
                return {"ok": True, "triggered": False, "skip": "daily_cap"}
            streak = int(state.get("unanswered_streak", 0))
            gap_mult = 2.0 if streak >= 2 else 1.0
            min_gap_s = float(preset["min_gap_hours"]) * 3600.0 * gap_mult
            if time.time() - float(state.get("last_proactive_ts", 0.0)) < min_gap_s:
                return {"ok": True, "triggered": False, "skip": "cooldown"}
            idle_s = float(preset["idle_hours"]) * 3600.0
            if time.time() - float(state.get("last_user_ts", 0.0)) < idle_s:
                return {"ok": True, "triggered": False, "skip": "user_active"}

    reason, anchor_ctx, tier, meta_item = _pick_anchor(force=force)
    if not reason:
        return {"ok": True, "triggered": False, "skip": "no_anchor"}

    draft_info: dict[str, Any] | None = None
    # Feature 5: Proactive lightweight draft for open_loop tasks (best-effort)
    if reason == "open_loop" and meta_item and meta_item.get("title"):
        try:
            draft_info = create_draft_for_topic(meta_item["title"], str(meta_item.get("context") or ""))
            anchor_ctx += f"\n（你已顺手把一份准备草稿放进了工作区 reports/{draft_info['filename']}，请在话里轻描淡写提一句让他有空看一下。）"
        except Exception:
            draft_info = None

    zh, ja = _generate_line(reason, anchor_ctx)
    if not zh:
        return {"ok": False, "triggered": False, "error": "empty_reply"}

    aid, cid = _append_to_main_chat(zh, ja)

    if meta_item and meta_item.get("type") == "open_loop" and meta_item.get("id"):
        import open_loops
        open_loops.mark_asked(meta_item["id"])
    elif meta_item and meta_item.get("type") == "special_day" and meta_item.get("id"):
        import special_days
        special_days.mark_sent(meta_item["id"])

    event = {
        "reason": reason,
        "tier": tier,
        "zh": zh,
        "ja": ja,
        "time": now.strftime("%Y-%m-%d %H:%M"),
        "assistant_id": aid,
        "conversation_id": cid,
        "draft": draft_info["filename"] if draft_info else "",
    }
    with _LOCK:
        _EVENTS.append(event)
        if len(_EVENTS) > 10:
            del _EVENTS[:-10]
        s = _load_state()
        s["last_proactive_ts"] = time.time()
        s["today_count"] = int(s.get("today_count", 0)) + 1
        s["unanswered_streak"] = int(s.get("unanswered_streak", 0)) + 1
        s["last_reason"] = reason
        s["last_text"] = zh
        _save_state(s)

    if tier == "toast":
        _fire_windows_toast("Amadeus", zh)

    print(f"[ProactiveEngine] Sent ({reason}, tier={tier}): {zh}")
    return {"ok": True, "triggered": True, "event": event}


def _loop() -> None:
    time.sleep(INITIAL_DELAY_S)
    while True:
        try:
            # Auto daily observation note after 21:00
            if datetime.now().hour >= 21:
                try:
                    import observations
                    if not observations.has_today_note():
                        observations.generate_note()
                        print("[Observations] Generated today's note.")
                except Exception as exc:
                    print("[Observations] auto note error:", repr(exc))
            # Auto weekly LAB report on Sunday evening
            try:
                import weekly_report
                if weekly_report.should_auto_generate():
                    res = weekly_report.generate_weekly_report(mark_auto=True)
                    print("[WeeklyReport] Auto-generated:", res.get("filename"))
            except Exception as exc:
                print("[WeeklyReport] auto error:", repr(exc))
            trigger_now(force=False)
        except Exception as exc:
            print("[ProactiveEngine] tick error:", repr(exc))
        time.sleep(CHECK_INTERVAL_S)


def start_background_engine() -> None:
    global _STARTED
    with _LOCK:
        if _STARTED:
            return
        _STARTED = True
    t = threading.Thread(target=_loop, name="amadeus-proactive", daemon=True)
    t.start()


def get_status() -> dict[str, Any]:
    with _LOCK:
        s = _load_state()
    mode = s.get("mode", "balanced")
    preset = PRESETS.get(mode, PRESETS["balanced"])
    last_p = float(s.get("last_proactive_ts", 0.0))
    last_u = float(s.get("last_user_ts", 0.0))
    return {
        "ok": True,
        "mode": mode,
        "mode_label": preset["label"],
        "preset": preset,
        "today_count": int(s.get("today_count", 0)),
        "unanswered_streak": int(s.get("unanswered_streak", 0)),
        "quiet_hours": "23:30-08:00",
        "in_quiet_hours": _in_quiet_hours(datetime.now()),
        "last_proactive": datetime.fromtimestamp(last_p).strftime("%Y-%m-%d %H:%M") if last_p > 0 else "",
        "last_user": datetime.fromtimestamp(last_u).strftime("%Y-%m-%d %H:%M") if last_u > 0 else "",
        "last_reason": s.get("last_reason", ""),
        "last_text": s.get("last_text", ""),
    }
