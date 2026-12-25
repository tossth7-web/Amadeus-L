"""Voice Engine (GPT-SoVITS 9880) Watchdog for Amadeus-L.

Checks port 9880 health periodically and restarts start_gptsovits.py if the
engine dies or hangs, while respecting startup warmup and avoiding thrashing.
"""
from __future__ import annotations

import os
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
VOICE_PY = PROJECT_DIR / "GPT-SoVITS" / ".venv" / "Scripts" / "python.exe"
START_SCRIPT = BACKEND_DIR / "start_gptsovits.py"
ENABLED_PATH = DATA_DIR / "voice_engine_enabled.txt"
PAUSED_PATH = DATA_DIR / "voice_watchdog_paused.flag"
IDLE_SLEEP_FLAG = DATA_DIR / "voice_idle_sleep.flag"

_LOCK = threading.Lock()
_STARTED = False
_STATE: dict[str, Any] = {
    "running": False,
    "paused": False,
    "sleeping": False,
    "last_check": "",
    "healthy": None,
    "consecutive_failures": 0,
    "restarts": 0,
    "last_restart": "",
    "last_sleep": "",
    "last_error": "",
}

HOST = "127.0.0.1"
PORT = 9880
CHECK_INTERVAL_S = 30
GRACE_PERIOD_S = 60
FAIL_THRESHOLD = 3
RESTART_COOLDOWN_S = 90
IDLE_SLEEP_SECONDS = max(0, int(os.environ.get("AMADEUS_VOICE_IDLE_SECONDS", "900") or "900"))
_last_restart_ts = 0.0
_last_activity_ts = time.time()


def touch_activity() -> None:
    """Record voice usage so the idle auto-sleep timer resets."""
    global _last_activity_ts
    _last_activity_ts = time.time()


def is_paused() -> bool:
    return PAUSED_PATH.exists()


def is_sleeping() -> bool:
    return bool(_STATE.get("sleeping")) or IDLE_SLEEP_FLAG.exists()


def _set_sleeping(sleeping: bool) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if sleeping:
            IDLE_SLEEP_FLAG.write_text("1", encoding="utf-8")
        elif IDLE_SLEEP_FLAG.exists():
            IDLE_SLEEP_FLAG.unlink()
    except OSError:
        pass
    _STATE["sleeping"] = sleeping
    if sleeping:
        _STATE["consecutive_failures"] = 0
        _STATE["last_sleep"] = time.strftime("%Y-%m-%d %H:%M:%S")


def set_paused(paused: bool) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if paused:
            PAUSED_PATH.write_text("1", encoding="utf-8")
        elif PAUSED_PATH.exists():
            PAUSED_PATH.unlink()
    except OSError:
        pass
    _STATE["paused"] = paused
    if paused:
        _STATE["consecutive_failures"] = 0


def _is_enabled() -> bool:
    try:
        return ENABLED_PATH.read_text(encoding="utf-8-sig").strip() == "1"
    except OSError:
        return False


def _probe_port(timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=timeout):
            return True
    except OSError:
        return False


def _kill_port_owner(port: int) -> None:
    try:
        ps = (
            f"$conns = Get-NetTCPConnection -State Listen -LocalPort {port} -ErrorAction SilentlyContinue; "
            "foreach ($c in $conns) { Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue }"
        )
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", ps],
            capture_output=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass


def restart_voice_engine(reason: str = "manual") -> dict[str, Any]:
    global _last_restart_ts
    with _LOCK:
        if not VOICE_PY.exists() or not START_SCRIPT.exists():
            msg = "未找到 GPT-SoVITS 虚拟环境或启动脚本。"
            _STATE["last_error"] = msg
            return {"ok": False, "error": msg}

        _kill_port_owner(PORT)
        time.sleep(1.0)
        set_paused(False)
        _set_sleeping(False)
        touch_activity()

        env = os.environ.copy()
        env["AMADEUS_SKIP_NLTK_FETCH"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.Popen(
                [str(VOICE_PY), "-u", str(START_SCRIPT)],
                cwd=str(PROJECT_DIR / "GPT-SoVITS"),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
        except Exception as exc:
            _STATE["last_error"] = str(exc)
            return {"ok": False, "error": str(exc)}

        _last_restart_ts = time.time()
        _STATE["restarts"] = int(_STATE["restarts"]) + 1
        _STATE["last_restart"] = time.strftime("%Y-%m-%d %H:%M:%S")
        _STATE["consecutive_failures"] = 0
        _STATE["last_error"] = ""
        print(f"[VoiceWatchdog] Restarted GPT-SoVITS on {PORT} (reason={reason})")
        return {"ok": True, "restarted": True, "reason": reason, "state": dict(_STATE)}


def sleep_voice_engine(reason: str = "idle") -> dict[str, Any]:
    """Gracefully stop GPT-SoVITS to release RAM/VRAM while keeping wake-on-demand enabled."""
    with _LOCK:
        _set_sleeping(True)
        _kill_port_owner(PORT)
        _STATE["healthy"] = None
        print(f"[VoiceWatchdog] GPT-SoVITS sleeping (reason={reason}) to release RAM/VRAM")
        return {"ok": True, "sleeping": True, "reason": reason}


def ensure_awake(timeout_s: float = 45.0) -> bool:
    """Reset idle timer and wake GPT-SoVITS on demand if it is auto-sleeping.

    Respects manual Eco pause (voice_watchdog_paused.flag): if the user explicitly
    entered Eco mode, we do NOT auto-wake the engine behind their back.
    """
    touch_activity()
    if _probe_port(timeout=0.8):
        if is_sleeping():
            _set_sleeping(False)
        return True
    if not _is_enabled() or is_paused():
        return False
    res = restart_voice_engine(reason="wake_on_demand")
    if not res.get("ok"):
        return False
    deadline = time.monotonic() + max(5.0, float(timeout_s))
    while time.monotonic() < deadline:
        if _probe_port(timeout=1.0):
            touch_activity()
            return True
        time.sleep(1.0)
    return False


def _loop() -> None:
    time.sleep(GRACE_PERIOD_S)
    while True:
        try:
            if not _is_enabled() or is_paused():
                _STATE["healthy"] = None
                _STATE["paused"] = is_paused()
                _STATE["consecutive_failures"] = 0
                _STATE["last_check"] = time.strftime("%Y-%m-%d %H:%M:%S")
                time.sleep(CHECK_INTERVAL_S)
                continue

            if is_sleeping():
                _STATE["healthy"] = None
                _STATE["sleeping"] = True
                _STATE["consecutive_failures"] = 0
                _STATE["last_check"] = time.strftime("%Y-%m-%d %H:%M:%S")
                time.sleep(CHECK_INTERVAL_S)
                continue

            ok = _probe_port(timeout=3.0)
            _STATE["last_check"] = time.strftime("%Y-%m-%d %H:%M:%S")
            _STATE["healthy"] = ok
            if ok:
                _STATE["consecutive_failures"] = 0
                if IDLE_SLEEP_SECONDS > 0 and (time.time() - _last_activity_ts) >= IDLE_SLEEP_SECONDS:
                    sleep_voice_engine(reason=f"idle_{int(IDLE_SLEEP_SECONDS)}s")
            else:
                fails = int(_STATE["consecutive_failures"]) + 1
                _STATE["consecutive_failures"] = fails
                if fails >= FAIL_THRESHOLD and (time.time() - _last_restart_ts) >= RESTART_COOLDOWN_S:
                    restart_voice_engine(reason=f"port_{PORT}_down_x{fails}")
        except Exception as exc:
            _STATE["last_error"] = str(exc)
        time.sleep(CHECK_INTERVAL_S)


def start_background_watchdog() -> None:
    global _STARTED
    with _LOCK:
        if _STARTED:
            return
        _STARTED = True
        _STATE["running"] = True
    t = threading.Thread(target=_loop, name="amadeus-voice-watchdog", daemon=True)
    t.start()


def get_status() -> dict[str, Any]:
    return {
        "ok": True,
        "enabled": _is_enabled(),
        "paused": is_paused(),
        "sleeping": is_sleeping(),
        "idle_seconds": int(max(0.0, time.time() - _last_activity_ts)),
        "idle_timeout_s": IDLE_SLEEP_SECONDS,
        "port_open": _probe_port(timeout=1.0),
        **dict(_STATE),
    }
