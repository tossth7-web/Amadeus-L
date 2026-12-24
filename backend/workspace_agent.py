"""Controlled Workspace Agent for Amadeus-L (configured via AMADEUS_WORKSPACE).

Supports 3 permission modes saved in backend/data/workspace_mode.txt:
  1. "ask"          - Ask approval before every file write/edit or command.
  2. "auto"         - Auto-allow file ops and safe read-only commands; ask approval
                      for destructive or high-risk commands.
  3. "unrestricted" - Execute all file ops and commands immediately (45s timeout).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any

import requests

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
MODE_PATH = DATA_DIR / "workspace_mode.txt"
_DEFAULT_WS = Path(__file__).resolve().parent.parent / "workspace"
WORKSPACE_ROOT = Path(os.getenv("AMADEUS_WORKSPACE", str(_DEFAULT_WS))).resolve()

VALID_MODES = ("ask", "auto", "unrestricted")
MAX_STEPS = 16
CMD_TIMEOUT_S = 45
MAX_READ_CHARS = 12000
MAX_OUT_CHARS = 6000

_RISKY_CMD_RE = re.compile(
    r"(?i)(\bremove-item\b|\brm\b|\bdel\b|\berase\b|\brdm\b|\brmdir\b|\brd\b|"
    r"\bformat-|\bstop-process\b|\btaskkill\b|\bkill\b|\breg\s+|\bnet\s+|"
    r"\bshutdown\b|\brestart-computer\b|\bset-executionpolicy\b|\binvoke-expression\b|"
    r"\biex\b|\bstart-process\b|\bcurl\b.*\|\s*|\biwr\b.*\|\s*|[c-df-z]:\\)"
)

_SESSIONS: dict[str, dict[str, Any]] = {}
_LAST_PENDING_SID: str = ""

_WS_PREFIX_RE = re.compile(r"^\s*/ws\b\s*", re.I)
_WS_STRONG_RE = re.compile(
    r"(?i)(工作区|列出.*文件|看看.*工作区|打开.*工作区|运行.*命令|执行.*命令|"
    r"(?:新建|创建|写入|修改|编辑|读取|查看|访问|操作|读写|删除|检查|管理|交付)[^\n。！？]{0,6}文件)"
)
_WS_FILE_RE = re.compile(r"(?i)\b[\w\-/\\]+\.(?:py|cpp|cc|c|h|hpp|md|txt|json|csv|js|ts|tsx|css|html|ps1|bat|sh|yaml|yml)\b")
_WS_ACTION_RE = re.compile(r"(?i)(新建|创建|写|生成|修改|编辑|读取|查看|运行|执行|编译|测试|保存|整理到|放到|写入|删除|list|read|write|edit|run|compile)")


def is_workspace_intent(text: str) -> bool:
    t = str(text or "").strip()
    if not t:
        return False
    if _WS_PREFIX_RE.match(t):
        return True
    if _WS_STRONG_RE.search(t):
        return True
    if _WS_FILE_RE.search(t) and _WS_ACTION_RE.search(t):
        return True
    return False


def strip_prefix(text: str) -> str:
    return _WS_PREFIX_RE.sub("", str(text or "").strip())


def format_result_for_chat(result: dict[str, Any]) -> str:
    lines: list[str] = []
    logs = result.get("logs") or []
    if logs:
        lines.append("【工作区操作记录】")
        for l in logs:
            name = l.get("name", "")
            args = l.get("args") or {}
            detail = args.get("path") or args.get("command") or args.get("subdir") or ""
            res_first = str(l.get("result") or "").splitlines()[0] if l.get("result") else ""
            lines.append(f"• {name} {detail}".strip() + (f" → {res_first}" if res_first else ""))
        lines.append("")
    if result.get("status") == "pending_approval":
        p = result.get("pending") or {}
        lines.append(
            f"⏸ 等待你的审核：{p.get('name')} {json.dumps(p.get('args', {}), ensure_ascii=False)}\n"
            "请在下方弹出的审核条中点击「批准执行」或「拒绝」。"
        )
    else:
        lines.append(str(result.get("reply") or "已完成。"))
    return "\n".join(lines).strip()


def get_pending_approval() -> dict[str, Any]:
    global _LAST_PENDING_SID
    if not _LAST_PENDING_SID or _LAST_PENDING_SID not in _SESSIONS:
        return {"ok": True, "has_pending": False}
    sess = _SESSIONS[_LAST_PENDING_SID]
    if not sess.get("pending_calls"):
        return {"ok": True, "has_pending": False}
    tc = sess["pending_calls"][0]
    fn = tc.get("function") or {}
    raw_args = fn.get("arguments") or "{}"
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
    except Exception:
        args = {}
    return {
        "ok": True,
        "has_pending": True,
        "session_id": _LAST_PENDING_SID,
        "conversation_id": sess.get("conversation_id"),
        "mode": load_mode(),
        "pending": {
            "tool_call_id": tc.get("id") or "",
            "name": str(fn.get("name") or ""),
            "args": args,
            "reason": sess.get("pending_reason") or "需要你的审核。",
        },
    }


def load_mode() -> str:
    try:
        m = MODE_PATH.read_text(encoding="utf-8-sig").strip().lower()
        if m in VALID_MODES:
            return m
    except OSError:
        pass
    return "ask"


def save_mode(mode: str) -> str:
    m = str(mode or "").strip().lower()
    if m == "1":
        m = "ask"
    elif m == "2":
        m = "auto"
    elif m == "3":
        m = "unrestricted"
    if m not in VALID_MODES:
        raise ValueError("Invalid mode; use ask, auto, or unrestricted")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MODE_PATH.write_text(m, encoding="utf-8")
    return m


def _safe_path(rel_path: str) -> Path:
    WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
    raw = str(rel_path or "").strip().replace("/", "\\")
    if not raw or raw in (".", "\\"):
        return WORKSPACE_ROOT
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = WORKSPACE_ROOT / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(WORKSPACE_ROOT)
    except ValueError as exc:
        raise PermissionError(f"路径超出工作区 ({WORKSPACE_ROOT}): {rel_path}") from exc
    return resolved


def list_workspace_files(subdir: str = "", limit: int = 80) -> list[dict[str, Any]]:
    target = _safe_path(subdir)
    if not target.exists():
        return []
    if target.is_file():
        st = target.stat()
        return [{
            "path": str(target.relative_to(WORKSPACE_ROOT)).replace("\\", "/"),
            "is_dir": False,
            "size": st.st_size,
        }]
    out: list[dict[str, Any]] = []
    for entry in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if len(out) >= limit:
            break
        try:
            st = entry.stat()
            out.append({
                "path": str(entry.relative_to(WORKSPACE_ROOT)).replace("\\", "/"),
                "is_dir": entry.is_dir(),
                "size": 0 if entry.is_dir() else st.st_size,
            })
        except OSError:
            continue
    return out


def _needs_approval(mode: str, tool_name: str, args: dict[str, Any]) -> tuple[bool, str]:
    if tool_name in ("list_files", "read_file"):
        return False, ""
    if mode == "unrestricted":
        return False, ""
    if mode == "ask":
        return True, "当前为「请求审核」模式，执行前需要你的确认。"
    # mode == "auto"
    if tool_name in ("write_file", "edit_file"):
        return False, ""
    if tool_name == "run_command":
        cmd = str(args.get("command") or "")
        if _RISKY_CMD_RE.search(cmd):
            return True, "检测到可能影响文件/系统或跨目录的命令，自动模式已暂停等待你审核。"
        return False, ""
    return True, "未知工具调用，需要确认。"


def _exec_tool(tool_name: str, args: dict[str, Any]) -> str:
    if tool_name == "list_files":
        subdir = str(args.get("subdir") or "")
        items = list_workspace_files(subdir, limit=100)
        return json.dumps(items, ensure_ascii=False)

    if tool_name == "read_file":
        p = _safe_path(str(args.get("path") or ""))
        if not p.exists() or not p.is_file():
            return f"错误：文件不存在 ({p})"
        text = p.read_text(encoding="utf-8", errors="replace")
        if len(text) > MAX_READ_CHARS:
            return text[:MAX_READ_CHARS] + f"\n... (已截断，共 {len(text)} 字符)"
        return text

    if tool_name == "write_file":
        p = _safe_path(str(args.get("path") or ""))
        content = str(args.get("content") or "")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"已写入文件：{p.relative_to(WORKSPACE_ROOT)}（{len(content)} 字符）"

    if tool_name == "edit_file":
        p = _safe_path(str(args.get("path") or ""))
        target = str(args.get("target") or "")
        replacement = str(args.get("replacement") or "")
        if not p.exists() or not p.is_file():
            return f"错误：文件不存在 ({p})"
        raw = p.read_text(encoding="utf-8", errors="replace")
        if not target or target not in raw:
            return "错误：未找到精确匹配的 target 文本。"
        count = raw.count(target)
        updated = raw.replace(target, replacement, 1)
        p.write_text(updated, encoding="utf-8")
        return f"已修改文件：{p.relative_to(WORKSPACE_ROOT)}（匹配 {count} 处，已替换第 1 处）"

    if tool_name == "run_command":
        cmd = str(args.get("command") or "").strip()
        if not cmd:
            return "错误：命令为空。"
        try:
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", cmd],
                cwd=str(WORKSPACE_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=CMD_TIMEOUT_S,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            out = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
            out = out.strip()
            if len(out) > MAX_OUT_CHARS:
                out = out[:MAX_OUT_CHARS] + "\n... (输出已截断)"
            return f"退出码: {proc.returncode}\n{out}" if out else f"退出码: {proc.returncode}（无输出）"
        except subprocess.TimeoutExpired:
            return f"错误：命令执行超过 {CMD_TIMEOUT_S} 秒已超时。"

    return f"错误：未知工具 {tool_name}"


TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "列出当前工作区下的文件或子目录。",
            "parameters": {
                "type": "object",
                "properties": {
                    "subdir": {"type": "string", "description": "相对工作区的子目录，留空表示根目录。"}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取当前工作区内的文本文件内容。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对路径或工作区内的绝对路径。"}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "在当前工作区内创建或覆盖写入文本文件。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "要写入的文件路径（相对于工作区根目录）。"},
                    "content": {"type": "string", "description": "完整的文件内容。"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "在当前工作区的现有文件中精确替换一段文本。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "目标文件路径。"},
                    "target": {"type": "string", "description": "要替换的精确原文本。"},
                    "replacement": {"type": "string", "description": "替换后的新文本。"},
                },
                "required": ["path", "target", "replacement"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "在当前工作区目录下运行 PowerShell 命令（如编译 C++、运行 Python、查看文件信息）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要执行的 PowerShell 命令。"}
                },
                "required": ["command"],
            },
        },
    },
]


def _continue_session(session_id: str) -> dict[str, Any]:
    import user_profile

    sess = _SESSIONS.get(session_id)
    if not sess:
        raise KeyError("会话已过期，请重新发送任务。")

    base, model, key = user_profile._load_active_llm()
    if not base or not model:
        raise RuntimeError("尚未配置模型服务，请先在 Settings → Connection 设置。")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    mode = load_mode()
    messages = sess["messages"]
    logs = sess["logs"]

    while sess["steps"] < MAX_STEPS:
        # First finish any queued tool calls that already got approved
        if sess["pending_calls"]:
            tc = sess["pending_calls"][0]
            fn = tc.get("function") or {}
            name = str(fn.get("name") or "")
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
            except Exception:
                args = {}

            if not tc.get("_approved"):
                need, reason = _needs_approval(mode, name, args)
                if need:
                    global _LAST_PENDING_SID
                    _LAST_PENDING_SID = session_id
                    sess["pending_reason"] = reason
                    return {
                        "ok": True,
                        "status": "pending_approval",
                        "session_id": session_id,
                        "mode": mode,
                        "workspace": str(WORKSPACE_ROOT),
                        "pending": {
                            "tool_call_id": tc.get("id") or "",
                            "name": name,
                            "args": args,
                            "reason": reason,
                        },
                        "logs": logs,
                    }

            sess["pending_calls"].pop(0)
            try:
                result = _exec_tool(name, args)
            except Exception as exc:
                result = f"工具执行失败：{exc}"
            logs.append({"name": name, "args": args, "result": result[:1000]})
            messages.append({
                "role": "tool",
                "tool_call_id": tc.get("id") or "call_0",
                "content": result,
            })
            continue

        sess["steps"] += 1
        payload = {
            "model": model,
            "messages": messages,
            "tools": TOOLS_SCHEMA,
            "tool_choice": "auto",
            "temperature": 0.3,
            "max_tokens": 3072,
        }
        r = requests.post(f"{base}/chat/completions", headers=headers, json=payload, timeout=60)
        if not r.ok:
            raise RuntimeError(f"模型接口返回错误 ({r.status_code}): {r.text[:240]}")
        msg = ((r.json().get("choices") or [{}])[0]).get("message") or {}
        tool_calls = msg.get("tool_calls") or []
        messages.append({
            "role": "assistant",
            "content": msg.get("content") or "",
            **({"tool_calls": tool_calls} if tool_calls else {}),
        })

        if not tool_calls:
            _SESSIONS.pop(session_id, None)
            return {
                "ok": True,
                "status": "done",
                "session_id": session_id,
                "mode": mode,
                "workspace": str(WORKSPACE_ROOT),
                "reply": str(msg.get("content") or "已完成。").strip(),
                "logs": logs,
            }

        sess["pending_calls"] = [dict(tc) for tc in tool_calls]

    # Reached step cap: make one final summary call without tools so she still replies usefully
    summary_reply = "已达到单次任务最大步数上限，请查看上方执行记录。"
    try:
        summary_messages = list(messages) + [{
            "role": "user",
            "content": "（系统提示：已达到工具调用步数上限，请不要再调用工具，直接基于上方已经读取到的目录和文件内容，用简洁清晰的简体中文、红莉栖口吻向用户汇报总结。）",
        }]
        r = requests.post(
            f"{base}/chat/completions",
            headers=headers,
            json={
                "model": model,
                "messages": summary_messages,
                "temperature": 0.4,
                "max_tokens": 2048,
            },
            timeout=60,
        )
        if r.ok:
            msg = ((r.json().get("choices") or [{}])[0]).get("message") or {}
            txt = str(msg.get("content") or "").strip()
            if txt:
                summary_reply = txt
    except Exception:
        pass

    _SESSIONS.pop(session_id, None)
    return {
        "ok": True,
        "status": "done",
        "session_id": session_id,
        "mode": mode,
        "workspace": str(WORKSPACE_ROOT),
        "reply": summary_reply,
        "logs": logs,
    }


def start_task(task: str, *, conversation_id: int | None = None, user_id: int | None = None) -> dict[str, Any]:
    task = strip_prefix(str(task or "").strip())
    if not task:
        raise ValueError("任务内容不能为空。")
    sid = uuid.uuid4().hex
    system_prompt = (
        f"你是 Amadeus（牧濑红莉栖），当前正在协助用户处理位于 {WORKSPACE_ROOT} 的文件与任务。"
        "你可以使用 list_files / read_file / write_file / edit_file / run_command 工具实际读写文件并运行命令。"
        "完成后请用简洁、专业、略带红莉栖口吻的简体中文汇报你具体创建/修改了哪些文件、运行了什么以及结果。"
        "路径默认相对于当前工作区根目录。"
    )
    _SESSIONS[sid] = {
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": task},
        ],
        "pending_calls": [],
        "logs": [],
        "steps": 0,
        "conversation_id": conversation_id,
        "user_id": user_id,
    }
    return _continue_session(sid)


def resolve_approval(session_id: str, decision: str) -> dict[str, Any]:
    sess = _SESSIONS.get(session_id)
    if not sess or not sess["pending_calls"]:
        raise KeyError("没有等待审核的操作或会话已过期。")
    tc = sess["pending_calls"][0]
    if str(decision or "").strip().lower() == "approve":
        tc["_approved"] = True
    else:
        sess["pending_calls"].pop(0)
        name = str((tc.get("function") or {}).get("name") or "")
        sess["logs"].append({"name": name, "args": {}, "result": "用户已拒绝执行该操作。"})
        sess["messages"].append({
            "role": "tool",
            "tool_call_id": tc.get("id") or "call_0",
            "content": "用户拒绝了本次操作，请不要再重复同一操作，直接说明情况或提供替代建议。",
        })
    return _continue_session(session_id)


def get_status() -> dict[str, Any]:
    files = list_workspace_files("", limit=40)
    return {
        "ok": True,
        "workspace": str(WORKSPACE_ROOT),
        "mode": load_mode(),
        "modes": [
            {"id": "ask", "label": "1. 请求审核"},
            {"id": "auto", "label": "2. 自动决定"},
            {"id": "unrestricted", "label": "3. 无限制"},
        ],
        "files": files,
    }
