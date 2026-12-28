from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from ocr_worker import main as ocr_worker


def _png_bytes():
    image = Image.new("RGB", (4, 4), "white")
    image_bytes = BytesIO()
    image.save(image_bytes, format="PNG")
    return image_bytes.getvalue()


def test_ocr_worker_requires_bearer_token(monkeypatch):
    monkeypatch.setenv("OCR_SERVICE_TOKEN", "worker-secret")
    client = TestClient(ocr_worker.app)

    response = client.post(
        "/ocr",
        files={"file": ("invoice.png", _png_bytes(), "image/png")},
    )

    assert response.status_code == 401


def test_ocr_worker_returns_recognized_text(monkeypatch):
    class OCRResult:
        txts = ("First line", "Second line")

    class FakeEngine:
        def __call__(self, image):
            assert image.mode == "RGB"
            return OCRResult()

    monkeypatch.setenv("OCR_SERVICE_TOKEN", "worker-secret")
    monkeypatch.setattr(ocr_worker, "_get_ocr_engine", lambda: FakeEngine())
    client = TestClient(ocr_worker.app)

    response = client.post(
        "/ocr",
        headers={"Authorization": "Bearer worker-secret"},
        files={"file": ("invoice.png", _png_bytes(), "image/png")},
    )

    assert response.status_code == 200
    assert response.json() == {"text": "First line\nSecond line"}


def test_ocr_worker_rejects_non_image_payload(monkeypatch):
    monkeypatch.setenv("OCR_SERVICE_TOKEN", "worker-secret")
    client = TestClient(ocr_worker.app)

    response = client.post(
        "/ocr",
        headers={"Authorization": "Bearer worker-secret"},
        files={"file": ("invoice.png", b"not an image", "image/png")},
    )

    assert response.status_code == 400
