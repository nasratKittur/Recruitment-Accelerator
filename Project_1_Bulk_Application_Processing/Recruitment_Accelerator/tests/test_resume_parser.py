"""
Unit Tests for Resume Parser and OCR Processor.
Generates synthetic PDFs, DOCXs, images, scanned PDFs, corrupted files, and empty files.
Validates extraction accuracy, scanned-document detection, and graceful error handling.
"""

import unittest
import io
import os
from pathlib import Path
import fitz  # PyMuPDF
import docx
from PIL import Image, ImageDraw

from modules.resume_parser import ResumeParser
from modules.ocr_processor import OCRProcessor


class TestResumeParserAndOCR(unittest.TestCase):
    """Test suite covering multi-format resume parsing and OCR handling."""

    @classmethod
    def setUpClass(cls):
        cls.ocr_processor = OCRProcessor()
        cls.parser = ResumeParser(ocr_processor=cls.ocr_processor)

    # -------------------------------------------------------------
    # 1. Digital PDF Extraction Test
    # -------------------------------------------------------------
    def test_digital_pdf_extraction(self):
        """Tests text extraction from a well-formed digital PDF with PyMuPDF."""
        doc = fitz.open()
        page = doc.new_page()
        test_content = (
            "Alex Morgan - Senior Python Developer\n"
            "Email: alex.morgan@testdomain.org | Phone: +1 555-0199\n"
            "Skills: Python, FastAPI, Docker, Kubernetes, PostgreSQL\n"
            "Experience: 6 years developing cloud-native microservices."
        )
        page.insert_text((50, 72), test_content, fontsize=11)
        pdf_bytes = doc.tobytes()
        doc.close()

        result = self.parser.parse(pdf_bytes, filename="alex_morgan_resume.pdf")

        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["file_type"], "pdf")
        self.assertEqual(result["extraction_method"], "PYMUPDF")
        self.assertEqual(result["page_count"], 1)
        self.assertIn("Alex Morgan", result["extracted_text"])
        self.assertIn("FastAPI", result["extracted_text"])
        self.assertIn("Kubernetes", result["extracted_text"])
        self.assertGreater(result["character_count"], 100)
        self.assertGreater(result["word_count"], 15)

    # -------------------------------------------------------------
    # 2. DOCX Extraction Test
    # -------------------------------------------------------------
    def test_docx_extraction(self):
        """Tests text and table extraction from a Word document (.docx)."""
        doc = docx.Document()
        doc.add_heading("Sarah Jenkins - Lead Data Scientist", level=1)
        doc.add_paragraph("Summary: 7 years of experience in Machine Learning and NLP.")
        
        # Add table (often used for skill breakdown in CVs)
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Category"
        table.cell(0, 1).text = "Technologies"
        table.cell(1, 0).text = "Machine Learning"
        table.cell(1, 1).text = "PyTorch, Scikit-Learn, Transformers"

        docx_stream = io.BytesIO()
        doc.save(docx_stream)
        docx_bytes = docx_stream.getvalue()

        result = self.parser.parse(docx_bytes, filename="sarah_jenkins.docx")

        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["file_type"], "docx")
        self.assertEqual(result["extraction_method"], "PYTHON_DOCX")
        self.assertIn("Sarah Jenkins", result["extracted_text"])
        self.assertIn("PyTorch", result["extracted_text"])
        self.assertIn("Machine Learning", result["extracted_text"])
        self.assertGreater(result["word_count"], 10)

    # -------------------------------------------------------------
    # 3. Image OCR Handling (JPG and PNG)
    # -------------------------------------------------------------
    def test_image_ocr_handling(self):
        """
        Tests image resume handling.
        If Tesseract is installed, checks extraction.
        If Tesseract is unavailable, verifies actionable error message.
        """
        # Create a synthetic test image with text
        img = Image.new("RGB", (400, 150), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.text((20, 30), "Candidate: Jordan Lee", fill=(0, 0, 0))
        draw.text((20, 60), "Skill: Python, SQL, Git", fill=(0, 0, 0))

        # PNG Test
        png_stream = io.BytesIO()
        img.save(png_stream, format="PNG")
        png_result = self.parser.parse(png_stream.getvalue(), filename="resume_scan.png")

        # JPG Test
        jpg_stream = io.BytesIO()
        img.save(jpg_stream, format="JPEG")
        jpg_result = self.parser.parse(jpg_stream.getvalue(), filename="resume_scan.jpg")

        if self.ocr_processor.is_available:
            self.assertIn(png_result["status"], ["SUCCESS", "EMPTY_TEXT"])
            self.assertIn(jpg_result["status"], ["SUCCESS", "EMPTY_TEXT"])
        else:
            self.assertEqual(png_result["status"], "OCR_UNAVAILABLE")
            self.assertEqual(png_result["extraction_method"], "OCR_UNAVAILABLE")
            self.assertIn("Tesseract OCR executable was not detected", png_result["error_message"])
            self.assertEqual(jpg_result["status"], "OCR_UNAVAILABLE")
            self.assertIn("Tesseract OCR executable was not detected", jpg_result["error_message"])

    # -------------------------------------------------------------
    # 4. Scanned PDF Detection and Routing
    # -------------------------------------------------------------
    def test_scanned_pdf_detection(self):
        """
        Tests that PDFs with no selectable digital text are detected
        as scanned documents and routed to the OCR processor.
        """
        doc = fitz.open()
        page = doc.new_page()  # Page with no text (representing scanned image page)
        pdf_bytes = doc.tobytes()
        doc.close()

        result = self.parser.parse(pdf_bytes, filename="scanned_resume.pdf")

        # Scanned PDF must be detected and routed to OCR
        self.assertEqual(result["file_type"], "pdf")
        self.assertEqual(result["extraction_method"], "OCR_SCANNED_PDF")

        if self.ocr_processor.is_available:
            self.assertIn(result["status"], ["SUCCESS", "EMPTY_TEXT"])
        else:
            self.assertEqual(result["status"], "OCR_UNAVAILABLE")
            self.assertIn("Tesseract OCR executable was not detected", result["error_message"])

    # -------------------------------------------------------------
    # 5. Corrupted Files Handling
    # -------------------------------------------------------------
    def test_corrupted_pdf_handling(self):
        """Tests that corrupted PDF bytes do not crash the application."""
        corrupted_bytes = b"%PDF-1.4 \x00\xff invalid corrupted data content"
        result = self.parser.parse(corrupted_bytes, filename="corrupted_file.pdf")

        self.assertEqual(result["status"], "CORRUPTED")
        self.assertEqual(result["extracted_text"], "")
        self.assertIsNotNone(result["error_message"])

    def test_corrupted_docx_handling(self):
        """Tests that non-zip / corrupted docx bytes return a clear error."""
        corrupted_bytes = b"PK\x03\x04 fake corrupted docx archive"
        result = self.parser.parse(corrupted_bytes, filename="corrupted_doc.docx")

        self.assertEqual(result["status"], "CORRUPTED")
        self.assertEqual(result["extracted_text"], "")
        self.assertIsNotNone(result["error_message"])

    # -------------------------------------------------------------
    # 6. Empty Files Handling
    # -------------------------------------------------------------
    def test_empty_file_handling(self):
        """Tests that a 0-byte file is rejected during validation."""
        empty_bytes = b""
        result = self.parser.parse(empty_bytes, filename="empty_resume.pdf")

        self.assertEqual(result["status"], "EMPTY_TEXT")
        self.assertIn("empty", result["error_message"].lower())

    # -------------------------------------------------------------
    # 7. Unsupported File Formats
    # -------------------------------------------------------------
    def test_unsupported_file_extension(self):
        """Tests that unsupported file extensions are caught cleanly."""
        file_bytes = b"echo hello world"
        result = self.parser.parse(file_bytes, filename="script.sh")

        self.assertEqual(result["status"], "UNSUPPORTED_FORMAT")
        self.assertIn("Unsupported file extension", result["error_message"])

    # -------------------------------------------------------------
    # 8. Tesseract Availability Flag Accuracy
    # -------------------------------------------------------------
    def test_tesseract_detector_accuracy(self):
        """Verifies that OCR availability reflects reality without false claims."""
        self.assertIsInstance(self.ocr_processor.is_available, bool)
        if not self.ocr_processor.is_available:
            self.assertIsNone(self.ocr_processor.tesseract_cmd)


if __name__ == "__main__":
    unittest.main()
