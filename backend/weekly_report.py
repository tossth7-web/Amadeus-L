"""LAB Weekly Observation Report generator for Amadeus-L.

Compiles user profile, trust stats, todos, open loops, proactive stats, and
Kurisu's daily observation notes into a Markdown report saved under
<workspace>\\reports\\LAB_本周观测周报_<YYYY-MM-DD>.md.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
STATE_PATH = DATA_DIR / "weekly_report_state.json"


def _load_state() -> dict[str, str]:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_state(state: dict[str, str]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def should_auto_generate() -> bool:
    now = datetime.now()
    # Sunday evening (>= 19:00), at most once per ISO week
    if now.weekday() != 6 or now.hour < 19:
        return False
    week_key = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
    return _load_state().get("last_week") != week_key


def generate_weekly_report(*, mark_auto: bool = False) -> dict[str, Any]:
    import observations
    import open_loops
    import proactive_engine
    import stats
    import todo_manager
    import user_profile
    import workspace_agent

    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    week_key = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"

    username = user_profile._read_text(DATA_DIR / "username.txt") or "Lab Member"
    prof = user_profile.load_profile() or {}
    todos = todo_manager.list_todos()
    pending = [x for x in todos if not x.get("done")]
    done = [x for x in todos if x.get("done")]
    total_todo = len(todos)
    done_rate = f"{round(len(done) * 100 / total_todo)}%" if total_todo else "—"

    loops_active = open_loops.list_loops(include_closed=False)
    loops_all = open_loops.list_loops(include_closed=True)
    loops_closed = [x for x in loops_all if x.get("status") == "closed"]
    p_status = proactive_engine.get_status()
    notes = observations.list_notes(limit=7)

    try:
        trust_val = float(stats.load_stat("trust") or 0)
        trust_peak = float(stats.load_stat("trust_peak") or trust_val)
    except Exception:
        trust_val, trust_peak = 0.0, 0.0

    lines = [
        f"# LAB 本周观测周报 · {week_key}",
        "",
        f"- **观测对象**：{username}",
        f"- **生成时间**：{now.strftime('%Y-%m-%d %H:%M')}",
        f"- **当前羁绊度**：{round(trust_val, 1)}（历史峰值 {round(trust_peak, 1)}）",
        f"- **待办完成率**：{len(done)} / {total_todo}（{done_rate}）",
        f"- **主动模式**：{p_status.get('mode_label', '平衡自然')}（今日主动 {p_status.get('today_count', 0)} 次）",
        "",
        "---",
        "",
        "## 一、本周画像与关注",
        "",
    ]
    if prof.get("headline"):
        lines.append(f"> {prof['headline']}")
        lines.append("")
    if prof.get("goals_and_concerns"):
        for g in prof["goals_and_concerns"][:6]:
            lines.append(f"- {g}")
        lines.append("")
    else:
        lines.append("暂无记录。")
        lines.append("")

    lines += ["## 二、待办执行情况", ""]
    lines.append(f"- **已完成**（{len(done)} 项）")
    for x in done[:10]:
        lines.append(f"  - [x] {x.get('title', '')}")
    lines.append(f"- **进行中**（{len(pending)} 项）")
    for x in pending[:10]:
        due = f"（⏰ {x['due_at']}）" if x.get("due_at") else ""
        lines.append(f"  - [ ] {x.get('title', '')}{due}")
    lines.append("")

    lines += ["## 三、未闭环事件（Open Loops）", ""]
    if loops_active:
        lines.append("### 仍在跟进")
        for x in loops_active[:10]:
            lines.append(f"- {x.get('title', '')}（状态：`{x.get('status', 'open')}`，跟进：`{x.get('follow_up_after', '')}`）")
        lines.append("")
    if loops_closed:
        lines.append(f"### 已闭环（累计 {len(loops_closed)} 项）")
        for x in loops_closed[-8:]:
            lines.append(f"- ~~{x.get('title', '')}~~")
        lines.append("")
    if not loops_active and not loops_closed:
        lines.append("暂无未闭环事件。")
        lines.append("")

    lines += ["## 四、Amadeus 的观察笔记", ""]
    if notes:
        for n in notes:
            lines.append(f"- **{n.get('date', '')}**：{n.get('text', '')}")
        lines.append("")
    else:
        lines.append("本周尚未生成观察笔记。")
        lines.append("")

    lines += ["---", "", "_El Psy Kongroo._", ""]
    md = "\n".join(lines)

    out_dir = workspace_agent.WORKSPACE_ROOT / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = f"LAB_本周观测周报_{date_str}.md"
    out_path = out_dir / fname
    out_path.write_text(md, encoding="utf-8")

    if mark_auto:
        st = _load_state()
        st["last_week"] = week_key
        st["last_file"] = fname
        _save_state(st)

    return {
        "ok": True,
        "week": week_key,
        "filename": fname,
        "path": str(out_path),
        "markdown": md,
    }
