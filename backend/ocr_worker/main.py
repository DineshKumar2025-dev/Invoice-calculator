import hmac
import os
from io import BytesIO

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

app = FastAPI(title="InvoiceGuard OCR Worker")
ocr_engine = None
MAX_IMAGE_SIZE = 30 * 1024 * 1024


def _get_ocr_engine():
    global ocr_engine
    if ocr_engine is None:
        from rapidocr import RapidOCR

        ocr_engine = RapidOCR()
    return ocr_engine


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ocr")
async def recognize_image(
    file: UploadFile = File(...),
    authorization: str | None = Header(default=None),
):
    expected_token = os.getenv("OCR_SERVICE_TOKEN")
    if not expected_token:
        raise HTTPException(503, "OCR worker authentication is not configured.")
    scheme, _, provided_token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(provided_token, expected_token):
        raise HTTPException(401, "Invalid OCR worker credentials.")

    image_content = await file.read(MAX_IMAGE_SIZE + 1)
    if len(image_content) > MAX_IMAGE_SIZE:
        raise HTTPException(413, "Image exceeds the OCR worker size limit.")

    try:
        with Image.open(BytesIO(image_content)) as image:
            result = _get_ocr_engine()(image.convert("RGB"))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise HTTPException(400, "Uploaded file is not a readable image.") from error

    return {"text": "\n".join(result.txts or [])}
