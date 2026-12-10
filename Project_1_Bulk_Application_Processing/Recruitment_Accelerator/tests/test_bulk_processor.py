"""
Unit Tests for Bulk Application Processor.
Validates batch creation, isolated multi-candidate processing, duplicate prevention,
missing data handling (SKIPPED), failure isolation (FAILED), retry mechanics without duplication,
database persistence, and pandas reporting integration.
"""

import unittest
import uuid
from typing import List, Dict, Any

from modules.database import DatabaseManager
from modules.job_matcher import JobMatcher, EmbeddingModelManager
from modules.bulk_processor import BulkProcessor
from modules.candidate_schema import CandidateProfile, EmploymentItem, EducationItem


class TestBulkProcessor(unittest.TestCase):
    """Test suite for bulk candidate processing and batch orchestration."""

    @classmethod
    def setUpClass(cls):
        import tempfile, os
        cls._tmp_dir = tempfile.mkdtemp()
        cls._tmp_db = os.path.join(cls._tmp_dir, "test_bulk.db")
        cls.db = DatabaseManager(db_path=cls._tmp_db)
        cls.emb_manager = EmbeddingModelManager.get_instance()
        cls.emb_manager.load_model()
        cls.matcher = JobMatcher(embedding_manager=cls.emb_manager)
        cls.processor = BulkProcessor(db=cls.db, matcher=cls.matcher)

        # Unique suffix to prevent test collisions in database
        uid = uuid.uuid4().hex[:6]

        # 1. Register synthetic job
        cls.job_id = f"JOB_BULK_TEST_{uid}"
        cls.job_data = {
            "id": cls.job_id,
            "title": "Full Stack Python Developer",
            "description": "Looking for Python and SQL developers with web framework experience.",
            "required_skills": ["Python", "SQL"],
            "preferred_skills": ["React"],
            "min_experience_years": 2.0,
            "education_requirements": "Bachelor's degree"
        }
        cls.db.save_job(cls.job_data)

        # 2. Register synthetic candidates
        cls.cand_valid_1 = CandidateProfile(
            candidate_id=f"CAND_BULK_V1_{uid}",
            candidate_name="Dana Vance",
            email="dana.vance@synthetic.fake",
            professional_summary="Experienced Python and SQL backend developer.",
            skills_explicit=["Python", "SQL", "React"],
            total_experience_years=4.0,
            employment_history=[
                EmploymentItem(company_name="Tech Solutions", job_title="Backend Developer", start_date="2020", end_date="Present")
            ],
            education=[
                EducationItem(degree="Bachelor of Science in Computer Science", institution="State University")
            ]
        )
        cls.db.save_candidate(cls.cand_valid_1.to_dict())

        cls.cand_valid_2 = CandidateProfile(
            candidate_id=f"CAND_BULK_V2_{uid}",
            candidate_name="Chris Bailey",
            email="chris.bailey@synthetic.fake",
            professional_summary="Software engineer with strong SQL and Python expertise.",
            skills_explicit=["Python", "SQL", "React"],
            total_experience_years=3.0,
            employment_history=[
                EmploymentItem(company_name="Web Dynamics", job_title="Developer", start_date="2021", end_date="Present")
            ]
        )
        cls.db.save_candidate(cls.cand_valid_2.to_dict())

        # 3. Empty / Sparse Candidate (Lacks essential info -> should be SKIPPED)
        cls.cand_empty = CandidateProfile(
            candidate_id=f"CAND_BULK_EMPTY_{uid}",
            candidate_name="Empty Profile",
            email="empty@synthetic.fake",
            skills_explicit=[],
            skills_derived=[],
            keywords=[],
            professional_summary=None,
            employment_history=[],
            education=[]
        )
        cls.db.save_candidate(cls.cand_empty.to_dict())

    @classmethod
    def tearDownClass(cls):
        import shutil, os
        if hasattr(cls, "_tmp_dir") and os.path.exists(cls._tmp_dir):
            shutil.rmtree(cls._tmp_dir, ignore_errors=True)

    # -------------------------------------------------------------
    # 1. Batch Creation & Validation
    # -------------------------------------------------------------
    def test_batch_creation_and_persistence(self):
        """Tests batch creation, unique ID generation, and duplicate ID detection."""
        candidate_ids = [
            self.cand_valid_1.candidate_id,
            self.cand_valid_2.candidate_id,
            self.cand_valid_1.candidate_id  # Duplicate ID
        ]

        batch_info = self.processor.create_batch(self.job_id, candidate_ids)

        self.assertIn("batch_id", batch_info)
        self.assertTrue(batch_info["batch_id"].startswith("BATCH_"))
        self.assertEqual(batch_info["total_records"], 3)
        self.assertEqual(len(batch_info["unique_candidate_ids"]), 2)
        self.assertEqual(batch_info["duplicate_count"], 1)

        # Verify DB persistence
        db_batch = self.db.get_batch(batch_info["batch_id"])
        self.assertIsNotNone(db_batch)
        self.assertEqual(db_batch["status"], "IN_PROGRESS")
        self.assertEqual(db_batch["job_id"], self.job_id)

    # -------------------------------------------------------------
    # 2. Multi-Candidate Processing & Status Separation
    # -------------------------------------------------------------
    def test_multi_candidate_processing_and_status_separation(self):
        """
        Tests processing multiple candidates in a batch:
        - Valid profiles achieve SUCCESS outcome.
        - Incomplete profiles receive SKIPPED outcome.
        - Recruiter decision remains PENDING_REVIEW (never auto-decided).
        """
        batch_info = self.processor.create_batch(
            self.job_id,
            [self.cand_valid_1.candidate_id, self.cand_empty.candidate_id]
        )
        batch_id = batch_info["batch_id"]

        summary = self.processor.process_batch(
            batch_id,
            candidates=[self.cand_valid_1, self.cand_empty]
        )

        self.assertEqual(summary["batch_id"], batch_id)
        self.assertEqual(summary["total_records"], 2)
        self.assertEqual(summary["successful_records"], 1)
        self.assertEqual(summary["skipped_records"], 1)
        self.assertEqual(summary["failed_records"], 0)
        self.assertEqual(summary["status"], "COMPLETED")
        self.assertGreater(summary["processing_duration"], 0.0)

        # Check applications in DB
        apps = self.db.get_applications_for_batch(batch_id)
        self.assertEqual(len(apps), 2)

        valid_app = next(a for a in apps if a["candidate_id"] == self.cand_valid_1.candidate_id)
        self.assertEqual(valid_app["processing_outcome"], "SUCCESS")
        self.assertEqual(valid_app["recruiter_decision"], "PENDING_REVIEW")
        self.assertGreaterEqual(valid_app["matching_score"], 80.0)

        skipped_app = next(a for a in apps if a["candidate_id"] == self.cand_empty.candidate_id)
        self.assertEqual(skipped_app["processing_outcome"], "SKIPPED")
        self.assertEqual(skipped_app["recruiter_decision"], "PENDING_REVIEW")
        self.assertEqual(skipped_app["matching_score"], 0.0)

    # -------------------------------------------------------------
    # 3. Duplicate Candidates Within Batch Handling
    # -------------------------------------------------------------
    def test_duplicate_candidate_in_batch(self):
        """Tests that passing duplicate candidates skips duplicates cleanly without crashing."""
        batch_info = self.processor.create_batch(self.job_id, [self.cand_valid_1.candidate_id])
        batch_id = batch_info["batch_id"]

        summary = self.processor.process_batch(
            batch_id,
            candidates=[self.cand_valid_1, self.cand_valid_1]
        )

        self.assertEqual(summary["successful_records"], 1)
        self.assertEqual(summary["skipped_records"], 1)

    # -------------------------------------------------------------
    # 4. Failure Isolation Test
    # -------------------------------------------------------------
    def test_failure_isolation(self):
        """
        Tests that an unexpected failure or malformed record on one candidate
        does NOT stop or corrupt other candidates in the batch.
        """
        batch_info = self.processor.create_batch(self.job_id, [self.cand_valid_1.candidate_id])
        batch_id = batch_info["batch_id"]

        # Passing an invalid candidate representation (invalid type for employment_history)
        broken_candidate = {
            "candidate_id": "CAND_BROKEN",
            "candidate_name": "Broken",
            "employment_history": "invalid_not_a_list"
        }

        summary = self.processor.process_batch(
            batch_id,
            candidates=[self.cand_valid_1, broken_candidate, self.cand_valid_2]
        )

        self.assertEqual(summary["successful_records"], 2)
        self.assertEqual(summary["failed_records"], 1)
        self.assertEqual(summary["status"], "COMPLETED_WITH_FAILURES")
        self.assertEqual(len(summary["error_details"]), 1)
        self.assertEqual(summary["error_details"][0]["candidate_id"], "CAND_BROKEN")

    # -------------------------------------------------------------
    # 5. Retry Behaviour Without Duplicate Records
    # -------------------------------------------------------------
    def test_retry_mechanics(self):
        """
        Tests that retrying a batch updates failed records without
        creating duplicate application entries for successful records.
        """
        batch_info = self.processor.create_batch(self.job_id, [self.cand_valid_1.candidate_id])
        batch_id = batch_info["batch_id"]

        # Run with valid + broken candidate (fails initial validation)
        broken_cand = {
            "candidate_id": "CAND_RETRY_BROKEN",
            "candidate_name": "Broken",
            "employment_history": "invalid_not_a_list"
        }
        self.processor.process_batch(batch_id, candidates=[self.cand_valid_1, broken_cand])

        initial_apps = self.db.get_applications_for_batch(batch_id)
        self.assertEqual(len(initial_apps), 2)

        # Save broken candidate into DB properly so retry can recover it
        repaired_cand = CandidateProfile(
            candidate_id="CAND_RETRY_BROKEN",
            candidate_name="Repaired Candidate",
            skills_explicit=["Python", "SQL"],
            total_experience_years=3.0
        )
        self.db.save_candidate(repaired_cand.to_dict())

        # Execute retry
        retry_res = self.processor.retry_failed_records(batch_id)

        self.assertEqual(retry_res["retry_count"], 1)
        self.assertEqual(retry_res["recovered_records"], 1)
        self.assertEqual(retry_res["remaining_failed"], 0)

        # Verify no duplicate applications were created (still exactly 2 applications)
        post_retry_apps = self.db.get_applications_for_batch(batch_id)
        self.assertEqual(len(post_retry_apps), 2)
        self.assertTrue(all(a["processing_outcome"] == "SUCCESS" for a in post_retry_apps))

    # -------------------------------------------------------------
    # 6. Reporting and Pandas DataFrames
    # -------------------------------------------------------------
    def test_pandas_dataframe_exports(self):
        """Tests generation of candidate-level and batch-level pandas DataFrames."""
        batch_info = self.processor.create_batch(self.job_id, [self.cand_valid_1.candidate_id])
        batch_id = batch_info["batch_id"]
        self.processor.process_batch(batch_id, candidates=[self.cand_valid_1])

        df_batch = self.processor.get_batch_dataframe(batch_id)
        self.assertFalse(df_batch.empty)
        self.assertIn("Candidate Name", df_batch.columns)
        self.assertIn("Matching Score (%)", df_batch.columns)
        self.assertIn("Processing Outcome", df_batch.columns)

        df_all = self.processor.get_all_batches_dataframe()
        self.assertFalse(df_all.empty)
        self.assertIn("total_records", df_all.columns)
        self.assertIn("successful_records", df_all.columns)


if __name__ == "__main__":
    unittest.main()
