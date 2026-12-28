import React from "react";

const navigation = [
  { id: "upload", label: "Upload invoice", icon: "+" },
  { id: "verification", label: "Verification", icon: "✓" },
  { id: "review", label: "Clerk review", icon: "▤" },
  { id: "history", label: "Invoice history", icon: "◷" },
];

export default function Sidebar({ activePage, onNavigate }) {
  return (
    <aside className="sidebar">
      <a className="sidebar-brand" href="#upload" onClick={() => onNavigate("upload")}>
        <span className="brand-mark">IG</span>
        <span><strong>InvoiceGuard</strong><small>INVOICE WORKSPACE</small></span>
      </a>
      <p className="sidebar-label">WORKSPACE</p>
      <nav aria-label="Main navigation">
        {navigation.map((item) => (
          <button
            type="button"
            key={item.id}
            className={`nav-item ${activePage === item.id ? "active" : ""}`}
            onClick={() => onNavigate(item.id)}
            aria-current={activePage === item.id ? "page" : undefined}
          >
            <span className="nav-icon" aria-hidden="true">{item.icon}</span>
            {item.label}
          </button>
        ))}
      </nav>
      <div className="sidebar-footer">Invoice processing &amp; review</div>
    </aside>
  );
}
