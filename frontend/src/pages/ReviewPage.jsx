import React from "react";
import { InvoiceDetails, InvoiceTable, PageHeading } from "../components/InvoiceComponents.jsx";

export default function ReviewPage({
  invoices,
  selected,
  uploadBatchIds = [],
  onSelect,
  onSaveEdits,
  note,
  onNoteChange,
  onDecide,
}) {
  const queue = invoices.filter((invoice) => ["Needs review", "Potential duplicate"].includes(invoice.status));
  const uploadedBatch = uploadBatchIds
    .map((id) => invoices.find((invoice) => invoice.id === id) || (selected?.id === id ? selected : null))
    .filter(Boolean);
  const selectedBatchIndex = uploadedBatch.findIndex((invoice) => invoice.id === selected?.id);

  function selectBatchInvoice(index) {
    const invoice = uploadedBatch[index];
    if (invoice) onSelect(invoice);
  }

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
          <div className="review-detail-column">
            {uploadedBatch.length > 1 && selectedBatchIndex >= 0 && (
              <div className="invoice-carousel" aria-label="Invoices from uploaded document">
                <button
                  type="button"
                  aria-label="Previous uploaded invoice"
                  onClick={() => selectBatchInvoice(selectedBatchIndex - 1)}
                  disabled={selectedBatchIndex === 0}
                >
                  ←
                </button>
                <span>
                  Invoice {selectedBatchIndex + 1} of {uploadedBatch.length}
                  {uploadedBatch[selectedBatchIndex].invoice_number
                    ? ` — ${uploadedBatch[selectedBatchIndex].invoice_number}`
                    : ""}
                </span>
                <button
                  type="button"
                  aria-label="Next uploaded invoice"
                  onClick={() => selectBatchInvoice(selectedBatchIndex + 1)}
                  disabled={selectedBatchIndex === uploadedBatch.length - 1}
                >
                  →
                </button>
              </div>
            )}
            <InvoiceDetails
              invoice={selected}
              note={note}
              onNoteChange={onNoteChange}
              onDecide={onDecide}
              onSaveEdits={onSaveEdits}
            />
          </div>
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
