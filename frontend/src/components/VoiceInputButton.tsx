import React, { useRef, useState } from "react";

const API_BASE = `http://${window.location.hostname || "127.0.0.1"}:5050`;

function interruptAllAudio() {
  document.querySelectorAll("audio").forEach((el) => {
    try {
      el.pause();
    } catch {
      /* ignore */
    }
  });
}

function insertIntoComposer(text: string) {
  const el = document.querySelector<HTMLTextAreaElement | HTMLInputElement>(
    ".composer textarea, textarea[placeholder*='Amadeus'], textarea[placeholder*='消息'], textarea"
  );
  if (!el) return false;
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  const next = el.value ? `${el.value.trimEnd()} ${text}` : text;
  if (setter) {
    setter.call(el, next);
  } else {
    el.value = next;
  }
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.focus();
  return true;
}

export default function VoiceInputButton() {
  const [state, setState] = useState<"idle" | "recording" | "transcribing">("idle");
  const [toast, setToast] = useState("");
  const recRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((cur) => (cur === msg ? "" : cur)), 2800);
  };

  const stopRecording = () => {
    const rec = recRef.current;
    if (rec && rec.state !== "inactive") {
      rec.stop();
    }
  };

  const toggle = async () => {
    if (state === "transcribing") return;
    if (state === "recording") {
      stopRecording();
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      showToast("当前环境不支持麦克风录音");
      return;
    }
    // Barge-in: immediately interrupt Amadeus's current voice playback
    interruptAllAudio();

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      chunksRef.current = [];
      const rec = new MediaRecorder(stream);
      recRef.current = rec;

      rec.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) {
          chunksRef.current.push(ev.data);
        }
      };

      rec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        streamRef.current = null;
        const mime = rec.mimeType || "audio/webm";
        const ext = mime.includes("ogg") ? ".ogg" : mime.includes("mp4") ? ".mp4" : ".webm";
        const blob = new Blob(chunksRef.current, { type: mime });
        chunksRef.current = [];
        if (blob.size < 400) {
          setState("idle");
          showToast("录音太短，请再说一次");
          return;
        }
        setState("transcribing");
        try {
          const form = new FormData();
          form.append("audio", blob, `mic${ext}`);
          form.append("language", "zh");
          const res = await fetch(`${API_BASE}/amadeus_asr/transcribe`, {
            method: "POST",
            body: form,
          });
          const json = await res.json();
          if (!res.ok || !json.ok) {
            throw new Error(json.error || `HTTP ${res.status}`);
          }
          const text = String(json.text || "").trim();
          if (!text) {
            showToast("没听清内容，请重试");
          } else if (insertIntoComposer(text)) {
            showToast(`已识别：「${text.slice(0, 24)}${text.length > 24 ? "…" : ""}」`);
          } else {
            await navigator.clipboard.writeText(text).catch(() => {});
            showToast("已识别并复制到剪贴板");
          }
        } catch (err) {
          showToast(err instanceof Error ? err.message : "语音识别失败");
        } finally {
          setState("idle");
        }
      };

      rec.start();
      setState("recording");
    } catch {
      showToast("无法打开麦克风，请检查系统权限");
      setState("idle");
    }
  };

  return (
    <>
      <button
        type="button"
        className={`am-voice-fab ${state === "recording" ? "is-recording" : ""}`}
        onClick={() => void toggle()}
        disabled={state === "transcribing"}
        title="点击说话（本地 CPU 识别，0 显存占用；开始说话会自动打断当前语音）"
      >
        <svg className="am-dock-svg" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="9" y="3" width="6" height="11" rx="3" />
          <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
        </svg>
        {state === "recording" ? "停止识别" : state === "transcribing" ? "识别中…" : "说话"}
      </button>
      {toast && <div className="am-toast">{toast}</div>}
    </>
  );
}
