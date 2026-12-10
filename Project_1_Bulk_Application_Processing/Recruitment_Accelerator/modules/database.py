"""
SQLite Database Layer for Recruitment Accelerator.
Manages persistent storage for Candidates, Jobs, Applications, Batches,
Audit Logs, and Communications with thread-safe connection handling.
"""

import sqlite3
import json
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path
from contextlib import contextmanager
from config.settings import DATABASE_PATH
from utils.logging_config import get_logger

logger = get_logger(__name__)

class DatabaseManager:
    """Encapsulates SQLite operations and schema lifecycle management."""

    def __init__(self, db_path: Path = DATABASE_PATH):
        self.db_path = Path(db_path).resolve()


    def configure_database(self):
        """Configure SQLite for concurrent local application access."""

        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0
        )

        try:
            conn.execute("PRAGMA busy_timeout = 30000")

            result = conn.execute(
                "PRAGMA journal_mode = WAL"
            ).fetchone()

            if not result or result[0].lower() != "wal":
                raise RuntimeError(
                    "Unable to enable SQLite WAL mode"
                )

            print("SQLite WAL mode enabled successfully.")

        finally:
            conn.close()

    @contextmanager
    def get_connection(self):
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0
        )

        conn.row_factory = sqlite3.Row

        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 30000")

            yield conn

            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()


    def init_db(self):
        """Initializes tables and indexes if they do not already exist."""
        with self.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")

            cursor = conn.cursor()

            # 1. Candidates Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS candidates (
                id TEXT PRIMARY KEY,
                name TEXT,
                email TEXT,
                phone TEXT,
                phone_status TEXT DEFAULT 'NOT_FOUND',
                location TEXT,
                professional_summary TEXT,
                employment_history_json TEXT,
                education_json TEXT,
                skills_explicit_json TEXT,
                skills_derived_json TEXT,
                keywords_json TEXT,
                certifications_json TEXT,
                licences_json TEXT,
                training_json TEXT,
                volunteer_json TEXT,
                languages_json TEXT,
                total_experience_years REAL,
                extraction_notes TEXT,
                source_filename TEXT,
                source_evidence_json TEXT,
                created_at TEXT,
                updated_at TEXT
            )
            """)

            # 2. Jobs Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT,
                required_skills_json TEXT,
                preferred_skills_json TEXT,
                min_experience_years REAL DEFAULT 0.0,
                education_requirements TEXT,
                other_conditions TEXT,
                weights_json TEXT,
                created_at TEXT,
                updated_at TEXT
            )
            """)

            # 3. Processing Batches Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS processing_batches (
                id TEXT PRIMARY KEY,
                job_id TEXT,
                total_records INTEGER DEFAULT 0,
                successful_records INTEGER DEFAULT 0,
                skipped_records INTEGER DEFAULT 0,
                failed_records INTEGER DEFAULT 0,
                pending_records INTEGER DEFAULT 0,
                selected_for_review_records INTEGER DEFAULT 0,
                started_at TEXT,
                completed_at TEXT,
                duration_seconds REAL DEFAULT 0.0,
                status TEXT DEFAULT 'IN_PROGRESS',
                FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE SET NULL
            )
            """)

            # 4. Applications Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS applications (
                id TEXT PRIMARY KEY,
                candidate_id TEXT NOT NULL,
                job_id TEXT NOT NULL,
                batch_id TEXT,
                matching_score REAL DEFAULT 0.0,
                score_breakdown_json TEXT,
                matched_skills_json TEXT,
                missing_skills_json TEXT,
                experience_evidence TEXT,
                matching_explanation TEXT,
                review_recommendation TEXT,
                processing_outcome TEXT DEFAULT 'PENDING',
                recruiter_decision TEXT DEFAULT 'PENDING_REVIEW',
                notes TEXT,
                processed_at TEXT,
                updated_at TEXT,
                FOREIGN KEY (candidate_id) REFERENCES candidates(id) ON DELETE CASCADE,
                FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE,
                FOREIGN KEY (batch_id) REFERENCES processing_batches(id) ON DELETE SET NULL
            )
            """)

            # 5. Processing Logs Table (Sanitized / PII-Free)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS processing_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT,
                candidate_id TEXT,
                candidate_identifier TEXT,
                level TEXT,
                stage TEXT,
                message TEXT,
                timestamp TEXT,
                FOREIGN KEY (batch_id) REFERENCES processing_batches(id) ON DELETE CASCADE
            )
            """)

            # 6. Communications Table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS communications (
                id TEXT PRIMARY KEY,
                candidate_id TEXT NOT NULL,
                job_id TEXT,
                recipient_email TEXT NOT NULL,
                template_type TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                status TEXT DEFAULT 'DRAFT',
                approved_by_recruiter INTEGER DEFAULT 0,
                sent_at TEXT,
                error_message TEXT,
                FOREIGN KEY (candidate_id) REFERENCES candidates(id) ON DELETE CASCADE,
                FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE SET NULL
            )
            """)

            # Indexes for performance
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_cand_email ON candidates(email)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_app_cand_job ON applications(candidate_id, job_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_app_batch ON applications(batch_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_comm_cand ON communications(candidate_id)")

            # Safe Migration: Check if retry_count column exists in processing_batches
            cursor.execute("PRAGMA table_info(processing_batches)")
            batch_cols = [r[1] for r in cursor.fetchall()]
            if "retry_count" not in batch_cols:
                cursor.execute("ALTER TABLE processing_batches ADD COLUMN retry_count INTEGER DEFAULT 0")

            # Safe Migration: Check if phone_status column exists in candidates
            cursor.execute("PRAGMA table_info(candidates)")
            cand_cols = [r[1] for r in cursor.fetchall()]
            if "phone_status" not in cand_cols:
                cursor.execute("ALTER TABLE candidates ADD COLUMN phone_status TEXT DEFAULT 'NOT_FOUND'")

            conn.commit()

    # -------------------------------------------------------------
    # Candidate Operations
    # -------------------------------------------------------------
    def save_candidate(self, candidate_dict: Dict[str, Any]) -> str:
        """Inserts or updates candidate profile in the database."""
        now = datetime.now(timezone.utc).isoformat()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cid = candidate_dict.get("candidate_id") or candidate_dict.get("id")
            if not cid:
                from utils.helpers import generate_id
                cid = generate_id("CAND")
            cname = candidate_dict.get("candidate_name") or candidate_dict.get("name")

            evidence = candidate_dict.get("source_evidence") or {}
            if not isinstance(evidence, dict):
                evidence = {}
            if candidate_dict.get("file_hash"):
                evidence["file_hash"] = candidate_dict["file_hash"]

            phone_status = candidate_dict.get("phone_status")
            if not phone_status and evidence.get("phone_status"):
                phone_status = evidence["phone_status"]
            if not phone_status:
                phone_status = "NOT_FOUND"

            cursor.execute("""
            INSERT INTO candidates (
                id, name, email, phone, phone_status, location, professional_summary,
                employment_history_json, education_json, skills_explicit_json,
                skills_derived_json, keywords_json, certifications_json,
                licences_json, training_json, volunteer_json, languages_json,
                total_experience_years, extraction_notes, source_filename,
                source_evidence_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name,
                email=excluded.email,
                phone=excluded.phone,
                phone_status=excluded.phone_status,
                location=excluded.location,
                professional_summary=excluded.professional_summary,
                employment_history_json=excluded.employment_history_json,
                education_json=excluded.education_json,
                skills_explicit_json=excluded.skills_explicit_json,
                skills_derived_json=excluded.skills_derived_json,
                keywords_json=excluded.keywords_json,
                certifications_json=excluded.certifications_json,
                licences_json=excluded.licences_json,
                training_json=excluded.training_json,
                volunteer_json=excluded.volunteer_json,
                languages_json=excluded.languages_json,
                total_experience_years=excluded.total_experience_years,
                extraction_notes=excluded.extraction_notes,
                source_filename=excluded.source_filename,
                source_evidence_json=excluded.source_evidence_json,
                updated_at=excluded.updated_at
            """, (
                cid,
                cname,
                candidate_dict.get("email"),
                candidate_dict.get("phone"),
                phone_status,
                candidate_dict.get("location"),
                candidate_dict.get("professional_summary"),
                json.dumps(candidate_dict.get("employment_history", []), default=str),
                json.dumps(candidate_dict.get("education", []), default=str),
                json.dumps(candidate_dict.get("skills_explicit", []), default=str),
                json.dumps(candidate_dict.get("skills_derived", []), default=str),
                json.dumps(candidate_dict.get("keywords", []), default=str),
                json.dumps(candidate_dict.get("certifications", []), default=str),
                json.dumps(candidate_dict.get("licences", []), default=str),
                json.dumps(candidate_dict.get("training", []), default=str),
                json.dumps(candidate_dict.get("volunteer_experience", []), default=str),
                json.dumps(candidate_dict.get("languages", []), default=str),
                candidate_dict.get("total_experience_years"),
                candidate_dict.get("extraction_notes"),
                candidate_dict.get("source_filename", "unknown"),
                json.dumps(evidence, default=str),
                now,
                now
            ))
            conn.commit()
            return cid

    def find_existing_candidate(
        self,
        email: Optional[str] = None,
        filename: Optional[str] = None,
        phone: Optional[str] = None,
        name: Optional[str] = None,
        file_hash: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Searches for an existing candidate record using prioritized matching criteria:
        1. Exact File Hash (SHA-256): identical file content matches previously registered candidate.
        2. Normalized Email: matches case-insensitive, trimmed email address.
        3. Normalized Phone: matches digits-only phone numbers (>= 8 digits, national suffix match).
        4. Normalized Filename: matches exact resume filename.
        5. Name Warning: potential name match flagged for recruiter review (does NOT auto-merge).
        """
        from utils.validators import normalize_email, normalize_phone, phones_match

        with self.get_connection() as conn:
            cursor = conn.cursor()

            # Priority 1: Exact File Hash Match
            if file_hash and file_hash.strip():
                h_val = file_hash.strip().lower()
                cursor.execute(
                    "SELECT * FROM candidates WHERE source_evidence_json LIKE ? LIMIT 1",
                    (f'%"file_hash": "{h_val}"%',)
                )
                row = cursor.fetchone()
                if row:
                    cand = self._row_to_candidate(row)
                    cand["_match_type"] = "FILE_HASH"
                    cand["_match_reason"] = (
                        f"Exact duplicate file content: identical SHA-256 hash ({h_val[:12]}...) "
                        f"previously registered for candidate '{cand.get('candidate_name')}' (ID: {cand.get('id')})."
                    )
                    return cand

            # Priority 2: Normalized Email Match
            clean_email = normalize_email(email)
            if clean_email:
                cursor.execute("SELECT * FROM candidates WHERE LOWER(TRIM(email)) = ? LIMIT 1", (clean_email,))
                row = cursor.fetchone()
                if row:
                    cand = self._row_to_candidate(row)
                    cand["_match_type"] = "EMAIL"
                    cand["_match_reason"] = (
                        f"Candidate with email '{clean_email}' already exists in database "
                        f"({cand.get('candidate_name')}, ID: {cand.get('id')})."
                    )
                    return cand

            # Priority 3: Normalized Phone Match
            if phone:
                norm_p = normalize_phone(phone)
                if norm_p:
                    cursor.execute("SELECT * FROM candidates WHERE phone IS NOT NULL AND TRIM(phone) != ''")
                    for row in cursor.fetchall():
                        if phones_match(phone, row["phone"]):
                            cand = self._row_to_candidate(row)
                            cand["_match_type"] = "PHONE"
                            cand["_match_reason"] = (
                                f"Candidate phone number '{phone}' matches registered "
                                f"candidate '{cand.get('candidate_name')}' (ID: {cand.get('id')})."
                            )
                            return cand

            # Priority 4: Exact Source Filename Match
            if filename and filename.strip():
                clean_fname = filename.strip()
                cursor.execute("SELECT * FROM candidates WHERE LOWER(TRIM(source_filename)) = LOWER(?) LIMIT 1", (clean_fname,))
                row = cursor.fetchone()
                if row:
                    cand = self._row_to_candidate(row)
                    cand["_match_type"] = "FILENAME"
                    cand["_match_reason"] = (
                        f"Resume file '{clean_fname}' was previously registered for "
                        f"candidate '{cand.get('candidate_name')}' (ID: {cand.get('id')})."
                    )
                    return cand

            # Priority 5: Name Match (Review Warning Signal Only - Never Auto-Merge)
            if name and name.strip():
                clean_name = name.strip()
                if len(clean_name) >= 3 and clean_name.lower() not in {"unknown", "candidate", "test candidate", "empty profile", "approval candidate"}:
                    cursor.execute("SELECT * FROM candidates WHERE LOWER(TRIM(name)) = LOWER(?) LIMIT 1", (clean_name,))
                    row = cursor.fetchone()
                    if row:
                        cand = self._row_to_candidate(row)
                        cand["_match_type"] = "NAME_WARNING"
                        cand["_match_reason"] = (
                            f"Potential name match with existing candidate '{cand.get('candidate_name')}' (ID: {cand.get('id')}). "
                            f"Contact details differ; review recommended."
                        )
                        return cand

        return None

    def get_candidate(self, candidate_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves a single candidate by ID."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM candidates WHERE id = ?", (candidate_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_candidate(row)
        return None

    def get_all_candidates(self, search_query: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetches all candidates with optional keyword search across name, email, skills, and summary."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if search_query and search_query.strip():
                param = f"%{search_query.strip().lower()}%"
                cursor.execute("""
                SELECT * FROM candidates
                WHERE LOWER(name) LIKE ? OR LOWER(email) LIKE ?
                   OR LOWER(skills_explicit_json) LIKE ? OR LOWER(keywords_json) LIKE ?
                   OR LOWER(professional_summary) LIKE ?
                ORDER BY created_at DESC
                """, (param, param, param, param, param))
            else:
                cursor.execute("SELECT * FROM candidates ORDER BY created_at DESC")
            rows = cursor.fetchall()
            return [self._row_to_candidate(r) for r in rows]

    def _row_to_candidate(self, row: sqlite3.Row) -> Dict[str, Any]:
        """Maps SQLite Row to candidate profile dict with deserialized JSON lists."""
        d = dict(row)
        for key in [
            "employment_history_json", "education_json", "skills_explicit_json",
            "skills_derived_json", "keywords_json", "certifications_json",
            "licences_json", "training_json", "volunteer_json", "languages_json",
            "source_evidence_json"
        ]:
            raw_val = d.pop(key, "[]")
            clean_key = key.replace("_json", "")
            try:
                d[clean_key] = json.loads(raw_val) if raw_val else ([] if "evidence" not in clean_key else {})
            except Exception:
                d[clean_key] = [] if "evidence" not in clean_key else {}
        d["candidate_name"] = d.pop("name", None)
        d["candidate_id"] = d.get("id")
        return d

    # -------------------------------------------------------------
    # Job Operations
    # -------------------------------------------------------------
    def save_job(self, job_dict: Dict[str, Any]) -> str:
        """Saves or updates a Job Description."""
        now = datetime.now(timezone.utc).isoformat()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            jid = job_dict.get("id")
            cursor.execute("""
            INSERT INTO jobs (
                id, title, description, required_skills_json, preferred_skills_json,
                min_experience_years, education_requirements, other_conditions,
                weights_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title=excluded.title,
                description=excluded.description,
                required_skills_json=excluded.required_skills_json,
                preferred_skills_json=excluded.preferred_skills_json,
                min_experience_years=excluded.min_experience_years,
                education_requirements=excluded.education_requirements,
                other_conditions=excluded.other_conditions,
                weights_json=excluded.weights_json,
                updated_at=excluded.updated_at
            """, (
                jid,
                job_dict.get("title", "Untitled Role"),
                job_dict.get("description", ""),
                json.dumps(job_dict.get("required_skills", []), default=str),
                json.dumps(job_dict.get("preferred_skills", []), default=str),
                float(job_dict.get("min_experience_years", 0.0) or 0.0),
                job_dict.get("education_requirements", ""),
                job_dict.get("other_conditions", ""),
                json.dumps(job_dict.get("weights", {}), default=str),
                now,
                now
            ))
            conn.commit()
            return jid

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves a single Job by ID."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM jobs WHERE id = ?", (job_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_job(row)
        return None

    def get_all_jobs(self) -> List[Dict[str, Any]]:
        """Retrieves all jobs ordered by recent creation."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM jobs ORDER BY created_at DESC")
            return [self._row_to_job(r) for r in cursor.fetchall()]

    def _row_to_job(self, row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        for key in ["required_skills_json", "preferred_skills_json", "weights_json"]:
            raw_val = d.pop(key, None)
            clean_key = key.replace("_json", "")
            try:
                d[clean_key] = json.loads(raw_val) if raw_val else ([] if "weights" not in clean_key else {})
            except Exception:
                d[clean_key] = [] if "weights" not in clean_key else {}
        return d

    # -------------------------------------------------------------
    # Application & Matching Operations
    # -------------------------------------------------------------
    def save_application(self, app_dict: Dict[str, Any]) -> str:
        """Records candidate application matching result."""
        now = datetime.now(timezone.utc).isoformat()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            aid = app_dict.get("id")
            cursor.execute("""
            INSERT INTO applications (
                id, candidate_id, job_id, batch_id, matching_score,
                score_breakdown_json, matched_skills_json, missing_skills_json,
                experience_evidence, matching_explanation, review_recommendation,
                processing_outcome, recruiter_decision, notes, processed_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                matching_score=excluded.matching_score,
                score_breakdown_json=excluded.score_breakdown_json,
                matched_skills_json=excluded.matched_skills_json,
                missing_skills_json=excluded.missing_skills_json,
                experience_evidence=excluded.experience_evidence,
                matching_explanation=excluded.matching_explanation,
                review_recommendation=excluded.review_recommendation,
                processing_outcome=excluded.processing_outcome,
                recruiter_decision=excluded.recruiter_decision,
                notes=excluded.notes,
                updated_at=excluded.updated_at
            """, (
                aid,
                app_dict.get("candidate_id"),
                app_dict.get("job_id"),
                app_dict.get("batch_id"),
                float(app_dict.get("matching_score", 0.0) or 0.0),
                json.dumps(app_dict.get("score_breakdown", {}), default=str),
                json.dumps(app_dict.get("matched_skills", []), default=str),
                json.dumps(app_dict.get("missing_skills", []), default=str),
                app_dict.get("experience_evidence", ""),
                app_dict.get("matching_explanation", ""),
                app_dict.get("review_recommendation", ""),
                app_dict.get("processing_outcome", "PENDING"),
                app_dict.get("recruiter_decision", "PENDING_REVIEW"),
                app_dict.get("notes", ""),
                now,
                now
            ))
            conn.commit()
            return aid

    def update_recruiter_decision(self, app_id: str, decision: str, notes: Optional[str] = None):
        """Allows recruiters to set selection decisions (e.g., SELECTED_FOR_REVIEW, SHORTLISTED, REJECTED)."""
        now = datetime.now(timezone.utc).isoformat()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if notes is not None:
                cursor.execute("""
                UPDATE applications
                SET recruiter_decision = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """, (decision, notes, now, app_id))
            else:
                cursor.execute("""
                UPDATE applications
                SET recruiter_decision = ?, updated_at = ?
                WHERE id = ?
                """, (decision, now, app_id))
            conn.commit()

    def get_applications_for_job(self, job_id: str) -> List[Dict[str, Any]]:
        """Retrieves all candidate applications for a specified job."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT a.*, c.name as candidate_name, c.email as candidate_email,
                   c.total_experience_years, c.source_filename
            FROM applications a
            JOIN candidates c ON a.candidate_id = c.id
            WHERE a.job_id = ?
            ORDER BY a.matching_score DESC
            """, (job_id,))
            rows = cursor.fetchall()
            return [self._row_to_app(r) for r in rows]

    def get_application_by_candidate_and_job(self, candidate_id: str, job_id: str) -> Optional[Dict[str, Any]]:
        """Finds application record for a given candidate and job."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT a.*, c.name as candidate_name, c.email as candidate_email
            FROM applications a
            JOIN candidates c ON a.candidate_id = c.id
            WHERE a.candidate_id = ? AND a.job_id = ?
            LIMIT 1
            """, (candidate_id, job_id))
            row = cursor.fetchone()
            if row:
                return self._row_to_app(row)
        return None

    def _row_to_app(self, row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        for key in ["score_breakdown_json", "matched_skills_json", "missing_skills_json"]:
            raw_val = d.pop(key, None)
            clean_key = key.replace("_json", "")
            try:
                d[clean_key] = json.loads(raw_val) if raw_val else ([] if "skills" in clean_key else {})
            except Exception:
                d[clean_key] = [] if "skills" in clean_key else {}
        return d

    # -------------------------------------------------------------
    # Batch Processing Operations
    # -------------------------------------------------------------
    def save_batch(self, batch_dict: Dict[str, Any]):
        """Creates or updates a processing batch entry."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO processing_batches (
                id, job_id, total_records, successful_records, skipped_records,
                failed_records, pending_records, selected_for_review_records,
                started_at, completed_at, duration_seconds, status, retry_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                total_records=excluded.total_records,
                successful_records=excluded.successful_records,
                skipped_records=excluded.skipped_records,
                failed_records=excluded.failed_records,
                pending_records=excluded.pending_records,
                selected_for_review_records=excluded.selected_for_review_records,
                completed_at=excluded.completed_at,
                duration_seconds=excluded.duration_seconds,
                status=excluded.status,
                retry_count=excluded.retry_count
            """, (
                batch_dict["id"],
                batch_dict.get("job_id"),
                batch_dict.get("total_records", 0),
                batch_dict.get("successful_records", 0),
                batch_dict.get("skipped_records", 0),
                batch_dict.get("failed_records", 0),
                batch_dict.get("pending_records", 0),
                batch_dict.get("selected_for_review_records", 0),
                batch_dict.get("started_at"),
                batch_dict.get("completed_at"),
                batch_dict.get("duration_seconds", 0.0),
                batch_dict.get("status", "IN_PROGRESS"),
                batch_dict.get("retry_count", 0)
            ))
            conn.commit()

    def get_applications_for_batch(self, batch_id: str) -> List[Dict[str, Any]]:
        """Retrieves all candidate application rows associated with a batch."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT a.*, c.name as candidate_name, c.email as candidate_email,
                   c.total_experience_years, c.source_filename
            FROM applications a
            LEFT JOIN candidates c ON a.candidate_id = c.id
            WHERE a.batch_id = ?
            ORDER BY a.matching_score DESC
            """, (batch_id,))
            rows = cursor.fetchall()
            return [self._row_to_app(r) for r in rows]

    def get_batch(self, batch_id: str) -> Optional[Dict[str, Any]]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM processing_batches WHERE id = ?", (batch_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_all_batches(self) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT b.*, j.title as job_title
            FROM processing_batches b
            LEFT JOIN jobs j ON b.job_id = j.id
            ORDER BY b.started_at DESC
            """)
            return [dict(r) for r in cursor.fetchall()]

    # -------------------------------------------------------------
    # Audit Logs Operations (PII-Safe)
    # -------------------------------------------------------------
    def add_log(self, batch_id: Optional[str], candidate_id: Optional[str],
                candidate_identifier: str, level: str, stage: str, message: str):
        """Records an audit log entry stripped of PII."""
        now = datetime.now(timezone.utc).isoformat()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO processing_logs (
                batch_id, candidate_id, candidate_identifier, level, stage, message, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (batch_id, candidate_id, candidate_identifier, level, stage, message, now))
            conn.commit()

    def get_logs(self, batch_id: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if batch_id:
                cursor.execute("""
                SELECT * FROM processing_logs WHERE batch_id = ? ORDER BY id DESC LIMIT ?
                """, (batch_id, limit))
            else:
                cursor.execute("SELECT * FROM processing_logs ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(r) for r in cursor.fetchall()]

    # -------------------------------------------------------------
    # Communication Operations
    # -------------------------------------------------------------
    def save_communication(self, comm_dict: Dict[str, Any]) -> str:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cid = comm_dict["id"]
            cursor.execute("""
            INSERT INTO communications (
                id, candidate_id, job_id, recipient_email, template_type,
                subject, body, status, approved_by_recruiter, sent_at, error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                subject=excluded.subject,
                body=excluded.body,
                status=excluded.status,
                approved_by_recruiter=excluded.approved_by_recruiter,
                sent_at=excluded.sent_at,
                error_message=excluded.error_message
            """, (
                cid,
                comm_dict["candidate_id"],
                comm_dict.get("job_id"),
                comm_dict["recipient_email"],
                comm_dict["template_type"],
                comm_dict["subject"],
                comm_dict["body"],
                comm_dict.get("status", "DRAFT"),
                1 if comm_dict.get("approved_by_recruiter") else 0,
                comm_dict.get("sent_at"),
                comm_dict.get("error_message")
            ))
            conn.commit()
            return cid

    def get_communications_for_candidate(self, candidate_id: str) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT c.*, j.title as job_title
            FROM communications c
            LEFT JOIN jobs j ON c.job_id = j.id
            WHERE c.candidate_id = ?
            ORDER BY c.sent_at DESC, c.id DESC
            """, (candidate_id,))
            return [dict(r) for r in cursor.fetchall()]

    def get_all_communications(self) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT c.*, cand.name as candidate_name, j.title as job_title
            FROM communications c
            JOIN candidates cand ON c.candidate_id = cand.id
            LEFT JOIN jobs j ON c.job_id = j.id
            ORDER BY c.id DESC
            """)
            return [dict(r) for r in cursor.fetchall()]

    # -------------------------------------------------------------
    # Dashboard KPI Aggregations
    # -------------------------------------------------------------
    def get_dashboard_metrics(self) -> Dict[str, Any]:
        """Calculates global metrics for the recruiter dashboard."""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # 1. Total Raw Candidates in Table
            cursor.execute("SELECT COUNT(*) FROM candidates")
            total_candidates = cursor.fetchone()[0]

            # 2. Distinct Unique Candidates (Deduplicated by normalized email or unique ID)
            cursor.execute("""
            SELECT COUNT(DISTINCT CASE 
                WHEN email IS NOT NULL AND TRIM(email) != '' 
                THEN LOWER(TRIM(email)) 
                ELSE id 
            END) FROM candidates
            """)
            unique_candidates = cursor.fetchone()[0]

            # 3. Total Job Postings (all catalog jobs are active)
            cursor.execute("SELECT COUNT(*) FROM jobs")
            total_jobs = cursor.fetchone()[0]

            # 4. Total Processing Batches
            cursor.execute("SELECT COUNT(*) FROM processing_batches")
            total_batches = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM processing_batches WHERE status = 'COMPLETED'")
            successful_batches = cursor.fetchone()[0]

            # 5. Candidate-Job Application Evaluation Records
            cursor.execute("SELECT COUNT(*) FROM applications WHERE processing_outcome = 'SUCCESS'")
            successful_applications = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM applications WHERE processing_outcome = 'SKIPPED'")
            skipped_applications = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM applications WHERE processing_outcome = 'FAILED'")
            failed_applications = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM applications WHERE recruiter_decision = 'PENDING_REVIEW'")
            pending_review = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM applications WHERE recruiter_decision IN ('SELECTED_FOR_REVIEW', 'SHORTLISTED')")
            selected_for_review = cursor.fetchone()[0]

            # 6. Candidate Communications
            cursor.execute("SELECT COUNT(*) FROM communications WHERE status IN ('PENDING_APPROVAL', 'DRAFT') AND approved_by_recruiter = 0")
            pending_communications = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM communications WHERE status = 'APPROVED' OR approved_by_recruiter = 1")
            approved_communications = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM communications WHERE status IN ('SENT', 'TEST_SENT')")
            communications_sent = cursor.fetchone()[0]

            return {
                "total_candidates": total_candidates,
                "unique_candidates": unique_candidates,
                "total_jobs": total_jobs,
                "active_jobs": total_jobs,
                "total_batches": total_batches,
                "resumes_processed": successful_applications,
                "successful_applications": successful_applications,
                "successful_records": successful_applications,
                "skipped_applications": skipped_applications,
                "skipped_records": skipped_applications,
                "failed_applications": failed_applications,
                "failed_records": failed_applications,
                "pending_review": pending_review,
                "selected_for_review": selected_for_review,
                "successful_batches": successful_batches,
                "pending_communications": pending_communications,
                "pending_approvals": pending_communications,
                "approved_communications": approved_communications,
                "communications_sent": communications_sent,
            }
