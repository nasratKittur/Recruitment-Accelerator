"""
Integration Tests for Streamlit Page Views, Routing, and Report Generation.
Verifies that all page modules import cleanly, render functions interact with backend modules correctly,
Excel and CSV exports generate valid byte streams, and approval gates are maintained.
"""

import unittest
from unittest.mock import patch, MagicMock
import io
import uuid

from modules.database import DatabaseManager
from modules.report_generator import ReportGenerator
from modules.candidate_schema import CandidateProfile
from modules.communication import CommunicationManager
from modules.job_matcher import JobMatcher
from modules.bulk_processor import BulkProcessor


class TestUIIntegration(unittest.TestCase):
    """Verifies that Streamlit page modules interface seamlessly with backend engines."""

    @classmethod
    def setUpClass(cls):
        import tempfile, os
        cls._tmp_dir = tempfile.mkdtemp()
        cls._tmp_db = os.path.join(cls._tmp_dir, "test_ui.db")
        cls.db = DatabaseManager(db_path=cls._tmp_db)
        cls.report_gen = ReportGenerator(db=cls.db)

    @classmethod
    def tearDownClass(cls):
        import shutil, os
        if hasattr(cls, "_tmp_dir") and os.path.exists(cls._tmp_dir):
            shutil.rmtree(cls._tmp_dir, ignore_errors=True)

    def test_page_imports(self):
        """Verifies that all Streamlit page controllers import without syntax or symbol errors."""
        try:
            import pages.dashboard
            import pages.resume_extraction
            import pages.job_management
            import pages.candidate_matching
            import pages.bulk_processing
            import pages.communication
            # NOTE: Recruitment_Accelerator/app.py is the Streamlit entry point.
            # It is NOT imported here because importing it triggers st.set_page_config()
            # which is incompatible with the unittest runner.
            # The six page-module imports above already verify all routing symbols.
        except Exception as e:
            self.fail(f"Failed to import Streamlit UI modules: {e}")

    def test_report_generator_excel_and_csv(self):
        """Tests that ReportGenerator produces valid Excel binary streams and CSV text."""
        uid = uuid.uuid4().hex[:6]
        job_id = f"JOB_REP_{uid}"
        self.db.save_job({"id": job_id, "title": "Test Role", "description": "Desc"})

        cand_id = f"CAND_REP_{uid}"
        self.db.save_candidate({
            "candidate_id": cand_id,
            "candidate_name": "Test Candidate",
            "email": "test@rep.fake",
            "skills_explicit": ["Python"]
        })

        processor = BulkProcessor(db=self.db)
        batch_meta = processor.create_batch(job_id, [cand_id])
        batch_id = batch_meta["batch_id"]

        processor.process_batch(batch_id, candidates=[{"candidate_id": cand_id, "skills_explicit": ["Python"]}])

        # Test Excel workbook generation
        excel_bytes = self.report_gen.generate_batch_excel(batch_id)
        self.assertIsInstance(excel_bytes, bytes)
        self.assertGreater(len(excel_bytes), 1000)  # Valid non-empty workbook

        # Test CSV export
        csv_text = self.report_gen.generate_batch_csv(batch_id)
        self.assertIsInstance(csv_text, str)
        self.assertIn("Test Candidate", csv_text)

        # Test All Candidates CSV export
        all_csv = self.report_gen.generate_candidates_export_csv()
        self.assertIsInstance(all_csv, str)
        self.assertIn("Candidate ID", all_csv)

    def test_communication_approval_enforced_in_workflow(self):
        """Verifies that UI-driven communication workflows enforce mandatory recruiter approval."""
        comm_mgr = CommunicationManager(db=self.db)
        uid = uuid.uuid4().hex[:6]
        job_id = f"JOB_COMM_UI_{uid}"
        self.db.save_job({"id": job_id, "title": "UI Test Role"})

        cand_id = f"CAND_COMM_UI_{uid}"
        self.db.save_candidate({
            "candidate_id": cand_id,
            "candidate_name": "Approval Candidate",
            "email": "appr@test.fake"
        })

        draft = comm_mgr.generate_draft(cand_id, job_id, "application_ack")
        comm_id = draft["id"]

        # Attempt to transmit draft without approval
        attempt = comm_mgr.send_email(comm_id, force_test_mode=True)
        self.assertEqual(attempt["status"], "APPROVAL_REQUIRED")

        # Explicitly approve
        comm_mgr.set_approval_status(comm_id, "APPROVED")
        approved_send = comm_mgr.send_email(comm_id, force_test_mode=True)
        self.assertEqual(approved_send["status"], "SENT")

    def test_keyword_excel_export_structure(self):
        """Verifies that generate_keyword_excel creates a valid 2-sheet workbook with required columns and types."""
        from openpyxl import load_workbook

        mock_payload = [
            {
                "candidate_id": "CAND_KW_001",
                "candidate_name": "Jordan Smith",
                "source_filename": "jordan_resume.pdf",
                "skills_explicit": ["Python", "FastAPI"],
                "skills_derived": ["Docker", "Agile"],
                "keyword_data": {
                    "keywords": ["python", "fastapi", "docker", "agile", "microservices"],
                    "technical_keywords": ["python", "fastapi", "docker"],
                    "soft_skills": ["agile"],
                    "domain_keywords": ["microservices"],
                    "keyword_scores": [("python", 0.8521), ("fastapi", 0.7634)],
                    "extraction_method": "KEYBERT_TRANSFORMERS",
                    "status": "SUCCESS"
                }
            }
        ]

        excel_bytes = self.report_gen.generate_keyword_excel(mock_payload)
        self.assertIsInstance(excel_bytes, bytes)
        self.assertGreater(len(excel_bytes), 2000)

        wb = load_workbook(io.BytesIO(excel_bytes))
        self.assertEqual(wb.sheetnames, ["Candidate Keyword Summary", "Detailed Keyword Extraction"])

        # Sheet 1 validation
        ws1 = wb["Candidate Keyword Summary"]
        headers1 = [ws1.cell(row=2, column=c).value for c in range(1, 10)]
        self.assertIn("Candidate ID", headers1)
        self.assertIn("Candidate Name", headers1)
        self.assertIn("Resume Filename", headers1)
        self.assertIn("Extracted Keywords", headers1)
        self.assertIn("Extraction Status", headers1)

        row3_vals = [ws1.cell(row=3, column=c).value for c in range(1, 10)]
        self.assertEqual(row3_vals[0], "CAND_KW_001")
        self.assertEqual(row3_vals[1], "Jordan Smith")
        self.assertEqual(row3_vals[4], "SUCCESS")

        # Sheet 2 validation
        ws2 = wb["Detailed Keyword Extraction"]
        headers2 = [ws2.cell(row=1, column=c).value for c in range(1, 9)]
        self.assertIn("Candidate ID", headers2)
        self.assertIn("Candidate Name", headers2)
        self.assertIn("Resume Filename", headers2)
        self.assertIn("Keyword", headers2)
        self.assertIn("Keyword Category", headers2)
        self.assertIn("Keyword Type", headers2)
        self.assertIn("Extraction Method", headers2)
        self.assertIn("Confidence", headers2)

        # Collect detailed rows
        detail_rows = {}
        for r in range(2, ws2.max_row + 1):
            kw = ws2.cell(row=r, column=4).value
            kw_type = ws2.cell(row=r, column=6).value
            conf = ws2.cell(row=r, column=8).value
            if kw:
                detail_rows[kw.lower()] = {"type": kw_type, "confidence": conf}

        self.assertIn("python", detail_rows)
        self.assertEqual(detail_rows["python"]["type"], "Explicit")
        self.assertEqual(detail_rows["python"]["confidence"], "0.8521")

        self.assertIn("docker", detail_rows)
        self.assertEqual(detail_rows["docker"]["type"], "Derived")

    def test_matching_excel_generation(self):
        """Verifies that generate_matching_excel creates a valid workbook for matching results."""
        from openpyxl import load_workbook

        mock_job = {"id": "JOB_TEST_REP", "title": "Lead Software Engineer"}
        mock_results = [
            {
                "candidate_id": "CAND_MATCH_001",
                "candidate_name": "Taylor Jones",
                "matching_score": 87.5,
                "review_recommendation": "STRONG_MATCH",
                "required_skills_matched": [{"skill": "Python"}, {"skill": "SQL"}],
                "preferred_skills_matched": [{"skill": "AWS"}],
                "required_skills_missing": [],
                "experience_evidence": "5 years experience",
                "education_comparison": {"status": "MEETS_REQUIREMENTS"},
                "semantic_similarity": 0.88,
                "matching_explanation": "Strong alignment across all criteria."
            }
        ]

        excel_bytes = self.report_gen.generate_matching_excel(mock_results, mock_job)
        self.assertIsInstance(excel_bytes, bytes)
        self.assertGreater(len(excel_bytes), 1500)

        wb = load_workbook(io.BytesIO(excel_bytes))
        self.assertIn("Matching Evaluation", wb.sheetnames)

    def test_isolated_database_does_not_pollute_production(self):
        """Verifies that test suites operating on temporary databases do not write to the production database."""
        from config.settings import DATABASE_PATH
        import sqlite3

        # Count records in production DB before
        prod_conn = sqlite3.connect(DATABASE_PATH)
        cur = prod_conn.cursor()
        cur.execute("SELECT COUNT(*) FROM candidates")
        cand_count_before = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM jobs")
        job_count_before = cur.fetchone()[0]
        prod_conn.close()

        # Perform writes to the test db instance
        test_uid = uuid.uuid4().hex[:6]
        self.db.save_job({"id": f"JOB_ISOLATE_{test_uid}", "title": "Isolated Job"})
        self.db.save_candidate({
            "candidate_id": f"CAND_ISOLATE_{test_uid}",
            "candidate_name": "Isolated Candidate",
            "email": "isolate@test.fake"
        })

        # Count records in production DB after
        prod_conn2 = sqlite3.connect(DATABASE_PATH)
        cur2 = prod_conn2.cursor()
        cur2.execute("SELECT COUNT(*) FROM candidates")
        cand_count_after = cur2.fetchone()[0]
        cur2.execute("SELECT COUNT(*) FROM jobs")
        job_count_after = cur2.fetchone()[0]
        prod_conn2.close()

        self.assertEqual(cand_count_before, cand_count_after, "Production candidates count changed during test!")
        self.assertEqual(job_count_before, job_count_after, "Production jobs count changed during test!")

    def test_empty_database_dashboard_metrics(self):
        """Verifies that an empty database returns zeroed metrics and empty collections without error."""
        import tempfile, os
        empty_dir = tempfile.mkdtemp()
        empty_db_path = os.path.join(empty_dir, "empty_recruitment.db")
        try:
            empty_db = DatabaseManager(db_path=empty_db_path)
            metrics = empty_db.get_dashboard_metrics()
            self.assertEqual(metrics["total_candidates"], 0)
            self.assertEqual(metrics["total_jobs"], 0)
            self.assertEqual(metrics["total_batches"], 0)
            self.assertEqual(metrics["successful_applications"], 0)
            self.assertEqual(metrics["skipped_applications"], 0)
            self.assertEqual(metrics["failed_applications"], 0)
            self.assertEqual(metrics["pending_communications"], 0)

            self.assertEqual(empty_db.get_all_candidates(), [])
            self.assertEqual(empty_db.get_all_jobs(), [])
            self.assertEqual(empty_db.get_all_batches(), [])
            self.assertEqual(empty_db.get_all_communications(), [])
        finally:
            import shutil
            shutil.rmtree(empty_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
