import React, { useState } from "react";
import { InvoiceTable, Metric, PageHeading } from "../components/InvoiceComponents.jsx";

export default function HistoryPage({ invoices, selected, onOpen }) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("All");
  const filtered = invoices.filter((invoice) => {
    const matchesText = `${invoice.invoice_number || ""} ${invoice.vendor || ""}`
      .toLowerCase()
      .includes(search.trim().toLowerCase());
    const matchesStatus = statusFilter === "All"
      || (statusFilter === "Needs attention" && ["Needs review", "Potential duplicate"].includes(invoice.status))
      || invoice.status === statusFilter;
    return matchesText && matchesStatus;
  });
  const verified = invoices.filter((invoice) => invoice.status === "Verified").length;
  const needsReview = invoices.filter((invoice) => ["Needs review", "Potential duplicate"].includes(invoice.status)).length;

  return (
    <section className="module-page">
      <PageHeading
        eyebrow="Module 04"
        title="Invoice history"
        description="Find previously uploaded invoices and inspect their extraction or review status."
        count={invoices.length}
      />
      <div className="metric-row">
        <Metric label="All invoices" value={invoices.length} onClick={() => setStatusFilter("All")} active={statusFilter === "All"} />
        <Metric label="Verified" value={verified} onClick={() => setStatusFilter("Verified")} active={statusFilter === "Verified"} />
        <Metric label="Needs review" value={needsReview} onClick={() => setStatusFilter("Needs attention")} active={statusFilter === "Needs attention"} />
      </div>
      <div className="panel">
        <div className="history-toolbar">
          <h3>All invoices</h3>
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search vendor or invoice"
            aria-label="Search invoices"
          />
        </div>
        <InvoiceTable
          invoices={filtered}
          selected={selected}
          onOpen={onOpen}
          emptyMessage="No invoices match your search."
        />
      </div>
    </section>
  );
}
