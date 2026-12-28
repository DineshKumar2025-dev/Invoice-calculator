import base64
import json
import logging
import mimetypes
import os
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

import fitz
import httpx

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from PIL import Image
from dotenv import load_dotenv
from google import genai
from .schemas import InvoiceExtraction, LineItem

load_dotenv()
logger = logging.getLogger(__name__)


def ocr_image(image):
    service_url = os.getenv("OCR_SERVICE_URL")
    if not service_url:
        raise DocumentExtractionError("Set OCR_SERVICE_URL to use the OCR worker.")
    service_token = os.getenv("OCR_SERVICE_TOKEN")
    if not service_token:
        raise DocumentExtractionError("Set OCR_SERVICE_TOKEN to authenticate with the OCR worker.")

    if isinstance(image, (str, Path)):
        image_path = Path(image)
        filename = image_path.name
        image_content = image_path.read_bytes()
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    elif isinstance(image, Image.Image):
        image_buffer = BytesIO()
        image.convert("RGB").save(image_buffer, format="PNG", optimize=True)
        filename = "page.png"
        image_content = image_buffer.getvalue()
        content_type = "image/png"
    else:
        raise DocumentExtractionError("OCR received an unsupported image input.")

    try:
        response = httpx.post(
            f"{service_url.rstrip('/')}/ocr",
            headers={"Authorization": f"Bearer {service_token}"},
            files={"file": (filename, image_content, content_type)},
            timeout=httpx.Timeout(90.0, connect=5.0),
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        if error.response.status_code in {401, 403}:
            detail = " Check OCR_SERVICE_TOKEN in the API and worker settings."
        else:
            detail = ""
        raise DocumentExtractionError(
            f"OCR worker returned HTTP {error.response.status_code}.{detail}"
        ) from error
    except httpx.RequestError as error:
        raise DocumentExtractionError(
            "Could not reach the OCR worker. Check OCR_SERVICE_URL and worker availability."
        ) from error

    try:
        result = response.json()
    except ValueError as error:
        raise DocumentExtractionError("OCR worker returned an invalid response.") from error
    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        raise DocumentExtractionError("OCR worker response did not contain recognized text.")
    return result["text"]


class DocumentExtractionError(Exception):
    pass


def _gemini_client():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise DocumentExtractionError("Set GEMINI_API_KEY to use Gemini document processing.")
    return genai.Client(api_key=api_key)


def _gemini_document_input(path: str) -> dict[str, str]:
    mime_type = {
        ".doc": "application/msword",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }.get(Path(path).suffix.lower())
    if not mime_type:
        raise DocumentExtractionError("Gemini text extraction supports DOC files only.")
    return {
        "type": "document",
        "data": base64.b64encode(Path(path).read_bytes()).decode("ascii"),
        "mime_type": mime_type,
    }


def _gemini_document_model() -> str:
    return os.getenv("GEMINI_DOCUMENT_MODEL", "gemini-helium")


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
    try:
        interaction = _gemini_client().interactions.create(
            model=_gemini_document_model(),
            input=[
                _gemini_document_input(path),
                {
                    "type": "text",
                    "text": (
                        "Extract all invoice text in reading order as plain text. Preserve "
                        "table rows and page boundaries where possible. Do not summarize."
                    ),
                },
            ],
        )
    except DocumentExtractionError:
        raise
    except Exception as error:
        raise DocumentExtractionError("Gemini could not extract text from this DOC file.") from error
    return (interaction.output_text or "").strip()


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


def recover_missing_image_fields(
    raw_text: str,
    image_path: str,
    invoice: InvoiceExtraction,
    confidence: float,
) -> tuple[InvoiceExtraction, float]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return invoice, confidence

    fields = (
        "vendor",
        "invoice_number",
        "invoice_date",
        "due_date",
        "line_items",
        "subtotal",
        "tax",
        "total",
    )
    missing_fields = []
    for field in fields:
        value = getattr(invoice, field)
        if value is None or value == "" or (field == "line_items" and not value):
            missing_fields.append(field)
    if not missing_fields:
        return invoice, confidence

    prompt = (
        "Read this invoice image and return valid JSON only, using these fields: "
        "vendor, invoice_number, invoice_date, due_date, line_items "
        "(description, quantity, unit_price, amount), subtotal, tax, total, currency. "
        f"Only recover these missing fields: {', '.join(missing_fields)}. "
        "Use null for anything that is not clearly visible. Do not infer or calculate values. "
        "Existing OCR text for context:\n" + raw_text
    )

    try:
        client = genai.Client(api_key=api_key)
        with Image.open(image_path) as image:
            response = client.models.generate_content(
                model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                contents=[prompt, image],
            )
        cleaned = response.text.strip().strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
        recovered = InvoiceExtraction.model_validate(json.loads(cleaned))
    except Exception:
        logger.warning("Gemini could not recover missing fields from the invoice image.", exc_info=True)
        return invoice, confidence

    recovered_fields = {}
    for field in missing_fields:
        value = getattr(recovered, field)
        if value:
            recovered_fields[field] = value
    if not recovered_fields:
        return invoice, confidence

    return invoice.model_copy(update=recovered_fields), max(confidence, 0.8)


def extract_invoice(raw_text: str) -> tuple[InvoiceExtraction, float]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return local_fallback(raw_text), 0.35

    try:
        client = genai.Client(api_key=api_key)
        prompt = (
            "Extract the invoice into valid JSON only. Use these fields: "
            "vendor, invoice_number, invoice_date, due_date, line_items "
            "(description, quantity, unit_price, amount), subtotal, tax, total, currency. "
            "Use null for unknown values. Do not include markdown.\n\n" + raw_text
        )
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=prompt,
        )
        cleaned = response.text.strip().strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
        data = json.loads(cleaned)
        return InvoiceExtraction.model_validate(data), 0.8
    except Exception:
        return local_fallback(raw_text), 0.35
