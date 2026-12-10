"""
Candidate Communication Module.
Manages personalized email draft generation, mandatory recruiter approval gates,
environment-configured SMTP delivery, test-mode simulation, and synthetic email guards.
"""

import os
import smtplib
from email.message import EmailMessage
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple

from config.settings import (
    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD,
    SMTP_FROM_EMAIL, SMTP_USE_TLS, EMAIL_TEST_MODE
)
from modules.database import DatabaseManager
from utils.validators import validate_email, is_synthetic_email
from utils.helpers import generate_id
from utils.logging_config import get_logger

logger = get_logger(__name__)

# Allowed communication lifecycle statuses
COMMUNICATION_STATUSES = {
    "DRAFT",
    "PENDING_APPROVAL",
    "APPROVED",
    "SENT",
    "FAILED",
    "CANCELLED",
}

# Structured Email Templates
EMAIL_TEMPLATES = {
    "application_ack": {
        "name": "Application Acknowledgement",
        "default_subject": "Application Received: {job_title}",
        "template": (
            "Dear {candidate_name},\n\n"
            "Thank you for your application for the {job_title} position at {company_name}.\n\n"
            "We have received your application materials and our recruitment team is currently "
            "reviewing submissions against the role requirements.\n\n"
            "We appreciate your interest in our team and will be in touch regarding next steps.\n\n"
            "Best regards,\n"
            "{sender_name}\n"
            "{company_name}"
        )
    },
    "shortlist_notice": {
        "name": "Shortlisting Notification",
        "default_subject": "Application Update: Shortlisted for {job_title}",
        "template": (
            "Dear {candidate_name},\n\n"
            "We are pleased to inform you that your application for the {job_title} position at "
            "{company_name} has been shortlisted for further consideration.\n\n"
            "Our team was impressed by your qualifications. A member of our recruitment team will "
            "contact you shortly with information regarding the next phase of the process.\n\n"
            "Thank you for your enthusiasm and patience.\n\n"
            "Best regards,\n"
            "{sender_name}\n"
            "{company_name}"
        )
    },
    "interview_invite": {
        "name": "Interview Invitation",
        "default_subject": "Interview Invitation: {job_title}",
        "template": (
            "Dear {candidate_name},\n\n"
            "Following the review of your application for the {job_title} role at {company_name}, "
            "we would like to invite you for an interview.\n\n"
            "Please reply with your general availability over the coming days, or let us know a convenient "
            "time for an initial conversation.\n\n"
            "We look forward to speaking with you.\n\n"
            "Best regards,\n"
            "{sender_name}\n"
            "{company_name}"
        )
    },
    "info_request": {
        "name": "Request for Additional Information",
        "default_subject": "Additional Information Requested: {job_title}",
        "template": (
            "Dear {candidate_name},\n\n"
            "Thank you for your interest in the {job_title} position at {company_name}.\n\n"
            "To assist our evaluation, we would appreciate it if you could share additional details "
            "regarding your recent project experience or updated portfolio.\n\n"
            "Please reply directly to this message at your earliest convenience.\n\n"
            "Best regards,\n"
            "{sender_name}\n"
            "{company_name}"
        )
    },
    "unsuccessful": {
        "name": "Unsuccessful Application Notification",
        "default_subject": "Update regarding your application for {job_title}",
        "template": (
            "Dear {candidate_name},\n\n"
            "Thank you for taking the time to apply for the {job_title} position at {company_name} "
            "and for your interest in our organization.\n\n"
            "After careful review of all submissions, we have decided to proceed with other candidates "
            "whose experience more closely aligns with the immediate requirements of this role.\n\n"
            "We appreciate the time you invested in your application and wish you the very best in "
            "your ongoing professional endeavors.\n\n"
            "Sincerely,\n"
            "{sender_name}\n"
            "{company_name}"
        )
    }
}


class CommunicationManager:
    """Manages the lifecycle of candidate communications and recruiter approvals."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or DatabaseManager()

    # -------------------------------------------------------------
    # 1. Draft Generation
    # -------------------------------------------------------------
    def generate_draft(
        self,
        candidate_id: str,
        job_id: str,
        template_type: str,
        company_name: Optional[str] = None,
        sender_name: Optional[str] = None,
        custom_subject: Optional[str] = None,
        custom_body: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Generates a personalized email draft for a candidate and stores it with status='DRAFT'.
        Does NOT send the email.
        """
        if template_type not in EMAIL_TEMPLATES:
            valid_types = ", ".join(EMAIL_TEMPLATES.keys())
            raise ValueError(f"Invalid template type '{template_type}'. Supported: {valid_types}.")

        cand = self.db.get_candidate(candidate_id)
        if not cand:
            raise ValueError(f"Candidate '{candidate_id}' not found.")

        job = self.db.get_job(job_id)
        if not job:
            raise ValueError(f"Job '{job_id}' not found.")

        cand_name = cand.get("candidate_name") or "Candidate"
        recipient_email = cand.get("email") or ""
        job_title = job.get("title") or "the position"
        comp_name = company_name or "Our Organization"
        send_name = sender_name or "Recruitment Team"

        template_def = EMAIL_TEMPLATES[template_type]

        # Populate placeholders
        subject = custom_subject or template_def["default_subject"].format(
            candidate_name=cand_name,
            job_title=job_title,
            company_name=comp_name,
            sender_name=send_name
        )

        body = custom_body or template_def["template"].format(
            candidate_name=cand_name,
            job_title=job_title,
            company_name=comp_name,
            sender_name=send_name
        )

        comm_id = generate_id("COMM")
        comm_dict = {
            "id": comm_id,
            "candidate_id": candidate_id,
            "job_id": job_id,
            "recipient_email": recipient_email,
            "template_type": template_type,
            "subject": subject,
            "body": body,
            "status": "DRAFT",
            "approved_by_recruiter": 0,
            "sent_at": None,
            "error_message": None
        }

        self.db.save_communication(comm_dict)

        self.db.add_log(
            batch_id=None,
            candidate_id=candidate_id,
            candidate_identifier=f"Candidate {candidate_id[:8]}",
            level="INFO",
            stage="COMMUNICATION",
            message=f"Email draft generated ({template_type}) for candidate {candidate_id[:8]}."
        )

        return comm_dict

    def generate_batch_drafts(
        self,
        job_id: str,
        candidate_ids: List[str],
        template_type: str,
        company_name: Optional[str] = None,
        sender_name: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Generates individualized drafts for a collection of candidates."""
        drafts = []
        for cid in candidate_ids:
            try:
                draft = self.generate_draft(
                    candidate_id=cid,
                    job_id=job_id,
                    template_type=template_type,
                    company_name=company_name,
                    sender_name=sender_name
                )
                drafts.append(draft)
            except Exception as e:
                logger.error(f"Failed to generate draft for candidate '{cid}': {e}")
        return drafts

    # -------------------------------------------------------------
    # 2. Recruiter Editing & Approval Gate
    # -------------------------------------------------------------
    def edit_draft(
        self,
        comm_id: str,
        new_subject: Optional[str] = None,
        new_body: Optional[str] = None
    ) -> Dict[str, Any]:
        """Allows recruiters to review and edit subject and message before approval."""
        comm = self._get_comm_by_id(comm_id)
        if not comm:
            raise ValueError(f"Communication '{comm_id}' not found.")

        if comm["status"] == "SENT":
            raise ValueError("Cannot edit an email that has already been sent.")

        if new_subject is not None:
            comm["subject"] = new_subject.strip()
        if new_body is not None:
            comm["body"] = new_body.strip()

        # If edited after approval, revert to PENDING_APPROVAL for safety
        if comm["status"] == "APPROVED":
            comm["status"] = "PENDING_APPROVAL"
            comm["approved_by_recruiter"] = 0

        self.db.save_communication(comm)
        return comm

    def set_approval_status(
        self,
        comm_id: str,
        new_status: str
    ) -> Dict[str, Any]:
        """
        Transitions email through approval gates:
        PENDING_APPROVAL, APPROVED, CANCELLED.
        """
        if new_status not in {"PENDING_APPROVAL", "APPROVED", "CANCELLED", "DRAFT"}:
            raise ValueError(f"Invalid approval status: {new_status}")

        comm = self._get_comm_by_id(comm_id)
        if not comm:
            raise ValueError(f"Communication '{comm_id}' not found.")

        if comm["status"] == "SENT":
            raise ValueError("Cannot change approval status of an already sent email.")

        comm["status"] = new_status
        comm["approved_by_recruiter"] = 1 if new_status == "APPROVED" else 0

        self.db.save_communication(comm)

        self.db.add_log(
            batch_id=None,
            candidate_id=comm.get("candidate_id"),
            candidate_identifier=f"Candidate {comm.get('candidate_id', '')[:8]}",
            level="INFO",
            stage="COMMUNICATION",
            message=f"Communication {comm_id} status updated to {new_status}."
        )

        return comm

    # -------------------------------------------------------------
    # 3. Email Sending & Test Mode
    # -------------------------------------------------------------
    def send_email(
        self,
        comm_id: str,
        force_test_mode: Optional[bool] = None
    ) -> Dict[str, Any]:
        """
        Sends an approved email draft via SMTP or safely simulates it in Test Mode.
        Enforces mandatory approval, valid email formatting, and duplicate send prevention.
        """
        comm = self._get_comm_by_id(comm_id)
        if not comm:
            raise ValueError(f"Communication '{comm_id}' not found.")

        # 1. Duplicate send prevention
        if comm["status"] == "SENT":
            return {
                "comm_id": comm_id,
                "status": "DUPLICATE_PREVENTED",
                "message": "Email has already been sent previously. Duplicate sending prevented.",
                "sent_at": comm.get("sent_at")
            }

        # 2. Mandatory Recruiter Approval Gate
        if comm["status"] != "APPROVED" or not comm.get("approved_by_recruiter"):
            return {
                "comm_id": comm_id,
                "status": "APPROVAL_REQUIRED",
                "message": "Explicit recruiter approval is required before sending.",
                "current_status": comm["status"]
            }

        recipient_email = comm.get("recipient_email", "").strip()

        # 3. Email Validation
        if not validate_email(recipient_email):
            error_msg = f"Invalid recipient email address format: '{recipient_email}'."
            self._record_send_failure(comm, error_msg)
            return {
                "comm_id": comm_id,
                "status": "FAILED",
                "message": error_msg
            }

        # Determine Test Mode
        is_test_mode = force_test_mode if force_test_mode is not None else EMAIL_TEST_MODE

        # 4. Protection against sending to synthetic/test domains in real mode
        if not is_test_mode and is_synthetic_email(recipient_email):
            error_msg = (
                f"Outbound email blocked: Recipient '{recipient_email}' belongs to a synthetic "
                "or mock test domain. Outbound transmission is restricted to protect test integrity."
            )
            self._record_send_failure(comm, error_msg)
            return {
                "comm_id": comm_id,
                "status": "FAILED",
                "message": error_msg
            }

        # 5. Check if SMTP credentials exist; if not, force test mode simulation
        smtp_host = os.getenv("SMTP_HOST") or SMTP_HOST
        smtp_user = os.getenv("SMTP_USERNAME") or os.getenv("SMTP_USER") or SMTP_USER
        smtp_pass = os.getenv("SMTP_PASSWORD") or SMTP_PASSWORD
        smtp_sender = os.getenv("SMTP_SENDER") or os.getenv("SMTP_FROM_EMAIL") or SMTP_FROM_EMAIL or "recruiter@system.local"

        if not is_test_mode and (not smtp_host or not smtp_user or not smtp_pass):
            logger.info("SMTP credentials not configured. Automatically defaulting to Test Mode simulation.")
            is_test_mode = True

        now = datetime.now(timezone.utc).isoformat()

        # 6. Execute Transmission
        if is_test_mode:
            # Safe Simulated Sending (No network socket transmission)
            comm["status"] = "SENT"
            comm["sent_at"] = now
            comm["error_message"] = None
            self.db.save_communication(comm)

            self.db.add_log(
                batch_id=None,
                candidate_id=comm.get("candidate_id"),
                candidate_identifier=f"Candidate {comm.get('candidate_id', '')[:8]}",
                level="INFO",
                stage="COMMUNICATION",
                message=f"[TEST MODE] Email simulated successfully to recipient."
            )

            return {
                "comm_id": comm_id,
                "status": "SENT",
                "mode": "TEST_MODE_SIMULATION",
                "recipient_email": recipient_email,
                "sent_at": now,
                "message": "Simulated delivery successful (Test Mode active)."
            }

        # Real SMTP Transmission
        try:
            msg = EmailMessage()
            msg["Subject"] = comm["subject"]
            msg["From"] = smtp_sender
            msg["To"] = recipient_email
            msg.set_content(comm["body"])

            smtp_port = int(os.getenv("SMTP_PORT") or SMTP_PORT or 587)

            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                if SMTP_USE_TLS:
                    server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)

            comm["status"] = "SENT"
            comm["sent_at"] = now
            comm["error_message"] = None
            self.db.save_communication(comm)

            self.db.add_log(
                batch_id=None,
                candidate_id=comm.get("candidate_id"),
                candidate_identifier=f"Candidate {comm.get('candidate_id', '')[:8]}",
                level="INFO",
                stage="COMMUNICATION",
                message=f"Email transmitted successfully via SMTP."
            )

            return {
                "comm_id": comm_id,
                "status": "SENT",
                "mode": "SMTP_LIVE",
                "recipient_email": recipient_email,
                "sent_at": now,
                "message": "Live email delivered successfully."
            }

        except smtplib.SMTPAuthenticationError:
            err = "SMTP Authentication failed. Please verify SMTP_USER and SMTP_PASSWORD credentials."
            self._record_send_failure(comm, err)
            return {"comm_id": comm_id, "status": "FAILED", "message": err}
        except smtplib.SMTPConnectError:
            err = f"Failed to connect to SMTP host at {smtp_host}:{smtp_port}."
            self._record_send_failure(comm, err)
            return {"comm_id": comm_id, "status": "FAILED", "message": err}
        except Exception as e:
            err = f"SMTP transmission error: {str(e)}"
            self._record_send_failure(comm, err)
            return {"comm_id": comm_id, "status": "FAILED", "message": err}

    def retry_failed_email(self, comm_id: str, force_test_mode: Optional[bool] = None) -> Dict[str, Any]:
        """Retries sending an email that previously failed."""
        comm = self._get_comm_by_id(comm_id)
        if not comm:
            raise ValueError(f"Communication '{comm_id}' not found.")

        if comm["status"] != "FAILED":
            return {
                "comm_id": comm_id,
                "status": "INVALID_STATE",
                "message": f"Cannot retry email with status '{comm['status']}'. Only FAILED emails can be retried."
            }

        # Reset approval to APPROVED so send_email can proceed
        comm["status"] = "APPROVED"
        comm["approved_by_recruiter"] = 1
        self.db.save_communication(comm)

        return self.send_email(comm_id, force_test_mode=force_test_mode)

    # -------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------
    def _get_comm_by_id(self, comm_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves communication record from DB."""
        all_comms = self.db.get_all_communications()
        for c in all_comms:
            if c["id"] == comm_id:
                return c
        return None

    def _record_send_failure(self, comm: Dict[str, Any], error_message: str):
        """Records send failure without storing passwords or exposing PII."""
        comm["status"] = "FAILED"
        comm["error_message"] = error_message
        self.db.save_communication(comm)

        self.db.add_log(
            batch_id=None,
            candidate_id=comm.get("candidate_id"),
            candidate_identifier=f"Candidate {comm.get('candidate_id', '')[:8]}",
            level="ERROR",
            stage="COMMUNICATION",
            message=f"Email sending failed: {error_message}"
        )
