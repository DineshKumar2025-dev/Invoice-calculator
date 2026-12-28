import React from "react";
import { InvoiceTable, Metric, PageHeading } from "../components/InvoiceComponents.jsx";

export default function VerificationPage({ invoices, onOpen }) {
  const flagged = invoices.filter((invoice) => invoice.validation?.length);
  const verified = invoices.filter((invoice) => invoice.status === "Verified").length;

  return (
    <section className="module-page">
      <PageHeading
        eyebrow="Module 02"
        title="Verification engine"
        description="Automated consistency, completeness, date, and duplicate checks."
        count={invoices.length}
      />
      <div className="metric-row">
        <Metric label="Invoices checked" value={invoices.length} />
        <Metric label="Passed" value={verified} />
        <Metric label="Flagged" value={flagged.length} />
      </div>
      <div className="panel">
        <h3>Invoices with verification findings</h3>
        <InvoiceTable
          invoices={flagged}
          emptyMessage="No verification findings. Invoices that need attention will appear here."
          onOpen={onOpen}
          showFindings
        />
      </div>
    </section>
  );
}
