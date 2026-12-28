# InvoiceGuard AI

InvoiceGuard AI is a full-stack invoice extraction and verification application.
It combines OCR/PDF text extraction, optional Gemini structured extraction,
deterministic financial validation, duplicate detection, and clerk review.

## Stack

- React + Vite
- FastAPI
- Supabase PostgreSQL with a local SQLite fallback
- PyMuPDF
- Tesseract OCR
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

Set `GEMINI_API_KEY` in `backend/.env` to enable AI extraction. Without a key,
the app uses conservative local parsing and remains usable.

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
- `POST /api/invoices/{id}/decision`
- `GET /api/health`
