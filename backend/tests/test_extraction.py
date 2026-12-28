from pathlib import Path

import pytest
from docx import Document

from app.extraction import (
    DocumentExtractionError,
    convert_word_to_pdf,
    extract_text,
    local_fallback,
    ocr_image,
    split_invoice_sections,
)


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


def test_ocr_image_joins_rapidocr_recognized_lines(monkeypatch):
    class OCRResult:
        txts = ("First line", "Second line")

    monkeypatch.setattr("app.extraction.ocr_engine", lambda image: OCRResult())

    assert ocr_image("invoice.png") == "First line\nSecond line"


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


def test_legacy_doc_requires_libreoffice_or_libreoffice_binary(monkeypatch):
    monkeypatch.setattr("app.extraction._libreoffice_converter", lambda: None)

    with pytest.raises(DocumentExtractionError, match="require LibreOffice"):
        extract_text("legacy.doc")


def test_word_to_pdf_uses_libreoffice_and_reads_generated_preview(monkeypatch, tmp_path):
    source_path = tmp_path / "invoice.docx"
    source_path.write_bytes(b"word fixture")

    def fake_run(command, **_kwargs):
        output_dir = Path(command[command.index("--outdir") + 1])
        (output_dir / "invoice.pdf").write_bytes(b"%PDF-1.4 preview")

    monkeypatch.setattr("app.extraction._libreoffice_converter", lambda: "soffice")
    monkeypatch.setattr("app.extraction.subprocess.run", fake_run)

    assert convert_word_to_pdf(str(source_path)) == b"%PDF-1.4 preview"


def test_word_to_pdf_requires_libreoffice(monkeypatch):
    monkeypatch.setattr("app.extraction._libreoffice_converter", lambda: None)

    with pytest.raises(DocumentExtractionError, match="preview requires LibreOffice"):
        convert_word_to_pdf("invoice.docx")
