# InvoiceGuard AI

InvoiceGuard AI is a full-stack invoice extraction and verification application.
It combines OCR/PDF text extraction, optional Gemini structured extraction,
deterministic financial validation, duplicate detection, and clerk review.

## Stack

- React + Vite
- FastAPI
- Supabase PostgreSQL with a local SQLite fallback
- PyMuPDF
- RapidOCR with ONNX Runtime for local CPU OCR
- Aspose.Words for local DOC/DOCX conversion and legacy DOC text extraction
- python-docx for Word documents
- Google Gemini (optional)

## Run locally

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

RapidOCR runs OCR locally; its model files may be downloaded on the first OCR
run. If `GEMINI_API_KEY` is set, extracted invoice text is sent to Google Gemini
for structured extraction. For image uploads, the image is also sent to Gemini
only when fields remain missing after OCR/text extraction. Leave the key empty
to keep extraction local; missing values can then be entered in Review.

Uploads may contain multiple invoices. The backend separates them when it finds
a different invoice number, keeps repeated pages with the same invoice number
together, and adds each invoice separately to the review queue. Every newly
extracted invoice stays pending until a clerk explicitly approves it; successful
automated checks do not approve invoices. The Review page provides previous and
next controls for invoices from a multi-invoice upload. Invoice extraction and
database saving finish before Word-to-PDF conversion starts in the background.
The original Word upload is kept only in a temporary file until extraction and
conversion finish; invoice records reference the resulting PDF stored in the
uploads folder. The review screen remains usable while the preview shows a
loading message. Aspose.Words performs conversion locally without LibreOffice
or Microsoft Word. Set `ASPOSE_WORDS_LICENSE_PATH` to a licensed Aspose.Words
license file for production use; the unlicensed evaluation mode can add a
watermark and limit document size.

To use Supabase, copy the PostgreSQL connection URI from your Supabase project's
database settings and put it in `SUPABASE_DB_URL` in `backend/.env`. Use the
database connection URI (not the Supabase API URL or anon key). The backend
creates the `invoices` table when it first connects. If Supabase is unavailable,
invoice requests use the local `backend/invoice_guard.db` SQLite database.
Requests that use SQLite are logged by the backend. Data saved to SQLite while
Supabase is unavailable is not automatically synchronized back to Supabase;
existing SQLite invoices are not automatically imported into Supabase either.

Keep `.env` private and never commit database credentials. `DATABASE_URL` is
also accepted as a legacy alternative to `SUPABASE_DB_URL`. To use a different
local fallback file, set `SQLITE_FALLBACK_URL` to a SQLite SQLAlchemy URL.

### Frontend

```powershell
cd frontend
npm install
copy .env.example .env
npm run dev
```

Set `VITE_API_URL` in `frontend/.env` to the backend base URL (default:
`http://localhost:8000`). Restart Vite after changing the value.

Open `http://localhost:5173`.

## API

- `POST /api/invoices/upload`
- `GET /api/invoices`
- `GET /api/invoices/{id}`
- `PATCH /api/invoices/{id}`
- `POST /api/invoices/{id}/decision`
- `GET /api/health`
