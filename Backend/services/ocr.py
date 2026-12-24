"""
Image preprocessing (OpenCV / Pillow) and Tesseract OCR service.

Important notes:
- OCR confidence is kept completely separate from classification confidence,
  similarity score, and verification confidence.
- OCR output alone is NEVER proof of document authenticity.
- Concurrency guarantee: save_ocr_result_atomic() locks the parent documents row
  with SELECT ... FOR UPDATE, sets previous is_latest=FALSE, flushes, inserts the
  new OcrResult row with is_latest=TRUE, and commits inside a single transaction.
- If Tesseract OCR or Poppler is not installed on the machine, OCR degrades
  gracefully by recording ocr_status='FAILED' with a clear message instead of
  fabricating text or crashing the API.
"""

from __future__ import annotations

import os
import re
import shutil
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import cv2
import numpy as np
import pytesseract
from pdf2image import convert_from_path
from PIL import Image
from sqlalchemy.orm import Session

from models import Document, OcrResult, utc_now
from utils.file_handler import BACKEND_DIR, get_processed_dir, resolve_stored_file_path


@dataclass
class OcrOutput:
    ocr_status: str  # COMPLETED, UNREADABLE, FAILED
    raw_text: str
    cleaned_text: str
    ocr_confidence: Decimal | None
    page_count: int
    processed_image_path: str | None
    processing_time_ms: int
    error_message: str | None = None


def configure_tesseract() -> str | None:
    """Configure pytesseract binary path from TESSERACT_CMD env var or PATH."""
    configured = os.getenv("TESSERACT_CMD", "").strip()
    if configured:
        pytesseract.pytesseract.tesseract_cmd = configured
        return configured if Path(configured).is_file() else None
    found = shutil.which("tesseract")
    if found:
        pytesseract.pytesseract.tesseract_cmd = found
        return found
    return None


def get_poppler_path() -> str | None:
    """Return configured POPPLER_PATH if valid, otherwise check system PATH."""
    configured = os.getenv("POPPLER_PATH", "").strip()
    if configured and Path(configured).is_dir():
        return configured
    return None


def is_poppler_available() -> bool:
    configured = get_poppler_path()
    if configured:
        return (Path(configured) / "pdftoppm.exe").is_file() or (
            Path(configured) / "pdftoppm"
        ).is_file()
    return shutil.which("pdftoppm") is not None


def clean_ocr_text(raw_text: str) -> str:
    """Normalize whitespace and drop repeated blank lines without altering meaning."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    lines = [line for line in lines if line]
    return "\n".join(lines)


def preprocess_image_for_ocr(image: Image.Image) -> np.ndarray:
    """
    Beginner-friendly OpenCV preprocessing pipeline:
    1. Convert PIL image to BGR/grayscale NumPy array.
    2. Upscale small images so Tesseract reads small text better.
    3. Denoise lightly with median blur.
    4. Apply adaptive Gaussian thresholding for uneven lighting/shadows.
    """
    rgb = np.array(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    height, width = gray.shape[:2]
    if max(height, width) < 1400:
        scale = 1400 / max(height, width)
        gray = cv2.resize(
            gray,
            (int(width * scale), int(height * scale)),
            interpolation=cv2.INTER_CUBIC,
        )

    denoised = cv2.medianBlur(gray, 3)
    thresh = cv2.adaptiveThreshold(
        denoised,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )
    return thresh


def _ocr_single_image(img_array: np.ndarray) -> tuple[str, list[float]]:
    """Run Tesseract on one preprocessed image and collect word-level confidences."""
    data = pytesseract.image_to_data(img_array, output_type=pytesseract.Output.DICT)
    words: list[str] = []
    confidences: list[float] = []
    n = len(data.get("text", []))
    for i in range(n):
        word = (data["text"][i] or "").strip()
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if word:
            words.append(word)
            if conf >= 0:
                confidences.append(conf)
    raw = pytesseract.image_to_string(img_array) or " ".join(words)
    return raw, confidences


def extract_text_from_document(file_path: str, file_extension: str) -> OcrOutput:
    """
    Load a document (PDF or image), preprocess with OpenCV, and run Tesseract OCR.
    Returns OcrOutput cleanly even if Tesseract or Poppler is missing.
    """
    started = time.perf_counter()
    resolved = resolve_stored_file_path(file_path)
    ext = file_extension.lower().lstrip(".")

    if not resolved.is_file():
        return OcrOutput(
            ocr_status="FAILED",
            raw_text="",
            cleaned_text="",
            ocr_confidence=None,
            page_count=1,
            processed_image_path=None,
            processing_time_ms=int((time.perf_counter() - started) * 1000),
            error_message="Stored document file was not found on disk.",
        )

    tesseract_bin = configure_tesseract()
    if tesseract_bin is None:
        return OcrOutput(
            ocr_status="FAILED",
            raw_text="",
            cleaned_text="",
            ocr_confidence=None,
            page_count=1,
            processed_image_path=None,
            processing_time_ms=int((time.perf_counter() - started) * 1000),
            error_message=(
                "Tesseract OCR executable is not installed or not configured. "
                "Install Tesseract OCR and add it to PATH or set TESSERACT_CMD in Backend/.env."
            ),
        )

    try:
        pages: list[Image.Image]
        if ext == "pdf":
            if not is_poppler_available():
                return OcrOutput(
                    ocr_status="FAILED",
                    raw_text="",
                    cleaned_text="",
                    ocr_confidence=None,
                    page_count=1,
                    processed_image_path=None,
                    processing_time_ms=int((time.perf_counter() - started) * 1000),
                    error_message=(
                        "Poppler (pdftoppm) is not installed or not configured for PDF OCR. "
                        "Install Poppler and add Library/bin to PATH or set POPPLER_PATH in Backend/.env."
                    ),
                )
            pages = convert_from_path(str(resolved), dpi=200, poppler_path=get_poppler_path())
        else:
            with Image.open(resolved) as img:
                pages = [img.copy()]

        all_text_parts: list[str] = []
        all_confidences: list[float] = []
        processed_rel_path: str | None = None
        processed_dir = get_processed_dir()

        for idx, page in enumerate(pages, start=1):
            processed_arr = preprocess_image_for_ocr(page)
            if idx == 1:
                out_name = f"{resolved.stem}_processed.png"
                out_file = processed_dir / out_name
                cv2.imwrite(str(out_file), processed_arr)
                try:
                    processed_rel_path = str(out_file.relative_to(BACKEND_DIR)).replace("\\", "/")
                except ValueError:
                    processed_rel_path = str(out_file)

            raw_page, page_confs = _ocr_single_image(processed_arr)
            if raw_page.strip():
                all_text_parts.append(raw_page.strip())
            all_confidences.extend(page_confs)

        combined_raw = "\n\n".join(all_text_parts)
        cleaned = clean_ocr_text(combined_raw)
        avg_conf = (
            Decimal(str(round(sum(all_confidences) / len(all_confidences), 2)))
            if all_confidences
            else None
        )

        low_threshold = float(os.getenv("OCR_LOW_CONFIDENCE_THRESHOLD", "60"))
        if not cleaned or (avg_conf is not None and float(avg_conf) < max(15.0, low_threshold / 3)):
            status_val = "UNREADABLE"
        else:
            status_val = "COMPLETED"

        return OcrOutput(
            ocr_status=status_val,
            raw_text=combined_raw,
            cleaned_text=cleaned,
            ocr_confidence=avg_conf,
            page_count=max(1, len(pages)),
            processed_image_path=processed_rel_path,
            processing_time_ms=int((time.perf_counter() - started) * 1000),
            error_message=None,
        )
    except Exception as exc:
        return OcrOutput(
            ocr_status="FAILED",
            raw_text="",
            cleaned_text="",
            ocr_confidence=None,
            page_count=1,
            processed_image_path=None,
            processing_time_ms=int((time.perf_counter() - started) * 1000),
            error_message=f"OCR processing error: {exc}",
        )


def save_ocr_result_atomic(
    db: Session,
    document_id: int,
    output: OcrOutput,
    *,
    engine_name: str = "tesseract",
) -> OcrResult:
    """
    Persist a new OCR result while preserving history and guaranteeing a single
    is_latest=TRUE row per document:
    1. Lock the parent documents row with SELECT ... FOR UPDATE.
    2. Flip existing is_latest=TRUE ocr_results rows to FALSE and flush.
    3. Insert the new ocr_results row with is_latest=TRUE.
    4. Update documents.ocr_status.
    5. Commit all changes atomically (rollback on any failure).
    """
    try:
        document = (
            db.query(Document)
            .filter(Document.id == document_id)
            .with_for_update()
            .first()
        )
        if document is None:
            raise ValueError(f"Document id={document_id} not found.")

        db.query(OcrResult).filter(
            OcrResult.document_id == document_id,
            OcrResult.is_latest.is_(True),
        ).update({"is_latest": False}, synchronize_session=False)
        db.flush()

        new_ocr = OcrResult(
            document_id=document_id,
            engine_name=engine_name,
            ocr_status=output.ocr_status,
            raw_text=output.raw_text,
            cleaned_text=output.cleaned_text,
            page_count=output.page_count,
            ocr_confidence=output.ocr_confidence,
            processed_image_path=output.processed_image_path,
            processing_time_ms=output.processing_time_ms,
            error_message=output.error_message,
            is_latest=True,
            processed_at=utc_now(),
        )
        db.add(new_ocr)
        document.ocr_status = output.ocr_status
        document.updated_at = utc_now()

        db.commit()
        db.refresh(new_ocr)
        return new_ocr
    except Exception:
        db.rollback()
        raise
