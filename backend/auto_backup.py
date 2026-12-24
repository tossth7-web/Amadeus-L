"""Automatic & Manual Safe Backup Manager for Amadeus-L backend/data/.

Creates SQLite-consistent zip snapshots in D:\\amadeus\\backups\\ and prunes
old archives so the disk stays tidy (default: keep latest 7 snapshots).
"""
from __future__ import annotations

import sqlite3
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"
BACKUP_DIR = PROJECT_DIR_PARENT = BACKEND_DIR.parent.parent / "backups"
MAX_KEEP = 7
AUTO_INTERVAL_S = 6 * 3600
AUTO_MIN_AGE_S = 12 * 3600

_STARTED = False
_LOCK = threading.Lock()


def list_backups(limit: int = 15) -> list[dict[str, Any]]:
    if not BACKUP_DIR.exists():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(BACKUP_DIR.glob("amadeus-data-*.zip"), key=lambda x: x.stat().st_mtime, reverse=True)[:limit]:
        st = p.stat()
        out.append({
            "name": p.name,
            "size": st.st_size,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
        })
    return out


def prune_old_backups(keep: int = MAX_KEEP) -> int:
    if not BACKUP_DIR.exists():
        return 0
    files = sorted(BACKUP_DIR.glob("amadeus-data-*.zip"), key=lambda x: x.stat().st_mtime, reverse=True)
    removed = 0
    for old in files[keep:]:
        try:
            old.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def create_backup(*, prune: bool = True, keep: int = MAX_KEEP) -> dict[str, Any]:
    with _LOCK:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        zip_path = BACKUP_DIR / f"amadeus-data-{stamp}.zip"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for item in sorted(DATA_DIR.rglob("*")):
                    if not item.is_file():
                        continue
                    rel = item.relative_to(DATA_DIR)
                    if item.name.endswith(("-wal", "-shm", ".lock")):
                        continue
                    # Skip bulky downloaded ASR cache models inside data/asr_models
                    if "asr_models" in rel.parts:
                        continue
                    if item.suffix == ".db":
                        snap = tmp_dir / item.name
                        src = sqlite3.connect(str(item))
                        dst = sqlite3.connect(str(snap))
                        try:
                            src.backup(dst)
                        finally:
                            dst.close()
                            src.close()
                        zf.write(snap, arcname=str(rel))
                    else:
                        try:
                            zf.write(item, arcname=str(rel))
                        except OSError:
                            continue
        removed = prune_old_backups(keep=keep) if prune else 0
        return {
            "ok": True,
            "file": zip_path.name,
            "path": str(zip_path),
            "size": zip_path.stat().st_size,
            "dir": str(BACKUP_DIR),
            "pruned": removed,
            "backups": list_backups(),
        }


def _needs_auto_backup() -> bool:
    if not BACKUP_DIR.exists():
        return True
    files = sorted(BACKUP_DIR.glob("amadeus-data-*.zip"), key=lambda x: x.stat().st_mtime, reverse=True)
    if not files:
        return True
    age = time.time() - files[0].stat().st_mtime
    return age >= AUTO_MIN_AGE_S


def _auto_loop() -> None:
    time.sleep(25)
    while True:
        try:
            if _needs_auto_backup():
                res = create_backup(prune=True, keep=MAX_KEEP)
                print(f"[AutoBackup] Created {res['file']} ({res['size'] // 1024} KB, pruned={res['pruned']})")
        except Exception as exc:
            print("[AutoBackup] failed:", repr(exc))
        time.sleep(AUTO_INTERVAL_S)


def start_background_auto_backup() -> None:
    global _STARTED
    if _STARTED:
        return
    _STARTED = True
    t = threading.Thread(target=_auto_loop, name="amadeus-auto-backup", daemon=True)
    t.start()
