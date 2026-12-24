"""Local CPU Speech-to-Text (ASR) for Amadeus-L microphone input.

Uses faster-whisper (device="cpu", compute_type="int8") so it uses ZERO RTX 5060
VRAM. Lazily loads the model on first microphone use.
"""
from __future__ import annotations

import gc
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

_MODEL_LOCK = threading.Lock()
_MODEL: Any = None
_LAST_USED_TS: float = 0.0
_IDLE_THREAD_STARTED = False
_IDLE_SECONDS = int(os.getenv("AMADEUS_ASR_IDLE_SECONDS", "300"))
_MODEL_NAME = os.getenv("AMADEUS_ASR_MODEL", "base")
_HF_DIR = Path(__file__).resolve().parent / "data" / "asr_models"


def unload_model() -> bool:
    """Release faster-whisper from RAM immediately."""
    global _MODEL
    with _MODEL_LOCK:
        if _MODEL is None:
            return False
        _MODEL = None
    gc.collect()
    return True


def _idle_reaper_loop() -> None:
    while True:
        time.sleep(30)
        try:
            if _MODEL is not None and _LAST_USED_TS > 0 and (time.time() - _LAST_USED_TS) >= _IDLE_SECONDS:
                if unload_model():
                    print(f"[LocalASR] Auto-unloaded {_MODEL_NAME} after {_IDLE_SECONDS}s idle.")
        except Exception:
            pass


def _ensure_idle_reaper() -> None:
    global _IDLE_THREAD_STARTED
    if _IDLE_THREAD_STARTED:
        return
    _IDLE_THREAD_STARTED = True
    t = threading.Thread(target=_idle_reaper_loop, name="amadeus-asr-idle", daemon=True)
    t.start()


def _get_model() -> Any:
    global _MODEL, _LAST_USED_TS
    _LAST_USED_TS = time.time()
    if _MODEL is not None:
        return _MODEL
    with _MODEL_LOCK:
        if _MODEL is not None:
            return _MODEL
        os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
        _HF_DIR.mkdir(parents=True, exist_ok=True)
        from faster_whisper import WhisperModel
        _MODEL = WhisperModel(
            _MODEL_NAME,
            device="cpu",
            compute_type="int8",
            cpu_threads=2,
            download_root=str(_HF_DIR),
        )
        _LAST_USED_TS = time.time()
        _ensure_idle_reaper()
        return _MODEL


def transcribe_audio_bytes(data: bytes, ext: str = ".webm", language: str = "zh") -> dict[str, Any]:
    if not data:
        raise ValueError("音频数据为空。")
    safe_ext = ext if ext.startswith(".") and len(ext) <= 6 else ".webm"
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / f"input{safe_ext}"
        wav = Path(tmp) / "output_16k.wav"
        src.write_bytes(data)
        # Normalize any browser MediaRecorder format (webm/ogg/m4a/wav) to 16kHz mono PCM WAV
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", str(src), "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(wav)],
            capture_output=True,
            timeout=30,
        )
        if proc.returncode != 0 or not wav.exists() or wav.stat().st_size < 200:
            raise RuntimeError("音频转码失败，请确认 ffmpeg 可用。")
        model = _get_model()

        # Pass numpy float32 array read via stdlib wave module to bypass PyAV 19's
        # removed metadata_errors kwarg incompatibility with faster-whisper 1.2.1.
        import wave
        import numpy as np
        with wave.open(str(wav), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            audio_input = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

        segments, info = model.transcribe(
            audio_input,
            language=language or None,
            vad_filter=False,
            beam_size=1,
        )
        text = "".join(seg.text for seg in segments).strip()
        return {
            "ok": True,
            "text": text,
            "language": getattr(info, "language", language),
            "model": _MODEL_NAME,
        }


def status() -> dict[str, Any]:
    installed = False
    try:
        import faster_whisper  # noqa: F401
        installed = True
    except Exception:
        pass
    return {
        "ok": True,
        "installed": installed,
        "loaded": _MODEL is not None,
        "model": _MODEL_NAME,
        "device": "cpu (int8, 0 VRAM)",
    }
