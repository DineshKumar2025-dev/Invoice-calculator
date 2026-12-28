import React from "react";
import { InvoiceDetails, InvoiceTable, PageHeading } from "../components/InvoiceComponents.jsx";

export default function ReviewPage({ invoices, selected, onSelect, note, onNoteChange, onDecide }) {
  const queue = invoices.filter((invoice) => ["Needs review", "Potential duplicate"].includes(invoice.status));

  return (
    <section className="module-page">
      <PageHeading
        eyebrow="Module 03"
        title="Clerk review dashboard"
        description="Inspect flagged invoices, add a note, and record a review decision."
        count={queue.length}
      />
      <div className="review-layout">
        <div className="panel queue-panel">
          <h3>Review queue</h3>
          <InvoiceTable
            invoices={queue}
            selected={selected}
            onOpen={onSelect}
            emptyMessage="The review queue is clear."
          />
        </div>
        {selected ? (
          <InvoiceDetails invoice={selected} note={note} onNoteChange={onNoteChange} onDecide={onDecide} />
        ) : (
          <div className="panel empty-selection">
            <strong>Select an invoice</strong>
            <span>Choose an invoice from the queue to view its details.</span>
          </div>
        )}
      </div>
    </section>
  );
}
