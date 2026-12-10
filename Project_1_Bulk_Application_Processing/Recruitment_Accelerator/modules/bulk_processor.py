"""
Bulk Processor Module for Mass Candidate Processing.
Orchestrates batch creation, isolated per-candidate evaluation, progress tracking,
error logging without PII leakage, and retry mechanisms without record duplication.
"""

import time
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional, Union
import pandas as pd

from modules.database import DatabaseManager
from modules.job_matcher import JobMatcher
from modules.candidate_schema import CandidateProfile
from utils.helpers import generate_id
from utils.logging_config import get_logger

logger = get_logger(__name__)


class BulkProcessor:
    """Manages batch processing workflows, error recovery, and batch reporting."""

    def __init__(
        self,
        db: Optional[DatabaseManager] = None,
        matcher: Optional[JobMatcher] = None
    ):
        self.db = db or DatabaseManager()
        self.matcher = matcher or JobMatcher()

    def create_batch(
        self,
        job_id: str,
        candidate_ids: List[str]
    ) -> Dict[str, Any]:
        """
        Creates a new batch record in the database, validates job existence,
        and initializes batch tracking metrics.
        """
        job = self.db.get_job(job_id)
        if not job:
            raise ValueError(f"Job with ID '{job_id}' does not exist in the database.")

        batch_id = generate_id("BATCH")
        now = datetime.now(timezone.utc).isoformat()

        # Deduplicate candidate IDs while preserving order
        seen_ids = set()
        deduped_ids = []
        duplicate_count = 0
        for cid in candidate_ids:
            if cid in seen_ids:
                duplicate_count += 1
            else:
                seen_ids.add(cid)
                deduped_ids.append(cid)

        total_count = len(deduped_ids) + duplicate_count

        batch_record = {
            "id": batch_id,
            "job_id": job_id,
            "total_records": total_count,
            "successful_records": 0,
            "skipped_records": duplicate_count,
            "failed_records": 0,
            "pending_records": len(deduped_ids),
            "selected_for_review_records": 0,
            "started_at": now,
            "completed_at": None,
            "duration_seconds": 0.0,
            "status": "IN_PROGRESS",
            "retry_count": 0
        }
        self.db.save_batch(batch_record)

        self.db.add_log(
            batch_id=batch_id,
            candidate_id=None,
            candidate_identifier="BATCH_INIT",
            level="INFO",
            stage="BATCH",
            message=f"Batch {batch_id} created for Job {job_id} with {total_count} candidate records."
        )

        return {
            "batch_id": batch_id,
            "job_id": job_id,
            "total_records": total_count,
            "unique_candidate_ids": deduped_ids,
            "duplicate_count": duplicate_count,
            "started_at": now
        }

    def process_batch(
        self,
        batch_id: str,
        candidates: Optional[List[Union[CandidateProfile, Dict[str, Any]]]] = None,
        custom_weights: Optional[Dict[str, float]] = None
    ) -> Dict[str, Any]:
        """
        Processes candidate profiles against the job description for the given batch.
        Guarantees failure isolation: failure on one candidate does not stop the batch.
        """
        start_time = time.time()
        batch = self.db.get_batch(batch_id)
        if not batch:
            raise ValueError(f"Batch with ID '{batch_id}' not found.")

        job_id = batch["job_id"]
        job = self.db.get_job(job_id)
        if not job:
            raise ValueError(f"Associated Job '{job_id}' not found for batch '{batch_id}'.")

        # Load candidates if not provided directly
        if candidates is None:
            db_candidates = self.db.get_all_candidates()
            # If candidates were pre-saved, filter; otherwise use all available
            candidates = db_candidates

        successful = 0
        skipped = batch.get("skipped_records", 0)
        failed = 0
        error_details = []
        seen_batch_candidates = set()

        for cand_item in candidates:
            cand_id = None
            cand_name = "Unknown"
            if isinstance(cand_item, dict):
                cand_id = cand_item.get("candidate_id")
                cand_name = cand_item.get("candidate_name") or "Unknown"
            elif hasattr(cand_item, "candidate_id"):
                cand_id = getattr(cand_item, "candidate_id")
                cand_name = getattr(cand_item, "candidate_name", "Unknown")

            try:
                # 1. Normalize candidate
                if isinstance(cand_item, CandidateProfile):
                    cand = cand_item
                elif isinstance(cand_item, dict):
                    cand = CandidateProfile.from_dict(cand_item)
                else:
                    raise ValueError(f"Invalid candidate object type: {type(cand_item)}")

                cand_id = cand.candidate_id
                cand_name = cand.candidate_name or "Unknown"

                # 2. Duplicate Check Within Batch
                if cand_id in seen_batch_candidates:
                    skipped += 1
                    reason = "Duplicate candidate entry in same batch."
                    self._record_skipped(batch_id, job_id, cand_id, cand_name, reason)
                    error_details.append({"candidate_id": cand_id, "reason": reason, "stage": "VALIDATION"})
                    continue

                seen_batch_candidates.add(cand_id)

                # 3. Essential Information Validation
                if not self._has_essential_information(cand):
                    skipped += 1
                    reason = "Candidate profile lacks essential qualifications or contact details."
                    self._record_skipped(batch_id, job_id, cand_id, cand_name, reason)
                    error_details.append({"candidate_id": cand_id, "reason": reason, "stage": "VALIDATION"})
                    continue

                # 4. Evaluate Candidate Against Job
                match_res = self.matcher.match_candidate(cand, job, custom_weights)

                if match_res.get("status") == "SUCCESS":
                    app_id = f"APP_{batch_id}_{cand_id}"
                    app_record = {
                        "id": app_id,
                        "candidate_id": cand_id,
                        "job_id": job_id,
                        "batch_id": batch_id,
                        "matching_score": match_res["matching_score"],
                        "score_breakdown": match_res["score_breakdown"],
                        "matched_skills": [m["skill"] for m in match_res.get("required_skills_matched", [])],
                        "missing_skills": match_res.get("required_skills_missing", []),
                        "experience_evidence": match_res.get("experience_evidence", ""),
                        "matching_explanation": match_res.get("matching_explanation", ""),
                        "review_recommendation": match_res.get("review_recommendation", ""),
                        "processing_outcome": "SUCCESS",
                        "recruiter_decision": "PENDING_REVIEW",  # Never auto-decide
                        "notes": "Candidate processed successfully. Awaiting human recruiter review."
                    }
                    self.db.save_application(app_record)
                    successful += 1

                    self.db.add_log(
                        batch_id=batch_id,
                        candidate_id=cand_id,
                        candidate_identifier=f"Candidate {cand_id[:8]}",
                        level="INFO",
                        stage="MATCHING",
                        message=f"Candidate processed: Score {match_res['matching_score']}%."
                    )
                else:
                    failed += 1
                    err_msg = match_res.get("error_message") or "Matching engine evaluation failure."
                    self._record_failed(batch_id, job_id, cand_id, cand_name, err_msg)
                    error_details.append({"candidate_id": cand_id, "reason": err_msg, "stage": "MATCHING"})

            except Exception as e:
                failed += 1
                fallback_cid = cand_id or "UNKNOWN"
                error_str = f"Unexpected processing exception: {str(e)}"
                logger.error(f"Bulk processing error for candidate '{fallback_cid}': {e}", exc_info=True)
                self._record_failed(batch_id, job_id, fallback_cid, cand_name, error_str)
                error_details.append({"candidate_id": fallback_cid, "reason": error_str, "stage": "PIPELINE"})

        # 5. Finalize Batch Metrics
        duration = round(time.time() - start_time, 2)
        total_records = len(candidates)
        completed_at = datetime.now(timezone.utc).isoformat()

        batch_status = "COMPLETED"
        if failed > 0 and successful == 0:
            batch_status = "FAILED"
        elif failed > 0:
            batch_status = "COMPLETED_WITH_FAILURES"

        updated_batch = {
            "id": batch_id,
            "job_id": job_id,
            "total_records": total_records,
            "successful_records": successful,
            "skipped_records": skipped,
            "failed_records": failed,
            "pending_records": 0,
            "selected_for_review_records": 0,
            "completed_at": completed_at,
            "duration_seconds": duration,
            "status": batch_status,
            "retry_count": batch.get("retry_count", 0)
        }
        self.db.save_batch(updated_batch)

        self.db.add_log(
            batch_id=batch_id,
            candidate_id=None,
            candidate_identifier="BATCH_COMPLETE",
            level="INFO",
            stage="BATCH",
            message=f"Batch {batch_id} completed in {duration}s. Success: {successful}, Skipped: {skipped}, Failed: {failed}."
        )

        return {
            "batch_id": batch_id,
            "job_id": job_id,
            "total_records": total_records,
            "successful_records": successful,
            "skipped_records": skipped,
            "failed_records": failed,
            "pending_records": 0,
            "selected_for_review_records": 0,
            "processing_duration": duration,
            "error_details": error_details,
            "retry_count": batch.get("retry_count", 0),
            "status": batch_status
        }

    def retry_failed_records(
        self,
        batch_id: str,
        retry_skipped: bool = False,
        max_retries: int = 3,
        custom_weights: Optional[Dict[str, float]] = None
    ) -> Dict[str, Any]:
        """
        Retries failed (and optionally skipped) records without duplicating successful records.
        """
        batch = self.db.get_batch(batch_id)
        if not batch:
            raise ValueError(f"Batch with ID '{batch_id}' not found.")

        current_retries = batch.get("retry_count", 0)
        if current_retries >= max_retries:
            return {
                "batch_id": batch_id,
                "status": "MAX_RETRIES_EXCEEDED",
                "message": f"Batch has already reached the maximum of {max_retries} retries.",
                "retry_count": current_retries
            }

        job = self.db.get_job(batch["job_id"])
        if not job:
            raise ValueError(f"Job '{batch['job_id']}' not found.")

        # Get existing applications for this batch
        batch_apps = self.db.get_applications_for_batch(batch_id)
        target_outcomes = {"FAILED"}
        if retry_skipped:
            target_outcomes.add("SKIPPED")

        records_to_retry = [a for a in batch_apps if a.get("processing_outcome") in target_outcomes]

        if not records_to_retry:
            return {
                "batch_id": batch_id,
                "status": "NO_RECORDS_TO_RETRY",
                "message": "There are no failed or target skipped records to retry in this batch.",
                "retry_count": current_retries
            }

        recovered_count = 0
        still_failed = 0

        for app in records_to_retry:
            cand_id = app["candidate_id"]
            cand_data = self.db.get_candidate(cand_id)
            if not cand_data:
                still_failed += 1
                continue

            try:
                cand = CandidateProfile.from_dict(cand_data)
                match_res = self.matcher.match_candidate(cand, job, custom_weights)

                if match_res.get("status") == "SUCCESS":
                    app_record = {
                        "id": app["id"],
                        "candidate_id": cand_id,
                        "job_id": batch["job_id"],
                        "batch_id": batch_id,
                        "matching_score": match_res["matching_score"],
                        "score_breakdown": match_res["score_breakdown"],
                        "matched_skills": [m["skill"] for m in match_res.get("required_skills_matched", [])],
                        "missing_skills": match_res.get("required_skills_missing", []),
                        "experience_evidence": match_res.get("experience_evidence", ""),
                        "matching_explanation": match_res.get("matching_explanation", ""),
                        "review_recommendation": match_res.get("review_recommendation", ""),
                        "processing_outcome": "SUCCESS",
                        "recruiter_decision": app.get("recruiter_decision", "PENDING_REVIEW"),
                        "notes": "Recovered successfully via retry."
                    }
                    self.db.save_application(app_record)
                    recovered_count += 1
                else:
                    still_failed += 1
            except Exception as e:
                logger.warning(f"Retry attempt failed for candidate '{cand_id}': {e}")
                still_failed += 1

        # Update batch summary
        new_successful = batch.get("successful_records", 0) + recovered_count
        new_failed = max(0, batch.get("failed_records", 0) - recovered_count)
        new_retry_count = current_retries + 1

        updated_batch = {
            "id": batch_id,
            "job_id": batch["job_id"],
            "total_records": batch["total_records"],
            "successful_records": new_successful,
            "skipped_records": batch.get("skipped_records", 0),
            "failed_records": new_failed,
            "pending_records": 0,
            "selected_for_review_records": batch.get("selected_for_review_records", 0),
            "duration_seconds": batch.get("duration_seconds", 0.0),
            "status": "COMPLETED" if new_failed == 0 else "COMPLETED_WITH_FAILURES",
            "retry_count": new_retry_count
        }
        self.db.save_batch(updated_batch)

        self.db.add_log(
            batch_id=batch_id,
            candidate_id=None,
            candidate_identifier="BATCH_RETRY",
            level="INFO",
            stage="BATCH",
            message=f"Retry #{new_retry_count} completed. Recovered: {recovered_count}, Remaining Failed: {still_failed}."
        )

        return {
            "batch_id": batch_id,
            "retry_count": new_retry_count,
            "recovered_records": recovered_count,
            "remaining_failed": still_failed,
            "total_successful": new_successful,
            "status": updated_batch["status"]
        }

    # -------------------------------------------------------------
    # Reporting Helpers
    # -------------------------------------------------------------
    def get_batch_dataframe(self, batch_id: str) -> pd.DataFrame:
        """Constructs a pandas DataFrame of candidate applications for a batch."""
        apps = self.db.get_applications_for_batch(batch_id)
        if not apps:
            return pd.DataFrame()

        rows = []
        for a in apps:
            rows.append({
                "Application ID": a.get("id"),
                "Candidate ID": a.get("candidate_id"),
                "Candidate Name": a.get("candidate_name") or "Unknown",
                "Email": a.get("candidate_email") or "N/A",
                "Matching Score (%)": a.get("matching_score", 0.0),
                "Processing Outcome": a.get("processing_outcome"),
                "Recruiter Decision": a.get("recruiter_decision"),
                "Review Recommendation": a.get("review_recommendation"),
                "Matched Skills": ", ".join(a.get("matched_skills", [])),
                "Missing Skills": ", ".join(a.get("missing_skills", [])),
                "Processed At": a.get("processed_at")
            })
        return pd.DataFrame(rows)

    def get_all_batches_dataframe(self) -> pd.DataFrame:
        """Constructs a pandas DataFrame summarizing all historical processing batches."""
        batches = self.db.get_all_batches()
        if not batches:
            return pd.DataFrame()
        return pd.DataFrame(batches)

    # -------------------------------------------------------------
    # Internal Validation & Storage Helpers
    # -------------------------------------------------------------
    def _has_essential_information(self, candidate: CandidateProfile) -> bool:
        """Checks whether candidate profile has sufficient substantive information to be evaluated."""
        if not candidate.candidate_id:
            return False
        has_skills = bool(candidate.skills_explicit or candidate.skills_derived or candidate.keywords)
        has_summary = bool(candidate.professional_summary and len(candidate.professional_summary) > 10)
        has_exp = bool(candidate.employment_history)
        has_edu = bool(candidate.education)
        return has_skills or has_summary or has_exp or has_edu

    def _ensure_candidate_exists(self, cand_id: str, cand_name: str):
        """Ensures candidate row exists in candidates table before foreign key insert."""
        try:
            existing = self.db.get_candidate(cand_id)
            if not existing:
                stub = {
                    "candidate_id": cand_id,
                    "candidate_name": cand_name,
                    "source_filename": "batch_input",
                    "extraction_notes": "Stub profile registered during bulk processing."
                }
                self.db.save_candidate(stub)
        except Exception as e:
            logger.debug(f"Candidate stub creation notice for '{cand_id}': {e}")

    def _record_skipped(
        self,
        batch_id: str,
        job_id: str,
        cand_id: str,
        cand_name: str,
        reason: str
    ):
        """Records a skipped candidate application entry."""
        self._ensure_candidate_exists(cand_id, cand_name)
        app_id = f"APP_{batch_id}_{cand_id}"
        app_record = {
            "id": app_id,
            "candidate_id": cand_id,
            "job_id": job_id,
            "batch_id": batch_id,
            "matching_score": 0.0,
            "score_breakdown": {},
            "matched_skills": [],
            "missing_skills": [],
            "experience_evidence": "Candidate skipped.",
            "matching_explanation": reason,
            "review_recommendation": "Skipped - Incomplete Information",
            "processing_outcome": "SKIPPED",
            "recruiter_decision": "PENDING_REVIEW",
            "notes": reason
        }
        try:
            self.db.save_application(app_record)
        except Exception as db_err:
            logger.error(f"Failed to record skipped application in DB for '{cand_id}': {db_err}")

        self.db.add_log(
            batch_id=batch_id,
            candidate_id=cand_id,
            candidate_identifier=f"Candidate {cand_id[:8]}",
            level="WARNING",
            stage="VALIDATION",
            message=f"Candidate skipped: {reason}"
        )

    def _record_failed(
        self,
        batch_id: str,
        job_id: str,
        cand_id: str,
        cand_name: str,
        error_msg: str
    ):
        """Records a failed candidate application entry."""
        self._ensure_candidate_exists(cand_id, cand_name)
        app_id = f"APP_{batch_id}_{cand_id}"
        app_record = {
            "id": app_id,
            "candidate_id": cand_id,
            "job_id": job_id,
            "batch_id": batch_id,
            "matching_score": 0.0,
            "score_breakdown": {},
            "matched_skills": [],
            "missing_skills": [],
            "experience_evidence": "Processing failed.",
            "matching_explanation": error_msg,
            "review_recommendation": "Error - Processing Failure",
            "processing_outcome": "FAILED",
            "recruiter_decision": "PENDING_REVIEW",
            "notes": f"Error: {error_msg}"
        }
        try:
            self.db.save_application(app_record)
        except Exception as db_err:
            logger.error(f"Failed to record failed application in DB for '{cand_id}': {db_err}")

        self.db.add_log(
            batch_id=batch_id,
            candidate_id=cand_id,
            candidate_identifier=f"Candidate {cand_id[:8]}",
            level="ERROR",
            stage="PROCESSING",
            message=f"Candidate processing failed: {error_msg}"
        )
