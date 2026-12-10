"""
Unit Tests for Candidate Communication Module.
Validates email draft generation, template personalization, recruiter approval gates,
test mode simulation, synthetic domain protections, mock SMTP operations, retry logic,
duplicate-send prevention, and database persistence.
"""

import unittest
from unittest.mock import patch, MagicMock
import smtplib
import uuid

from modules.database import DatabaseManager
from modules.communication import CommunicationManager, EMAIL_TEMPLATES
from modules.candidate_schema import CandidateProfile


class TestCommunicationManager(unittest.TestCase):
    """Test suite covering email drafting, approval gates, and delivery workflows."""

    @classmethod
    def setUpClass(cls):
        import tempfile, os
        cls._tmp_dir = tempfile.mkdtemp()
        cls._tmp_db = os.path.join(cls._tmp_dir, "test_comm.db")
        cls.db = DatabaseManager(db_path=cls._tmp_db)
        cls.comm_manager = CommunicationManager(db=cls.db)

        uid = uuid.uuid4().hex[:6]
        cls.job_id = f"JOB_COMM_{uid}"
        cls.db.save_job({
            "id": cls.job_id,
            "title": "Principal Cloud Architect",
            "description": "Cloud architecture and governance role."
        })

        cls.cand_id = f"CAND_COMM_{uid}"
        cls.cand = CandidateProfile(
            candidate_id=cls.cand_id,
            candidate_name="Morgan Chase",
            email="morgan.chase@synthetic-test.fake",
            skills_explicit=["AWS", "Enterprise Architecture"]
        )
        cls.db.save_candidate(cls.cand.to_dict())

        # Candidate with missing name
        cls.cand_no_name_id = f"CAND_NONAME_{uid}"
        cls.cand_no_name = CandidateProfile(
            candidate_id=cls.cand_no_name_id,
            candidate_name=None,
            email="candidate.anon@synthetic-test.fake"
        )
        cls.db.save_candidate(cls.cand_no_name.to_dict())

        # Candidate with invalid email
        cls.cand_invalid_email_id = f"CAND_INVAL_{uid}"
        cls.cand_invalid_email = CandidateProfile(
            candidate_id=cls.cand_invalid_email_id,
            candidate_name="Invalid Email Cand",
            email=None  # Invalid
        )
        cls.db.save_candidate(cls.cand_invalid_email.to_dict())

    @classmethod
    def tearDownClass(cls):
        import shutil, os
        if hasattr(cls, "_tmp_dir") and os.path.exists(cls._tmp_dir):
            shutil.rmtree(cls._tmp_dir, ignore_errors=True)

    # -------------------------------------------------------------
    # 1. All Template Generations
    # -------------------------------------------------------------
    def test_all_template_draft_generation(self):
        """Verifies that all 5 email templates generate valid drafts with populated placeholders."""
        templates = ["application_ack", "shortlist_notice", "interview_invite", "info_request", "unsuccessful"]

        for t_type in templates:
            draft = self.comm_manager.generate_draft(
                candidate_id=self.cand_id,
                job_id=self.job_id,
                template_type=t_type,
                company_name="Apex Global",
                sender_name="Sarah Connor"
            )

            self.assertIn("comm_id" if "comm_id" in draft else "id", draft)
            self.assertEqual(draft["status"], "DRAFT")
            self.assertEqual(draft["approved_by_recruiter"], 0)
            self.assertIn("Principal Cloud Architect", draft["subject"] + draft["body"])
            self.assertIn("Morgan Chase", draft["body"])
            self.assertIn("Apex Global", draft["body"])
            self.assertIn("Sarah Connor", draft["body"])

    # -------------------------------------------------------------
    # 2. Missing Candidate Information Fallback
    # -------------------------------------------------------------
    def test_missing_candidate_name_fallback(self):
        """Tests that a candidate lacking a name defaults safely to 'Candidate' without errors."""
        draft = self.comm_manager.generate_draft(
            candidate_id=self.cand_no_name_id,
            job_id=self.job_id,
            template_type="application_ack"
        )
        self.assertIn("Dear Candidate", draft["body"])

    # -------------------------------------------------------------
    # 3. Draft Editing
    # -------------------------------------------------------------
    def test_draft_editing(self):
        """Tests that recruiters can edit subject and body before approval."""
        draft = self.comm_manager.generate_draft(
            candidate_id=self.cand_id,
            job_id=self.job_id,
            template_type="interview_invite"
        )
        comm_id = draft["id"]

        updated = self.comm_manager.edit_draft(
            comm_id=comm_id,
            new_subject="Custom Subject: Interview for Cloud Lead",
            new_body="Custom message body for Morgan."
        )

        self.assertEqual(updated["subject"], "Custom Subject: Interview for Cloud Lead")
        self.assertEqual(updated["body"], "Custom message body for Morgan.")

    # -------------------------------------------------------------
    # 4. Mandatory Recruiter Approval Gate
    # -------------------------------------------------------------
    def test_approval_gate_prevents_unapproved_sending(self):
        """Tests requirement: 'No email may be sent before explicit recruiter approval.'"""
        draft = self.comm_manager.generate_draft(
            candidate_id=self.cand_id,
            job_id=self.job_id,
            template_type="shortlist_notice"
        )
        comm_id = draft["id"]

        # Attempt to send directly from DRAFT status
        res_draft = self.comm_manager.send_email(comm_id, force_test_mode=True)
        self.assertEqual(res_draft["status"], "APPROVAL_REQUIRED")

        # Transition to PENDING_APPROVAL
        self.comm_manager.set_approval_status(comm_id, "PENDING_APPROVAL")
        res_pending = self.comm_manager.send_email(comm_id, force_test_mode=True)
        self.assertEqual(res_pending["status"], "APPROVAL_REQUIRED")

        # Explicitly APPROVE
        self.comm_manager.set_approval_status(comm_id, "APPROVED")
        res_approved = self.comm_manager.send_email(comm_id, force_test_mode=True)
        self.assertEqual(res_approved["status"], "SENT")

    # -------------------------------------------------------------
    # 5. Duplicate Sending Prevention
    # -------------------------------------------------------------
    def test_duplicate_send_prevention(self):
        """Tests that already SENT communications cannot be re-transmitted."""
        draft = self.comm_manager.generate_draft(
            candidate_id=self.cand_id,
            job_id=self.job_id,
            template_type="application_ack"
        )
        comm_id = draft["id"]
        self.comm_manager.set_approval_status(comm_id, "APPROVED")

        # First send
        send_1 = self.comm_manager.send_email(comm_id, force_test_mode=True)
        self.assertEqual(send_1["status"], "SENT")

        # Second send attempt
        send_2 = self.comm_manager.send_email(comm_id, force_test_mode=True)
        self.assertEqual(send_2["status"], "DUPLICATE_PREVENTED")
        self.assertIn("already been sent", send_2["message"])

    # -------------------------------------------------------------
    # 6. Test Email Mode Simulation
    # -------------------------------------------------------------
    def test_test_mode_simulation(self):
        """Tests simulated transmission in test mode (no real network sockets created)."""
        draft = self.comm_manager.generate_draft(
            candidate_id=self.cand_id,
            job_id=self.job_id,
            template_type="interview_invite"
        )
        comm_id = draft["id"]
        self.comm_manager.set_approval_status(comm_id, "APPROVED")

        res = self.comm_manager.send_email(comm_id, force_test_mode=True)
        self.assertEqual(res["status"], "SENT")
        self.assertEqual(res["mode"], "TEST_MODE_SIMULATION")

    # -------------------------------------------------------------
    # 7. Synthetic Address Protection in Live Mode
    # -------------------------------------------------------------
    def test_synthetic_domain_blocked_in_live_mode(self):
        """
        Tests requirement: 'Do not send messages to synthetic or anonymised test addresses.'
        In live (non-test) mode, synthetic domains (@synthetic-test.fake) must be blocked.
        """
        draft = self.comm_manager.generate_draft(
            candidate_id=self.cand_id,
            job_id=self.job_id,
            template_type="shortlist_notice"
        )
        comm_id = draft["id"]
        self.comm_manager.set_approval_status(comm_id, "APPROVED")

        res = self.comm_manager.send_email(comm_id, force_test_mode=False)
        self.assertEqual(res["status"], "FAILED")
        self.assertIn("synthetic or mock test domain", res["message"])

    # -------------------------------------------------------------
    # 8. Mock Live SMTP Transmission (Success and Failure)
    # -------------------------------------------------------------
    @patch("smtplib.SMTP")
    def test_smtp_mock_success(self, mock_smtp):
        """Tests live SMTP transmission with mocked smtplib.SMTP."""
        mock_server = MagicMock()
        mock_smtp.return_value.__enter__.return_value = mock_server

        # Create candidate with real-looking domain for test
        cid = f"CAND_LIVE_{uuid.uuid4().hex[:6]}"
        self.db.save_candidate({
            "candidate_id": cid,
            "candidate_name": "Jordan Real",
            "email": "jordan.real@legitimatecompany.org",
            "source_filename": "resume.pdf"
        })

        draft = self.comm_manager.generate_draft(
            candidate_id=cid,
            job_id=self.job_id,
            template_type="interview_invite"
        )
        comm_id = draft["id"]
        self.comm_manager.set_approval_status(comm_id, "APPROVED")

        with patch.dict("os.environ", {"SMTP_HOST": "smtp.test.org", "SMTP_USER": "u", "SMTP_PASSWORD": "p"}):
            res = self.comm_manager.send_email(comm_id, force_test_mode=False)

        self.assertEqual(res["status"], "SENT")
        self.assertEqual(res["mode"], "SMTP_LIVE")
        mock_server.send_message.assert_called_once()

    @patch("smtplib.SMTP")
    def test_smtp_mock_auth_failure_and_retry(self, mock_smtp):
        """Tests SMTP authentication error handling and retry functionality."""
        mock_server = MagicMock()
        mock_server.login.side_effect = smtplib.SMTPAuthenticationError(535, b"Auth failed")
        mock_smtp.return_value.__enter__.return_value = mock_server

        cid = f"CAND_FAIL_{uuid.uuid4().hex[:6]}"
        self.db.save_candidate({
            "candidate_id": cid,
            "candidate_name": "Taylor Auth",
            "email": "taylor@legitimatecompany.org",
            "source_filename": "resume.pdf"
        })

        draft = self.comm_manager.generate_draft(
            candidate_id=cid,
            job_id=self.job_id,
            template_type="application_ack"
        )
        comm_id = draft["id"]
        self.comm_manager.set_approval_status(comm_id, "APPROVED")

        with patch.dict("os.environ", {"SMTP_HOST": "smtp.test.org", "SMTP_USER": "u", "SMTP_PASSWORD": "wrong"}):
            res = self.comm_manager.send_email(comm_id, force_test_mode=False)

        self.assertEqual(res["status"], "FAILED")
        self.assertIn("Authentication failed", res["message"])

        # Test retry in test mode
        retry_res = self.comm_manager.retry_failed_email(comm_id, force_test_mode=True)
        self.assertEqual(retry_res["status"], "SENT")

    # -------------------------------------------------------------
    # 9. Batch Draft Generation
    # -------------------------------------------------------------
    def test_batch_draft_generation(self):
        """Tests generating drafts across multiple candidate records."""
        candidate_ids = [self.cand_id, self.cand_no_name_id]
        drafts = self.comm_manager.generate_batch_drafts(
            job_id=self.job_id,
            candidate_ids=candidate_ids,
            template_type="application_ack"
        )

        self.assertEqual(len(drafts), 2)
        self.assertEqual(drafts[0]["status"], "DRAFT")
        self.assertEqual(drafts[1]["status"], "DRAFT")


if __name__ == "__main__":
    unittest.main()
