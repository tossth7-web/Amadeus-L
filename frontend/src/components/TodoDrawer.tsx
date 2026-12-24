import React, { useEffect, useState } from "react";

interface TodoItem {
  id: string;
  title: string;
  due_at: string;
  done: boolean;
  notified?: boolean;
  created_at?: string;
}

const API_BASE = `http://${window.location.hostname || "127.0.0.1"}:5050`;

export default function TodoDrawer() {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<TodoItem[]>([]);
  const [title, setTitle] = useState("");
  const [dueAt, setDueAt] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const fetchTodos = async () => {
    try {
      const res = await fetch(`${API_BASE}/amadeus_todo`);
      const json = await res.json();
      if (json.ok) setItems(json.items || []);
    } catch {
      /* ignore transient */
    }
  };

  useEffect(() => {
    void fetchTodos();
    if (!open) return;
    const t = window.setInterval(() => void fetchTodos(), 8000);
    return () => window.clearInterval(t);
  }, [open]);

  const pendingCount = items.filter((i) => !i.done).length;

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || saving) return;
    setSaving(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/amadeus_todo`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: title.trim(), due_at: dueAt }),
      });
      const json = await res.json();
      if (!res.ok || !json.ok) throw new Error(json.error || `HTTP ${res.status}`);
      setItems(json.items || []);
      setTitle("");
      setDueAt("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleToggle = async (id: string) => {
    try {
      const res = await fetch(`${API_BASE}/amadeus_todo/toggle`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id }),
      });
      const json = await res.json();
      if (json.ok) setItems(json.items || []);
    } catch {
      /* ignore */
    }
  };

  const handleDelete = async (id: string) => {
    try {
      const res = await fetch(`${API_BASE}/amadeus_todo/delete`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id }),
      });
      const json = await res.json();
      if (json.ok) setItems(json.items || []);
    } catch {
      /* ignore */
    }
  };

  return (
    <>
      <button
        type="button"
        className="am-todo-fab"
        onClick={() => setOpen(true)}
        title="本地待办与来电提醒（聊天说“提醒我…”也会自动加入）"
      >
        <span className="am-todo-fab-dot" aria-hidden="true" />
        待办{pendingCount > 0 ? ` (${pendingCount})` : ""}
      </button>

      {open && (
        <div
          className="am-profile-backdrop"
          onClick={() => setOpen(false)}
          role="dialog"
          aria-modal="true"
          aria-label="待办与提醒"
        >
          <aside className="am-profile-drawer" onClick={(e) => e.stopPropagation()}>
            <header className="am-profile-header">
              <div>
                <div className="eyebrow">TODO &amp; REMINDERS</div>
                <h3>待办与来电提醒</h3>
              </div>
              <button
                type="button"
                className="close-button"
                onClick={() => setOpen(false)}
                aria-label="关闭"
              >
                ×
              </button>
            </header>

            <div className="am-profile-body">
              <section className="am-profile-card am-profile-card-accent">
                <span className="am-profile-label">新增待办 / 定时提醒</span>
                <form className="am-todo-form" onSubmit={handleAdd}>
                  <input
                    type="text"
                    placeholder="例如：看 D1 讲义 / 10 分钟后喝水"
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                  />
                  <input
                    type="datetime-local"
                    value={dueAt}
                    onChange={(e) => setDueAt(e.target.value)}
                    title="可选：到点时红莉栖会主动来电语音提醒"
                  />
                  <button
                    type="submit"
                    className="primary-button am-profile-refresh"
                    disabled={saving || !title.trim()}
                  >
                    {saving ? "添加中…" : "添加"}
                  </button>
                </form>
                <p className="am-agent-mode-hint">
                  也可以直接在主对话里说「今晚 9 点提醒我看 D1」或「10 分钟后提醒我休息」，到点会自动弹出红莉栖语音来电。
                </p>
                {error && <div className="am-profile-error" style={{ marginTop: 8 }}>{error}</div>}
              </section>

              <section className="am-profile-card">
                <span className="am-profile-label">任务清单（{items.length}）</span>
                {items.length === 0 ? (
                  <div className="am-agent-file-empty">还没有待办事项。</div>
                ) : (
                  <div className="am-todo-list">
                    {items.map((item) => (
                      <div key={item.id} className={`am-todo-row ${item.done ? "is-done" : ""}`}>
                        <label className="am-todo-check">
                          <input
                            type="checkbox"
                            checked={item.done}
                            onChange={() => void handleToggle(item.id)}
                          />
                          <span className="am-todo-text">
                            <strong>{item.title}</strong>
                            {item.due_at && (
                              <small>
                                ⏰ {item.due_at}
                                {item.notified && !item.done ? " · 已提醒" : ""}
                              </small>
                            )}
                          </span>
                        </label>
                        <button
                          type="button"
                          className="am-todo-del"
                          onClick={() => void handleDelete(item.id)}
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
    </>
  );
}
