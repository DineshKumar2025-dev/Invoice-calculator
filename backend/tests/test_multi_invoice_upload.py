import re
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.database import get_db
from app.models import Base
from app.schemas import InvoiceExtraction


def test_upload_returns_each_invoice_and_duplicate_document(monkeypatch, tmp_path):
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=test_engine)
    test_session = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = test_session()
        try:
            yield db
        finally:
            db.close()

    def fake_extract_invoice(text):
        number = re.search(r"Invoice number:\s*([A-Z0-9-]+)", text).group(1)
        vendor = next(line for line in text.splitlines() if line.startswith("Vendor "))
        total = float(re.search(r"Invoice total:\s*([\d.]+)", text).group(1))
        return InvoiceExtraction(
            vendor=vendor,
            invoice_number=number,
            subtotal=total,
            tax=0,
            total=total,
        ), 0.8

    document_text = (
        "Vendor A\nInvoice number: A-100\nInvoice total: 100.00\n"
        "\fVendor B\nInvoice number: B-200\nInvoice total: 200.00\n"
    )
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(main, "extract_text", lambda _: document_text)
    monkeypatch.setattr(main, "extract_invoice", fake_extract_invoice)
    main.app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(main.app) as client:
            first_response = client.post(
                "/api/invoices/upload",
                files={"file": ("batch.pdf", b"pdf fixture", "application/pdf")},
            )
            assert first_response.status_code == 200
            first_result = first_response.json()
            assert [invoice["invoice_number"] for invoice in first_result["invoices"]] == [
                "A-100",
                "B-200",
            ]
            assert first_result["invoice"]["invoice_number"] == "A-100"
            assert [invoice["status"] for invoice in first_result["invoices"]] == [
                "Needs review",
                "Needs review",
            ]
            assert all(invoice["clerk_decision"] is None for invoice in first_result["invoices"])

            file_response = client.get(f"/api/invoices/{first_result['invoice']['id']}/file")
            assert file_response.status_code == 200
            assert file_response.content == b"pdf fixture"
            assert file_response.headers["content-type"] == "application/pdf"
            assert file_response.headers["content-disposition"].startswith("inline;")

            converted_previews = []
            word_processing_steps = []

            def fake_word_to_pdf(path):
                assert word_processing_steps == ["extracted"]
                assert Path(path).read_bytes() == b"word fixture"
                persisted_db = test_session()
                try:
                    persisted_invoice = (
                        persisted_db.query(main.Invoice)
                        .filter(main.Invoice.invoice_number == "C-300")
                        .one()
                    )
                    assert persisted_invoice.source_file.endswith(".pdf")
                finally:
                    persisted_db.close()
                word_processing_steps.append("converted")
                converted_previews.append(path)
                return b"%PDF-1.4 converted preview"

            def fake_extract_word(path):
                assert Path(path).suffix == ".docx"
                assert Path(path).read_bytes() == b"word fixture"
                word_processing_steps.append("extracted")
                return "Vendor C\nInvoice number: C-300\nInvoice total: 300.00"

            monkeypatch.setattr(
                main,
                "extract_text",
                fake_extract_word,
            )
            monkeypatch.setattr(main, "convert_word_to_pdf", fake_word_to_pdf)
            word_response = client.post(
                "/api/invoices/upload",
                files={
                    "file": (
                        "batch.docx",
                        b"word fixture",
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )
            assert word_response.status_code == 200
            assert word_processing_steps == ["extracted", "converted"]
            word_invoice_id = word_response.json()["invoice"]["id"]
            assert word_response.json()["invoice"]["source_file"].endswith(".pdf")
            assert word_response.json()["invoice"]["preview_pending"] is True
            assert not list(tmp_path.glob(".word-upload-*"))
            assert not list(tmp_path.glob("*.docx"))
            assert not list(tmp_path.glob("*.doc"))

            pdf_path = tmp_path / word_response.json()["invoice"]["source_file"]
            pdf_path.unlink()
            main._pending_word_previews.add(pdf_path.name)
            pending_response = client.get(f"/api/invoices/{word_invoice_id}/file")
            assert pending_response.status_code == 202
            main._pending_word_previews.discard(pdf_path.name)
            pdf_path.write_bytes(b"%PDF-1.4 converted preview")

            stored_pdf_response = client.get(f"/api/invoices/{word_invoice_id}/file")
            assert stored_pdf_response.content == b"%PDF-1.4 converted preview"
            assert stored_pdf_response.headers["content-type"] == "application/pdf"
            assert stored_pdf_response.headers["content-disposition"].startswith("inline;")
            assert client.get("/api/invoices").json()[0]["preview_pending"] is False

            client.get(f"/api/invoices/{word_invoice_id}/file")
            assert len(converted_previews) == 1

            duplicate_word_response = client.post(
                "/api/invoices/upload",
                files={
                    "file": (
                        "batch.docx",
                        b"word fixture",
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )
            assert duplicate_word_response.status_code == 200
            assert duplicate_word_response.json()["duplicate_upload"] is True
            assert len(converted_previews) == 1

            image_recoveries = []

            def fake_image_recovery(text, image_path, invoice, confidence):
                image_recoveries.append((text, Path(image_path).suffix))
                return invoice.model_copy(update={"due_date": "2026-12-30"}), max(confidence, 0.8)

            monkeypatch.setattr(
                main,
                "extract_text",
                lambda _: "Vendor D\nInvoice number: D-400\nInvoice total: 400.00",
            )
            monkeypatch.setattr(main, "recover_missing_image_fields", fake_image_recovery)
            image_response = client.post(
                "/api/invoices/upload",
                files={"file": ("invoice.jpg", b"image fixture", "image/jpeg")},
            )
            assert image_response.status_code == 200
            assert image_response.json()["invoice"]["due_date"] == "2026-12-30"
            assert len(image_recoveries) == 1
            assert image_recoveries[0][1] == ".jpg"

            edit_response = client.patch(
                f"/api/invoices/{first_result['invoice']['id']}",
                json={
                    "invoice_date": "2026-12-18",
                    "subtotal": 100,
                    "tax": 18,
                    "total": 118,
                },
            )
            assert edit_response.status_code == 200
            edited_invoice = edit_response.json()
            assert edited_invoice["invoice_date"] == "2026-12-18"
            assert edited_invoice["subtotal"] == 100
            assert edited_invoice["tax"] == 18
            assert edited_invoice["total"] == 118
            assert edited_invoice["validation"] == []
            assert edited_invoice["status"] == "Needs review"
            assert edited_invoice["clerk_decision"] is None

            decision_response = client.post(
                f"/api/invoices/{first_result['invoice']['id']}/decision",
                json={"decision": "approved", "note": ""},
            )
            assert decision_response.status_code == 200
            assert decision_response.json()["status"] == "Verified"
            assert decision_response.json()["clerk_decision"] == "approved"

            duplicate_response = client.post(
                "/api/invoices/upload",
                files={"file": ("batch.pdf", b"pdf fixture", "application/pdf")},
            )
            assert duplicate_response.status_code == 200
            assert duplicate_response.json()["duplicate_upload"] is True
            assert len(duplicate_response.json()["invoices"]) == 2
    finally:
        main.app.dependency_overrides.pop(get_db, None)
        test_engine.dispose()
