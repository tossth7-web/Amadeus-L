import React, { useEffect, useState } from "react";

declare global {
  interface Window {
    __amadeusAddFiles?: (files: File[]) => void;
    __amadeusReloadMessages?: () => Promise<void>;
  }
}

export default function ScreenCaptureButton() {
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((cur) => (cur === msg ? "" : cur)), 2600);
  };

  // Global Ctrl+V clipboard image paste support into the main chat tray
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const items = e.clipboardData?.items;
      if (!items) return;
      const files: File[] = [];
      for (let i = 0; i < items.length; i += 1) {
        const it = items[i];
        if (it.type.startsWith("image/")) {
          const f = it.getAsFile();
          if (f) {
            const ext = (f.type.split("/")[1] || "png").replace("jpeg", "jpg");
            files.push(new File([f], `paste-${Date.now()}.${ext}`, { type: f.type }));
          }
        }
      }
      if (files.length && window.__amadeusAddFiles) {
        window.__amadeusAddFiles(files);
        showToast(`已粘贴 ${files.length} 张截图到对话`);
      }
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, []);

  // Alt+Q clipboard reader shortcut: pulls copied text/error/code into main composer
  useEffect(() => {
    const onKeyDown = async (e: KeyboardEvent) => {
      if (!(e.altKey && !e.ctrlKey && !e.metaKey && e.key.toLowerCase() === "q")) return;
      e.preventDefault();
      try {
        const clip = (await navigator.clipboard.readText()).trim();
        if (!clip) {
          showToast("剪贴板里没有文本内容");
          return;
        }
        const el = document.querySelector<HTMLTextAreaElement | HTMLInputElement>(
          ".composer textarea, textarea[placeholder*='Amadeus'], textarea[placeholder*='消息'], textarea"
        );
        if (!el) {
          showToast("未找到主输入框");
          return;
        }
        const formatted = `帮我解释/分析这段内容：\n\`\`\`\n${clip.slice(0, 4000)}\n\`\`\``;
        const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
        const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
        if (setter) {
          setter.call(el, formatted);
        } else {
          el.value = formatted;
        }
        el.dispatchEvent(new Event("input", { bubbles: true }));
        el.focus();
        showToast("已读取剪贴板内容（Alt+Q），确认后按回车发送");
      } catch {
        showToast("无法读取剪贴板，请确认已授权或改用 Ctrl+V");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const captureScreen = async () => {
    if (busy) return;
    if (!navigator.mediaDevices?.getDisplayMedia) {
      showToast("当前浏览器不支持屏幕捕获，可直接 Ctrl+V 粘贴截图");
      return;
    }
    setBusy(true);
    let stream: MediaStream | null = null;
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({
        video: { cursor: "always" } as MediaTrackConstraints,
        audio: false,
      });
      const video = document.createElement("video");
      video.srcObject = stream;
      video.muted = true;
      await video.play();
      // Give one frame to settle
      await new Promise((r) => window.requestAnimationFrame(() => window.requestAnimationFrame(r)));
      const w = video.videoWidth || 1280;
      const h = video.videoHeight || 720;
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new Error("无法创建画布");
      ctx.drawImage(video, 0, 0, w, h);
      const blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob(resolve, "image/png")
      );
      if (!blob) throw new Error("截图生成失败");
      const file = new File([blob], `screen-${Date.now()}.png`, { type: "image/png" });
      if (window.__amadeusAddFiles) {
        window.__amadeusAddFiles([file]);
        showToast("已抓取屏幕截图，输入问题后发送即可");
      } else {
        showToast("主对话框尚未就绪，请稍后重试");
      }
    } catch (err) {
      const name = err instanceof Error ? err.name : "";
      if (name !== "NotAllowedError" && name !== "AbortError") {
        showToast("截图失败，也可直接 Ctrl+V 粘贴图片");
      }
    } finally {
      if (stream) {
        stream.getTracks().forEach((t) => t.stop());
      }
      setBusy(false);
    }
  };

  return (
    <>
      <button
        type="button"
        className="am-screen-fab"
        onClick={() => void captureScreen()}
        disabled={busy}
        title="抓取当前屏幕或窗口发给红莉栖看（也支持直接 Ctrl+V 粘贴截图）"
      >
        <svg className="am-dock-svg" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="3" y="5" width="18" height="14" rx="2" />
          <circle cx="12" cy="12" r="2.5" />
        </svg>
        {busy ? "截图中…" : "看屏幕"}
      </button>
      {toast && <div className="am-toast">{toast}</div>}
    </>
  );
}
