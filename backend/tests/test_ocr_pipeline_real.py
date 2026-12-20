"""Real Tesseract/Poppler run: image and multi-page PDF -> OCR text -> structured extraction -> follow-ups.

Skipped automatically when Tesseract is not installed.
"""

import shutil
import tempfile
import unittest
from pathlib import Path

from support import PortalTestCase  # noqa: F401

from app.services.extraction_service import extract_structured
from app.services.followup_service import build_followups

LINES = ["City Care Hospital", "Patient Name: Ramesh Patil", "Date: 12/03/2024",
         "1. Tab. Metformin 500 mg twice daily for 30 days", "2. Tab. Amlodipine 5 mg once daily"]


def _render(lines, size=(1400, 600)):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
    except OSError:
        font = ImageFont.load_default()
    for i, line in enumerate(lines):
        draw.text((40, 30 + i * 70), line, fill="black", font=font)
    return image


@unittest.skipUnless(shutil.which("tesseract"), "Tesseract not installed")
class RealOcrTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_png_through_to_followups(self):
        from app.services.ocr_service import extract_text_from_document

        path = self.tmp / "rx.png"
        _render(LINES).save(path)
        text = extract_text_from_document(path)
        e = extract_structured(text, "Prescription")
        names = [m["name"]["value"] for m in e["medications"]]
        self.assertIn("Metformin", names)
        amlodipine = next(m for m in e["medications"] if m["name"]["value"] == "Amlodipine")
        self.assertEqual(amlodipine["duration"]["status"], "missing")
        ids = [q["id"] for q in build_followups(e, "English")]
        self.assertTrue(any(i.endswith(".duration") for i in ids))

    @unittest.skipUnless(shutil.which("pdftoppm"), "Poppler not installed")
    def test_multipage_pdf(self):
        from app.services.ocr_service import extract_text_from_document

        path = self.tmp / "rx.pdf"
        _render(LINES[:3]).save(path, "PDF", save_all=True, append_images=[_render(LINES[3:])])
        text = extract_text_from_document(path)
        self.assertIn("--- Page 2 ---", text)
        names = [m["name"]["value"] for m in extract_structured(text)["medications"]]
        self.assertIn("Metformin", names)

    def test_blank_image_yields_unreadable_result_not_invented_values(self):
        from app.services.ocr_service import extract_text_from_document

        path = self.tmp / "blank.png"
        _render([]).save(path)
        e = extract_structured(extract_text_from_document(path))
        self.assertEqual((e["medications"], e["lab_results"]), ([], []))

    def test_corrupt_file_raises_ocr_error(self):
        from app.services.ocr_service import OcrError, extract_text_from_document

        path = self.tmp / "bad.png"
        path.write_bytes(b"not an image")
        with self.assertRaises(OcrError):
            extract_text_from_document(path)


if __name__ == "__main__":
    unittest.main()
