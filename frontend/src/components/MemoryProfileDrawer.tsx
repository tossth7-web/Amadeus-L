import React, { useEffect, useState } from "react";

interface UserProfile {
  headline: string;
  summary: string;
  basics: string[];
  preferences: string[];
  habits: string[];
  goals_and_concerns: string[];
  shared_memories: string[];
  pinned_notes?: string[];
  updated_at?: string;
  raw_message_count?: number;
  analyzed_messages?: number;
  model?: string;
}

interface CmBucket {
  count?: number;
  rows?: unknown[];
}

interface ProfileResponse {
  ok: boolean;
  username?: string;
  message_count?: number;
  profile?: UserProfile | null;
  character_memory?: Record<string, CmBucket>;
  cm_online?: boolean;
  error?: string;
}

interface DraftState {
  headline: string;
  summary: string;
  pinned_notes: string;
  basics: string;
  preferences: string;
  habits: string;
  goals_and_concerns: string;
  shared_memories: string;
}

const API_BASE = `http://${window.location.hostname || "127.0.0.1"}:5050`;

function toDraft(p?: UserProfile | null): DraftState {
  return {
    headline: p?.headline ?? "",
    summary: p?.summary ?? "",
    pinned_notes: (p?.pinned_notes ?? []).join("\n"),
    basics: (p?.basics ?? []).join("\n"),
    preferences: (p?.preferences ?? []).join("\n"),
    habits: (p?.habits ?? []).join("\n"),
    goals_and_concerns: (p?.goals_and_concerns ?? []).join("\n"),
    shared_memories: (p?.shared_memories ?? []).join("\n"),
  };
}

export default function MemoryProfileDrawer() {
  const [open, setOpen] = useState(false);
  const [closing, setClosing] = useState(false);
  const closeDrawer = () => {
    if (closing) return;
    setClosing(true);
    window.setTimeout(() => {
      setOpen(false);
      setClosing(false);
    }, 210);
  };
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [data, setData] = useState<ProfileResponse | null>(null);
  const [draft, setDraft] = useState<DraftState>(() => toDraft(null));
  const [error, setError] = useState<string>("");
  const [notice, setNotice] = useState<string>("");
  const [backingUp, setBackingUp] = useState(false);
  const [backupList, setBackupList] = useState<Array<{ name: string; size: number; created_at: string }>>([]);
  const [exporting, setExporting] = useState(false);
  const [proactiveStatus, setProactiveStatus] = useState<{
    mode: string;
    mode_label: string;
    today_count: number;
    unanswered_streak: number;
    quiet_hours: string;
    preset?: { max_per_day?: number };
  } | null>(null);
  const [openLoops, setOpenLoops] = useState<Array<{
    id: string;
    title: string;
    context?: string;
    follow_up_after?: string;
    priority?: string;
    status?: string;
  }>>([]);
  const [observations, setObservations] = useState<Array<{ date: string; text: string }>>([]);
  const [specialDays, setSpecialDays] = useState<Array<{ id: string; mmdd: string; title: string }>>([]);
  const [timeline, setTimeline] = useState<{
    days_together: number;
    total_messages: number;
    trust_score: number;
    items: Array<{ date: string; kind: string; title: string; detail: string }>;
  } | null>(null);
  const [focusStats, setFocusStats] = useState<{ today_minutes: number; week_minutes: number } | null>(null);
  const [busyLoop, setBusyLoop] = useState(false);
  const [busyObs, setBusyObs] = useState(false);
  const [busyWeekly, setBusyWeekly] = useState(false);
  const [sdDate, setSdDate] = useState("");
  const [sdTitle, setSdTitle] = useState("");

  const fetchCompanionExtras = async () => {
    try {
      const [pr, lr, or, sr, tr, fr] = await Promise.all([
        fetch(`${API_BASE}/amadeus_proactive/status`).then((r) => r.json()).catch(() => null),
        fetch(`${API_BASE}/amadeus_open_loops`).then((r) => r.json()).catch(() => null),
        fetch(`${API_BASE}/amadeus_observations`).then((r) => r.json()).catch(() => null),
        fetch(`${API_BASE}/amadeus_special_days`).then((r) => r.json()).catch(() => null),
        fetch(`${API_BASE}/amadeus_timeline`).then((r) => r.json()).catch(() => null),
        fetch(`${API_BASE}/amadeus_focus/stats`).then((r) => r.json()).catch(() => null),
      ]);
      if (pr?.ok) setProactiveStatus(pr);
      if (lr?.ok) setOpenLoops(lr.items || []);
      if (or?.ok) setObservations(or.items || []);
      if (sr?.ok) setSpecialDays(sr.items || []);
      if (tr?.ok) setTimeline(tr);
      if (fr?.ok) setFocusStats(fr);
    } catch {
      /* ignore */
    }
  };

  const handleSetProactiveMode = async (mode: string) => {
    try {
      const r = await fetch(`${API_BASE}/amadeus_proactive/mode`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      const j = await r.json();
      if (j.ok) {
        setProactiveStatus(j);
        setNotice(`主动模式已切换为：${j.mode_label}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const handleTriggerProactive = async () => {
    if (busyLoop) return;
    setBusyLoop(true);
    setError("");
    try {
      const r = await fetch(`${API_BASE}/amadeus_proactive/trigger`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ force: true }),
      });
      const j = await r.json();
      if (j.ok && j.triggered) {
        const w = window as unknown as { __amadeusReloadMessages?: () => void };
        w.__amadeusReloadMessages?.();
        setNotice(`已主动发出：${j.event?.zh || ""}`);
        void fetchCompanionExtras();
      } else {
        setNotice(`未触发：${j.skip || j.error || "未知原因"}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusyLoop(false);
    }
  };

  const handleLoopAction = async (op: "close" | "delete" | "draft", item: { id: string; title: string; context?: string }) => {
    setError("");
    try {
      if (op === "draft") {
        setBusyLoop(true);
        const r = await fetch(`${API_BASE}/amadeus_proactive/draft`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: item.title, context: item.context || "" }),
        });
        const j = await r.json();
        if (!j.ok) throw new Error(j.error || "生成草稿失败");
        setNotice(`已生成主动草稿：${j.path}`);
        return;
      }
      const r = await fetch(`${API_BASE}/amadeus_open_loops/${op}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: item.id }),
      });
      const j = await r.json();
      if (j.items) setOpenLoops(j.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusyLoop(false);
    }
  };

  const handleGenerateObservation = async () => {
    if (busyObs) return;
    setBusyObs(true);
    setError("");
    try {
      const r = await fetch(`${API_BASE}/amadeus_observations/generate`, { method: "POST" });
      const j = await r.json();
      if (!j.ok) throw new Error(j.error || "生成失败");
      setObservations(j.items || []);
      setNotice("已写下今日观察笔记。");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusyObs(false);
    }
  };

  const handleGenerateWeekly = async () => {
    if (busyWeekly) return;
    setBusyWeekly(true);
    setError("");
    try {
      const r = await fetch(`${API_BASE}/amadeus_weekly_report`, { method: "POST" });
      const j = await r.json();
      if (!j.ok) throw new Error(j.error || "生成周报失败");
      const blob = new Blob([String(j.markdown || "")], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = String(j.filename || "LAB_本周观测周报.md");
      a.click();
      URL.revokeObjectURL(url);
      setNotice(`已生成本周周报：${j.path}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusyWeekly(false);
    }
  };

  const handleAddSpecialDay = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sdDate.trim() || !sdTitle.trim()) return;
    setError("");
    try {
      const r = await fetch(`${API_BASE}/amadeus_special_days`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mmdd: sdDate.trim(), title: sdTitle.trim() }),
      });
      const j = await r.json();
      if (!r.ok || !j.ok) throw new Error(j.error || `HTTP ${r.status}`);
      setSpecialDays(j.items || []);
      setSdDate("");
      setSdTitle("");
      setNotice("已添加纪念日。");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };
  const [trust, setTrust] = useState<{
    trust: number;
    peak: number;
    max: number;
    tier_en: string;
    tier_zh: string;
    next_tier_zh: string;
    next_at: number;
    progress: number;
  } | null>(null);

  const fetchTrust = async () => {
    try {
      const res = await fetch(`${API_BASE}/amadeus_trust`);
      const json = await res.json();
      if (json.ok) setTrust(json);
    } catch {
      /* ignore */
    }
  };

  const handleExportMarkdown = async () => {
    if (exporting) return;
    setExporting(true);
    setError("");
    try {
      const worldline = document.body.dataset.worldline || "beta";
      const res = await fetch(`${API_BASE}/amadeus_export_log`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ worldline }),
      });
      const json = await res.json();
      if (!res.ok || !json.ok) throw new Error(json.error || `HTTP ${res.status}`);
      // Also trigger browser download of the generated .md file
      const blob = new Blob([String(json.markdown || "")], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = String(json.filename || "LAB_观测日志.md");
      a.click();
      URL.revokeObjectURL(url);
      setNotice(`已导出观测日志：${json.path}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setExporting(false);
    }
  };

  const fetchBackups = async () => {
    try {
      const res = await fetch(`${API_BASE}/amadeus_backup/list`);
      const json = await res.json();
      if (json.ok) setBackupList(json.backups || []);
    } catch {
      /* ignore */
    }
  };

  const handleBackup = async () => {
    if (backingUp) return;
    setBackingUp(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/amadeus_backup`, { method: "POST" });
      const json = await res.json();
      if (!res.ok || !json.ok) throw new Error(json.error || `HTTP ${res.status}`);
      setBackupList(json.backups || []);
      setNotice(`已创建备份：${json.file}（${Math.round((json.size || 0) / 1024)} KB）`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBackingUp(false);
    }
  };

  const openBackupFolder = async () => {
    try {
      await fetch(`${API_BASE}/amadeus_backup/open_folder`, { method: "POST" });
    } catch {
      /* ignore */
    }
  };

  const fetchProfile = async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/amadeus_profile`);
      const json = (await res.json()) as ProfileResponse;
      if (!res.ok) throw new Error(json.error || `HTTP ${res.status}`);
      setData(json);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    setError("");
    setNotice("");
    try {
      const res = await fetch(`${API_BASE}/amadeus_profile/refresh`, {
        method: "POST",
      });
      const json = (await res.json()) as ProfileResponse;
      if (!res.ok) throw new Error(json.error || `HTTP ${res.status}`);
      setData(json);
      setEditing(false);
      setNotice("已根据最新对话重新整理档案（置顶偏好已保留）");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRefreshing(false);
    }
  };

  const startEdit = () => {
    setDraft(toDraft(data?.profile));
    setError("");
    setNotice("");
    setEditing(true);
  };

  const handleSave = async () => {
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const splitLines = (s: string) =>
        s
          .split("\n")
          .map((x) => x.trim())
          .filter(Boolean);
      const res = await fetch(`${API_BASE}/amadeus_profile/save`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          headline: draft.headline,
          summary: draft.summary,
          pinned_notes: splitLines(draft.pinned_notes),
          basics: splitLines(draft.basics),
          preferences: splitLines(draft.preferences),
          habits: splitLines(draft.habits),
          goals_and_concerns: splitLines(draft.goals_and_concerns),
          shared_memories: splitLines(draft.shared_memories),
        }),
      });
      const json = (await res.json()) as ProfileResponse;
      if (!res.ok) throw new Error(json.error || `HTTP ${res.status}`);
      setData(json);
      setEditing(false);
      setNotice("修改已保存");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  useEffect(() => {
    if (open) {
      void fetchProfile();
      void fetchBackups();
      void fetchTrust();
      void fetchCompanionExtras();
    }
  }, [open]);

  const profile = data?.profile;
  const cm = data?.character_memory || {};
  const cmStats = [
    { key: "user_facts", label: "事实" },
    { key: "episodic", label: "事件" },
    { key: "user_summary", label: "画像" },
    { key: "user_directives", label: "习惯指令" },
  ];

  return (
    <>
      <button
        type="button"
        className="am-profile-fab"
        onClick={() => setOpen(true)}
        title="查看她眼中的我（记忆档案）"
      >
        <span className="am-profile-fab-dot" aria-hidden="true" />
        记忆档案
      </button>

      {open && (
        <div
          className={`am-profile-backdrop${closing ? " is-closing" : ""}`}
          onClick={closeDrawer}
          role="dialog"
          aria-modal="true"
          aria-label="她眼中的我"
        >
          <aside
            className="am-profile-drawer"
            onClick={(e) => e.stopPropagation()}
          >
            <header className="am-profile-header">
              <div>
                <div className="eyebrow">AMADEUS MEMORY PROFILE</div>
                <h3>她眼中的我</h3>
              </div>
              <div className="am-profile-header-actions">
                {!editing ? (
                  <>
                    <button
                      type="button"
                      className="ghost-button am-profile-edit-btn"
                      onClick={startEdit}
                    >
                      编辑
                    </button>
                    <button
                      type="button"
                      className="primary-button am-profile-refresh"
                      onClick={handleRefresh}
                      disabled={refreshing}
                    >
                      {refreshing ? "整理中…" : "立即更新"}
                    </button>
                  </>
                ) : (
                  <>
                    <button
                      type="button"
                      className="ghost-button am-profile-edit-btn"
                      onClick={() => setEditing(false)}
                    >
                      取消
                    </button>
                    <button
                      type="button"
                      className="primary-button am-profile-refresh"
                      onClick={handleSave}
                      disabled={saving}
                    >
                      {saving ? "保存中…" : "保存"}
                    </button>
                  </>
                )}
                <button
                  type="button"
                  className="close-button"
                  onClick={closeDrawer}
                  aria-label="关闭"
                >
                  ×
                </button>
              </div>
            </header>

            <div className="am-profile-body">
              {error && <div className="am-profile-error">{error}</div>}
              {notice && <div className="am-profile-notice">{notice}</div>}

              {trust && (
                <section className="am-profile-card am-trust-card">
                  <div className="am-profile-cm-head">
                    <span className="am-profile-label" style={{ marginBottom: 0 }}>
                      亲密度 / 关系阶段
                    </span>
                    <span className="am-trust-badge">
                      {trust.tier_zh} · {trust.trust}
                    </span>
                  </div>
                  <div className="am-trust-track">
                    <div
                      className="am-trust-fill"
                      style={{ width: `${Math.max(3, trust.progress)}%` }}
                    />
                  </div>
                  <div className="am-profile-meta" style={{ marginTop: 8, paddingTop: 0, borderTop: "none" }}>
                    <span>峰值 {trust.peak} / {trust.max}</span>
                    <span>
                      {trust.next_tier_zh
                        ? `距「${trust.next_tier_zh}」还需 ${Math.max(0, Number((trust.next_at - trust.trust).toFixed(1)))} 分`
                        : "已达最高羁绊阶段"}
                    </span>
                  </div>
                </section>
              )}

              {editing ? (
                <div className="am-profile-editor">
                  <label className="am-profile-field">
                    <span>置顶偏好 / 固定规则（每行一条，AI 重整理时不会被覆盖）</span>
                    <textarea
                      rows={3}
                      value={draft.pinned_notes}
                      placeholder="例如：叫我 Lab Member&#10;熬夜超过1点提醒我睡觉"
                      onChange={(e) =>
                        setDraft({ ...draft, pinned_notes: e.target.value })
                      }
                    />
                  </label>
                  <label className="am-profile-field">
                    <span>一句话印象</span>
                    <input
                      type="text"
                      value={draft.headline}
                      onChange={(e) =>
                        setDraft({ ...draft, headline: e.target.value })
                      }
                    />
                  </label>
                  <label className="am-profile-field">
                    <span>整体了解</span>
                    <textarea
                      rows={3}
                      value={draft.summary}
                      onChange={(e) =>
                        setDraft({ ...draft, summary: e.target.value })
                      }
                    />
                  </label>
                  <label className="am-profile-field">
                    <span>基本信息（每行一条）</span>
                    <textarea
                      rows={3}
                      value={draft.basics}
                      onChange={(e) =>
                        setDraft({ ...draft, basics: e.target.value })
                      }
                    />
                  </label>
                  <label className="am-profile-field">
                    <span>偏好与喜好（每行一条）</span>
                    <textarea
                      rows={3}
                      value={draft.preferences}
                      onChange={(e) =>
                        setDraft({ ...draft, preferences: e.target.value })
                      }
                    />
                  </label>
                  <label className="am-profile-field">
                    <span>说话与沟通习惯（每行一条）</span>
                    <textarea
                      rows={3}
                      value={draft.habits}
                      onChange={(e) =>
                        setDraft({ ...draft, habits: e.target.value })
                      }
                    />
                  </label>
                  <label className="am-profile-field">
                    <span>近期关注 / 值得追问的事（每行一条）</span>
                    <textarea
                      rows={3}
                      value={draft.goals_and_concerns}
                      onChange={(e) =>
                        setDraft({
                          ...draft,
                          goals_and_concerns: e.target.value,
                        })
                      }
                    />
                  </label>
                  <label className="am-profile-field">
                    <span>共同记忆片段（每行一条）</span>
                    <textarea
                      rows={3}
                      value={draft.shared_memories}
                      onChange={(e) =>
                        setDraft({ ...draft, shared_memories: e.target.value })
                      }
                    />
                  </label>
                </div>
              ) : (
                <>
                  {loading && !profile && (
                    <div className="am-profile-empty">正在读取记忆档案…</div>
                  )}

                  {!loading && !profile && !error && (
                    <div className="am-profile-empty">
                      <p>
                        还没有生成你的档案（当前共有{" "}
                        <strong>{data?.message_count ?? 0}</strong> 条聊天记录）。
                      </p>
                      <p>
                        点击右上角「立即更新」，让红莉栖根据聊天整理她对你的了解；或点「编辑」手动添加置顶偏好。
                      </p>
                    </div>
                  )}

                  {profile && (
                    <>
                      {profile.pinned_notes && profile.pinned_notes.length > 0 && (
                        <ListSection
                          title="置顶偏好 / 固定规则"
                          items={profile.pinned_notes}
                          accent
                        />
                      )}

                      {profile.headline && (
                        <section className="am-profile-card am-profile-hero">
                          <span className="am-profile-label">一句话印象</span>
                          <p className="am-profile-headline">{profile.headline}</p>
                          {profile.summary && (
                            <p className="am-profile-summary">{profile.summary}</p>
                          )}
                          <div className="am-profile-meta">
                            <span>更新于 {profile.updated_at || "刚刚"}</span>
                            <span>
                              已分析 {profile.analyzed_messages ?? 0} /{" "}
                              {profile.raw_message_count ??
                                data?.message_count ??
                                0}{" "}
                              条 · 满10条自动整理
                            </span>
                          </div>
                        </section>
                      )}

                      <TagSection title="基本信息" items={profile.basics} />
                      <TagSection
                        title="偏好与喜好"
                        items={profile.preferences}
                      />
                      <ListSection
                        title="说话与沟通习惯"
                        items={profile.habits}
                      />
                      <ListSection
                        title="近期关注 / 值得追问的事"
                        items={profile.goals_and_concerns}
                        accent
                      />
                      <ListSection
                        title="共同记忆片段"
                        items={profile.shared_memories}
                      />
                    </>
                  )}
                </>
              )}

              <section className="am-profile-card am-profile-cm">
                <div className="am-profile-cm-head">
                  <span className="am-profile-label">
                    底层记忆引擎（CharacterMemory）
                  </span>
                  <span
                    className={`am-profile-status ${
                      data?.cm_online ? "online" : "offline"
                    }`}
                  >
                    {data?.cm_online ? "9870 在线" : "未连接"}
                  </span>
                </div>
                <div className="am-profile-cm-grid">
                  {cmStats.map((s) => (
                    <div key={s.key} className="am-profile-cm-stat">
                      <strong>{cm[s.key]?.count ?? 0}</strong>
                      <span>{s.label}</span>
                    </div>
                  ))}
                </div>
              </section>

              <section className="am-profile-card">
                <div className="am-profile-cm-head">
                  <span className="am-profile-label" style={{ marginBottom: 0 }}>
                    一键数据备份（backups 目录）
                  </span>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button
                      type="button"
                      className="ghost-button am-profile-edit-btn"
                      onClick={() => void handleExportMarkdown()}
                      disabled={exporting}
                    >
                      {exporting ? "导出中…" : "导出 MD"}
                    </button>
                    <button
                      type="button"
                      className="ghost-button am-profile-edit-btn"
                      onClick={() => void openBackupFolder()}
                    >
                      打开目录
                    </button>
                    <button
                      type="button"
                      className="primary-button am-profile-refresh"
                      onClick={() => void handleBackup()}
                      disabled={backingUp}
                    >
                      {backingUp ? "备份中…" : "立即备份"}
                    </button>
                  </div>
                </div>
                {backupList.length > 0 && (
                  <div className="am-agent-files" style={{ maxHeight: 110, marginTop: 10 }}>
                    {backupList.slice(0, 5).map((b) => (
                      <div key={b.name} className="am-agent-file-row">
                        <span>📦 {b.name}</span>
                        <small>{Math.round(b.size / 1024)} KB</small>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="am-profile-card">
                <div className="am-profile-cm-head">
                  <span className="am-profile-label" style={{ marginBottom: 0 }}>
                    主动与待追问（Open Loops）
                  </span>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button
                      type="button"
                      className="ghost-button am-profile-edit-btn"
                      onClick={() => void handleGenerateWeekly()}
                      disabled={busyWeekly}
                    >
                      {busyWeekly ? "生成中…" : "本周周报"}
                    </button>
                    <button
                      type="button"
                      className="ghost-button am-profile-edit-btn"
                      onClick={() => void handleTriggerProactive()}
                      disabled={busyLoop}
                    >
                      {busyLoop ? "执行中…" : "试触发"}
                    </button>
                  </div>
                </div>
                {proactiveStatus && (
                  <div style={{ marginTop: 8, display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                    {([
                      ["quiet", "安静"],
                      ["balanced", "平衡"],
                      ["clingy", "黏人"],
                    ] as const).map(([m, label]) => (
                      <button
                        key={m}
                        type="button"
                        className={proactiveStatus.mode === m ? "primary-button am-profile-refresh" : "ghost-button am-profile-edit-btn"}
                        style={{ padding: "4px 10px", fontSize: 12 }}
                        onClick={() => void handleSetProactiveMode(m)}
                      >
                        {label}
                      </button>
                    ))}
                    <span style={{ fontSize: 12, opacity: 0.72, marginLeft: "auto" }}>
                      今日 {proactiveStatus.today_count}/{proactiveStatus.preset?.max_per_day ?? 3}
                      {proactiveStatus.unanswered_streak >= 2 ? " · 退避中" : ""}
                    </span>
                  </div>
                )}
                {openLoops.length > 0 ? (
                  <div className="am-agent-files" style={{ maxHeight: 150, marginTop: 10 }}>
                    {openLoops.map((it) => (
                      <div key={it.id} className="am-agent-file-row" style={{ gap: 8, alignItems: "center" }}>
                        <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          {it.priority === "high" ? "⚡ " : "• "}
                          {it.title}
                        </span>
                        <button
                          type="button"
                          className="ghost-button"
                          style={{ fontSize: 11, padding: "2px 6px" }}
                          onClick={() => void handleLoopAction("draft", it)}
                          title="生成准备草稿到工作区 reports 目录"
                        >
                          草稿
                        </button>
                        <button
                          type="button"
                          className="ghost-button"
                          style={{ fontSize: 11, padding: "2px 6px" }}
                          onClick={() => void handleLoopAction("close", it)}
                        >
                          完成
                        </button>
                        <button
                          type="button"
                          className="ghost-button"
                          style={{ fontSize: 11, padding: "2px 6px" }}
                          onClick={() => void handleLoopAction("delete", it)}
                        >
                          删
                        </button>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div style={{ fontSize: 12, opacity: 0.65, marginTop: 8 }}>
                    暂时没有待追问的未闭环事件。聊天里提到“明天答辩 / 在调 bug / 熬夜”等线索时她会自动记下。
                  </div>
                )}
              </section>

              <section className="am-profile-card">
                <div className="am-profile-cm-head">
                  <span className="am-profile-label" style={{ marginBottom: 0 }}>
                    她的观察笔记（内心独白）
                  </span>
                  <button
                    type="button"
                    className="ghost-button am-profile-edit-btn"
                    onClick={() => void handleGenerateObservation()}
                    disabled={busyObs}
                  >
                    {busyObs ? "记录中…" : "生成今日笔记"}
                  </button>
                </div>
                {observations.length > 0 ? (
                  <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 6 }}>
                    {observations.slice(0, 3).map((n) => (
                      <div key={n.date} style={{ fontSize: 12.5, lineHeight: 1.5, opacity: 0.9 }}>
                        <span style={{ opacity: 0.55, marginRight: 6 }}>{n.date}</span>
                        {n.text}
                      </div>
                    ))}
                  </div>
                ) : (
                  <div style={{ fontSize: 12, opacity: 0.65, marginTop: 8 }}>
                    每晚 21:00 后会自动写一条，也可以点右上角提前看她眼里的今天。
                  </div>
                )}
              </section>

              <section className="am-profile-card">
                <span className="am-profile-label">特殊日子与纪念日</span>
                <div className="am-profile-tags" style={{ marginBottom: 8 }}>
                  {specialDays.map((sd) => (
                    <span key={sd.id} className="am-profile-tag">
                      {sd.mmdd} · {sd.title}
                    </span>
                  ))}
                </div>
                <form onSubmit={(e) => void handleAddSpecialDay(e)} style={{ display: "flex", gap: 6 }}>
                  <input
                    type="text"
                    placeholder="MM-DD"
                    value={sdDate}
                    onChange={(e) => setSdDate(e.target.value)}
                    style={{ width: 78, fontSize: 12 }}
                  />
                  <input
                    type="text"
                    placeholder="例如：我的生日 / 认识纪念日"
                    value={sdTitle}
                    onChange={(e) => setSdTitle(e.target.value)}
                    style={{ flex: 1, fontSize: 12 }}
                  />
                  <button type="submit" className="ghost-button am-profile-edit-btn">
                    添加
                  </button>
                </form>
              </section>

              {timeline && (
                <section className="am-profile-card">
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span className="am-profile-label">LAB 观测时间轴</span>
                    <span style={{ fontSize: 11, opacity: 0.7 }}>
                      陪伴 {timeline.days_together} 天 · 羁绊 {timeline.trust_score}
                      {focusStats ? ` · 本周专注 ${focusStats.week_minutes}m` : ""}
                    </span>
                  </div>
                  <div className="am-timeline">
                    {timeline.items.slice(0, 8).map((it, idx) => (
                      <div key={`${it.date}-${it.kind}-${idx}`} className="am-timeline-item">
                        <span className={`am-timeline-dot is-${it.kind}`} aria-hidden="true" />
                        <div className="am-timeline-content">
                          <div className="am-timeline-head">
                            <strong>{it.title}</strong>
                            <span>{it.date}</span>
                          </div>
                          {it.detail && <div className="am-timeline-detail">{it.detail}</div>}
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
              )}
            </div>
          </aside>
        </div>
      )}
    </>
  );
}

function TagSection({ title, items }: { title: string; items?: string[] }) {
  if (!items || items.length === 0) return null;
  return (
    <section className="am-profile-card">
      <span className="am-profile-label">{title}</span>
      <div className="am-profile-tags">
        {items.map((item, i) => (
          <span key={i} className="am-profile-tag">
            {item}
          </span>
        ))}
      </div>
    </section>
  );
}

function ListSection({
  title,
  items,
  accent,
}: {
  title: string;
  items?: string[];
  accent?: boolean;
}) {
  if (!items || items.length === 0) return null;
  return (
    <section
      className={`am-profile-card ${accent ? "am-profile-card-accent" : ""}`}
    >
      <span className="am-profile-label">{title}</span>
      <ul className="am-profile-list">
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </section>
  );
}
