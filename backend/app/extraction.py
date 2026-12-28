import os
import re
import fitz
import pytesseract
from PIL import Image
from dotenv import load_dotenv
import google.generativeai as genai
from .schemas import InvoiceExtraction

load_dotenv()


def extract_text(path: str) -> str:
    text_parts = []
    if path.lower().endswith(".pdf"):
        with fitz.open(path) as document:
            for page in document:
                text = page.get_text()
                if text.strip():
                    text_parts.append(text)
                else:
                    pix = page.get_pixmap(dpi=300)
                    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    text_parts.append(pytesseract.image_to_string(image))
    else:
        text_parts.append(pytesseract.image_to_string(Image.open(path)))
    return "\n".join(text_parts).strip()


def local_fallback(raw_text: str) -> InvoiceExtraction:
    def find(pattern, default=None):
        match = re.search(pattern, raw_text, re.IGNORECASE)
        return match.group(1).strip() if match else default

    number = find(
        r"(?:invoice\s*(?:number|no\.?|#)|inv(?:voice)?\.?\s*(?:no\.?|#))"
        r"\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-\/]*)"
    )

    def find_money(label):
        match = re.search(
            rf"{label}\s*[:\-]?\s*(?:[₹$£€]|INR|USD|GBP|EUR)?\s*([\d][\d,]*(?:\.\d+)?)",
            raw_text,
            re.IGNORECASE,
        )
        return match.group(1) if match else None

    subtotal = find_money(r"(?:sub[\s-]*total)")
    tax = find_money(r"(?:tax|gst|vat)")
    total = find_money(r"(?:grand\s+total|invoice\s+total|amount\s+due|balance\s+due)")
    if total is None:
        total = find_money(r"total")

    invoice_date = find(
        r"(?:invoice\s+date|date\s+of\s+invoice|issue(?:d)?\s+date)\s*[:\-]?\s*"
        r"(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})"
    )
    due_date = find(
        r"(?:due\s+date|payment\s+due)\s*[:\-]?\s*"
        r"(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})"
    )

    def parse_date(value):
        if not value:
            return None
        for date_format in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%m-%d-%Y", "%d/%m/%y", "%d-%m-%y"):
            try:
                return __import__("datetime").datetime.strptime(value, date_format).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return value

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
