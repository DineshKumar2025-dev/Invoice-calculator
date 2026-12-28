from app.schemas import InvoiceExtraction, LineItem
from app.verification import validate_invoice


def test_clean_invoice_passes():
    invoice = InvoiceExtraction(
        vendor="ABC Suppliers",
        invoice_number="INV-001",
        invoice_date="2026-12-10",
        subtotal=5000,
        tax=900,
        total=5900,
        line_items=[LineItem(description="Office supplies", quantity=10, unit_price=500, amount=5000)],
    )
    checks, status = validate_invoice(invoice, [])
    assert checks == []
    assert status == "Verified"


def test_calculation_mismatch_is_flagged():
    invoice = InvoiceExtraction(vendor="ABC", invoice_number="INV-002", subtotal=12000, tax=1800, total=15000)
    checks, status = validate_invoice(invoice, [])
    assert any(check["code"] == "total_mismatch" for check in checks)
    assert status == "Needs review"


def test_duplicate_is_flagged():
    original = type("Original", (), {"id": 1, "vendor": "ABC Suppliers", "invoice_number": "INV-001"})()
    invoice = InvoiceExtraction(vendor="ABC Suppliers", invoice_number="INV-001")
    checks, status = validate_invoice(invoice, [original])
    assert any(check["code"] == "potential_duplicate" for check in checks)
    assert status == "Potential duplicate"


def test_due_date_before_invoice_is_flagged():
    invoice = InvoiceExtraction(
        vendor="ABC",
        invoice_number="INV-003",
        invoice_date="2026-12-20",
        due_date="2026-12-10",
        subtotal=100,
        tax=18,
        total=118,
    )
    checks, status = validate_invoice(invoice, [])
    assert any(check["code"] == "due_before_invoice" for check in checks)
    assert status == "Needs review"
