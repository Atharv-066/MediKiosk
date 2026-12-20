"""Upload validation, doctor-verification gating and patient-confirmed text (Phase 1 / 3)."""

import io
import json
import unittest

from PIL import Image

from support import DatabaseTestCase
from app.services.file_validation import UnsupportedFileError, sniff_file_type, validate_upload
from app.services import patient_record_service as records

MINIMAL_PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Count 0/Kids[]>>endobj\n"
    b"xref\n0 3\n0000000000 65535 f \ntrailer<</Size 3/Root 1 0 R>>\nstartxref\n9\n%%EOF\n"
)


def image_bytes(fmt, size=(24, 24)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, fmt)
    return buffer.getvalue()


class FileValidation(unittest.TestCase):
    def test_accepts_real_pdf_png_jpeg(self):
        self.assertEqual(validate_upload(MINIMAL_PDF).extension, ".pdf")
        self.assertEqual(validate_upload(image_bytes("PNG")).content_type, "image/png")
        self.assertEqual(validate_upload(image_bytes("JPEG")).extension, ".jpg")

    def test_type_comes_from_content_not_from_the_name(self):
        # A PNG is a PNG whatever it is called; a script is never accepted.
        self.assertEqual(sniff_file_type(image_bytes("PNG")).kind, "png")
        for payload in (b"<script>alert(1)</script>", b"MZ\x90\x00 fake exe", b"GIF89a....", b"PK\x03\x04 zip"):
            with self.assertRaises(UnsupportedFileError):
                validate_upload(payload)

    def test_malformed_files_are_rejected(self):
        png = image_bytes("PNG")
        for bad in (b"", b"x", png[:30], png[: len(png) // 2], b"%PDF-1.4 garbage with no end", b"\xff\xd8\xff\xe0 junk"):
            with self.assertRaises(UnsupportedFileError):
                validate_upload(bad)

    def test_oversized_image_dimensions_are_rejected(self):
        from app.services import file_validation as fv

        original = fv.MAX_IMAGE_PIXELS
        fv.MAX_IMAGE_PIXELS = 100
        try:
            with self.assertRaises(UnsupportedFileError):
                validate_upload(image_bytes("PNG", (50, 50)))
        finally:
            fv.MAX_IMAGE_PIXELS = original


class DocumentVerification(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.make_patient("PAT-1")
        records.add_document("PAT-1", {
            "document_id": "doc-1", "file_name": "rx.png", "stored_file": "uploads/medical_documents/doc-1.png",
            "content_type": "image/png", "file_size": 10, "document_type": "Prescription",
            "uploaded_at": "2026-01-01T00:00:00+00:00", "source": "patient", "ocr_status": "processing", "ocr_text": "",
        })

    def doc(self):
        return next(d for d in records.get_patient_record("PAT-1")["documents"] if d["document_id"] == "doc-1")

    def test_doctor_cannot_verify_before_ocr_completes(self):
        with self.assertRaises(records.DocumentNotReadyError):
            records.review_document("PAT-1", "doc-1", "DOC-001", True)
        self.assertFalse(self.doc()["verified"])

    def test_doctor_cannot_verify_before_patient_confirms(self):
        records.update_document_ocr("PAT-1", "doc-1", "Hb 7.0 g/dL", "completed")
        with self.assertRaises(records.DocumentNotReadyError):
            records.review_document("PAT-1", "doc-1", "DOC-001", True)
        # A reviewed-but-unconfirmed text is still not enough.
        records.review_patient_document("PAT-1", "doc-1", "Hb 7.0 g/dL", False)
        with self.assertRaises(records.DocumentNotReadyError):
            records.review_document("PAT-1", "doc-1", "DOC-001", True)

    def test_failed_ocr_blocks_verification_even_if_patient_typed_text(self):
        records.update_document_ocr("PAT-1", "doc-1", "", "failed", ocr_error="OCR_FAILED")
        records.review_patient_document("PAT-1", "doc-1", "typed by patient", True)
        with self.assertRaises(records.DocumentNotReadyError):
            records.review_document("PAT-1", "doc-1", "DOC-001", True)

    def test_verification_binds_to_patient_confirmed_text_and_raw_ocr_is_untouched(self):
        records.update_document_ocr("PAT-1", "doc-1", "Hb 17 g/dl RAW", "completed")
        records.review_patient_document("PAT-1", "doc-1", "Hb 11 g/dL corrected by patient", True)
        records.review_document("PAT-1", "doc-1", "DOC-001", True, notes="ok")
        d = self.doc()
        self.assertTrue(d["verified"])
        self.assertEqual(d["ocr_text"], "Hb 17 g/dl RAW")                      # raw OCR never modified
        self.assertEqual(d["patient_review_text"], "Hb 11 g/dL corrected by patient")
        self.assertEqual(d["doctor_review"]["reviewed_text_sha256"], records._text_digest("Hb 11 g/dL corrected by patient"))
        self.assertEqual(d["clinical_validation"]["validated_text"], "patient_confirmed")

    def test_changing_confirmed_text_clears_doctor_verification(self):
        records.update_document_ocr("PAT-1", "doc-1", "raw", "completed")
        records.review_patient_document("PAT-1", "doc-1", "version one", True)
        records.review_document("PAT-1", "doc-1", "DOC-001", True)
        records.review_patient_document("PAT-1", "doc-1", "version two", True)
        d = self.doc()
        self.assertFalse(d["verified"])
        self.assertTrue(d["doctor_review"]["stale"])

    def test_withdrawing_confirmation_clears_verification(self):
        records.update_document_ocr("PAT-1", "doc-1", "raw", "completed")
        records.review_patient_document("PAT-1", "doc-1", "text", True)
        records.review_document("PAT-1", "doc-1", "DOC-001", True)
        records.review_patient_document("PAT-1", "doc-1", "text", False)
        self.assertFalse(self.doc()["verified"])

    def test_unverify_is_always_allowed_and_unknown_document_returns_none(self):
        self.assertIsNotNone(records.review_document("PAT-1", "doc-1", "DOC-001", False))
        self.assertIsNone(records.review_document("PAT-1", "missing", "DOC-001", False))


if __name__ == "__main__":
    unittest.main()
