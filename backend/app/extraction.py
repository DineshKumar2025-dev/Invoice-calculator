import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile

import fitz
from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from PIL import Image
from dotenv import load_dotenv
import google.generativeai as genai
from rapidocr import RapidOCR
from .schemas import InvoiceExtraction, LineItem

load_dotenv()
ocr_engine = RapidOCR()


def ocr_image(image):
    result = ocr_engine(image)
    return "\n".join(result.txts or [])


class DocumentExtractionError(Exception):
    pass


def _libreoffice_converter() -> str | None:
    converter = shutil.which("soffice") or shutil.which("libreoffice")
    if converter:
        return converter

    for program_files in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if program_files:
            candidate = Path(program_files) / "LibreOffice" / "program" / "soffice.exe"
            if candidate.is_file():
                return str(candidate)
    return None


def convert_word_to_pdf(path: str) -> bytes:
    converter = _libreoffice_converter()
    if not converter:
        raise DocumentExtractionError(
            "Word document preview requires LibreOffice. Install it on the backend server."
        )

    with tempfile.TemporaryDirectory() as output_dir:
        try:
            subprocess.run(
                [converter, "--headless", "--convert-to", "pdf", "--outdir", output_dir, path],
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise DocumentExtractionError(
                "LibreOffice could not convert this Word document to PDF."
            ) from error

        converted_path = Path(output_dir) / f"{Path(path).stem}.pdf"
        if not converted_path.is_file():
            raise DocumentExtractionError("LibreOffice did not produce a PDF preview.")
        return converted_path.read_bytes()


def _extract_docx_text(path: str) -> str:
    try:
        document = Document(path)
    except (PackageNotFoundError, BadZipFile) as error:
        raise DocumentExtractionError("The uploaded DOCX file is invalid or unreadable.") from error

    text_parts = []
    for block in document.element.body.iterchildren():
        if isinstance(block, CT_P):
            paragraph = Paragraph(block, document)
            if block.xpath("./w:pPr/w:pageBreakBefore"):
                text_parts.append("\f")
            text_parts.append(paragraph.text)
            if block.xpath(".//w:br[@w:type='page']") or block.xpath(".//w:lastRenderedPageBreak"):
                text_parts.append("\f")
        elif isinstance(block, CT_Tbl):
            table = Table(block, document)
            for row in table.rows:
                text_parts.append(
                    "\n".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                )
    return "\n".join(text_parts).strip()


def _extract_legacy_doc_text(path: str) -> str:
    converter = _libreoffice_converter()
    if not converter:
        raise DocumentExtractionError(
            "Legacy .doc files require LibreOffice. Install it or save the document as .docx."
        )

    with tempfile.TemporaryDirectory() as output_dir:
        try:
            subprocess.run(
                [converter, "--headless", "--convert-to", "docx", "--outdir", output_dir, path],
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise DocumentExtractionError(
                "LibreOffice could not convert this .doc file. Try saving it as .docx."
            ) from error

        converted_path = Path(output_dir) / f"{Path(path).stem}.docx"
        if not converted_path.is_file():
            raise DocumentExtractionError(
                "LibreOffice did not produce a readable DOCX file. Try saving the document as .docx."
            )
        return _extract_docx_text(str(converted_path))


def extract_text(path: str) -> str:
    text_parts = []
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        with fitz.open(path) as document:
            for page in document:
                text = page.get_text()
                if text.strip():
                    text_parts.append(text)
                else:
                    pix = page.get_pixmap(dpi=300)
                    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    text_parts.append(ocr_image(image))
    elif suffix == ".docx":
        return _extract_docx_text(path)
    elif suffix == ".doc":
        return _extract_legacy_doc_text(path)
    else:
        text_parts.append(ocr_image(path))
    separator = "\n\f\n" if suffix == ".pdf" else "\n"
    return separator.join(text_parts).strip()


_INVOICE_NUMBER_LINE = re.compile(
    r"^\s*(?:tax\s+)?(?:invoice|inv\.?)\s*(?:number|no\.?|#)\s*[:#\-]?\s*"
    r"(?P<number>[A-Z0-9][A-Z0-9._/-]*)?\s*$",
    re.IGNORECASE,
)


def _invoice_number_at(lines: list[str], index: int) -> str | None:
    match = _INVOICE_NUMBER_LINE.match(lines[index])
    if not match:
        return None
    number = match.group("number")
    if not number:
        for candidate in lines[index + 1:index + 3]:
            candidate = candidate.strip()
            if not candidate:
                continue
            if re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]*", candidate, re.IGNORECASE):
                number = candidate
            break
    return number.casefold() if number else None


def split_invoice_sections(raw_text: str) -> list[str]:
    sections = []
    current_lines = []
    current_number = None

    for page in raw_text.split("\f"):
        page_lines = page.splitlines()
        page_markers = [
            number
            for index in range(len(page_lines))
            if (number := _invoice_number_at(page_lines, index))
        ]
        if current_number and page_markers and page_markers[0] != current_number and current_lines:
            section = "\n".join(current_lines).strip()
            if section:
                sections.append(section)
            current_lines = []
            current_number = None

        for line_index, line in enumerate(page_lines):
            number = _invoice_number_at(page_lines, line_index)
            if number and current_number and number != current_number and current_lines:
                section = "\n".join(current_lines).strip()
                if section:
                    sections.append(section)
                current_lines = []
                current_number = None
            current_lines.append(line)
            if number:
                current_number = number

    current_section = "\n".join(current_lines).strip()
    if current_section:
        sections.append(current_section)
    return sections


def local_fallback(raw_text: str) -> InvoiceExtraction:
    def find(pattern, default=None):
        match = re.search(pattern, raw_text, re.IGNORECASE)
        return match.group(1).strip() if match else default

    number = find(
        r"(?:invoice\s*(?:number|no\.?|#)|inv(?:voice)?\.?\s*(?:no\.?|#))"
        r"\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-\/]*)"
    )

    def find_money(label):
        lines = raw_text.splitlines()
        for index, line in enumerate(lines):
            match = re.search(rf"\b(?:{label})\b", line, re.IGNORECASE)
            if match:
                for candidate in [line[match.end():], *lines[index + 1:index + 3]]:
                    amounts = re.findall(
                        r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w.%])",
                        candidate,
                    )
                    if amounts:
                        return amounts[-1]
        return None

    subtotal = find_money(r"sub[\s-]*total")
    tax = find_money(r"tax|gst|vat")
    total = find_money(r"grand\s+total|invoice\s+total|amount\s+due|balance\s+due|total\s+due")
    if total is None:
        total = find_money(r"\btotal\b")

    date_pattern = (
        r"(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}"
        r"|\d{1,2}\s+[A-Za-z]+\s+\d{4})"
    )

    invoice_date = find(
        r"(?:invoice\s+date|date\s+of\s+invoice|issue(?:d)?\s+date)\s*[:\-]?\s*"
        + date_pattern
    )
    due_date = find(
        r"(?:due\s+date|payment\s+due)\s*[:\-]?\s*"
        + date_pattern
    )

    def parse_date(value):
        if not value:
            return None
        for date_format in (
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%m/%d/%Y",
            "%m-%d-%Y",
            "%d/%m/%y",
            "%d-%m-%y",
            "%d %B %Y",
            "%d %b %Y",
        ):
            try:
                return datetime.strptime(value, date_format).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return value

    line_item_pattern = re.compile(
        r"^\s*(?P<description>.+?)\s{2,}(?P<quantity>\d+(?:\.\d+)?)\s+"
        r"(?P<unit_price>\d[\d,]*(?:\.\d+)?)\s+"
        r"(?P<amount>\d[\d,]*(?:\.\d+)?)\s*$"
    )
    def numeric_value(value):
        match = re.fullmatch(r"\s*[^\d]*?(\d[\d,]*(?:\.\d+)?)\s*", value)
        return float(match.group(1).replace(",", "")) if match else None

    def clean_description(value):
        return value.replace("\ufffd", "-").strip()

    text_lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    line_items = []
    for index, line in enumerate(text_lines):
        match = line_item_pattern.match(line)
        if match:
            line_items.append(
                LineItem(
                    description=clean_description(match.group("description")),
                    quantity=float(match.group("quantity")),
                    unit_price=float(match.group("unit_price").replace(",", "")),
                    amount=float(match.group("amount").replace(",", "")),
                )
            )
            continue

        if index + 3 < len(text_lines):
            quantity, unit_price, amount = (
                numeric_value(value) for value in text_lines[index + 1:index + 4]
            )
            if quantity is not None and unit_price is not None and amount is not None:
                line_items.append(
                    LineItem(
                        description=clean_description(line),
                        quantity=quantity,
                        unit_price=unit_price,
                        amount=amount,
                    )
                )

    vendor = None
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    for line in lines[:8]:
        lowered = line.lower()
        if not any(word in lowered for word in ("invoice", "tax invoice", "bill to", "gst", "vat", "www.", "http")):
            if re.search(r"[A-Za-z]", line):
                vendor = re.sub(r"[\r\n]+", " ", line).strip(" .:-")
                break

    currency = "INR"
    if "$" in raw_text:
        currency = "USD"
    elif "£" in raw_text:
        currency = "GBP"
    elif "€" in raw_text:
        currency = "EUR"

    def money(value):
        return float(value.replace(",", "")) if value else None

    return InvoiceExtraction(
        vendor=vendor,
        invoice_number=number,
        invoice_date=parse_date(invoice_date),
        due_date=parse_date(due_date),
        line_items=line_items,
        subtotal=money(subtotal),
        tax=money(tax),
        total=money(total),
        currency=currency,
    )


def extract_invoice(raw_text: str) -> tuple[InvoiceExtraction, float]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return local_fallback(raw_text), 0.35

    try:
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(os.getenv("GEMINI_MODEL", "gemini-1.5-flash"))
        prompt = (
            "Extract the invoice into valid JSON only. Use these fields: "
            "vendor, invoice_number, invoice_date, due_date, line_items "
            "(description, quantity, unit_price, amount), subtotal, tax, total, currency. "
            "Use null for unknown values. Do not include markdown.\n\n" + raw_text
        )
        response = model.generate_content(prompt)
        cleaned = response.text.strip().strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
        import json
        data = json.loads(cleaned)
        return InvoiceExtraction.model_validate(data), 0.8
    except Exception:
        return local_fallback(raw_text), 0.35
