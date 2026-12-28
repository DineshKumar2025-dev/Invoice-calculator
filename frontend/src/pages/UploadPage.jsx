import React from "react";
import { PageHeading } from "../components/InvoiceComponents.jsx";

export default function UploadPage({ uploading, onChooseFile }) {
  return (
    <section className="module-page">
      <PageHeading
        eyebrow="Module 01"
        title="Invoice upload & extraction"
        description="Upload a document containing one or more invoices to extract details and run automated checks for each."
      />
      <div className="upload-dropzone">
        <div className="upload-symbol" aria-hidden="true">↑</div>
        <h3>{uploading ? "Extracting invoices..." : "Choose a document to process"}</h3>
        <p>Supported formats: PDF, DOCX, DOC, JPG and PNG. Word files are kept in their original format and can be downloaded from Review. Legacy DOC extraction requires a Gemini API key. Maximum file size: 10 MB.</p>
        <button type="button" className="primary-button" onClick={onChooseFile} disabled={uploading}>
          {uploading ? "Processing..." : "Choose invoice"}
        </button>
        <p className="muted small">Each detected invoice is extracted, verified, and added to the clerk review queue.</p>
      </div>
    </section>
  );
}
