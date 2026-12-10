"""
Unit Tests for Bulk Resume Upload and Batch Processing.

Verifies:
1. Multi-file upload across supported formats (PDF, DOCX, Images).
2. Independent parsing, text extraction, AI profile extraction, and keyword extraction.
3. Failure isolation: invalid/corrupted files do not prevent valid files from processing.
4. In-batch duplicate detection (duplicate filenames, duplicate emails).
5. Database duplicate detection (email or filename already present in DB).
6. Accurate batch summary metrics (total_files, successful, skipped, failed, duplicates_detected).
7. Database persistence with auto_save.
8. Multi-sheet Excel report generation (Extracted_Keywords_Report.xlsx) covering all files.
9. Isolated temporary SQLite database usage (zero modifications to production database).
"""

import unittest
import os
import sys
import io
import shutil
import tempfile
from pathlib import Path
import fitz  # PyMuPDF
import docx
from PIL import Image
import openpyxl

# Ensure project root is in sys.path
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from modules.database import DatabaseManager
from modules.resume_parser import ResumeParser, BatchResumeProcessor
from modules.ocr_processor import OCRProcessor
from modules.keyword_extractor import KeywordExtractor
from modules.ai_extractor import AIExtractor
from modules.report_generator import ReportGenerator


class TestBulkResumeUpload(unittest.TestCase):
    """Test suite for bulk resume uploading, batch processing, and reporting."""

    @classmethod
    def setUpClass(cls):
        # 1. Create completely isolated temporary directory and SQLite database
        cls._tmp_dir = tempfile.mkdtemp()
        cls._tmp_db = os.path.join(cls._tmp_dir, "test_bulk_upload.db")
        cls.db = DatabaseManager(db_path=cls._tmp_db)

        # 2. Initialize processing modules
        cls.ocr = OCRProcessor()
        cls.parser = ResumeParser(ocr_processor=cls.ocr)
        cls.keyword_ext = KeywordExtractor()
        cls.ai_ext = AIExtractor()
        cls.report_gen = ReportGenerator(db=cls.db)

        cls.batch_processor = BatchResumeProcessor(
            parser=cls.parser,
            ai_extractor=cls.ai_ext,
            keyword_extractor=cls.keyword_ext,
            db=cls.db,
        )

    @classmethod
    def tearDownClass(cls):
        # Cleanup temporary SQLite database and artifacts
        try:
            shutil.rmtree(cls._tmp_dir, ignore_errors=True)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Helper utilities to synthesize test files in-memory
    # ------------------------------------------------------------------
    @staticmethod
    def _create_sample_pdf(name: str, email: str, skills: list, experience_text: str = "", phone: str = "") -> bytes:
        if not phone:
            phone_suffix = abs(hash(name)) % 10000
            phone = f"+1 555-{phone_suffix:04d}"
        doc = fitz.open()
        page = doc.new_page()
        content = (
            f"{name}\n"
            f"Email: {email} | Phone: {phone} | Location: New York, NY\n"
            f"Professional Summary: Dedicated software engineer with experience in cloud architectures.\n"
            f"Skills: {', '.join(skills)}\n"
            f"Experience:\n"
            f"{experience_text or 'Senior Engineer at Tech Corp (2020 - 2024): Designed REST APIs and microservices.'}\n"
            f"Education: Bachelor of Science in Computer Science, University of Technology (2019)\n"
        )
        page.insert_text((50, 72), content, fontsize=11)
        pdf_bytes = doc.tobytes()
        doc.close()
        return pdf_bytes

    @staticmethod
    def _create_sample_docx(name: str, email: str, skills: list, phone: str = "") -> bytes:
        if not phone:
            phone_suffix = abs(hash(name)) % 10000
            phone = f"+1 555-{phone_suffix:04d}"
        doc = docx.Document()
        doc.add_heading(name, 0)
        doc.add_paragraph(f"Email: {email} | Phone: {phone} | Location: San Francisco, CA")
        doc.add_paragraph("Summary: Experienced DevOps professional with strong cloud infrastructure background.")
        doc.add_heading("Technical Skills", level=1)
        doc.add_paragraph(", ".join(skills))
        doc.add_heading("Work History", level=1)
        doc.add_paragraph("DevOps Engineer at CloudSoft (2021 - Present): Maintained Kubernetes clusters.")
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def _create_sample_image(format: str = "PNG") -> bytes:
        img = Image.new("RGB", (300, 100), color=(255, 255, 255))
        buf = io.BytesIO()
        img.save(buf, format=format)
        return buf.getvalue()

    # ------------------------------------------------------------------
    # Test 1: Multiple Valid Resumes (PDF & DOCX)
    # ------------------------------------------------------------------
    def test_multiple_valid_resumes(self):
        """Processes multiple valid PDF and DOCX files simultaneously."""
        pdf1 = self._create_sample_pdf("Elena Rostova", "elena.rostova@example.com", ["Python", "Docker", "PostgreSQL"])
        docx1 = self._create_sample_docx("Marcus Brody", "marcus.brody@example.com", ["Kubernetes", "AWS", "Terraform"])

        files = [
            ("elena_rostova_resume.pdf", pdf1),
            ("marcus_brody_resume.docx", docx1),
        ]

        batch_out = self.batch_processor.process_batch(files, auto_save=False)
        summary = batch_out["summary"]
        results = batch_out["results"]

        self.assertEqual(summary["total_files"], 2)
        self.assertEqual(summary["successful"], 2)
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(summary["skipped"], 0)
        self.assertEqual(summary["duplicates_detected"], 0)

        # Validate item 1
        r0 = results[0]
        self.assertEqual(r0["status"], "SUCCESS")
        self.assertEqual(r0["filename"], "elena_rostova_resume.pdf")
        self.assertIn("elena.rostova@example.com", r0["email"].lower())
        self.assertGreater(len(r0["skills_explicit"]) + len(r0["keywords"]), 0)

        # Validate item 2
        r1 = results[1]
        self.assertEqual(r1["status"], "SUCCESS")
        self.assertEqual(r1["filename"], "marcus_brody_resume.docx")
        self.assertIn("marcus.brody@example.com", r1["email"].lower())
        self.assertGreater(len(r1["skills_explicit"]) + len(r1["keywords"]), 0)

    # ------------------------------------------------------------------
    # Test 2: Mixed File Formats (PDF, DOCX, Image)
    # ------------------------------------------------------------------
    def test_mixed_file_formats(self):
        """Processes mixed file types including an image when OCR is unavailable."""
        pdf = self._create_sample_pdf("David Kim", "david.kim@example.com", ["Java", "Spring Boot"])
        docx_bytes = self._create_sample_docx("Sarah Jenkins", "sarah.j@example.com", ["React", "TypeScript"])
        png_bytes = self._create_sample_image("PNG")

        files = [
            ("david_kim.pdf", pdf),
            ("sarah_jenkins.docx", docx_bytes),
            ("scanned_receipt.png", png_bytes),
        ]

        batch_out = self.batch_processor.process_batch(files, auto_save=False)
        summary = batch_out["summary"]
        results = batch_out["results"]

        self.assertEqual(summary["total_files"], 3)
        self.assertEqual(summary["successful"], 2)

        # The image file should either be SKIPPED (OCR_UNAVAILABLE) or SUCCESS (if OCR were installed)
        img_result = next(r for r in results if r["filename"] == "scanned_receipt.png")
        if not self.ocr.is_available:
            self.assertEqual(img_result["status"], "SKIPPED")
            self.assertIn("OCR", img_result["error_message"].upper())
            self.assertEqual(summary["skipped"], 1)
        else:
            self.assertIn(img_result["status"], ["SUCCESS", "SKIPPED"])

    # ------------------------------------------------------------------
    # Test 3: Invalid and Corrupted Files Handling
    # ------------------------------------------------------------------
    def test_invalid_files(self):
        """Validates error isolation on corrupted, empty, and unsupported files."""
        corrupted_pdf = b"%PDF-1.4 header without any valid xref or body data 000000000000"
        corrupted_docx = b"PK\x03\x04This is not a real zip archive or docx document"
        empty_file = b""
        unsupported_file = b"echo 'hello world'"

        files = [
            ("corrupt_doc.pdf", corrupted_pdf),
            ("corrupt_doc.docx", corrupted_docx),
            ("empty_resume.pdf", empty_file),
            ("script_exploit.sh", unsupported_file),
        ]

        batch_out = self.batch_processor.process_batch(files, auto_save=False)
        summary = batch_out["summary"]
        results = batch_out["results"]

        self.assertEqual(summary["total_files"], 4)
        self.assertEqual(summary["successful"], 0)
        self.assertEqual(summary["failed"], 4)

        for r in results:
            self.assertEqual(r["status"], "FAILED")
            self.assertTrue(len(r["error_message"]) > 0)

    # ------------------------------------------------------------------
    # Test 4: In-Batch Duplicate Detection (Filename and Email)
    # ------------------------------------------------------------------
    def test_duplicate_files_in_batch(self):
        """Detects duplicate filenames and duplicate candidate emails in the same batch."""
        pdf1 = self._create_sample_pdf("Arthur Dent", "arthur.dent@galaxy.org", ["Python", "Flask"])
        pdf2_dup_email = self._create_sample_pdf("Arthur Dent Copy", "arthur.dent@galaxy.org", ["Python", "Django"])

        files = [
            ("arthur_dent.pdf", pdf1),
            ("arthur_dent.pdf", pdf1),             # Duplicate filename
            ("arthur_dent_v2.pdf", pdf2_dup_email), # Duplicate email
        ]

        batch_out = self.batch_processor.process_batch(files, auto_save=False)
        summary = batch_out["summary"]
        results = batch_out["results"]

        self.assertEqual(summary["total_files"], 3)
        self.assertEqual(summary["successful"], 1)
        self.assertEqual(summary["duplicates_detected"], 2)
        self.assertEqual(summary["skipped"], 2)

        # File 1: Success
        self.assertEqual(results[0]["status"], "SUCCESS")
        # File 2: In-batch duplicate filename
        self.assertEqual(results[1]["status"], "DUPLICATE")
        self.assertIn("Duplicate file", results[1]["error_message"])
        # File 3: In-batch duplicate email
        self.assertEqual(results[2]["status"], "DUPLICATE")
        self.assertIn("Candidate email", results[2]["error_message"])

    # ------------------------------------------------------------------
    # Test 5: Existing Candidate in Database Duplicate Detection
    # ------------------------------------------------------------------
    def test_duplicate_candidate_in_database(self):
        """Detects if candidate already exists in database and prevents silent overwrite."""
        # Pre-seed candidate in isolated DB
        cand_id = self.db.save_candidate({
            "candidate_id": "CAND_EXISTING_DB_TEST",
            "candidate_name": "Nadia Petrova",
            "email": "nadia.petrova@enterprise.org",
            "phone": "+1 555-4321",
            "skills_explicit": ["Golang", "Kubernetes"],
            "source_filename": "nadia_existing.pdf"
        })
        self.assertIsNotNone(cand_id)

        # Attempt to process a resume with the same email
        new_pdf = self._create_sample_pdf("Nadia Petrova", "nadia.petrova@enterprise.org", ["Golang", "AWS"])
        batch_out = self.batch_processor.process_batch([("new_nadia_upload.pdf", new_pdf)], auto_save=False)

        summary = batch_out["summary"]
        r = batch_out["results"][0]

        self.assertEqual(summary["total_files"], 1)
        self.assertEqual(summary["successful"], 0)
        self.assertEqual(summary["duplicates_detected"], 1)
        self.assertEqual(r["status"], "DUPLICATE")
        self.assertIn("already exists in database", r["error_message"])

    # ------------------------------------------------------------------
    # Test 6: Partial Batch Failures & Isolation
    # ------------------------------------------------------------------
    def test_partial_batch_failures_isolation(self):
        """Confirms that failed files do not halt or corrupt processing of valid files."""
        valid_pdf1 = self._create_sample_pdf("Victor Stone", "victor.stone@cyborg.net", ["C++", "Robotics"])
        valid_docx = self._create_sample_docx("Clark Kent", "clark.kent@dailyplanet.org", ["Journalism", "Research"])
        corrupted = b"Corrupted garbage data not a file"

        files = [
            ("victor_stone.pdf", valid_pdf1),
            ("corrupt_one.pdf", corrupted),
            ("clark_kent.docx", valid_docx),
            ("corrupt_two.docx", corrupted),
        ]

        batch_out = self.batch_processor.process_batch(files, auto_save=False)
        summary = batch_out["summary"]
        results = batch_out["results"]

        self.assertEqual(summary["total_files"], 4)
        self.assertEqual(summary["successful"], 2)
        self.assertEqual(summary["failed"], 2)

        # Check results in order
        self.assertEqual(results[0]["status"], "SUCCESS")
        self.assertEqual(results[0]["candidate_name"], "Victor Stone")
        self.assertEqual(results[1]["status"], "FAILED")
        self.assertEqual(results[2]["status"], "SUCCESS")
        self.assertEqual(results[2]["candidate_name"], "Clark Kent")
        self.assertEqual(results[3]["status"], "FAILED")

    # ------------------------------------------------------------------
    # Test 7: Database Storage with auto_save
    # ------------------------------------------------------------------
    def test_database_storage(self):
        """Validates that auto_save=True successfully persists candidates into SQLite."""
        pdf = self._create_sample_pdf("Rachel Green", "rachel.green@fashion.com", ["Marketing", "Merchandising"])
        files = [("rachel_green.pdf", pdf)]

        batch_out = self.batch_processor.process_batch(files, auto_save=True)
        r = batch_out["results"][0]

        self.assertEqual(r["status"], "SUCCESS")
        self.assertTrue(r.get("saved_to_db"))
        saved_id = r.get("candidate_id")
        self.assertIsNotNone(saved_id)

        # Verify record in isolated DB
        stored = self.db.get_candidate(saved_id)
        self.assertIsNotNone(stored)
        self.assertEqual(stored.get("candidate_name"), "Rachel Green")
        self.assertEqual(stored.get("email"), "rachel.green@fashion.com")
        self.assertIn("Marketing", stored.get("skills_explicit", []))

    # ------------------------------------------------------------------
    # Test 8: Batch Summary Metrics Verification
    # ------------------------------------------------------------------
    def test_batch_summary_metrics(self):
        """Verifies summary counters strictly match the itemized outcomes."""
        pdf_valid = self._create_sample_pdf("Diana Prince", "diana.prince@themyscira.gov", ["Leadership", "Strategy"])
        pdf_corrupt = b"not a valid pdf"
        image_bytes = self._create_sample_image("PNG")

        files = [
            ("diana_valid.pdf", pdf_valid),
            ("diana_valid.pdf", pdf_valid), # Duplicate filename -> DUPLICATE
            ("bad.pdf", pdf_corrupt),       # FAILED
            ("img.png", image_bytes),       # SKIPPED (assuming OCR unavailable) or SUCCESS
        ]

        batch_out = self.batch_processor.process_batch(files, auto_save=False)
        s = batch_out["summary"]

        self.assertEqual(s["total_files"], len(files))
        self.assertEqual(s["total_files"], s["successful"] + s["skipped"] + s["failed"])
        self.assertEqual(s["duplicates_detected"], 1)

    # ------------------------------------------------------------------
    # Test 9: Multi-Sheet Excel Export (Extracted_Keywords_Report.xlsx)
    # ------------------------------------------------------------------
    def test_excel_batch_export(self):
        """Verifies report generator creates valid multi-sheet Excel report covering all batch items."""
        pdf1 = self._create_sample_pdf("Bruce Wayne", "bruce.wayne@wayne.com", ["Python", "Cryptography", "Security"])
        corrupt = b"Corrupted data"

        files = [
            ("bruce_wayne.pdf", pdf1),
            ("broken_upload.docx", corrupt),
        ]

        batch_out = self.batch_processor.process_batch(files, auto_save=False)
        results = batch_out["results"]

        excel_bytes = self.report_gen.generate_keyword_excel(results)
        self.assertIsInstance(excel_bytes, bytes)
        self.assertGreater(len(excel_bytes), 1000)

        # Parse with openpyxl to verify worksheet structure
        wb = openpyxl.load_workbook(io.BytesIO(excel_bytes))
        self.assertIn("Candidate Keyword Summary", wb.sheetnames)
        self.assertIn("Detailed Keyword Extraction", wb.sheetnames)

        # Verify Sheet 1
        ws1 = wb["Candidate Keyword Summary"]
        headers = [cell.value for cell in ws1[2]]
        self.assertIn("Candidate ID", headers)
        self.assertIn("Candidate Name", headers)
        self.assertIn("Resume Filename", headers)
        self.assertIn("Extraction Status", headers)
        self.assertIn("Extraction Method", headers)
        self.assertIn("Error / Notes", headers)

        # We should have 2 candidate rows (rows 3 and 4)
        row3_vals = [cell.value for cell in ws1[3]]
        row4_vals = [cell.value for cell in ws1[4]]

        # One row is Bruce Wayne (SUCCESS), one row is broken_upload.docx (FAILED)
        row_texts = [str(r) for r in (row3_vals, row4_vals)]
        self.assertTrue(any("Bruce Wayne" in t for t in row_texts))
        self.assertTrue(any("broken_upload.docx" in t for t in row_texts))
        self.assertTrue(any("FAILED" in t for t in row_texts))


if __name__ == "__main__":
    unittest.main()
