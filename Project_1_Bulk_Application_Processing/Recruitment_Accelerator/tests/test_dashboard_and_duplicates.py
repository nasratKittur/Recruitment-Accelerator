"""
Unit Tests for Dashboard Metrics and Duplicate Candidate Detection.

Verifies:
1. Accurate unique candidate counts (deduplicating by normalized email / identity).
2. Test-record separation where classification exists.
3. Accurate batch counts and status tracking.
4. Accurate processing event counts (applications table evaluation events).
5. Exact duplicate file detection via SHA-256 hash.
6. In-batch duplicate detection (filenames, emails, phones).
7. Existing candidate email matching with case and whitespace normalization.
8. Phone number matching after normalization (handling international prefix, formatting, and filtering dummy numbers).
9. Name-based warning without automatic merging (NEEDS_REVIEW status).
10. Explicit recruiter update of existing candidate profile.
11. Candidate applying to multiple distinct jobs without blocking.
12. Strict isolation from production database (data/recruitment.db).
"""

import unittest
import os
import sys
import io
import shutil
import tempfile
import hashlib
from pathlib import Path

# Ensure project root is in sys.path
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import fitz  # PyMuPDF
import docx

from modules.database import DatabaseManager
from modules.resume_parser import ResumeParser, BatchResumeProcessor
from modules.ocr_processor import OCRProcessor
from modules.keyword_extractor import KeywordExtractor
from modules.ai_extractor import AIExtractor
from pages.dashboard import _is_test_candidate, _is_test_job
from utils.validators import normalize_email, normalize_phone, phones_match


class TestDashboardAndDuplicates(unittest.TestCase):
    """Test suite covering Dashboard metric accuracy and multi-layer duplicate detection."""

    @classmethod
    def setUpClass(cls):
        # 1. Isolated temporary database
        cls._tmp_dir = tempfile.mkdtemp()
        cls._tmp_db = os.path.join(cls._tmp_dir, "test_dash_dup.db")
        cls.db = DatabaseManager(db_path=cls._tmp_db)

        # 2. Processing modules
        cls.ocr = OCRProcessor()
        cls.parser = ResumeParser(ocr_processor=cls.ocr)
        cls.keyword_ext = KeywordExtractor()
        cls.ai_ext = AIExtractor()

        cls.batch_processor = BatchResumeProcessor(
            parser=cls.parser,
            ai_extractor=cls.ai_ext,
            keyword_extractor=cls.keyword_ext,
            db=cls.db,
        )

    @classmethod
    def tearDownClass(cls):
        try:
            shutil.rmtree(cls._tmp_dir, ignore_errors=True)
        except Exception:
            pass

    @staticmethod
    def _create_sample_pdf(name: str, email: str, phone: str = "", skills: list = None) -> bytes:
        skills = skills or ["Python", "SQL"]
        doc = fitz.open()
        page = doc.new_page()
        content = (
            f"{name}\n"
            f"Email: {email} | Phone: {phone or '+1 555-0199'} | Location: Seattle, WA\n"
            f"Summary: Software Engineer experienced in web development.\n"
            f"Skills: {', '.join(skills)}\n"
            f"Experience: Developer at TechCorp (2021 - 2024)\n"
        )
        page.insert_text((50, 72), content, fontsize=11)
        pdf_bytes = doc.tobytes()
        doc.close()
        return pdf_bytes

    # ------------------------------------------------------------------
    # 1. Unique Candidate Counts
    # ------------------------------------------------------------------
    def test_accurate_unique_candidate_counts(self):
        """Verifies candidate counts deduplicate identical emails and avoid double-counting."""
        # Insert 2 candidates with distinct emails and 1 candidate sharing the same email
        self.db.save_candidate({
            "candidate_id": "CAND_UNIQUE_1",
            "candidate_name": "Alice Smith",
            "email": "alice.smith@example.com",
            "phone": "+1 555-1111"
        })
        self.db.save_candidate({
            "candidate_id": "CAND_UNIQUE_2",
            "candidate_name": "Bob Jones",
            "email": "bob.jones@example.com",
            "phone": "+1 555-2222"
        })
        self.db.save_candidate({
            "candidate_id": "CAND_UNIQUE_1_DUP",
            "candidate_name": "Alice Smith Reupload",
            "email": "ALICE.SMITH@EXAMPLE.COM",  # Same email with uppercase
            "phone": "+1 555-1111"
        })

        metrics = self.db.get_dashboard_metrics()
        # Raw total records should count all 3 rows
        self.assertGreaterEqual(metrics["total_candidates"], 3)
        # Unique candidates must normalize and count Alice once, Bob once (at least 2 unique)
        self.assertLess(metrics["unique_candidates"], metrics["total_candidates"])

    # ------------------------------------------------------------------
    # 2. Test Record Separation
    # ------------------------------------------------------------------
    def test_test_record_separation(self):
        """Tests classification between automated test fixtures and recruiter records."""
        recruiter_cand = {
            "id": "CAND_20261119_120000_12345678",
            "name": "Sarah Connor",
            "email": "sarah.connor@cyberdyne.org"
        }
        test_cand_1 = {
            "id": "CAND_BULK_V1_81fc55",
            "name": "Dana Vance",
            "email": "dana.vance@synthetic.fake"
        }
        test_cand_2 = {
            "id": "CAND_COMM_67d962",
            "name": "Morgan Chase",
            "email": "morgan.chase@synthetic-test.fake"
        }
        test_cand_3 = {
            "id": "CAND_LIVE_0116ed",
            "name": "Jordan Real",
            "email": "jordan.real@legitimatecompany.org"
        }

        self.assertFalse(_is_test_candidate(recruiter_cand))
        self.assertTrue(_is_test_candidate(test_cand_1))
        self.assertTrue(_is_test_candidate(test_cand_2))
        self.assertTrue(_is_test_candidate(test_cand_3))

        recruiter_job = {"id": "JOB_20261119_120000_AABBCCDD", "title": "Lead Cloud Architect"}
        test_job = {"id": "JOB_BULK_TEST_81fc55", "title": "Full Stack Python Developer"}

        self.assertFalse(_is_test_job(recruiter_job))
        self.assertTrue(_is_test_job(test_job))

    # ------------------------------------------------------------------
    # 3. Accurate Batch Counts
    # ------------------------------------------------------------------
    def test_accurate_batch_counts(self):
        """Verifies processing_batches metrics reflect actual batch counts and statuses."""
        self.db.save_batch({
            "id": "BATCH_TEST_1",
            "total_records": 5,
            "successful_records": 5,
            "status": "COMPLETED"
        })
        self.db.save_batch({
            "id": "BATCH_TEST_2",
            "total_records": 3,
            "successful_records": 1,
            "failed_records": 2,
            "status": "COMPLETED_WITH_FAILURES"
        })

        metrics = self.db.get_dashboard_metrics()
        self.assertGreaterEqual(metrics["total_batches"], 2)
        self.assertGreaterEqual(metrics["successful_batches"], 1)

    # ------------------------------------------------------------------
    # 4. Accurate Processing Event Counts
    # ------------------------------------------------------------------
    def test_accurate_processing_event_counts(self):
        """Verifies application outcomes represent evaluation events, not candidate totals."""
        job_id = "JOB_EVENT_TEST"
        self.db.save_job({"id": job_id, "title": "Test Role"})

        # Pre-seed candidate records to satisfy foreign key constraints
        self.db.save_candidate({"candidate_id": "CAND_EVT_A", "candidate_name": "Event Candidate A"})
        self.db.save_candidate({"candidate_id": "CAND_EVT_B", "candidate_name": "Event Candidate B"})

        # Candidate A evaluated twice (e.g., initial match and retry)
        self.db.save_application({
            "id": "APP_EVT_1",
            "candidate_id": "CAND_EVT_A",
            "job_id": job_id,
            "processing_outcome": "SUCCESS",
            "recruiter_decision": "PENDING_REVIEW"
        })
        self.db.save_application({
            "id": "APP_EVT_2",
            "candidate_id": "CAND_EVT_A",
            "job_id": job_id,
            "processing_outcome": "SKIPPED",
            "recruiter_decision": "PENDING_REVIEW"
        })
        self.db.save_application({
            "id": "APP_EVT_3",
            "candidate_id": "CAND_EVT_B",
            "job_id": job_id,
            "processing_outcome": "SUCCESS",
            "recruiter_decision": "SELECTED_FOR_REVIEW"
        })

        metrics = self.db.get_dashboard_metrics()
        self.assertGreaterEqual(metrics["successful_applications"], 2)
        self.assertGreaterEqual(metrics["skipped_applications"], 1)
        self.assertGreaterEqual(metrics["selected_for_review"], 1)

    # ------------------------------------------------------------------
    # 5. Exact Duplicate File Detection (SHA-256)
    # ------------------------------------------------------------------
    def test_exact_duplicate_file_detection(self):
        """Detects identical file content even when filenames differ."""
        pdf_bytes = self._create_sample_pdf("Harry Potter", "harry.potter@hogwarts.edu")

        # Two files with DIFFERENT filenames but identical binary content
        files = [
            ("harry_potter_cv.pdf", pdf_bytes),
            ("potter_harry_final_v2.pdf", pdf_bytes),
        ]

        batch_out = self.batch_processor.process_batch(files, auto_save=False)
        summary = batch_out["summary"]
        results = batch_out["results"]

        self.assertEqual(summary["total_files"], 2)
        self.assertEqual(summary["successful"], 1)
        self.assertEqual(summary["duplicates_detected"], 1)
        self.assertEqual(results[1]["status"], "DUPLICATE")
        self.assertIn("duplicate file content", results[1]["duplicate_reason"].lower())

    # ------------------------------------------------------------------
    # 6. In-Batch Duplicate Filenames
    # ------------------------------------------------------------------
    def test_duplicate_files_within_batch(self):
        """Detects identical filenames uploaded in the same batch."""
        pdf1 = self._create_sample_pdf("Ron Weasley", "ron.weasley@hogwarts.edu")
        files = [
            ("ron_resume.pdf", pdf1),
            ("ron_resume.pdf", pdf1),
        ]

        batch_out = self.batch_processor.process_batch(files, auto_save=False)
        self.assertEqual(batch_out["summary"]["duplicates_detected"], 1)
        self.assertEqual(batch_out["results"][1]["status"], "DUPLICATE")

    # ------------------------------------------------------------------
    # 7. Existing Candidate Email Matching
    # ------------------------------------------------------------------
    def test_existing_candidate_email_matching(self):
        """Matches existing candidate by normalized email (trim + lowercase)."""
        # Pre-seed in DB
        self.db.save_candidate({
            "candidate_id": "CAND_HERMIONE_EXISTING",
            "candidate_name": "Hermione Granger",
            "email": "hermione@ministry.gov",
            "phone": "+1 555-8888"
        })

        # Process resume with mixed case and trailing spaces
        pdf = self._create_sample_pdf("Hermione Granger", "  HERMIONE@MINISTRY.GOV  ")
        batch_out = self.batch_processor.process_batch([("hermione_new.pdf", pdf)], auto_save=False)

        res = batch_out["results"][0]
        self.assertEqual(res["status"], "DUPLICATE")
        self.assertEqual(res["existing_candidate_id"], "CAND_HERMIONE_EXISTING")
        self.assertIn("already exists in database", res["duplicate_reason"])

    # ------------------------------------------------------------------
    # 8. Phone Number Matching After Normalization
    # ------------------------------------------------------------------
    def test_phone_number_matching_after_normalization(self):
        """Matches phone number across international formatting while ignoring dummy numbers."""
        self.db.save_candidate({
            "candidate_id": "CAND_NEVILLE_EXISTING",
            "candidate_name": "Neville Longbottom",
            "email": "neville@plants.org",
            "phone": "+1 (555) 345-6789"
        })

        # Match with dotted notation and no country code
        self.assertTrue(phones_match("+1 (555) 345-6789", "555.345.6789"))
        # Non-matching phone
        self.assertFalse(phones_match("+1 (555) 345-6789", "555.999.0000"))
        # Dummy numbers should not match
        self.assertFalse(phones_match("0000000000", "0000000000"))
        self.assertFalse(phones_match("123", "123"))

        # Test database phone lookup
        existing = self.db.find_existing_candidate(phone="555.345.6789")
        self.assertIsNotNone(existing)
        self.assertEqual(existing["id"], "CAND_NEVILLE_EXISTING")
        self.assertEqual(existing["_match_type"], "PHONE")

    # ------------------------------------------------------------------
    # 9. Name-Based Warning Without Automatic Merging
    # ------------------------------------------------------------------
    def test_name_based_warning_without_automatic_merging(self):
        """Ensures name match alone generates a review signal without merging or auto-rejecting."""
        self.db.save_candidate({
            "candidate_id": "CAND_GREGORY_EXISTING",
            "candidate_name": "Gregory House",
            "email": "house@princeton.org",
            "phone": "+1 555-111-2222"
        })

        # Different email and phone, same name
        pdf = self._create_sample_pdf("Gregory House", "dr.house@clinic.net", phone="+1 555-333-4444")
        batch_out = self.batch_processor.process_batch([("gregory_house_cv.pdf", pdf)], auto_save=False)

        res = batch_out["results"][0]
        # Must be flagged for review, NOT silently marked as duplicate or auto-merged
        self.assertEqual(res["status"], "NEEDS_REVIEW")
        self.assertTrue(res.get("needs_review"))
        self.assertEqual(res.get("existing_candidate_id"), "CAND_GREGORY_EXISTING")
        self.assertIn("review recommended", res.get("duplicate_reason", "").lower())

    # ------------------------------------------------------------------
    # 10. Recruiter Update of Existing Candidate Resume
    # ------------------------------------------------------------------
    def test_updated_resumes_for_existing_candidates(self):
        """Allows intentional profile update of existing candidate through explicit recruiter save."""
        cid = self.db.save_candidate({
            "candidate_id": "CAND_ALBUS_ORIGINAL",
            "candidate_name": "Albus Dumbledore",
            "email": "albus@hogwarts.ac.uk",
            "total_experience_years": 50.0,
            "skills_explicit": ["Magic", "Leadership"]
        })
        self.assertEqual(cid, "CAND_ALBUS_ORIGINAL")

        # Explicitly update candidate with refreshed skills
        updated_payload = {
            "candidate_id": "CAND_ALBUS_ORIGINAL",
            "candidate_name": "Albus Dumbledore",
            "email": "albus@hogwarts.ac.uk",
            "total_experience_years": 55.0,
            "skills_explicit": ["Magic", "Leadership", "Advanced Alchemy"]
        }
        self.db.save_candidate(updated_payload)

        # Confirm update in DB
        cand = self.db.get_candidate("CAND_ALBUS_ORIGINAL")
        self.assertEqual(cand["total_experience_years"], 55.0)
        self.assertIn("Advanced Alchemy", cand["skills_explicit"])

    # ------------------------------------------------------------------
    # 11. Candidates Applying for Different Jobs
    # ------------------------------------------------------------------
    def test_candidates_applying_for_different_jobs(self):
        """Ensures an existing candidate can apply to multiple jobs without blockage."""
        cand_id = "CAND_MULTI_APPLY"
        self.db.save_candidate({
            "candidate_id": cand_id,
            "candidate_name": "Minerva McGonagall",
            "email": "minerva@hogwarts.edu"
        })

        job1_id = "JOB_TRANSMUTATION"
        job2_id = "JOB_HEADMISTRESS"
        self.db.save_job({"id": job1_id, "title": "Professor of Transfiguration"})
        self.db.save_job({"id": job2_id, "title": "Deputy Headmistress"})

        # Apply to Job 1
        app1_id = self.db.save_application({
            "id": "APP_MINERVA_1",
            "candidate_id": cand_id,
            "job_id": job1_id,
            "matching_score": 95.0,
            "processing_outcome": "SUCCESS"
        })

        # Apply to Job 2
        app2_id = self.db.save_application({
            "id": "APP_MINERVA_2",
            "candidate_id": cand_id,
            "job_id": job2_id,
            "matching_score": 98.0,
            "processing_outcome": "SUCCESS"
        })

        self.assertNotEqual(app1_id, app2_id)
        app1 = self.db.get_application_by_candidate_and_job(cand_id, job1_id)
        app2 = self.db.get_application_by_candidate_and_job(cand_id, job2_id)
        self.assertIsNotNone(app1)
        self.assertIsNotNone(app2)
        self.assertEqual(app1["matching_score"], 95.0)
        self.assertEqual(app2["matching_score"], 98.0)

    # ------------------------------------------------------------------
    # 12. No Production Database Contamination
    # ------------------------------------------------------------------
    def test_no_production_database_contamination(self):
        """Verifies tests operate exclusively on temporary SQLite database."""
        prod_path = Path("data/recruitment.db")
        if prod_path.exists():
            prod_db = DatabaseManager(db_path=prod_path)
            # Querying production DB confirms test artifacts were not saved there
            self.assertIsNone(prod_db.get_candidate("CAND_ALBUS_ORIGINAL"))
            self.assertIsNone(prod_db.get_candidate("CAND_NEVILLE_EXISTING"))


if __name__ == "__main__":
    unittest.main()
