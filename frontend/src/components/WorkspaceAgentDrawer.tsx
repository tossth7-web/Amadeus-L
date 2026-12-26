import React, { useEffect, useState } from "react";

type AgentMode = "ask" | "auto" | "unrestricted";

interface FileEntry {
  path: string;
  is_dir: boolean;
  size: number;
}

interface PendingAction {
  tool_call_id: string;
  name: string;
  args: Record<string, unknown>;
  reason: string;
}

interface AgentStatus {
  ok: boolean;
  workspace: string;
  mode: AgentMode;
  files: FileEntry[];
}

const API_BASE = `http://${window.location.hostname || "127.0.0.1"}:5050`;

const MODE_LABELS: { id: AgentMode; label: string; hint: string }[] = [
  { id: "ask", label: "1. 请求审核", hint: "每次写文件/跑命令前都先问你" },
  { id: "auto", label: "2. 自动决定", hint: "常规读写自动放行，高危命令先问你" },
  { id: "unrestricted", label: "3. 无限制", hint: "所有操作和命令直接执行（谨慎使用）" },
];

export default function WorkspaceAgentDrawer() {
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
  const [workspace, setWorkspace] = useState("workspace");
  const [mode, setMode] = useState<AgentMode>("ask");
  const [files, setFiles] = useState<FileEntry[]>([]);
  const [pendingSid, setPendingSid] = useState("");
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [deciding, setDeciding] = useState(false);
  const [error, setError] = useState("");

  const fetchStatus = async () => {
    try {
      const res = await fetch(`${API_BASE}/amadeus_agent/status`);
      const json = (await res.json()) as AgentStatus;
      if (json.ok) {
        setWorkspace(json.workspace);
        setMode(json.mode);
        setFiles(json.files || []);
      }
    } catch {
      /* ignore transient error */
    }
  };

  // Poll for pending tool approvals triggered from the normal main chat
  useEffect(() => {
    const poll = async () => {
      try {
        const res = await fetch(`${API_BASE}/amadeus_agent/pending`);
        const json = await res.json();
        if (json.ok && json.has_pending && json.pending) {
          setPendingSid(String(json.session_id || ""));
          setPending(json.pending as PendingAction);
        } else if (!deciding) {
          setPending(null);
          setPendingSid("");
        }
      } catch {
        /* ignore */
      }
    };
    void fetchStatus();
    void poll();
    const timer = window.setInterval(() => void poll(), 1800);
    return () => window.clearInterval(timer);
  }, [deciding]);

  useEffect(() => {
    if (open) {
      void fetchStatus();
    }
  }, [open]);

  const changeMode = async (next: AgentMode) => {
    setError("");
    try {
      const res = await fetch(`${API_BASE}/amadeus_agent/mode`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: next }),
      });
      const json = await res.json();
      if (!res.ok || !json.ok) throw new Error(json.error || `HTTP ${res.status}`);
      setMode(json.mode);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const openFolder = async () => {
    try {
      await fetch(`${API_BASE}/amadeus_agent/open_folder`, { method: "POST" });
    } catch {
      /* ignore */
    }
  };

  const decide = async (decision: "approve" | "reject") => {
    if (!pendingSid || deciding) return;
    setDeciding(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/amadeus_agent/approve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: pendingSid, decision }),
      });
      const json = await res.json();
      if (!res.ok || !json.ok) throw new Error(json.error || `HTTP ${res.status}`);
      if (json.status === "pending_approval" && json.pending) {
        setPendingSid(String(json.session_id || pendingSid));
        setPending(json.pending as PendingAction);
      } else {
        setPending(null);
        setPendingSid("");
        // Smoothly refresh main conversation thread without full page reload
        const reload = (window as unknown as { __amadeusReloadMessages?: () => Promise<void> }).__amadeusReloadMessages;
        if (reload) {
          await reload();
          void fetchStatus();
        } else {
          window.location.reload();
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setDeciding(false);
    }
  };

  const currentHint = MODE_LABELS.find((m) => m.id === mode)?.hint || "";

  return (
    <>
      {/* Bottom-left compact permission & folder button (NO separate chat!) */}
      <button
        type="button"
        className={`am-agent-fab ${mode === "unrestricted" ? "is-danger" : ""}`}
        onClick={() => setOpen(true)}
        title="工作区权限与目录（直接在主对话框发消息即可操作文件）"
      >
        <span className="am-agent-fab-dot" aria-hidden="true" />
        工作区
      </button>

      {/* Global inline approval card whenever a normal chat turn pauses for permission */}
      {pending && (
        <div className="am-inline-approval" role="alertdialog" aria-label="审核工作区操作">
          <div className="am-inline-approval-head">
            <span className="am-profile-label" style={{ marginBottom: 0 }}>
              AMADEUS 请求审核
            </span>
            <span className="am-inline-approval-tool">{pending.name}</span>
          </div>
          <p className="am-agent-approval-reason">{pending.reason}</p>
          <pre className="am-inline-approval-pre">
            {JSON.stringify(pending.args, null, 2)}
          </pre>
          {error && <div className="am-profile-error">{error}</div>}
          <div className="am-agent-approval-actions">
            <button
              type="button"
              className="am-call-btn accept"
              onClick={() => decide("approve")}
              disabled={deciding}
            >
              {deciding ? "执行中…" : "批准执行"}
            </button>
            <button
              type="button"
              className="am-call-btn hangup"
              onClick={() => decide("reject")}
              disabled={deciding}
            >
              拒绝
            </button>
          </div>
        </div>
      )}

      {/* Lightweight Workspace Settings Drawer (no separate chat) */}
      {open && (
        <div
          className={`am-profile-backdrop${closing ? " is-closing" : ""}`}
          onClick={closeDrawer}
          role="dialog"
          aria-modal="true"
          aria-label="工作区设置"
        >
          <aside
            className="am-profile-drawer"
            onClick={(e) => e.stopPropagation()}
          >
            <header className="am-profile-header">
              <div>
                <div className="eyebrow">WORKSPACE PERMISSIONS</div>
                <h3>工作区设置</h3>
              </div>
              <div className="am-profile-header-actions">
                <button
                  type="button"
                  className="ghost-button am-profile-edit-btn"
                  onClick={openFolder}
                >
                  打开目录
                </button>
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
              <section className="am-profile-card am-profile-card-accent">
                <span className="am-profile-label">已接入主对话</span>
                <p className="am-profile-summary">
                  现在<strong>无需分开对话</strong>，直接在主聊天框里对红莉栖说（如「列出工作区文件」「新建 notes/cpp.md 写学习计划」或加前缀 <code>/ws</code>）即可触发文件编辑与命令执行。
                </p>
              </section>

              <section className="am-profile-card">
                <span className="am-profile-label">权限模式（{workspace}）</span>
                <div className="am-agent-modes">
                  {MODE_LABELS.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      className={`am-agent-mode-btn ${m.id === mode ? "active" : ""} ${
                        m.id === "unrestricted" ? "danger" : ""
                      }`}
                      onClick={() => changeMode(m.id)}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
                <p className="am-agent-mode-hint">{currentHint}</p>
                {error && <div className="am-profile-error" style={{ marginTop: 10 }}>{error}</div>}
              </section>

              <section className="am-profile-card">
                <span className="am-profile-label">工作区文件（{files.length}）</span>
                <div className="am-agent-files" style={{ maxHeight: 340, marginTop: 4 }}>
                  {files.length === 0 ? (
                    <div className="am-agent-file-empty">目录为空</div>
                  ) : (
                    files.map((f) => (
                      <div key={f.path} className="am-agent-file-row">
                        <span>{f.is_dir ? "📁" : "📄"} {f.path}</span>
                        {!f.is_dir && <small>{f.size} B</small>}
                      </div>
                    ))
                  )}
                </div>
              </section>
            </div>
          </aside>
        </div>
      )}
    </>
  );
}
