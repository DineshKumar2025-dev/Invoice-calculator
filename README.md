# InvoiceGuard AI

InvoiceGuard AI is a full-stack invoice extraction and verification application.
It combines OCR/PDF text extraction, optional Gemini structured extraction,
deterministic financial validation, duplicate detection, and clerk review.

## Stack

- React + Vite
- FastAPI
- Supabase PostgreSQL with a local SQLite fallback
- PyMuPDF
- Google Cloud Run OCR worker using RapidOCR and ONNX Runtime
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

Image uploads and scanned PDF pages are sent to the OCR worker configured
by `OCR_SERVICE_URL` and `OCR_SERVICE_TOKEN`. RapidOCR and ONNX Runtime are
installed only in `backend/ocr_worker`, keeping them out of the Vercel API
dependencies. If `GEMINI_API_KEY` is set, extracted invoice text is sent to
Google Gemini for structured extraction. For image uploads, the image is also
sent to Gemini only when fields remain missing after OCR/text extraction. Word
documents are kept in their original format and can be downloaded from Review.
DOCX text is extracted locally; legacy DOC extraction requires the Gemini API
key.

For local development, install the worker dependencies into the backend venv
and run it in a separate terminal:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r ocr_worker\requirements.txt
$env:OCR_SERVICE_TOKEN = "replace-with-a-local-random-token"
.\.venv\Scripts\python.exe -m uvicorn --app-dir ocr_worker main:app --reload --port 8081
```

Set `OCR_SERVICE_URL=http://127.0.0.1:8081` and the same token in
`backend/.env` for the API process. To deploy on Cloud Run, create an
Artifact Registry Docker repository and a Secret Manager secret for
`OCR_SERVICE_TOKEN`, then build and deploy the worker image:

```powershell
$REGION = "us-central1"
$PROJECT_ID = gcloud config get-value project
$IMAGE = "$REGION-docker.pkg.dev/$PROJECT_ID/invoiceguard/ocr-worker:latest"
gcloud artifacts repositories create invoiceguard --repository-format=docker --location=$REGION
gcloud builds submit --tag $IMAGE backend/ocr_worker
gcloud run deploy invoiceguard-ocr --image $IMAGE --region $REGION --allow-unauthenticated --memory 2Gi --cpu 2 --concurrency 1 --max 3 --set-secrets OCR_SERVICE_TOKEN=invoiceguard-ocr-token:latest
```

Grant the Cloud Run service identity access to the Secret Manager secret.
Then set `OCR_SERVICE_URL` to the deployed service URL and set the same token
in the Vercel backend environment. Cloud Run allows public invocation for the
Vercel-to-worker request, while the `/ocr` route requires the bearer token;
`/health` is available for service health checks.

Uploads may contain multiple invoices. The backend separates them when it finds
a different invoice number, keeps repeated pages with the same invoice number
together, and adds each invoice separately to the review queue. Every newly
extracted invoice stays pending until a clerk explicitly approves it; successful
automated checks do not approve invoices. The Review page provides previous and
next controls for invoices from a multi-invoice upload. Invoice extraction and
database saving finish while Word uploads are stored unchanged in the uploads
folder. Open a Word file by downloading it from the review dialog. No Word
preview conversion is performed.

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
