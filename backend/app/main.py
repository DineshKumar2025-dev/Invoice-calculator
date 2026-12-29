import hashlib
import json
import logging
import tempfile
import threading
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

import os
from dotenv import load_dotenv
load_dotenv()
from .database import (
    SUPABASE_CONFIGURED,
    fallback_engine,
    get_db,
    engine,
)
from .extraction import (
    DocumentExtractionError,
    convert_word_to_pdf,
    extract_invoice,
    extract_text,
    recover_missing_image_fields,
    split_invoice_sections,
)
from .models import Base, Invoice
from .schemas import InvoiceExtraction, InvoiceUpdate, LineItem
from .verification import validate_invoice

Base.metadata.create_all(bind=fallback_engine)
if not SUPABASE_CONFIGURED and engine is not fallback_engine:
    Base.metadata.create_all(bind=engine)


app = FastAPI(title="InvoiceGuard AI")

allowed_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv("FRONTEND_URL", "").split(",")
    if origin.strip()
]



app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_EXTENSIONS = {".pdf", ".doc", ".docx", ".jpg", ".jpeg", ".png"}
MAX_SIZE = 10 * 1024 * 1024
logger = logging.getLogger(__name__)
_pending_word_previews: set[str] = set()
_word_preview_errors: dict[str, str] = {}
_preview_state_lock = threading.Lock()


def pending_review_status(checks):
    if any(check["code"] == "potential_duplicate" for check in checks):
        return "Potential duplicate"
    return "Needs review"


def invoice_response(invoice: Invoice):
    with _preview_state_lock:
        preview_pending = invoice.source_file in _pending_word_previews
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
        "preview_pending": preview_pending,
        "file_hash": invoice.file_hash,
        "confidence": invoice.confidence,
        "clerk_decision": invoice.clerk_decision,
        "decision_note": invoice.decision_note,
        "created_at": invoice.created_at.isoformat() if invoice.created_at else None,
    }


def generate_word_preview(source_path: Path, preview_path: Path):
    temporary_path = None
    try:
        pdf_content = convert_word_to_pdf(str(source_path))
        with tempfile.NamedTemporaryFile(
            dir=UPLOAD_DIR,
            prefix=".word-preview-",
            suffix=".pdf",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(pdf_content)
        temporary_path.replace(preview_path)
    except DocumentExtractionError as error:
        with _preview_state_lock:
            _word_preview_errors[preview_path.name] = str(error)
    except Exception:
        logger.exception("Unexpected error while creating a Word document PDF preview.")
        with _preview_state_lock:
            _word_preview_errors[preview_path.name] = "Could not create the PDF preview. See the backend log."
    finally:
        for path in (temporary_path, source_path):
            if path and path.exists():
                try:
                    path.unlink()
                except OSError:
                    logger.exception("Could not remove temporary Word preview file %s.", path)
        with _preview_state_lock:
            _pending_word_previews.discard(preview_path.name)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/invoices/upload")
async def upload_invoice(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Supported files are PDF, DOC, DOCX, JPG and PNG.")

    content = await file.read()
    if not content:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(content) > MAX_SIZE:
        raise HTTPException(400, "File exceeds the 10 MB size limit.")

    file_hash = hashlib.sha256(content).hexdigest()
    existing_hashes = (
        db.query(Invoice)
        .filter(Invoice.file_hash == file_hash)
        .order_by(Invoice.id.asc())
        .all()
    )
    if existing_hashes:
        invoice_responses = [invoice_response(invoice) for invoice in existing_hashes]
        return {
            "invoice": invoice_responses[0],
            "invoices": invoice_responses,
            "duplicate_upload": True,
            "message": "This exact file was uploaded before.",
        }

    is_word_document = suffix in {".doc", ".docx"}
    source_path = None
    conversion_scheduled = False
    if is_word_document:
        with tempfile.NamedTemporaryFile(
            dir=UPLOAD_DIR,
            prefix=".word-upload-",
            suffix=suffix,
            delete=False,
        ) as source_file:
            source_path = Path(source_file.name)
            source_file.write(content)
        saved_path = UPLOAD_DIR / f"{file_hash}.pdf"
    else:
        saved_path = UPLOAD_DIR / f"{file_hash}{suffix}"
        saved_path.write_bytes(content)

    try:
        try:
            raw_text = extract_text(str(source_path if is_word_document else saved_path))
        except DocumentExtractionError as error:
            raise HTTPException(422, str(error)) from error
        invoice_sections = split_invoice_sections(raw_text)
        if not invoice_sections:
            raise HTTPException(422, "No readable invoice content was found in the document.")

        existing = db.query(Invoice).all()
        invoices = []
        for section in invoice_sections:
            extracted, confidence = extract_invoice(section)
            if suffix in {".jpg", ".jpeg", ".png"}:
                extracted, confidence = recover_missing_image_fields(
                    section,
                    str(saved_path),
                    extracted,
                    confidence,
                )
            checks, _ = validate_invoice(extracted, [*existing, *invoices])
            status = pending_review_status(checks)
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
                raw_text=section,
                confidence=confidence,
            )
            db.add(invoice)
            db.flush()
            invoices.append(invoice)

        db.commit()
        for invoice in invoices:
            db.refresh(invoice)

        if is_word_document:
            with _preview_state_lock:
                _word_preview_errors.pop(saved_path.name, None)
                _pending_word_previews.add(saved_path.name)
            background_tasks.add_task(generate_word_preview, source_path, saved_path)
            conversion_scheduled = True

        invoice_responses = [invoice_response(invoice) for invoice in invoices]
        return {
            "invoice": invoice_responses[0],
            "invoices": invoice_responses,
            "duplicate_upload": False,
        }
    finally:
        if source_path and not conversion_scheduled and source_path.exists():
            source_path.unlink()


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


@app.patch("/api/invoices/{invoice_id}")
def update_invoice(invoice_id: int, body: InvoiceUpdate, db: Session = Depends(get_db)):
    invoice = db.get(Invoice, invoice_id)
    if not invoice:
        raise HTTPException(404, "Invoice not found.")

    updates = body.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(400, "Provide at least one invoice field to update.")

    changed = False
    for field, value in updates.items():
        if isinstance(value, str):
            value = value.strip() or None
        if getattr(invoice, field) != value:
            setattr(invoice, field, value)
            changed = True

    if not changed:
        return invoice_response(invoice)

    existing = db.query(Invoice).filter(Invoice.id != invoice_id).all()
    line_items = [LineItem.model_validate(item) for item in json.loads(invoice.line_items or "[]")]
    extracted = InvoiceExtraction(
        vendor=invoice.vendor,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        due_date=invoice.due_date,
        line_items=line_items,
        subtotal=invoice.subtotal,
        tax=invoice.tax,
        total=invoice.total,
        currency=invoice.currency or "INR",
    )
    checks, _ = validate_invoice(extracted, existing)

    invoice.validation = json.dumps(checks)
    invoice.status = pending_review_status(checks)
    invoice.clerk_decision = None
    invoice.decision_note = None
    db.commit()
    db.refresh(invoice)
    return invoice_response(invoice)


@app.get("/api/invoices/{invoice_id}/file")
def get_invoice_file(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.get(Invoice, invoice_id)
    if not invoice:
        raise HTTPException(404, "Invoice not found.")
    path = UPLOAD_DIR / invoice.source_file
    if not path.exists():
        with _preview_state_lock:
            if path.name in _pending_word_previews:
                return JSONResponse(
                    status_code=202,
                    content={"detail": "Word document PDF preview is still being prepared."},
                    headers={"Retry-After": "1"},
                )
            preview_error = _word_preview_errors.get(path.name)
        if preview_error:
            raise HTTPException(422, preview_error)
        raise HTTPException(404, "Source file not found.")
    media_type = {
        ".pdf": "application/pdf",
        ".doc": "application/msword",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
    }.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(
        path,
        media_type=media_type,
        filename=path.name,
        content_disposition_type=(
            "attachment" if path.suffix.lower() in {".doc", ".docx"} else "inline"
        ),
    )


@app.get("/api/invoices/{invoice_id}/preview")
def get_invoice_preview(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.get(Invoice, invoice_id)
    if not invoice:
        raise HTTPException(404, "Invoice not found.")

    source_path = UPLOAD_DIR / invoice.source_file
    if not source_path.exists():
        raise HTTPException(404, "Source file not found.")
    if source_path.suffix.lower() not in {".doc", ".docx"}:
        raise HTTPException(415, "PDF previews are only generated for Word documents.")

    preview_path = source_path.with_name(f"{source_path.stem}.preview.pdf")
    if not preview_path.exists():
        try:
            pdf_content = convert_word_to_pdf(str(source_path))
        except DocumentExtractionError as error:
            raise HTTPException(422, str(error)) from error

        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=UPLOAD_DIR,
                prefix=".word-preview-",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                temporary_file.write(pdf_content)
            temporary_path.replace(preview_path)
        finally:
            if temporary_path and temporary_path.exists():
                temporary_path.unlink()

    return FileResponse(
        preview_path,
        media_type="application/pdf",
        filename=f"{source_path.stem}.pdf",
        content_disposition_type="inline",
    )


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
