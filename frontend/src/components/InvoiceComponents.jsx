import React, { useEffect, useState } from "react";
import { API_BASE_URL } from "../config.js";

export function PageHeading({ eyebrow, title, description, count }) {
  return (
    <div className="page-heading">
      <div>
        <p className="eyebrow">{eyebrow}</p>
        <h2>{title}</h2>
        {description && <p className="page-description">{description}</p>}
      </div>
      {count !== undefined && <span className="record-count">{count} records</span>}
    </div>
  );
}

export function Metric({ label, value, onClick, active = false }) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag
      type={onClick ? "button" : undefined}
      className={`metric-card ${active ? "active" : ""}`}
      onClick={onClick}
    >
      <strong>{value}</strong><span>{label}</span>
    </Tag>
  );
}

function PaginationControls({ total, startIndex, pageSize, page, pageCount, onPageChange, onPageSizeChange }) {
  return (
    <div className="table-pagination">
      <span>Showing {startIndex + 1}–{Math.min(startIndex + pageSize, total)} of {total}</span>
      <div className="pagination-controls">
        <label>
          Rows per page
          <select value={pageSize} onChange={onPageSizeChange} aria-label="Rows per page">
            <option value={10}>10</option>
            <option value={25}>25</option>
            <option value={50}>50</option>
          </select>
        </label>
        <button type="button" onClick={() => onPageChange(page - 1)} disabled={page === 1}>
          Previous
        </button>
        <span>Page {page} of {pageCount}</span>
        <button type="button" onClick={() => onPageChange(page + 1)} disabled={page === pageCount}>
          Next
        </button>
      </div>
    </div>
  );
}

export function InvoiceTable({ invoices, selected, onOpen, emptyMessage, showFindings = false }) {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const invoiceIds = invoices.map((invoice) => invoice.id).join(",");
  const pageCount = Math.max(1, Math.ceil(invoices.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const startIndex = (currentPage - 1) * pageSize;
  const visibleInvoices = invoices.slice(startIndex, startIndex + pageSize);

  useEffect(() => {
    setPage(1);
  }, [invoiceIds]);

  function changePageSize(event) {
    setPageSize(Number(event.target.value));
    setPage(1);
  }

  return (
    <>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Invoice</th><th>Vendor</th><th>Amount</th><th>Status</th>
              {showFindings && <th>Findings</th>}
            </tr>
          </thead>
          <tbody>
            {visibleInvoices.map((invoice) => (
              <tr
                key={invoice.id}
                className={selected?.id === invoice.id ? "active" : ""}
                onClick={() => onOpen(invoice)}
              >
                <td>{invoice.invoice_number || "Missing"}</td>
                <td>{invoice.vendor || "Unknown"}</td>
                <td>{invoice.currency} {invoice.total?.toFixed(2) ?? "-"}</td>
                <td><Status value={invoice.status} /></td>
                {showFindings && <td>{invoice.validation?.length || 0}</td>}
              </tr>
            ))}
            {!invoices.length && (
              <tr><td className="empty-row" colSpan={showFindings ? 5 : 4}>{emptyMessage}</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {!!invoices.length && (
        <PaginationControls
          total={invoices.length}
          startIndex={startIndex}
          pageSize={pageSize}
          page={currentPage}
          pageCount={pageCount}
          onPageChange={setPage}
          onPageSizeChange={changePageSize}
        />
      )}
    </>
  );
}

function invoiceDraft(invoice) {
  return {
    vendor: invoice.vendor || "",
    invoice_number: invoice.invoice_number || "",
    invoice_date: invoice.invoice_date || "",
    due_date: invoice.due_date || "",
    currency: invoice.currency || "",
    subtotal: invoice.subtotal == null ? "" : String(invoice.subtotal),
    tax: invoice.tax == null ? "" : String(invoice.tax),
    total: invoice.total == null ? "" : String(invoice.total),
  };
}

export function InvoiceDetails({ invoice, note, onNoteChange, onDecide, onSaveEdits }) {
  const [isEditing, setIsEditing] = useState(false);
  const [draft, setDraft] = useState(() => invoiceDraft(invoice));
  const [saving, setSaving] = useState(false);
  const [editError, setEditError] = useState("");
  const [isDocumentOpen, setIsDocumentOpen] = useState(false);
  const [documentUrl, setDocumentUrl] = useState("");
  const [documentLoading, setDocumentLoading] = useState(true);
  const [documentError, setDocumentError] = useState("");
  const [lineItemPage, setLineItemPage] = useState(1);
  const [lineItemPageSize, setLineItemPageSize] = useState(10);
  const fileUrl = `${API_BASE_URL}/api/invoices/${invoice.id}/file`;
  const isPdf = invoice.source_file?.toLowerCase().endsWith(".pdf");
  const isWordDocument = /\.(doc|docx)$/i.test(invoice.source_file || "");
  const isHtmlPreview = invoice.source_file?.toLowerCase().endsWith(".html");
  const lineItems = invoice.line_items || [];
  const lineItemPageCount = Math.max(1, Math.ceil(lineItems.length / lineItemPageSize));
  const currentLineItemPage = Math.min(lineItemPage, lineItemPageCount);
  const lineItemStartIndex = (currentLineItemPage - 1) * lineItemPageSize;
  const visibleLineItems = lineItems.slice(lineItemStartIndex, lineItemStartIndex + lineItemPageSize);

  useEffect(() => {
    setIsEditing(false);
    setDraft(invoiceDraft(invoice));
    setEditError("");
    setIsDocumentOpen(false);
    setLineItemPage(1);
  }, [invoice.id]);

  useEffect(() => {
    if (!isDocumentOpen) return undefined;

    function closeOnEscape(event) {
      if (event.key === "Escape") setIsDocumentOpen(false);
    }

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [isDocumentOpen]);

  useEffect(() => {
    setDocumentUrl("");
    setDocumentError("");
    if (isWordDocument) {
      setDocumentLoading(false);
      return undefined;
    }

    setDocumentLoading(true);
    const controller = new AbortController();
    let objectUrl;
    async function loadDocument() {
      while (!controller.signal.aborted) {
        const response = await fetch(fileUrl, { signal: controller.signal });
        if (response.status === 202) {
          await new Promise((resolve) => window.setTimeout(resolve, 750));
          continue;
        }

        if (!response.ok) {
          const error = await response.json();
          throw new Error(
            typeof error.detail === "string"
              ? error.detail
              : `File request failed (${response.status} ${response.statusText}).`,
          );
        }

        return response.blob();
      }
      return null;
    }

    loadDocument()
      .then((blob) => {
        if (!blob) return;
        objectUrl = URL.createObjectURL(blob);
        setDocumentUrl(objectUrl);
        setDocumentLoading(false);
      })
      .catch((error) => {
        if (error.name !== "AbortError") {
          setDocumentError(error instanceof Error ? error.message : "Could not load the invoice file.");
          setDocumentLoading(false);
        }
      });

    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [fileUrl, isWordDocument]);

  function updateDraft(field, value) {
    setDraft((current) => ({ ...current, [field]: value }));
  }

  function changeLineItemPageSize(event) {
    setLineItemPageSize(Number(event.target.value));
    setLineItemPage(1);
  }

  function cancelEdits() {
    setDraft(invoiceDraft(invoice));
    setEditError("");
    setIsEditing(false);
  }

  async function saveEdits() {
    setSaving(true);
    setEditError("");
    try {
      const updates = {
        vendor: draft.vendor.trim() || null,
        invoice_number: draft.invoice_number.trim() || null,
        invoice_date: draft.invoice_date.trim() || null,
        due_date: draft.due_date.trim() || null,
        currency: draft.currency.trim() || null,
      };
      for (const field of ["subtotal", "tax", "total"]) {
        const value = draft[field].trim();
        if (!value) {
          updates[field] = null;
          continue;
        }
        const parsed = Number(value);
        if (!Number.isFinite(parsed)) throw new Error(`${field} must be a valid number.`);
        updates[field] = parsed;
      }

      const updatedInvoice = await onSaveEdits(invoice.id, updates);
      setDraft(invoiceDraft(updatedInvoice));
      setIsEditing(false);
    } catch (error) {
      setEditError(error instanceof Error ? error.message : "Could not save invoice details.");
    } finally {
      setSaving(false);
    }
  }

  function renderField(label, field, displayValue, type = "text") {
    return (
      <div key={field}>
        <dt>{label}</dt>
        <dd>
          {isEditing ? (
            <input
              aria-label={label}
              type={type}
              step={type === "number" ? "0.01" : undefined}
              placeholder={field.endsWith("_date") ? "YYYY-MM-DD" : ""}
              value={draft[field]}
              onChange={(event) => updateDraft(field, event.target.value)}
            />
          ) : displayValue || "-"}
        </dd>
      </div>
    );
  }

  const currencyPrefix = invoice.currency ? `${invoice.currency} ` : "";
  const previewLoadingMessage = "Loading document…";

  return (
    <section className="panel invoice-details">
      <div className="detail-header">
        <div><p className="eyebrow">Invoice #{invoice.id}</p><h3>{invoice.invoice_number || "Missing invoice number"}</h3></div>
        <Status value={invoice.status} />
      </div>
      <div
        className="preview preview-clickable"
        role="button"
        tabIndex={0}
        aria-label="Open invoice document"
        onClick={() => setIsDocumentOpen(true)}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            setIsDocumentOpen(true);
          }
        }}
      >
        {documentError ? (
          <div className="document-preview-message" role="alert">{documentError}</div>
        ) : documentLoading ? (
          <div className="document-preview-message">{previewLoadingMessage}</div>
        ) : isWordDocument ? (
          <div className="document-preview-message">Word document. Download to view.</div>
        ) : isPdf || isHtmlPreview ? (
          <iframe
            title="Invoice preview"
            src={documentUrl}
            sandbox={isHtmlPreview ? "" : undefined}
            tabIndex={-1}
            aria-hidden="true"
          />
        ) : (
          <img src={documentUrl} alt="" aria-hidden="true" />
        )}
        <span className="preview-open-hint">Click to open document</span>
      </div>
      <div className="confidence">Extraction confidence: <strong>{Math.round((invoice.confidence || 0) * 100)}%</strong></div>
      <div className="field-controls">
        <button
          type="button"
          className="lock-button"
          aria-label={isEditing ? "Editing invoice fields" : "Unlock invoice fields to edit"}
          aria-pressed={isEditing}
          disabled={saving || isEditing}
          onClick={() => setIsEditing(true)}
        >
          {isEditing ? "🔓 Editing fields" : "🔒 Unlock to edit"}
        </button>
      </div>
      <dl className="fields">
        {renderField("Vendor", "vendor", invoice.vendor || "Unknown")}
        {renderField("Invoice number", "invoice_number", invoice.invoice_number || "Missing")}
        {renderField("Invoice date", "invoice_date", invoice.invoice_date)}
        {renderField("Due date", "due_date", invoice.due_date)}
        {renderField("Currency", "currency", invoice.currency)}
        {renderField("Subtotal", "subtotal", `${currencyPrefix}${invoice.subtotal?.toFixed(2) ?? "-"}`, "number")}
        {renderField("Tax", "tax", `${currencyPrefix}${invoice.tax?.toFixed(2) ?? "-"}`, "number")}
        {renderField("Total", "total", `${currencyPrefix}${invoice.total?.toFixed(2) ?? "-"}`, "number")}
      </dl>
      {isEditing && (
        <>
          {editError && <p className="edit-error" role="alert">{editError}</p>}
          <div className="invoice-edit-actions">
            <button type="button" className="cancel-edit" onClick={cancelEdits} disabled={saving}>
              Cancel
            </button>
            <button type="button" className="primary-button" onClick={saveEdits} disabled={saving}>
              {saving ? "Saving..." : "Save changes"}
            </button>
          </div>
        </>
      )}
      {!!lineItems.length && (
        <>
          <h3>Line items</h3>
          <table className="line-items">
            <thead><tr><th>Description</th><th>Qty</th><th>Amount</th></tr></thead>
            <tbody>
              {visibleLineItems.map((item, index) => (
                <tr key={index}><td>{item.description}</td><td>{item.quantity}</td><td>{item.amount.toFixed(2)}</td></tr>
              ))}
            </tbody>
          </table>
          <PaginationControls
            total={lineItems.length}
            startIndex={lineItemStartIndex}
            pageSize={lineItemPageSize}
            page={currentLineItemPage}
            pageCount={lineItemPageCount}
            onPageChange={setLineItemPage}
            onPageSizeChange={changeLineItemPageSize}
          />
        </>
      )}
      <h3>Verification</h3>
      {invoice.validation?.length ? (
        <ul className="warnings">
          {invoice.validation.map((check, index) => (
            <li key={index} className={check.level}><strong>{check.code}</strong>: {check.message}</li>
          ))}
        </ul>
      ) : <p className="pass">All automated checks passed.</p>}
      <textarea value={note} onChange={(event) => onNoteChange(event.target.value)} placeholder="Optional clerk note" aria-label="Clerk note" />
      <div className="actions">
        <button className="approve" onClick={() => onDecide("approved")} disabled={isEditing}>Approve</button>
        <button className="review-button" onClick={() => onDecide("needs_review")} disabled={isEditing}>Needs review</button>
        <button className="reject" onClick={() => onDecide("rejected")} disabled={isEditing}>Reject</button>
      </div>
      {invoice.clerk_decision && (
        <p className="decision">Decision: <strong>{invoice.clerk_decision}</strong>{invoice.decision_note && ` — ${invoice.decision_note}`}</p>
      )}
      {isDocumentOpen && (
        <div
          className="document-modal-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setIsDocumentOpen(false);
          }}
        >
          <section
            className="document-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="document-modal-title"
          >
            <header className="document-modal-header">
              <h2 id="document-modal-title">
                {invoice.invoice_number || "Invoice document"}
              </h2>
              <button
                type="button"
                className="document-modal-close"
                aria-label="Close document viewer"
                onClick={() => setIsDocumentOpen(false)}
              >
                ×
              </button>
            </header>
            <div className="document-modal-body">
              {documentError ? (
                <div className="document-preview-message" role="alert">{documentError}</div>
              ) : documentLoading ? (
                <div className="document-preview-message">{previewLoadingMessage}</div>
              ) : isWordDocument ? (
                <div className="document-preview-message word-download-prompt">
                  <p>This Word document is kept in its original format.</p>
                  <a className="primary-button" href={fileUrl}>
                    Download Word document
                  </a>
                </div>
              ) : isHtmlPreview ? (
                <div className="word-converted-preview">
                  <div className="word-converted-toolbar">
                    <span>Saved HTML preview</span>
                  </div>
                  <iframe title="Saved HTML preview" src={documentUrl} sandbox="" />
                </div>
              ) : isPdf ? (
                <iframe title="Full invoice document" src={documentUrl} />
              ) : (
                <img src={documentUrl} alt="Full invoice document" />
              )}
            </div>
          </section>
        </div>
      )}
    </section>
  );
}

function Status({ value }) {
  const className = value === "Verified"
    ? "verified"
    : value === "Potential duplicate"
      ? "duplicate"
      : value === "Rejected"
        ? "rejected"
        : "review";
  return <span className={`status `}>{value}</span>;
}
