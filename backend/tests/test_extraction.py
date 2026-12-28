from io import BytesIO

from docx import Document
from PIL import Image

from app.extraction import (
    extract_text,
    local_fallback,
    ocr_image,
    recover_missing_image_fields,
    split_invoice_sections,
)
from app.schemas import InvoiceExtraction


def test_local_fallback_extracts_text_dates_and_amounts_with_currency_glyphs():
    invoice = local_fallback(
        """
        NORTHSTAR OFFICE SUPPLIES
        Invoice number: NS-2026-1048
        Invoice date: 18 December 2026
        Due date: 17 January 2027
        Subtotal ■ 11,600.00
        GST (18%) ■ 2,088.00
        TOTAL DUE ■ 13,688.00
        """
    )

    assert invoice.invoice_date == "2026-12-18"
    assert invoice.due_date == "2027-01-17"
    assert invoice.subtotal == 11600
    assert invoice.tax == 2088
    assert invoice.total == 13688


def test_local_fallback_extracts_values_split_across_pdf_text_lines():
    invoice = local_fallback(
        """
        NORTHSTAR OFFICE SUPPLIES
        Invoice number: NS-2026-1048
        Invoice date: 18 December 2026
        Due date: 17 January 2027
        A4 copier paper \ufffd 5 reams per carton
        4
        1,250.00
        5,000.00
        Black toner cartridge
        2
        2,400.00
        4,800.00
        Desk organisers
        5
        360.00
        1,800.00
        Subtotal
        I 11,600.00
        GST (18%)
        I 2,088.00
        TOTAL DUE
        I 13,688.00
        """
    )

    assert invoice.subtotal == 11600
    assert invoice.tax == 2088
    assert invoice.total == 13688
    assert len(invoice.line_items) == 3
    assert invoice.line_items[0].description == "A4 copier paper - 5 reams per carton"


def test_local_fallback_extracts_line_items_from_text_rows():
    invoice = local_fallback(
        """
        NORTHSTAR OFFICE SUPPLIES
        A4 copier paper — 5 reams per carton       4 1,250.00 5,000.00
        Black toner cartridge                      2 2,400.00 4,800.00
        Desk organisers                            5   360.00 1,800.00
        """
    )

    assert [item.description for item in invoice.line_items] == [
        "A4 copier paper — 5 reams per carton",
        "Black toner cartridge",
        "Desk organisers",
    ]
    assert [(item.quantity, item.unit_price, item.amount) for item in invoice.line_items] == [
        (4, 1250, 5000),
        (2, 2400, 4800),
        (5, 360, 1800),
    ]


def test_ocr_image_sends_image_to_configured_worker(monkeypatch, tmp_path):
    image_path = tmp_path / "invoice.png"
    Image.new("RGB", (4, 4), "white").save(image_path)
    captured_request = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"text": "First line\nSecond line"}

    def fake_post(url, **kwargs):
        captured_request["url"] = url
        captured_request.update(kwargs)
        return FakeResponse()

    monkeypatch.setenv("OCR_SERVICE_URL", "https://ocr.example.test/")
    monkeypatch.setenv("OCR_SERVICE_TOKEN", "test-token")
    monkeypatch.setattr("app.extraction.httpx.post", fake_post)

    assert ocr_image(image_path) == "First line\nSecond line"
    assert captured_request["url"] == "https://ocr.example.test/ocr"
    assert captured_request["headers"]["Authorization"] == "Bearer test-token"
    filename, content, content_type = captured_request["files"]["file"]
    assert filename == "invoice.png"
    assert content_type == "image/png"
    assert Image.open(BytesIO(content)).size == (4, 4)


def test_gemini_image_recovery_fills_only_missing_invoice_fields(monkeypatch, tmp_path):
    image_path = tmp_path / "invoice.png"
    Image.new("RGB", (4, 4), "white").save(image_path)
    requested_prompts = []

    class FakeResponse:
        text = (
            '{"vendor":"Gemini Vendor","invoice_number":"G-100",'
            '"invoice_date":"2026-12-01","subtotal":90,"tax":10,"total":100}'
        )

    class FakeModels:
        def generate_content(self, **kwargs):
            requested_prompts.append(kwargs["contents"][0])
            assert isinstance(kwargs["contents"][1], Image.Image)
            return FakeResponse()

    class FakeClient:
        models = FakeModels()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr("app.extraction.genai.Client", lambda **_: FakeClient())
    invoice = InvoiceExtraction(vendor="OCR Vendor", total=120)

    recovered, confidence = recover_missing_image_fields(
        "Invoice number: unreadable",
        str(image_path),
        invoice,
        0.35,
    )

    assert recovered.vendor == "OCR Vendor"
    assert recovered.invoice_number == "G-100"
    assert recovered.subtotal == 90
    assert recovered.total == 120
    assert confidence == 0.8
    assert "invoice_number" in requested_prompts[0]
    assert "vendor" not in requested_prompts[0].split("Only recover these missing fields: ", 1)[1]


def test_gemini_image_recovery_is_skipped_without_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    invoice = InvoiceExtraction(vendor="OCR Vendor")

    recovered, confidence = recover_missing_image_fields(
        "OCR text",
        "not-an-image.png",
        invoice,
        0.35,
    )

    assert recovered is invoice
    assert confidence == 0.35


def test_splits_new_invoice_numbers_but_keeps_continuation_pages_together():
    text = (
        "NORTHSTAR OFFICE SUPPLIES\nInvoice number\nNS-1048\nFirst page\n"
        "\fSecond page\nInvoice number\nNS-1048\nMore items\n"
        "\fOTHER SUPPLIES\nInvoice number\nOS-2041\nSecond invoice\n"
    )

    sections = split_invoice_sections(text)

    assert len(sections) == 2
    assert "Second page" in sections[0]
    assert "NORTHSTAR OFFICE SUPPLIES" not in sections[1]
    assert sections[1].startswith("OTHER SUPPLIES")


def test_docx_text_preserves_invoice_content_and_page_breaks(tmp_path):
    path = tmp_path / "batch.docx"
    document = Document()
    document.add_paragraph("NORTHSTAR OFFICE SUPPLIES")
    document.add_paragraph("Invoice number: NS-1048")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Subtotal"
    table.cell(0, 1).text = "11,600.00"
    document.add_page_break()
    document.add_paragraph("OTHER SUPPLIES")
    document.add_paragraph("Invoice number: OS-2041")
    document.save(path)

    sections = split_invoice_sections(extract_text(str(path)))

    assert len(sections) == 2
    assert "Subtotal" in sections[0]
    assert sections[1].startswith("OTHER SUPPLIES")


def test_legacy_doc_text_is_extracted_with_gemini(monkeypatch, tmp_path):
    legacy_path = tmp_path / "legacy.doc"
    legacy_path.write_bytes(b"legacy Word document")
    requested = {}

    class FakeInteraction:
        output_text = "Vendor: Northstar Supplies\nInvoice number: NS-1048"

    class FakeInteractions:
        def create(self, **kwargs):
            requested.update(kwargs)
            return FakeInteraction()

    class FakeClient:
        interactions = FakeInteractions()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr("app.extraction.genai.Client", lambda **_: FakeClient())

    text = extract_text(str(legacy_path))

    assert "Vendor: Northstar Supplies" in text
    assert "Invoice number: NS-1048" in text
    assert requested["input"][0]["mime_type"] == "application/msword"
