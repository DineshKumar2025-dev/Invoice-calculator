import React, { useEffect, useRef, useState } from "react";
import Sidebar from "./Sidebar.jsx";
import Topnbar from "./topnbar.jsx";
import HistoryPage from "./pages/HistoryPage.jsx";
import ReviewPage from "./pages/ReviewPage.jsx";
import UploadPage from "./pages/UploadPage.jsx";
import VerificationPage from "./pages/VerificationPage.jsx";
import { API_BASE_URL } from "./config.js";

const pages = ["upload", "verification", "review", "history"];

function getPageFromHash() {
  const page = window.location.hash.slice(1);
  return pages.includes(page) ? page : "upload";
}

export default function App() {
  const [activePage, setActivePage] = useState(getPageFromHash);
  const [invoices, setInvoices] = useState([]);
  const [selected, setSelected] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState("");
  const [note, setNote] = useState("");
  const fileInput = useRef(null);

  async function loadInvoices() {
    const response = await fetch(`${API_BASE_URL}/api/invoices`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Could not load invoices.");
    setInvoices(data);
  }

  useEffect(() => {
    function syncPage() {
      setActivePage(getPageFromHash());
    }
    window.addEventListener("hashchange", syncPage);
    loadInvoices().catch((error) => setMessage(error.message));
    return () => window.removeEventListener("hashchange", syncPage);
  }, []);

  function navigate(page) {
    if (!pages.includes(page)) return;
    setActivePage(page);
    if (window.location.hash !== `#${page}`) window.location.hash = page;
  }

  async function upload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setMessage("");
    const form = new FormData();
    form.append("file", file);
    try {
      const response = await fetch(`${API_BASE_URL}/api/invoices/upload`, { method: "POST", body: form });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Upload failed.");
      setSelected(data.invoice);
      setNote(data.invoice.decision_note || "");
      setMessage(data.duplicate_upload ? "Potential duplicate: this exact file was uploaded before." : "Invoice uploaded and processed.");
      await loadInvoices();
      navigate("review");
    } catch (error) {
      setMessage(error.message);
    } finally {
      setUploading(false);
      event.target.value = "";
    }
  }

  async function decide(decision) {
    if (!selected) return;
    try {
      const response = await fetch(`${API_BASE_URL}/api/invoices/${selected.id}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision, note }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not save decision.");
      setSelected(data);
      setNote("");
      setMessage(`Decision saved: ${decision.replace("_", " ")}.`);
      await loadInvoices();
    } catch (error) {
      setMessage(error.message);
    }
  }

  function openInvoice(invoice) {
    setSelected(invoice);
    setNote(invoice.decision_note || "");
    navigate("review");
  }

  function selectForReview(invoice) {
    setSelected(invoice);
    setNote(invoice.decision_note || "");
  }

  return (
    <div className="workspace">
      <Sidebar activePage={activePage} onNavigate={navigate} />
      <div className="workspace-main">
        <Topnbar
          activePage={activePage}
          uploading={uploading}
          onUploadClick={() => fileInput.current?.click()}
        />
        <input
          ref={fileInput}
          className="visually-hidden"
          type="file"
          accept=".pdf,.jpg,.jpeg,.png"
          onChange={upload}
          disabled={uploading}
          aria-label="Choose invoice file"
        />
        <main className="page-content">
          {message && (
            <div className="banner" role="status">
              <span>{message}</span>
              <button type="button" aria-label="Dismiss message" onClick={() => setMessage("")}>×</button>
            </div>
          )}
          {activePage === "upload" && (
            <UploadPage uploading={uploading} onChooseFile={() => fileInput.current?.click()} />
          )}
          {activePage === "verification" && (
            <VerificationPage invoices={invoices} onOpen={openInvoice} />
          )}
          {activePage === "review" && (
            <ReviewPage
              invoices={invoices}
              selected={selected}
              onSelect={selectForReview}
              note={note}
              onNoteChange={setNote}
              onDecide={decide}
            />
          )}
          {activePage === "history" && (
            <HistoryPage invoices={invoices} selected={selected} onOpen={openInvoice} />
          )}
        </main>
      </div>
    </div>
  );
}
