"""Contextual incoming call generator for Amadeus-L.

Generates a short, in-character Makise Kurisu line (Japanese + Chinese) using
the active LLM and local user_profile.json, then synthesizes real Kurisu voice
via GPT-SoVITS (127.0.0.1:9880) when available.
"""
from __future__ import annotations

import base64
import json
import time
from pathlib import Path
from typing import Any

import requests

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
PROFILE_PATH = DATA_DIR / "user_profile.json"

REASON_PROMPTS = {
    "late_night": "现在已经是深夜了，用户还在线没睡。请主动打来电话，用简洁、克制、略带傲娇和关心的口吻催他早点休息。",
    "focus_done": "用户刚才的专注学习/研究计时结束了。请主动打来电话，表扬一下他的坚持，并提醒他站起来休息、喝口水或切换任务。",
    "morning": "这是早上主动打来的问候电话。请结合时间简短打招呼，提醒他今天合理安排计划。",
    "todo_due": "用户设置的待办提醒到时间了。请主动打来电话，简短、干脆地提醒他该去做备注里的这件事，可以带一点红莉栖式的督促感。",
    "dmail_due": "用户以前封存的一封 D-Mail（时间胶囊）刚刚跨越世界线送达了！请主动打来电话，带着一点命运石之门的仪式感和温柔，把备注里他写给未来的话简短念给他听。",
    "special_day": "今天是一个特别的日子（节日或纪念日）！请主动打来电话，带着一点红莉栖式的笨拙温柔和仪式感，结合备注里的节日或纪念日向他送上祝福。",
    "random": "这是你主动发起的一次简短来电。请结合你对用户的了解，自然地问候一句或追问他最近在忙的事。",
}


def _load_profile_snippet() -> str:
    try:
        p = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        parts = []
        if p.get("headline"):
            parts.append(f"印象：{p['headline']}")
        if p.get("goals_and_concerns"):
            parts.append("最近关注：" + "；".join(p["goals_and_concerns"][:3]))
        return "\n".join(parts)
    except Exception:
        return ""


def _synthesize_wav_b64(japanese_text: str) -> str:
    try:
        import tts
        import voice_engine
        if not voice_engine.is_enabled():
            return ""
        try:
            import voice_watchdog
            if not voice_watchdog.ensure_awake(timeout_s=45.0):
                return ""
        except Exception:
            pass
        payload = tts._request_payload(japanese_text, lang="ja")
        payload["streaming_mode"] = 0
        r = requests.post(
            f"{tts.GPTSOVITS_API_URL.rstrip('/')}/tts",
            json=payload,
            timeout=35,
        )
        if r.ok and r.content and len(r.content) > 1000:
            return base64.b64encode(r.content).decode("ascii")
    except Exception:
        pass
    return ""


def generate_call(reason: str = "random", note: str = "") -> dict[str, Any]:
    import user_profile

    base, model, key = user_profile._load_active_llm()
    if not base or not model:
        raise RuntimeError("尚未配置模型服务或模型名称。")

    username = user_profile._read_text(DATA_DIR / "username.txt") or "你"
    now_str = time.strftime("%Y-%m-%d %H:%M")
    profile_hint = _load_profile_snippet()
    reason_desc = REASON_PROMPTS.get(reason, REASON_PROMPTS["random"])
    if note:
        reason_desc += f" 备注：{note}"

    system_prompt = (
        "你是《命运石之门 0》里的 Amadeus（牧濑红莉栖）。"
        "请模拟你主动给用户打电话接通后的开场白：自然、简短（1-2句话，适合语音播报），"
        "不要出现舞台动作描写或括号。\n"
        "严格只输出 JSON 对象：\n"
        '{"ja": "自然的日语台词", "zh": "对应的简体中文翻译"}'
    )
    user_prompt = (
        f"当前时间：{now_str}\n用户称呼：{username}\n"
        + (f"{profile_hint}\n" if profile_hint else "")
        + f"来电原因：{reason_desc}"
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

    data = resp.json()
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    content = str(msg.get("content") or "").strip()
    parsed = user_profile._extract_json_object(content)
    ja = str(parsed.get("ja") or "").strip()
    zh = str(parsed.get("zh") or "").strip()
    if not ja and not zh:
        raise RuntimeError("未能生成有效的来电台词。")

    audio_b64 = _synthesize_wav_b64(ja) if ja else ""
    return {
        "ok": True,
        "reason": reason,
        "ja": ja,
        "zh": zh,
        "time": now_str,
        "audio_b64": audio_b64,
    }
