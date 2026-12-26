import React, { useEffect, useRef, useState } from "react";

interface CallData {
  reason: string;
  ja: string;
  zh: string;
  time: string;
  audio_b64?: string;
}

const API_BASE = `http://${window.location.hostname || "127.0.0.1"}:5050`;

type WorldlineId = "alpha" | "beta" | "sg";

const WORLDLINES: Record<WorldlineId, { label: string; digits: string }> = {
  alpha: { label: "α 幽蓝", digits: "0.571024" },
  beta: { label: "β 琥珀", digits: "1.130205" },
  sg: { label: "S;G 赤红", digits: "1.048596" },
};

export default function AmadeusCallOverlay() {
  const [now, setNow] = useState(() => new Date());
  const [menuOpen, setMenuOpen] = useState(false);
  const [menuClosing, setMenuClosing] = useState(false);
  const closeNixieMenu = () => {
    if (!menuOpen || menuClosing) return;
    setMenuClosing(true);
    window.setTimeout(() => {
      setMenuOpen(false);
      setMenuClosing(false);
    }, 190);
  };
  const toggleNixieMenu = () => {
    if (menuOpen) {
      closeNixieMenu();
    } else {
      setMenuClosing(false);
      setMenuOpen(true);
    }
  };
  const [lateNightEnabled, setLateNightEnabled] = useState(true);
  const [focusLeftSec, setFocusLeftSec] = useState<number | null>(null);
  const [focusLabel, setFocusLabel] = useState("专注学习");
  const [callState, setCallState] = useState<"idle" | "ringing" | "loading" | "active">("idle");
  const [callData, setCallData] = useState<CallData | null>(null);
  const [callError, setCallError] = useState("");
  const [miniMode, setMiniMode] = useState(false);
  const [worldline, setWorldline] = useState<WorldlineId>(() => {
    const saved = localStorage.getItem("amadeus.worldline");
    return saved === "alpha" || saved === "sg" ? saved : "beta";
  });
  const [scrambleDigits, setScrambleDigits] = useState<string | null>(null);
  const [wlJumping, setWlJumping] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [focusQuiet, setFocusQuiet] = useState(true);
  const focusStartMinsRef = useRef<number>(25);
  const [theme, setTheme] = useState<"lab-amber" | "cyber-blue" | "paper-night">(() => {
    const saved = localStorage.getItem("amadeus.theme");
    return saved === "cyber-blue" || saved === "paper-night" ? saved : "lab-amber";
  });
  const [notifyToast, setNotifyToast] = useState("");
  const [notifyPerm, setNotifyPerm] = useState<string>(() =>
    typeof Notification !== "undefined" ? Notification.permission : "unsupported"
  );
  const [dmailOpen, setDmailOpen] = useState(false);
  const [dmails, setDmails] = useState<Array<{ id: string; message: string; deliver_at: string; sent: boolean }>>([]);
  const [dmailMsg, setDmailMsg] = useState("");
  const [dmailAt, setDmailAt] = useState("");
  const [dmailBusy, setDmailBusy] = useState(false);
  const [ambiance, setAmbiance] = useState<{
    period: string;
    label: string;
    badge: string;
    special_title: string;
  } | null>(null);
  const lastLateNightRef = useRef<number>(0);

  useEffect(() => {
    const fetchAmbiance = async () => {
      try {
        const r = await fetch(`${API_BASE}/amadeus_ambiance`);
        const j = await r.json();
        if (j?.ok) {
          setAmbiance(j);
          document.body.dataset.ambiance = String(j.period || "evening");
        }
      } catch {
        /* ignore */
      }
    };
    void fetchAmbiance();
    const timer = window.setInterval(() => void fetchAmbiance(), 10 * 60 * 1000);
    return () => {
      window.clearInterval(timer);
      delete document.body.dataset.ambiance;
    };
  }, []);

  // Theme skin sync (data-theme on <body>)
  useEffect(() => {
    document.body.dataset.theme = theme;
    localStorage.setItem("amadeus.theme", theme);
  }, [theme]);

  // Global <audio> playback listener for Speaking Visualizer
  useEffect(() => {
    let activeCount = 0;
    const onPlay = (e: Event) => {
      if (e.target instanceof HTMLAudioElement) {
        activeCount += 1;
        setSpeaking(true);
      }
    };
    const onStop = (e: Event) => {
      if (e.target instanceof HTMLAudioElement) {
        activeCount = Math.max(0, activeCount - 1);
        if (activeCount === 0) setSpeaking(false);
      }
    };
    document.addEventListener("play", onPlay, true);
    document.addEventListener("pause", onStop, true);
    document.addEventListener("ended", onStop, true);
    return () => {
      document.removeEventListener("play", onPlay, true);
      document.removeEventListener("pause", onStop, true);
      document.removeEventListener("ended", onStop, true);
    };
  }, []);

  // Focus Companion Quiet Mode class on <body>
  useEffect(() => {
    const active = focusLeftSec !== null && focusQuiet;
    document.body.classList.toggle("am-focus-active", active);
    return () => {
      document.body.classList.remove("am-focus-active");
    };
  }, [focusLeftSec, focusQuiet]);

  // Layered CRT worldline-shift sound: tries optional local custom SFX first
  // (frontend/public/sfx/worldline_shift.wav/.mp3, gitignored), otherwise plays
  // an original Web Audio synthesized tube-click + low warp sweep + lock chime.
  const playWorldlineChime = () => {
    try {
      const custom = new Audio("/sfx/worldline_shift.mp3");
      custom.volume = 0.45;
      custom.play().catch(() => {
        const wav = new Audio("/sfx/worldline_shift.wav");
        wav.volume = 0.45;
        wav.play().catch(() => playSynthWorldlineShift());
      });
    } catch {
      playSynthWorldlineShift();
    }
  };

  // Original cold analog-sci-fi worldline shift sound:
  // 1) subtle detuned CRT hum + crisp Nixie relay ticks during scramble
  // 2) brief reverse-envelope vacuum swell leading into lock-in
  // 3) icy metallic FM upward sweep ("shing") fed into a cold procedural reverb tail
  const playSynthWorldlineShift = () => {
    try {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const nowT = ctx.currentTime;
      const totalDur = 0.56;

      // Master bus
      const master = ctx.createGain();
      master.gain.setValueAtTime(0.62, nowT);
      master.connect(ctx.destination);

      // Procedural cold reverb tail (tiny stereo damped noise IR, zero assets)
      const irLen = Math.floor(ctx.sampleRate * 0.95);
      const irBuf = ctx.createBuffer(2, irLen, ctx.sampleRate);
      for (let ch = 0; ch < 2; ch++) {
        const d = irBuf.getChannelData(ch);
        for (let i = 0; i < irLen; i++) {
          const decay = Math.pow(1 - i / irLen, 2.7);
          d[i] = (Math.random() * 2 - 1) * decay;
        }
      }
      const reverb = ctx.createConvolver();
      reverb.buffer = irBuf;
      const revHP = ctx.createBiquadFilter();
      revHP.type = "highpass";
      revHP.frequency.setValueAtTime(420, nowT);
      const revWet = ctx.createGain();
      revWet.gain.setValueAtTime(0.38, nowT);
      reverb.connect(revHP);
      revHP.connect(revWet);
      revWet.connect(master);

      // 1. Dark detuned CRT transformer hum
      const hum1 = ctx.createOscillator();
      const hum2 = ctx.createOscillator();
      const humLP = ctx.createBiquadFilter();
      const humGain = ctx.createGain();
      hum1.type = "sawtooth";
      hum2.type = "sawtooth";
      hum1.frequency.setValueAtTime(64, nowT);
      hum1.frequency.exponentialRampToValueAtTime(48, nowT + totalDur);
      hum2.frequency.setValueAtTime(66.9, nowT);
      hum2.frequency.exponentialRampToValueAtTime(50.2, nowT + totalDur);
      humLP.type = "lowpass";
      humLP.frequency.setValueAtTime(200, nowT);
      humGain.gain.setValueAtTime(0.0001, nowT);
      humGain.gain.linearRampToValueAtTime(0.075, nowT + 0.06);
      humGain.gain.exponentialRampToValueAtTime(0.0001, nowT + totalDur + 0.06);
      hum1.connect(humLP);
      hum2.connect(humLP);
      humLP.connect(humGain);
      humGain.connect(master);
      hum1.start(nowT);
      hum2.start(nowT);
      hum1.stop(nowT + totalDur + 0.08);
      hum2.stop(nowT + totalDur + 0.08);

      // Shared dry impulse for mechanical relay clicks
      const tickLen = Math.floor(ctx.sampleRate * 0.011);
      const tickBuf = ctx.createBuffer(1, tickLen, ctx.sampleRate);
      const td = tickBuf.getChannelData(0);
      for (let i = 0; i < tickLen; i++) {
        td[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / tickLen, 2.9);
      }
      for (let i = 0; i < 11; i++) {
        const t = nowT + i * 0.043 + (Math.random() - 0.5) * 0.005;
        const src = ctx.createBufferSource();
        src.buffer = tickBuf;
        const bp = ctx.createBiquadFilter();
        bp.type = "bandpass";
        bp.frequency.setValueAtTime(1250 + Math.random() * 1400, t);
        bp.Q.setValueAtTime(3.1, t);
        const g = ctx.createGain();
        g.gain.setValueAtTime(i < 2 ? 0.09 : 0.045 + Math.random() * 0.03, t);
        g.gain.exponentialRampToValueAtTime(0.0001, t + 0.013);
        src.connect(bp);
        bp.connect(g);
        g.connect(master);
        src.start(t);
      }

      // 2. Brief reverse-envelope vacuum suck-in leading into the lock-in
      const revLen = Math.floor(ctx.sampleRate * 0.22);
      const revBuf = ctx.createBuffer(1, revLen, ctx.sampleRate);
      const rd = revBuf.getChannelData(0);
      for (let i = 0; i < revLen; i++) {
        const p = i / revLen;
        rd[i] = (Math.random() * 2 - 1) * Math.pow(p, 2.4);
      }
      const suck = ctx.createBufferSource();
      suck.buffer = revBuf;
      const suckBP = ctx.createBiquadFilter();
      suckBP.type = "bandpass";
      const suckStart = nowT + totalDur - 0.25;
      suckBP.frequency.setValueAtTime(380, suckStart);
      suckBP.frequency.exponentialRampToValueAtTime(2900, suckStart + 0.21);
      suckBP.Q.setValueAtTime(2.6, suckStart);
      const suckGain = ctx.createGain();
      suckGain.gain.setValueAtTime(0.09, suckStart);
      suck.connect(suckBP);
      suckBP.connect(suckGain);
      suckGain.connect(master);
      suckGain.connect(reverb);
      suck.start(suckStart);

      // 3. Icy metallic FM glass-fork upward sweep ("shing") + cold reverb tail
      const lockT = nowT + totalDur - 0.04;
      const carrier = ctx.createOscillator();
      const mod = ctx.createOscillator();
      const modGain = ctx.createGain();
      const cBP = ctx.createBiquadFilter();
      const cGain = ctx.createGain();

      carrier.type = "sine";
      mod.type = "sine";
      // Non-integer ratio (2.76) creates glassy / metallic overtones
      carrier.frequency.setValueAtTime(520, lockT);
      carrier.frequency.exponentialRampToValueAtTime(1580, lockT + 0.16);
      mod.frequency.setValueAtTime(520 * 2.76, lockT);
      mod.frequency.exponentialRampToValueAtTime(1580 * 2.76, lockT + 0.16);

      modGain.gain.setValueAtTime(980, lockT);
      modGain.gain.exponentialRampToValueAtTime(90, lockT + 0.24);

      cBP.type = "bandpass";
      cBP.frequency.setValueAtTime(1850, lockT);
      cBP.Q.setValueAtTime(1.1, lockT);

      cGain.gain.setValueAtTime(0.0001, lockT);
      cGain.gain.linearRampToValueAtTime(0.11, lockT + 0.02);
      cGain.gain.exponentialRampToValueAtTime(0.0001, lockT + 0.36);

      mod.connect(modGain);
      modGain.connect(carrier.frequency);
      carrier.connect(cBP);
      cBP.connect(cGain);
      cGain.connect(master);
      cGain.connect(reverb);

      mod.start(lockT);
      carrier.start(lockT);
      mod.stop(lockT + 0.38);
      carrier.stop(lockT + 0.38);

      window.setTimeout(() => void ctx.close().catch(() => {}), 1800);
    } catch {
      /* ignore audio block */
    }
  };

  const switchWorldline = (next: WorldlineId) => {
    if (next === worldline && !wlJumping) return;
    setWorldline(next);
    setWlJumping(true);
    playWorldlineChime();
    let ticks = 0;
    const totalTicks = 13;
    const iv = window.setInterval(() => {
      ticks += 1;
      if (ticks >= totalTicks) {
        window.clearInterval(iv);
        setScrambleDigits(null);
        setWlJumping(false);
        return;
      }
      const d = () => Math.floor(Math.random() * 10);
      setScrambleDigits(`${d()}.${d()}${d()}${d()}${d()}${d()}${d()}`);
    }, 42);
  };

  const fetchDmails = async () => {
    try {
      const r = await fetch(`${API_BASE}/amadeus_dmail`);
      const j = await r.json();
      if (j.ok) setDmails(j.items || []);
    } catch {
      /* ignore */
    }
  };

  const handleAddDmail = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!dmailMsg.trim() || !dmailAt || dmailBusy) return;
    setDmailBusy(true);
    try {
      const r = await fetch(`${API_BASE}/amadeus_dmail`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: dmailMsg.trim(), deliver_at: dmailAt }),
      });
      const j = await r.json();
      if (!r.ok || !j.ok) throw new Error(j.error || `HTTP ${r.status}`);
      setDmails(j.items || []);
      setDmailMsg("");
      setDmailAt("");
      showToast("D-Mail 已封存，到点将跨越世界线送达！");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "封存失败");
    } finally {
      setDmailBusy(false);
    }
  };

  const handleDeleteDmail = async (id: string) => {
    try {
      const r = await fetch(`${API_BASE}/amadeus_dmail/delete`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id }),
      });
      const j = await r.json();
      if (j.ok) setDmails(j.items || []);
    } catch {
      /* ignore */
    }
  };

  const handleRestartVoice = async () => {
    setMenuOpen(false);
    showToast("正在重启 GPT-SoVITS 语音引擎（约 10–15 秒）…");
    try {
      const r = await fetch(`${API_BASE}/amadeus_voice/restart`, { method: "POST" });
      const j = await r.json();
      showToast(j.ok ? "语音引擎重启命令已发出！" : `重启失败：${j.error || r.status}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "重启请求失败");
    }
  };

  const showToast = (msg: string) => {
    setNotifyToast(msg);
    window.setTimeout(() => setNotifyToast((cur) => (cur === msg ? "" : cur)), 3200);
  };
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const pendingReasonRef = useRef<string>("random");
  const pendingNoteRef = useRef<string>("");

  // Live Nixie clock (1 Hz)
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(t);
  }, []);

  // Gentle late-night check (01:00 - 05:00, at most once per 45 min)
  useEffect(() => {
    if (!lateNightEnabled) return;
    const h = now.getHours();
    if (h >= 1 && h < 5 && callState === "idle") {
      const elapsed = Date.now() - lastLateNightRef.current;
      if (lastLateNightRef.current > 0 && elapsed < 45 * 60 * 1000) return;
      if (lastLateNightRef.current === 0) {
        // Don't ring immediately on page load; arm first alert after 20 minutes
        lastLateNightRef.current = Date.now() - 25 * 60 * 1000;
        return;
      }
      lastLateNightRef.current = Date.now();
      startRing("late_night", "");
    }
  }, [now, lateNightEnabled, callState]);

  // Focus timer countdown
  useEffect(() => {
    if (focusLeftSec === null) return;
    if (focusLeftSec <= 0) {
      const doneMins = focusStartMinsRef.current;
      const doneLabel = focusLabel;
      setFocusLeftSec(null);
      void fetch(`${API_BASE}/amadeus_focus/log`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ minutes: doneMins, label: doneLabel }),
      }).catch(() => {});
      startRing("focus_done", `刚刚完成了「${doneLabel}」（${doneMins} 分钟）专注计时`);
      return;
    }
    const t = window.setTimeout(() => setFocusLeftSec((s) => (s === null ? null : s - 1)), 1000);
    return () => window.clearTimeout(t);
  }, [focusLeftSec, focusLabel]);

  // Poll local due todos every 15s and trigger incoming voice call reminder
  useEffect(() => {
    if (callState !== "idle") return;
    const checkDue = async () => {
      try {
        const res = await fetch(`${API_BASE}/amadeus_todo/due`);
        const json = await res.json();
        const due = (json?.due || []) as Array<{ title: string; due_at?: string }>;
        if (due.length > 0) {
          const summary = due.map((d) => d.title).join("；");
          startRing("todo_due", `待办提醒：${summary}`);
        }
      } catch {
        /* ignore transient */
      }
    };
    const timer = window.setInterval(() => void checkDue(), 15000);
    return () => window.clearInterval(timer);
  }, [callState]);

  // Poll sealed D-Mails every 20s and ring when one arrives from the past worldline
  useEffect(() => {
    if (callState !== "idle") return;
    const checkDmail = async () => {
      try {
        const res = await fetch(`${API_BASE}/amadeus_dmail/due`);
        const json = await res.json();
        const due = (json?.due || []) as Array<{ message: string; deliver_at?: string }>;
        if (due.length > 0) {
          startRing("dmail_due", `封存的 D-Mail 送达：${due[0].message}`);
        }
      } catch {
        /* ignore */
      }
    };
    const timer = window.setInterval(() => void checkDmail(), 20000);
    return () => window.clearInterval(timer);
  }, [callState]);

  // Poll proactive check-in events every 30s (reload chat + toast/call tier)
  useEffect(() => {
    const checkProactive = async () => {
      try {
        const res = await fetch(`${API_BASE}/amadeus_proactive/events`);
        const json = await res.json();
        const events = (json?.events || []) as Array<{ reason: string; tier: string; zh: string; ja?: string }>;
        if (events.length > 0) {
          const w = window as unknown as { __amadeusReloadMessages?: () => void };
          w.__amadeusReloadMessages?.();
          const last = events[events.length - 1];
          if (last.tier === "call" && callState === "idle") {
            startRing("proactive", last.zh || "");
          } else if (last.zh) {
            showToast(`Amadeus：${last.zh.slice(0, 36)}${last.zh.length > 36 ? "…" : ""}`);
            // Auto-speak short proactive Japanese line when window is visible (fail-soft)
            if (last.ja && !document.hidden) {
              void fetch(`${API_BASE}/amadeus_tts_speak`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ ja: last.ja }),
              })
                .then((r) => r.json())
                .then((t) => {
                  if (t?.ok && t.audio_b64) {
                    const a = new Audio(`data:audio/wav;base64,${t.audio_b64}`);
                    void a.play().catch(() => {});
                  }
                })
                .catch(() => {});
            }
          }
        }
      } catch {
        /* ignore */
      }
    };
    const timer = window.setInterval(() => void checkProactive(), 30000);
    return () => window.clearInterval(timer);
  }, [callState]);

  // Sync compact floating mini-mode class on body
  useEffect(() => {
    document.body.classList.toggle("am-mini-mode", miniMode);
    return () => document.body.classList.remove("am-mini-mode");
  }, [miniMode]);

  // Sync active worldline theme dataset on body (purely visual)
  useEffect(() => {
    document.body.dataset.worldline = worldline;
    try {
      localStorage.setItem("amadeus.worldline", worldline);
    } catch {
      /* ignore */
    }
  }, [worldline]);

  // Check daily morning briefing / evening recap once per session & every 10 min
  useEffect(() => {
    if (callState !== "idle") return;
    const checkBriefing = async () => {
      try {
        const res = await fetch(`${API_BASE}/amadeus_briefing/check`);
        const json = await res.json();
        if (json?.ok && (json.due === "morning" || json.due === "evening")) {
          startRing(json.due === "morning" ? "briefing_morning" : "briefing_evening", "");
        }
      } catch {
        /* ignore */
      }
    };
    const t0 = window.setTimeout(() => void checkBriefing(), 12000);
    const timer = window.setInterval(() => void checkBriefing(), 10 * 60 * 1000);
    return () => {
      window.clearTimeout(t0);
      window.clearInterval(timer);
    };
  }, [callState]);

  // Check special day / anniversary once shortly after open and trigger real incoming call
  useEffect(() => {
    if (callState !== "idle") return;
    const checkSpecialDay = async () => {
      try {
        const res = await fetch(`${API_BASE}/amadeus_special_days/due?mark=1`);
        const json = await res.json();
        const due = json?.due as { title?: string; note?: string; mmdd?: string } | null;
        if (json?.ok && due?.title) {
          const note = `今天是「${due.title}」（${due.mmdd || ""}）。${due.note || ""}`;
          startRing("special_day", note);
        }
      } catch {
        /* ignore */
      }
    };
    const t0 = window.setTimeout(() => void checkSpecialDay(), 15000);
    const timer = window.setInterval(() => void checkSpecialDay(), 30 * 60 * 1000);
    return () => {
      window.clearTimeout(t0);
      window.clearInterval(timer);
    };
  }, [callState]);

  const pushDesktopToast = (reason: string, note: string) => {
    const titleMap: Record<string, string> = {
      todo_due: "Amadeus · 待办提醒",
      dmail_due: "Amadeus · D-Mail 送达",
      late_night: "Amadeus · 深夜提醒",
      focus_done: "Amadeus · 专注结束",
      briefing_morning: "Amadeus · 晨报来电",
      briefing_evening: "Amadeus · 晚安复盘",
      special_day: "Amadeus · 特别的日子来电",
      proactive: "Amadeus · 主动来电",
      random: "Amadeus · 牧濑红莉栖来电",
    };
    const title = titleMap[reason] || "Amadeus · 来电提醒";
    const body = note || "牧濑红莉栖正在呼叫你，点击查看或接听。";

    // Always try native Windows toast when window is hidden or web Notification unavailable
    const fireWindowsToast = () => {
      void fetch(`${API_BASE}/amadeus_notify`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, body }),
      }).catch(() => {});
    };

    if (typeof Notification !== "undefined" && Notification.permission === "granted") {
      try {
        const n = new Notification(title, {
          body,
          icon: "/icons/amadeus-logo.png",
          tag: `amadeus-${reason}`,
          requireInteraction: true,
        });
        n.onclick = () => {
          window.focus();
          n.close();
        };
      } catch {
        fireWindowsToast();
      }
      if (document.hidden) {
        fireWindowsToast();
      }
    } else {
      fireWindowsToast();
    }
  };

  const requestNotifyPermission = async () => {
    // Always fire a real Windows native toast immediately so the user gets instant visual feedback
    try {
      const r = await fetch(`${API_BASE}/amadeus_notify`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: "Amadeus · 牧濑红莉栖",
          body: "桌面弹窗提醒已正常连接！待办到点或深夜提醒时会像这样弹出来叫你。",
        }),
      });
      const json = await r.json();
      if (json.ok) {
        showToast("已发送 Windows 桌面弹窗（若没看到请检查系统勿扰模式）");
      } else {
        showToast(`弹窗失败：${json.error || r.status}`);
      }
    } catch (err) {
      showToast(`弹窗请求失败：${err instanceof Error ? err.message : String(err)}`);
    }

    // Also request browser Notification permission in the background if supported
    if (typeof Notification !== "undefined" && Notification.permission === "default") {
      try {
        const p = await Notification.requestPermission();
        setNotifyPerm(p);
      } catch {
        /* ignore */
      }
    }
  };

  const startRing = (reason: string, note: string) => {
    pendingReasonRef.current = reason;
    pendingNoteRef.current = note;
    setCallData(null);
    setCallError("");
    setCallState("ringing");
    setMenuOpen(false);
    pushDesktopToast(reason, note);
  };

  const acceptCall = async () => {
    setCallState("loading");
    setCallError("");
    try {
      const reason = pendingReasonRef.current;
      const isBriefing = reason === "briefing_morning" || reason === "briefing_evening";
      const res = await fetch(
        isBriefing ? `${API_BASE}/amadeus_briefing/generate` : `${API_BASE}/amadeus_call`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(
            isBriefing
              ? { kind: reason === "briefing_morning" ? "morning" : "evening", mark_sent: true }
              : { reason, note: pendingNoteRef.current }
          ),
        }
      );
      const json = await res.json();
      if (!res.ok || !json.ok) {
        throw new Error(json.error || `HTTP ${res.status}`);
      }
      setCallData(json);
      setCallState("active");
      if (json.audio_b64) {
        const src = `data:audio/wav;base64,${json.audio_b64}`;
        const audio = new Audio(src);
        audioRef.current = audio;
        void audio.play().catch(() => {});
      }
    } catch (e) {
      setCallError(e instanceof Error ? e.message : String(e));
      setCallState("active");
    }
  };

  const endCall = () => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    setCallState("idle");
    setCallData(null);
    setCallError("");
  };

  const startTimer = (mins: number, label: string) => {
    focusStartMinsRef.current = mins;
    setFocusLabel(label);
    setFocusLeftSec(mins * 60);
    closeNixieMenu();
  };

  const hh = String(now.getHours()).padStart(2, "0");
  const mm = String(now.getMinutes()).padStart(2, "0");
  const ss = String(now.getSeconds()).padStart(2, "0");

  const timerText =
    focusLeftSec !== null
      ? `${String(Math.floor(focusLeftSec / 60)).padStart(2, "0")}:${String(
          focusLeftSec % 60
        ).padStart(2, "0")}`
      : null;

  return (
    <>
      {wlJumping && <div className="am-worldline-flash" aria-hidden="true" />}
      {speaking && (
        <>
          <div className="am-speaking-halo" aria-hidden="true" />
          <div className="am-speaking-pill" aria-label="Amadeus 正在说话">
            <span className="am-wave-bars" aria-hidden="true">
              <i /><i /><i /><i /><i />
            </span>
            <span>SPEAKING</span>
          </div>
        </>
      )}
      {focusLeftSec !== null && focusQuiet && (
        <div className="am-focus-banner">
          <span>⏱ {focusLabel} · 剩余 {timerText}</span>
          <button
            type="button"
            onClick={() => setFocusQuiet(false)}
          >
            恢复聊天区
          </button>
          <button
            type="button"
            onClick={() => setFocusLeftSec(null)}
          >
            结束
          </button>
        </div>
      )}
      {/* Authentic Steins;Gate Nixie-tube Divergence Meter & Call Control */}
      <div className="am-nixie-bar">
        <button
          type="button"
          className="am-nixie-meter"
          onClick={toggleNixieMenu}
          title="世界线变动率探测仪 · 点击打开主动来电与专注计时"
        >
          <span className="am-nixie-tubes" aria-label={`世界线变动率 ${WORLDLINES[worldline].digits}`}>
            {(scrambleDigits ?? WORLDLINES[worldline].digits).split("").map((ch, idx) => (
              <span
                key={idx}
                className={`am-nixie-tube ${ch === "." ? "is-dot" : ""}`}
              >
                <span className="am-nixie-glass" aria-hidden="true" />
                <span className="am-nixie-char">{ch}</span>
                <span className="am-nixie-base" aria-hidden="true" />
              </span>
            ))}
          </span>
          <span className="am-nixie-meta">
            <span className="am-nixie-clock">
              {hh}:{mm}:{ss}
            </span>
            {ambiance && (
              <span
                className={`am-ambiance-badge${ambiance.special_title ? " is-special" : ""}`}
                title={ambiance.special_title ? `今日特殊日子：${ambiance.special_title}` : `当前时段：${ambiance.label}`}
              >
                {ambiance.badge || ambiance.label}
              </span>
            )}
            {timerText && (
              <span className="am-nixie-timer">⏱ {timerText}</span>
            )}
          </span>
        </button>

        {menuOpen && (
          <div className={`am-nixie-menu${menuClosing ? " is-closing" : ""}`}>
            <div className="am-nixie-menu-title">AMADEUS CALL &amp; FOCUS</div>
            <button
              type="button"
              className="am-nixie-action primary"
              onClick={() => startRing("random", "")}
            >
              模拟红莉栖主动来电
            </button>
            <button
              type="button"
              className="am-nixie-action"
              onClick={() => startRing("late_night", "")}
            >
              测试深夜熬夜提醒
            </button>
            <button
              type="button"
              className="am-nixie-action"
              onClick={() => void requestNotifyPermission()}
            >
              {notifyPerm === "granted" ? "测试桌面弹窗通知" : "开启桌面弹窗提醒"}
            </button>
            <button
              type="button"
              className="am-nixie-action"
              onClick={() => {
                setMenuOpen(false);
                void fetchDmails();
                setDmailOpen(true);
              }}
            >
              D-Mail 时间胶囊
            </button>
            <button
              type="button"
              className="am-nixie-action"
              onClick={() => void handleRestartVoice()}
            >
              重启语音引擎 (9880)
            </button>
            <div className="am-nixie-row" style={{ marginTop: 4 }}>
              <button
                type="button"
                className="am-nixie-chip"
                onClick={() => startRing("briefing_morning", "")}
              >
                晨报简报
              </button>
              <button
                type="button"
                className="am-nixie-chip"
                onClick={() => startRing("briefing_evening", "")}
              >
                晚安复盘
              </button>
            </div>
            <div className="am-nixie-divider" />
            <div className="am-nixie-row" title="切换世界线配色（含时空跃迁动画，不动人设）">
              {(["alpha", "beta", "sg"] as WorldlineId[]).map((id) => (
                <button
                  key={id}
                  type="button"
                  className={`am-nixie-chip ${worldline === id ? "active" : ""}`}
                  onClick={() => switchWorldline(id)}
                >
                  {WORLDLINES[id].label}
                </button>
              ))}
            </div>
            <div className="am-nixie-row" style={{ marginTop: 4 }} title="切换主题皮肤（详见 docs/THEMING_ZH.md）">
              {([
                { id: "lab-amber", label: "Lab 琥珀" },
                { id: "cyber-blue", label: "冰蓝" },
                { id: "paper-night", label: "纸感" },
              ] as const).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  className={`am-nixie-chip ${theme === t.id ? "active" : ""}`}
                  onClick={() => setTheme(t.id)}
                >
                  {t.label}
                </button>
              ))}
            </div>
            <div className="am-nixie-divider" />
            <div className="am-nixie-row">
              <button
                type="button"
                className={`am-nixie-chip ${miniMode ? "active" : ""}`}
                onClick={() => {
                  setMiniMode((m) => !m);
                  setMenuOpen(false);
                }}
              >
                {miniMode ? "退出迷你模式" : "迷你挂件模式"}
              </button>
              <button
                type="button"
                className="am-nixie-chip"
                onClick={() => {
                  window.open(window.location.href, "AmadeusMini", "width=380,height=640,popup=yes");
                  setMenuOpen(false);
                }}
              >
                独立小窗
              </button>
            </div>
            <div className="am-nixie-divider" />
            <div className="am-nixie-row">
              <button
                type="button"
                className="am-nixie-chip"
                onClick={() => startTimer(25, "专注 25 分钟")}
              >
                25m 专注
              </button>
              <button
                type="button"
                className="am-nixie-chip"
                onClick={() => startTimer(45, "C++ / AI 研究")}
              >
                45m 专注
              </button>
              {focusLeftSec !== null && (
                <button
                  type="button"
                  className="am-nixie-chip danger"
                  onClick={() => setFocusLeftSec(null)}
                >
                  取消
                </button>
              )}
            </div>
            <label className="am-nixie-toggle">
              <input
                type="checkbox"
                checked={lateNightEnabled}
                onChange={(e) => setLateNightEnabled(e.target.checked)}
              />
              <span>深夜（01:00–05:00）自动来电提醒休息</span>
            </label>
          </div>
        )}
      </div>

      {/* Incoming Call Modal */}
      {callState !== "idle" && (
        <div className="am-call-backdrop" role="dialog" aria-modal="true" aria-label="Amadeus 来电">
          <div className="am-call-card">
            <div className="am-call-eyebrow">
              {callState === "ringing"
                ? "INCOMING CALL"
                : callState === "loading"
                ? "CONNECTING..."
                : `CONNECTED · ${WORLDLINES[worldline].digits}`}
            </div>
            <div className="am-call-avatar-ring">
              <img src="/icons/amadeus-logo.png" alt="Amadeus" />
            </div>
            <h3 className="am-call-name">Amadeus — 牧濑红莉栖</h3>

            {callState === "ringing" && (
              <p className="am-call-sub">正在呼叫你…</p>
            )}
            {callState === "loading" && (
              <p className="am-call-sub">正在接通并合成语音…</p>
            )}
            {callState === "active" && callError && (
              <p className="am-call-error">{callError}</p>
            )}
            {callState === "active" && callData && (
              <div className="am-call-lines">
                <p className="am-call-zh">{callData.zh}</p>
                {callData.ja && <p className="am-call-ja">{callData.ja}</p>}
              </div>
            )}

            <div className="am-call-actions">
              {callState === "ringing" ? (
                <>
                  <button
                    type="button"
                    className="am-call-btn accept"
                    onClick={acceptCall}
                  >
                    接听
                  </button>
                  <button
                    type="button"
                    className="am-call-btn hangup"
                    onClick={endCall}
                  >
                    挂断
                  </button>
                </>
              ) : (
                <>
                  {callState === "active" && callData?.audio_b64 && (
                    <button
                      type="button"
                      className="am-call-btn replay"
                      onClick={() => {
                        const a = new Audio(`data:audio/wav;base64,${callData.audio_b64}`);
                        audioRef.current = a;
                        void a.play().catch(() => {});
                      }}
                    >
                      重播语音
                    </button>
                  )}
                  <button
                    type="button"
                    className="am-call-btn hangup"
                    onClick={endCall}
                  >
                    结束通话
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      )}
      {dmailOpen && (
        <div
          className="am-profile-backdrop"
          onClick={() => setDmailOpen(false)}
          role="dialog"
          aria-modal="true"
          aria-label="D-Mail 时间胶囊"
        >
          <aside className="am-profile-drawer" onClick={(e) => e.stopPropagation()}>
            <header className="am-profile-header">
              <div>
                <div className="eyebrow">D-MAIL · TIME CAPSULE</div>
                <h3>D-Mail 时间胶囊</h3>
              </div>
              <button
                type="button"
                className="close-button"
                onClick={() => setDmailOpen(false)}
                aria-label="关闭"
              >
                ×
              </button>
            </header>
            <div className="am-profile-body">
              <section className="am-profile-card am-profile-card-accent">
                <span className="am-profile-label">封存给未来的消息</span>
                <form className="am-todo-form" onSubmit={handleAddDmail}>
                  <textarea
                    className="am-agent-textarea"
                    rows={3}
                    placeholder="写给未来自己的一句话、目标或提醒…"
                    value={dmailMsg}
                    onChange={(e) => setDmailMsg(e.target.value)}
                  />
                  <input
                    type="datetime-local"
                    value={dmailAt}
                    onChange={(e) => setDmailAt(e.target.value)}
                  />
                  <button
                    type="submit"
                    className="primary-button am-profile-refresh"
                    disabled={dmailBusy || !dmailMsg.trim() || !dmailAt}
                  >
                    {dmailBusy ? "封存中…" : "封存 D-Mail"}
                  </button>
                </form>
                <p className="am-agent-mode-hint">
                  到达设定时间后，Amadeus 会通过 Windows 弹窗 + 语音来电把这封消息念给你听。
                </p>
              </section>
              <section className="am-profile-card">
                <span className="am-profile-label">已封存记录（{dmails.length}）</span>
                {dmails.length === 0 ? (
                  <div className="am-agent-file-empty">还没有封存的 D-Mail。</div>
                ) : (
                  <div className="am-todo-list">
                    {dmails.map((d) => (
                      <div key={d.id} className={`am-todo-row ${d.sent ? "is-done" : ""}`}>
                        <span className="am-todo-text">
                          <strong>{d.message}</strong>
                          <small>
                            {d.sent ? "✓ 已送达 · " : "⏳ 送达时间 · "}
                            {d.deliver_at}
                          </small>
                        </span>
                        <button
                          type="button"
                          className="am-todo-del"
                          onClick={() => void handleDeleteDmail(d.id)}
                          title="删除"
                        >
                          ×
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          </aside>
        </div>
      )}
      {notifyToast && <div className="am-toast">{notifyToast}</div>}
    </>
  );
}
