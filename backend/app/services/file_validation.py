"""Content-based validation of uploaded medical documents.

The filename extension and the client-supplied MIME type are never trusted.
The real type is determined from the file's leading bytes ("magic numbers"),
then confirmed by actually decoding images with Pillow and checking that PDFs
have a sane structure.
"""

import io
from dataclasses import dataclass

from PIL import Image, UnidentifiedImageError

# Refuse absurdly large images (decompression bombs) before OCR sees them.
MAX_IMAGE_PIXELS = 60_000_000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class UnsupportedFileError(ValueError):
    """The upload is not a valid PDF, PNG or JPEG."""


@dataclass(frozen=True)
class DetectedFile:
    kind: str          # "pdf" | "png" | "jpeg"
    extension: str     # canonical stored extension, e.g. ".jpg"
    content_type: str  # canonical MIME type


_PDF = DetectedFile("pdf", ".pdf", "application/pdf")
_PNG = DetectedFile("png", ".png", "image/png")
_JPEG = DetectedFile("jpeg", ".jpg", "image/jpeg")

SUPPORTED_FORMATS_MESSAGE = "Unsupported or damaged document. Supported formats: PDF, PNG, JPG, JPEG."


def sniff_file_type(data: bytes) -> DetectedFile | None:
    """Identify the format from leading bytes only."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return _PNG
    if data.startswith(b"\xff\xd8\xff"):
        return _JPEG
    if data[:1024].lstrip(b"\x00\t\n\r\x0c ").startswith(b"%PDF-"):
        return _PDF
    return None


def _validate_image(data: bytes, expected_format: str) -> None:
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != expected_format:
                raise UnsupportedFileError(SUPPORTED_FORMATS_MESSAGE)
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise UnsupportedFileError(SUPPORTED_FORMATS_MESSAGE)
            image.verify()
        # verify() does not decode pixel data; decode once to catch truncation.
        with Image.open(io.BytesIO(data)) as image:
            image.load()
    except UnsupportedFileError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise UnsupportedFileError(SUPPORTED_FORMATS_MESSAGE) from error


def _validate_pdf(data: bytes) -> None:
    # A complete PDF ends with an %%EOF marker (trailing whitespace allowed)
    # and contains a cross-reference/startxref section.
    tail = data[-2048:]
    if b"%%EOF" not in tail or b"startxref" not in data[-4096:]:
        raise UnsupportedFileError(SUPPORTED_FORMATS_MESSAGE)


def validate_upload(data: bytes) -> DetectedFile:
    """Return the detected file type or raise ``UnsupportedFileError``."""
    detected = sniff_file_type(data)
    if detected is None:
        raise UnsupportedFileError(SUPPORTED_FORMATS_MESSAGE)
    if detected is _PNG:
        _validate_image(data, "PNG")
    elif detected is _JPEG:
        _validate_image(data, "JPEG")
    else:
        _validate_pdf(data)
    return detected
