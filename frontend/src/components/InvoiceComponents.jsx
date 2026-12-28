import React from "react";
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

export function InvoiceTable({ invoices, selected, onOpen, emptyMessage, showFindings = false }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Invoice</th><th>Vendor</th><th>Amount</th><th>Status</th>
            {showFindings && <th>Findings</th>}
          </tr>
        </thead>
        <tbody>
          {invoices.map((invoice) => (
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
  );
}

export function InvoiceDetails({ invoice, note, onNoteChange, onDecide }) {
  return (
    <section className="panel invoice-details">
      <div className="detail-header">
        <div><p className="eyebrow">Invoice #{invoice.id}</p><h3>{invoice.invoice_number || "Missing invoice number"}</h3></div>
        <Status value={invoice.status} />
      </div>
      <div className="preview">
        {invoice.source_file?.toLowerCase().endsWith(".pdf") ? (
          <iframe title="Invoice preview" src={`${API_BASE_URL}/api/invoices/${invoice.id}/file`} />
        ) : (
          <img src={`${API_BASE_URL}/api/invoices/${invoice.id}/file`} alt="Invoice preview" />
        )}
      </div>
      <div className="confidence">Extraction confidence: <strong>{Math.round((invoice.confidence || 0) * 100)}%</strong></div>
      <dl className="fields">
        <div><dt>Vendor</dt><dd>{invoice.vendor || "Unknown"}</dd></div>
        <div><dt>Invoice date</dt><dd>{invoice.invoice_date || "-"}</dd></div>
        <div><dt>Due date</dt><dd>{invoice.due_date || "-"}</dd></div>
        <div><dt>Subtotal</dt><dd>{invoice.currency} {invoice.subtotal?.toFixed(2) ?? "-"}</dd></div>
        <div><dt>Tax</dt><dd>{invoice.currency} {invoice.tax?.toFixed(2) ?? "-"}</dd></div>
        <div><dt>Total</dt><dd>{invoice.currency} {invoice.total?.toFixed(2) ?? "-"}</dd></div>
      </dl>
      {!!invoice.line_items?.length && (
        <>
          <h3>Line items</h3>
          <table className="line-items">
            <thead><tr><th>Description</th><th>Qty</th><th>Amount</th></tr></thead>
            <tbody>
              {invoice.line_items.map((item, index) => (
                <tr key={index}><td>{item.description}</td><td>{item.quantity}</td><td>{item.amount.toFixed(2)}</td></tr>
              ))}
            </tbody>
          </table>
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
        <button className="approve" onClick={() => onDecide("approved")}>Approve</button>
        <button className="review-button" onClick={() => onDecide("needs_review")}>Needs review</button>
        <button className="reject" onClick={() => onDecide("rejected")}>Reject</button>
      </div>
      {invoice.clerk_decision && (
        <p className="decision">Decision: <strong>{invoice.clerk_decision}</strong>{invoice.decision_note && ` — ${invoice.decision_note}`}</p>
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
