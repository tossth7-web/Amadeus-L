import React, { useEffect, useState } from "react";

const STORAGE_KEY = "amadeus.rail_open";

export default function SidebarToggle() {
  const [open, setOpen] = useState<boolean>(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) === "1";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    document.body.classList.toggle("am-rail-open", open);
    try {
      localStorage.setItem(STORAGE_KEY, open ? "1" : "0");
    } catch {
      /* ignore */
    }
    return () => {
      document.body.classList.remove("am-rail-open");
    };
  }, [open]);

  return (
    <button
      type="button"
      className={`am-dock-rail-btn${open ? " is-open" : ""}`}
      onClick={() => setOpen((v) => !v)}
      title={open ? "收起对话列表" : "展开对话列表"}
      aria-pressed={open}
    >
      <svg className="am-dock-svg" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M4 6h16M4 12h10M4 18h16" />
      </svg>
      <span>{open ? "收起" : "对话"}</span>
    </button>
  );
}
