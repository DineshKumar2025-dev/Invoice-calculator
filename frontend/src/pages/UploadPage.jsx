import React from "react";
import { PageHeading } from "../components/InvoiceComponents.jsx";

export default function UploadPage({ uploading, onChooseFile }) {
  return (
    <section className="module-page">
      <PageHeading
        eyebrow="Module 01"
        title="Invoice upload & extraction"
        description="Upload a PDF or image to extract invoice details and run automated checks."
      />
      <div className="upload-dropzone">
        <div className="upload-symbol" aria-hidden="true">↑</div>
        <h3>{uploading ? "Extracting invoice..." : "Select an invoice to get started"}</h3>
        <p>Supported formats: PDF, JPG, JPEG and PNG. Maximum file size: 10 MB.</p>
        <button type="button" className="primary-button" onClick={onChooseFile} disabled={uploading}>
          {uploading ? "Processing..." : "Choose invoice"}
        </button>
        <p className="muted small">The file is extracted, verified, and added to the clerk review queue.</p>
      </div>
    </section>
  );
}
