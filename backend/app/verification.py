from datetime import datetime
from typing import Iterable
from .schemas import InvoiceExtraction


def normalize(value):
    return "".join(ch.lower() for ch in (value or "") if ch.isalnum())


def validate_invoice(invoice: InvoiceExtraction, existing: Iterable) -> tuple[list[dict], str]:
    checks = []

    if not invoice.vendor:
        checks.append({"level": "warning", "code": "missing_vendor", "message": "Vendor is missing."})
    if not invoice.invoice_number:
        checks.append({"level": "warning", "code": "missing_invoice_number", "message": "Invoice number is missing."})
    if invoice.subtotal is None:
        checks.append({"level": "warning", "code": "missing_subtotal", "message": "Subtotal is missing."})
    if invoice.tax is None:
        checks.append({"level": "warning", "code": "missing_tax", "message": "Tax is missing."})
    if invoice.total is None:
        checks.append({"level": "warning", "code": "missing_total", "message": "Invoice total is missing."})
    if invoice.subtotal is not None and invoice.subtotal < 0:
        checks.append({"level": "danger", "code": "negative_subtotal", "message": "Subtotal cannot be negative."})
    if invoice.tax is not None and invoice.tax < 0:
        checks.append({"level": "danger", "code": "negative_tax", "message": "Tax cannot be negative."})
    if invoice.total is not None and invoice.total < 0:
        checks.append({"level": "danger", "code": "negative_total", "message": "Invoice total cannot be negative."})

    for field, label in (("invoice_date", "Invoice date"), ("due_date", "Due date")):
        value = getattr(invoice, field)
        if value:
            try:
                datetime.strptime(value, "%Y-%m-%d")
            except ValueError:
                checks.append({"level": "warning", "code": f"invalid_{field}", "message": f"{label} is not in YYYY-MM-DD format."})

    if invoice.invoice_date and invoice.due_date:
        try:
            invoice_date = datetime.strptime(invoice.invoice_date, "%Y-%m-%d").date()
            due_date = datetime.strptime(invoice.due_date, "%Y-%m-%d").date()
            if due_date < invoice_date:
                checks.append({"level": "warning", "code": "due_before_invoice", "message": "Due date is before the invoice date."})
        except ValueError:
            pass

    line_total = 0.0
    mismatch = False
    for item in invoice.line_items:
        if item.quantity < 0 or item.unit_price < 0 or item.amount < 0:
            checks.append({"level": "danger", "code": "negative_line_item", "message": "Line items cannot contain negative quantities or amounts."})
            mismatch = True
            break
        expected = round(item.quantity * item.unit_price, 2)
        if abs(expected - item.amount) > 0.01:
            mismatch = True
        line_total += item.amount
    if mismatch:
        checks.append({"level": "warning", "code": "line_item_mismatch", "message": "One or more line-item amounts do not match quantity × unit price."})
    if invoice.subtotal is not None and invoice.line_items:
        if abs(round(line_total, 2) - round(invoice.subtotal, 2)) > 0.01:
            checks.append({"level": "warning", "code": "subtotal_mismatch", "message": "Line-item sum does not match subtotal."})
    if invoice.subtotal is not None and invoice.tax is not None and invoice.total is not None:
        expected = round(invoice.subtotal + invoice.tax, 2)
        if abs(expected - round(invoice.total, 2)) > 0.01:
            checks.append({"level": "warning", "code": "total_mismatch", "message": f"Subtotal + tax is {expected:.2f}, but extracted total is {invoice.total:.2f}."})

    vendor_key = normalize(invoice.vendor)
    number_key = normalize(invoice.invoice_number)
    if vendor_key and number_key:
        for old in existing:
            if normalize(old.vendor) == vendor_key and normalize(old.invoice_number) == number_key:
                checks.append({"level": "danger", "code": "potential_duplicate", "message": f"Potential duplicate of invoice #{old.invoice_number} (invoice ID {old.id})."})
                break

    if any(check["level"] == "danger" for check in checks):
        status = "Potential duplicate"
    elif checks:
        status = "Needs review"
    else:
        status = "Verified"
    return checks, status
