import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .database import (
    SUPABASE_CONFIGURED,
    fallback_engine,
    get_db,
    engine,
)
from .extraction import extract_invoice, extract_text
from .models import Base, Invoice
from .verification import validate_invoice

Base.metadata.create_all(bind=fallback_engine)
if not SUPABASE_CONFIGURED and engine is not fallback_engine:
    Base.metadata.create_all(bind=engine)

app = FastAPI(title="InvoiceGuard AI")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_SIZE = 10 * 1024 * 1024


def invoice_response(invoice: Invoice):
    return {
        "id": invoice.id,
        "vendor": invoice.vendor,
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date,
        "due_date": invoice.due_date,
        "line_items": json.loads(invoice.line_items or "[]"),
        "subtotal": invoice.subtotal,
        "tax": invoice.tax,
        "total": invoice.total,
        "currency": invoice.currency,
        "validation": json.loads(invoice.validation or "[]"),
        "status": invoice.status,
        "source_file": invoice.source_file,
        "file_hash": invoice.file_hash,
        "confidence": invoice.confidence,
        "clerk_decision": invoice.clerk_decision,
        "decision_note": invoice.decision_note,
        "created_at": invoice.created_at.isoformat() if invoice.created_at else None,
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/invoices/upload")
async def upload_invoice(file: UploadFile = File(...), db: Session = Depends(get_db)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Only PDF, JPG and PNG files are supported.")

    content = await file.read()
    if not content:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(content) > MAX_SIZE:
        raise HTTPException(400, "File exceeds the 10 MB size limit.")

    file_hash = hashlib.sha256(content).hexdigest()
    existing_hash = db.query(Invoice).filter(Invoice.file_hash == file_hash).first()
    saved_path = UPLOAD_DIR / f"{file_hash}{suffix}"
    saved_path.write_bytes(content)

    if existing_hash:
        return {
            "invoice": invoice_response(existing_hash),
            "duplicate_upload": True,
            "message": "This exact file was uploaded before.",
        }

    raw_text = extract_text(str(saved_path))
    extracted, confidence = extract_invoice(raw_text)
    existing = db.query(Invoice).all()
    checks, status = validate_invoice(extracted, existing)

    if any(check["code"] == "potential_duplicate" for check in checks):
        status = "Potential duplicate"
    invoice = Invoice(
        vendor=extracted.vendor,
        invoice_number=extracted.invoice_number,
        invoice_date=extracted.invoice_date,
        due_date=extracted.due_date,
        subtotal=extracted.subtotal,
        tax=extracted.tax,
        total=extracted.total,
        currency=extracted.currency,
        line_items=json.dumps([item.model_dump() for item in extracted.line_items]),
        validation=json.dumps(checks),
        status=status,
        source_file=saved_path.name,
        file_hash=file_hash,
        raw_text=raw_text,
        confidence=confidence,
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)
    return {"invoice": invoice_response(invoice), "duplicate_upload": False}


@app.get("/api/invoices")
def list_invoices(status: str | None = None, search: str | None = None, db: Session = Depends(get_db)):
    query = db.query(Invoice)
    if status:
        query = query.filter(Invoice.status == status)
    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            (Invoice.vendor.ilike(term))
            | (Invoice.invoice_number.ilike(term))
            | (Invoice.clerk_decision.ilike(term))
        )
    invoices = query.order_by(Invoice.created_at.desc()).all()
    return [invoice_response(invoice) for invoice in invoices]


@app.get("/api/invoices/{invoice_id}")
def get_invoice(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.get(Invoice, invoice_id)
    if not invoice:
        raise HTTPException(404, "Invoice not found.")
    return invoice_response(invoice)


@app.get("/api/invoices/{invoice_id}/file")
def get_invoice_file(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.get(Invoice, invoice_id)
    if not invoice:
        raise HTTPException(404, "Invoice not found.")
    path = UPLOAD_DIR / invoice.source_file
    if not path.exists():
        raise HTTPException(404, "Source file not found.")
    media_type = "application/pdf" if path.suffix.lower() == ".pdf" else "image/png"
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        media_type = "image/jpeg"
    return FileResponse(path, media_type=media_type)


@app.post("/api/invoices/{invoice_id}/decision")
def decide(invoice_id: int, body: dict, db: Session = Depends(get_db)):
    invoice = db.get(Invoice, invoice_id)
    if not invoice:
        raise HTTPException(404, "Invoice not found.")
    decision = body.get("decision")
    if decision not in {"approved", "rejected", "needs_review"}:
        raise HTTPException(400, "Decision must be approved, rejected or needs_review.")
    checks = json.loads(invoice.validation or "[]")
    if decision == "approved" and any(check["level"] in {"warning", "danger"} for check in checks):
        raise HTTPException(400, "Approval requires all validation warnings and duplicates to be resolved.")
    invoice.clerk_decision = decision
    invoice.decision_note = body.get("note", "")
    invoice.status = {
        "approved": "Verified",
        "rejected": "Rejected",
        "needs_review": "Needs review",
    }[decision]
    db.commit()
    db.refresh(invoice)
    return invoice_response(invoice)
