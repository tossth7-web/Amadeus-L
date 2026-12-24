"""Lightweight Bilibili video link reader for Amadeus-L.

Uses Bilibili's public web API directly (fast and accessible in China) to
extract video metadata, tags, description, parts, and top comments so Amadeus
can understand and discuss any pasted bilibili.com/video/BV... or b23.tv link.
"""
from __future__ import annotations

import datetime
import re
from typing import Any

import requests

_HEADERS = {
    "User-Agent": "Mozilla/5.0",
}

_BV_RE = re.compile(r"\b(BV[0-9A-Za-z]{10})\b")
_AV_RE = re.compile(r"bilibili\.com/video/av(\d+)", re.I)
_B23_RE = re.compile(r"https?://b23\.tv/[0-9A-Za-z]+", re.I)


def is_bilibili_url(url: str) -> bool:
    u = str(url or "").strip()
    if not u:
        return False
    low = u.lower()
    return ("bilibili.com/video/" in low) or ("b23.tv/" in low)


def _resolve_bvid(url: str, timeout: float = 8.0) -> tuple[str | None, int | None, str]:
    u = str(url or "").strip()
    final_url = u
    if _B23_RE.search(u):
        try:
            r = requests.get(u, headers=_HEADERS, allow_redirects=True, timeout=timeout)
            final_url = r.url or u
        except Exception:
            pass
    m_bv = _BV_RE.search(final_url) or _BV_RE.search(u)
    if m_bv:
        return m_bv.group(1), None, final_url
    m_av = _AV_RE.search(final_url) or _AV_RE.search(u)
    if m_av:
        return None, int(m_av.group(1)), final_url
    return None, None, final_url


def _fmt_duration(seconds: int) -> str:
    s = max(0, int(seconds or 0))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{sec:02d}"
    return f"{m}:{sec:02d}"


def fetch_bilibili_link(url: str, timeout: float = 10.0) -> dict[str, Any]:
    bvid, aid, final_url = _resolve_bvid(url, timeout=min(timeout, 8.0))
    if not bvid and not aid:
        return {"status": "failed", "final_url": final_url, "reason": "未识别到有效的 B 站 BV/AV 号"}

    params = {"bvid": bvid} if bvid else {"aid": aid}
    try:
        r = requests.get(
            "https://api.bilibili.com/x/web-interface/view",
            params=params,
            headers=_HEADERS,
            timeout=timeout,
        )
        data = r.json()
    except Exception as exc:
        return {"status": "failed", "final_url": final_url, "reason": f"B 站接口请求失败: {exc}"}

    if data.get("code") != 0 or not isinstance(data.get("data"), dict):
        return {
            "status": "failed",
            "final_url": final_url,
            "reason": f"B 站接口返回异常 ({data.get('message') or data.get('code')})",
        }

    info = data["data"]
    real_bvid = info.get("bvid") or bvid or ""
    real_aid = info.get("aid") or aid
    canonical = f"https://www.bilibili.com/video/{real_bvid}" if real_bvid else final_url
    title = str(info.get("title") or "").strip()
    owner = (info.get("owner") or {}).get("name") or "未知 UP 主"
    tname = info.get("tname") or ""
    desc = str(info.get("desc") or "").strip()
    duration = _fmt_duration(int(info.get("duration") or 0))
    pubdate_ts = int(info.get("pubdate") or 0)
    pubdate = (
        datetime.datetime.fromtimestamp(pubdate_ts).strftime("%Y-%m-%d")
        if pubdate_ts > 0
        else ""
    )
    stat = info.get("stat") or {}

    # Tags (best effort)
    tags: list[str] = []
    if real_bvid:
        try:
            rt = requests.get(
                "https://api.bilibili.com/x/tag/archive/tags",
                params={"bvid": real_bvid},
                headers=_HEADERS,
                timeout=4.0,
            )
            tj = rt.json()
            if tj.get("code") == 0 and isinstance(tj.get("data"), list):
                tags = [str(t.get("tag_name") or "").strip() for t in tj["data"][:10] if t.get("tag_name")]
        except Exception:
            pass

    # Top comments (best effort)
    comments: list[str] = []
    if real_aid:
        try:
            rc = requests.get(
                "https://api.bilibili.com/x/v2/reply",
                params={"type": 1, "oid": real_aid, "sort": 2, "ps": 6},
                headers=_HEADERS,
                timeout=4.0,
            )
            cj = rc.json()
            replies = ((cj.get("data") or {}).get("replies") or []) if cj.get("code") == 0 else []
            for rep in replies[:6]:
                uname = (rep.get("member") or {}).get("uname") or "观众"
                msg = str((rep.get("content") or {}).get("message") or "").strip().replace("\n", " ")
                like = int(rep.get("like") or 0)
                if msg:
                    comments.append(f"- {uname}（{like}赞）：{msg[:180]}")
        except Exception:
            pass

    # Parts (if multi-P)
    pages = info.get("pages") or []
    parts_lines = []
    if len(pages) > 1:
        for pg in pages[:10]:
            parts_lines.append(f"  P{pg.get('page')}: {pg.get('part')} ({_fmt_duration(int(pg.get('duration') or 0))})")

    lines = [
        f"【B站视频信息】",
        f"标题：{title}",
        f"UP主：{owner}",
        f"分区：{tname}" if tname else "",
        f"时长：{duration}" + (f" | 发布日期：{pubdate}" if pubdate else ""),
        f"数据：播放 {stat.get('view', 0)} | 弹幕 {stat.get('danmaku', 0)} | 点赞 {stat.get('like', 0)} | 投币 {stat.get('coin', 0)} | 收藏 {stat.get('favorite', 0)}",
        f"链接：{canonical}",
    ]
    if tags:
        lines.append(f"标签：{' / '.join(tags)}")
    if desc:
        lines.append(f"\n视频简介：\n{desc[:1500]}")
    if parts_lines:
        lines.append("\n分P列表：\n" + "\n".join(parts_lines))
    if comments:
        lines.append("\n热门评论摘录：\n" + "\n".join(comments))

    text = "\n".join(x for x in lines if x is not None and x != "")
    return {
        "status": "ok",
        "final_url": canonical,
        "title": f"{title} - {owner}（B站）" if title else "B站视频",
        "date": pubdate,
        "text": text,
        "via": "bilibili",
    }
