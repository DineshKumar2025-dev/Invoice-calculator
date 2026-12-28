import React from "react";

const pageTitles = {
  upload: ["Upload invoice", "Add an invoice for extraction and verification."],
  verification: ["Verification engine", "Review automated checks and flagged invoices."],
  review: ["Clerk review", "Resolve exceptions and record a decision."],
  history: ["Invoice history", "Search and review previously processed invoices."],
};

export default function Topnbar({ activePage, uploading, onUploadClick }) {
  const [title, subtitle] = pageTitles[activePage] || pageTitles.upload;

  return (
    <header className="topbar">
      <div className="topbar-copy">
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      <button className="upload-button" type="button" onClick={onUploadClick} disabled={uploading}>
        {uploading ? "Processing..." : "+ Upload invoice"}
      </button>
    </header>
  );
}
