import logging
from pathlib import Path
import os
import shutil

import pytesseract
from PIL import Image
from pdf2image import convert_from_path
from dotenv import load_dotenv


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

load_dotenv()

logger = logging.getLogger("medikiosk.ocr")


class OcrError(RuntimeError):
    """OCR failed. The message is safe to log but is never shown to clients;
    details (paths, library errors) go to the server log only."""

TESSERACT_PATH = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")
POPPLER_PATH = os.getenv("POPPLER_PATH") or None

if TESSERACT_PATH:
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH


# ---------------------------------------------------------
# Image OCR
# ---------------------------------------------------------

def extract_text_from_image(
    file_path: str | Path,
) -> str:
    """
    Extract text from an image using Tesseract OCR.

    Supported:
    - PNG
    - JPG
    - JPEG
    """

    path = Path(file_path)

    if not path.exists():
        logger.error("Image OCR: file not found: %s", path)
        raise OcrError("Document not found.")

    try:
        if not TESSERACT_PATH and not shutil.which("tesseract"):
            raise RuntimeError("Tesseract was not found. Install Tesseract or set TESSERACT_CMD.")
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            text = pytesseract.image_to_string(image, lang="eng")

    except Exception as error:
        logger.exception("Image OCR failed for %s", path.name)
        raise OcrError("Image OCR failed.") from error

    return text.strip()


# ---------------------------------------------------------
# PDF OCR
# ---------------------------------------------------------

def extract_text_from_pdf(
    file_path: str | Path,
) -> str:
    """
    Extract text from a PDF.

    Each PDF page is converted into an image using
    Poppler and then processed with Tesseract.
    """

    path = Path(file_path)

    if not path.exists():
        logger.error("PDF OCR: file not found: %s", path)
        raise OcrError("Document not found.")

    try:
        if not TESSERACT_PATH and not shutil.which("tesseract"):
            raise RuntimeError("Tesseract was not found. Install Tesseract or set TESSERACT_CMD.")
        pages = convert_from_path(
            str(path),
            dpi=200,
            poppler_path=POPPLER_PATH,
        )

    except Exception as error:
        logger.exception("PDF conversion failed for %s", path.name)
        raise OcrError("PDF conversion failed.") from error

    extracted_pages: list[str] = []

    for page_number, page in enumerate(
        pages,
        start=1,
    ):
        try:
            text = pytesseract.image_to_string(
                page,
                lang="eng",
            ).strip()

            if text:
                extracted_pages.append(
                    f"--- Page {page_number} ---\n{text}"
                )

        except Exception as error:
            logger.exception("OCR failed on page %d of %s", page_number, path.name)
            raise OcrError("PDF page OCR failed.") from error

    return "\n\n".join(extracted_pages)


# ---------------------------------------------------------
# Automatic Document OCR
# ---------------------------------------------------------

def extract_text_from_document(
    file_path: str | Path,
) -> str:
    """
    Automatically select the correct OCR pipeline.

    The upload endpoint has already validated the real file type from the
    file's content and stored the file with a matching extension.
    This function is synchronous and CPU/IO heavy: call it through
    ``run_in_threadpool`` from async request handlers.
    """

    path = Path(file_path)

    if not path.exists():
        logger.error("OCR: file not found: %s", path)
        raise OcrError("Document not found.")

    extension = path.suffix.lower()

    if extension in {
        ".png",
        ".jpg",
        ".jpeg",
    }:
        return extract_text_from_image(path)

    if extension == ".pdf":
        return extract_text_from_pdf(path)

    raise OcrError("Unsupported document type.")