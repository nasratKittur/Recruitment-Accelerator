import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager

from dotenv import load_dotenv

import json

import pandas as pd

import re
import uuid
from datetime import datetime, timezone

# --------------------------------------------------
# 1. Load environment configuration
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


# --------------------------------------------------
# 2. Read and validate database path
# --------------------------------------------------

DATABASE_PATH_VALUE = os.getenv("RECRUITMENT_DB_PATH")

if not DATABASE_PATH_VALUE:
    raise RuntimeError(
        "RECRUITMENT_DB_PATH environment variable is not configured."
    )

DATABASE_PATH = Path(DATABASE_PATH_VALUE).expanduser().resolve()

if not DATABASE_PATH.is_file():
    raise FileNotFoundError(
        f"Recruitment database not found: {DATABASE_PATH}"
    )


# --------------------------------------------------
# 3. Create database connection
# --------------------------------------------------

def get_connection():
    """
    Return a connection to the existing recruitment database.
    Does not create a missing database file.
    """

    connection_uri = DATABASE_PATH.as_uri() + "?mode=rw"

    connection = sqlite3.connect(
        connection_uri,
        uri=True,
        timeout=15
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")

    return connection


# --------------------------------------------------
# 4. Connection context manager
# --------------------------------------------------

@contextmanager
def get_db_connection():
    """
    Open a database connection and close it safely.

    Commits successful operations and rolls back
    failed operations.
    """

    connection = get_connection()

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# --------------------------------------------------
# 5. Transaction context manager
# --------------------------------------------------

@contextmanager
def transaction():
    """
    Provide an explicit transaction for database writes.
    """

    with get_db_connection() as connection:
        try:
            yield connection

        except Exception:
            raise


# --------------------------------------------------
# 6. Execute SELECT queries
# --------------------------------------------------

def execute_query(query, parameters=()):
    """
    Execute a SELECT query and return all matching rows.
    """

    with get_db_connection() as connection:
        cursor = connection.execute(query, parameters)

        return cursor.fetchall()


# --------------------------------------------------
# 7. Execute INSERT, UPDATE and DELETE queries
# --------------------------------------------------

def execute_write(query, parameters=()):
    """
    Execute a write query and commit the transaction.
    """

    with get_db_connection() as connection:
        cursor = connection.execute(query, parameters)

        return cursor.rowcount

# --------------------------------------------------
# 8. Retrieves Candidate Information
# --------------------------------------------------

def parse_json_field(value):
    """
    Convert a JSON string from SQLite into a Python object.

    Returns an empty list when the database value is empty
    or cannot be decoded.
    """

    if not value:
        return []

    try:
        return json.loads(value)

    except (json.JSONDecodeError, TypeError):
        return []


def get_all_candidates():
    """
    Retrieve all candidate profiles from the shared
    Recruitment Accelerator SQLite database.
    """

    query = """
        SELECT
            id,
            name,
            location,
            professional_summary,
            skills_explicit_json,
            skills_derived_json,
            keywords_json,
            total_experience_years,
            education_json,
            employment_history_json,
            certifications_json,
            licences_json,
            training_json,
            languages_json

        FROM candidates

        ORDER BY name
    """

    with get_db_connection() as connection:
        rows = connection.execute(query).fetchall()

    candidates = []

    for row in rows:

        # Parse each JSON field once.
        explicit_skills = parse_json_field(
            row["skills_explicit_json"]
        )

        derived_skills = parse_json_field(
            row["skills_derived_json"]
        )

        education = parse_json_field(
            row["education_json"]
        )

        employment_history = parse_json_field(
            row["employment_history_json"]
        )

        candidate = {

            "Candidate_ID": row["id"],

            "Candidate_Name": row["name"],

            "Location": row["location"],

            "Professional_Summary": row["professional_summary"],

            "Skills_Explicit": explicit_skills,

            "Skills_Derived": derived_skills,

            "Extracted_Skills": (
                explicit_skills + derived_skills
            ),

            "Extracted_Keywords": parse_json_field(
                row["keywords_json"]
            ),

            "Years_of_Experience": row[
                "total_experience_years"
            ],

            "Qualifications": education,

            "Education": education,

            "Employment_History": employment_history,

            "Certifications": parse_json_field(
                row["certifications_json"]
            ),

            "Licences": parse_json_field(
                row["licences_json"]
            ),

            "Training": parse_json_field(
                row["training_json"]
            ),

            "Languages": parse_json_field(
                row["languages_json"]
            ),
        }

        candidates.append(candidate)

    return candidates

# --------------------------------------------------
# 9. Candidate Loading Function
# --------------------------------------------------

def load_candidates_from_database():

    """
    Retrieve candidate records from SQLite
    and convert them into a Pandas DataFrame.
    """

    candidates = get_all_candidates()

    if not candidates:

        print("No candidates found in the database.")

        return pd.DataFrame()

    candidates_df = pd.DataFrame(candidates)

    print(
        f"Successfully loaded {len(candidates_df)} "
        "candidates from SQLite."
    )

    return candidates_df

# --------------------------------------------------
# 10. Job Retrieval Functions
# --------------------------------------------------

import json


def parse_job_json(value):
    """
    Convert JSON fields stored in SQLite into Python objects.
    """

    if not value:
        return []

    try:
        return json.loads(value)

    except (json.JSONDecodeError, TypeError):
        return []


def get_all_jobs():
    """
    Retrieve all jobs from the shared Recruitment Accelerator
    SQLite database.

    Returns:
        list[dict]: Available job records.
    """

    query = """
        SELECT
            id,
            title,
            description,
            required_skills_json,
            preferred_skills_json,
            min_experience_years,
            education_requirements,
            other_conditions,
            weights_json

        FROM jobs

        ORDER BY title
    """

    with get_db_connection() as connection:

        rows = connection.execute(query).fetchall()

    jobs = []

    for row in rows:

        job = {

            "Job_ID": row["id"],

            "Job_Title": row["title"],

            "Job_Description": row["description"],

            "Required_Skills": parse_job_json(
                row["required_skills_json"]
            ),

            "Preferred_Skills": parse_job_json(
                row["preferred_skills_json"]
            ),

            "Required_Experience": row["min_experience_years"],

            "Education_Requirements": row["education_requirements"],

            "Other_Conditions": row["other_conditions"],

            "Weights": parse_job_json(
                row["weights_json"]
            )
        }

        jobs.append(job)

    return jobs


def get_job_by_id(job_id):
    """
    Retrieve one specific job using its database ID.

    Args:
        job_id: Existing job ID.

    Returns:
        dict or None: Job information.
    """

    query = """
        SELECT
            id,
            title,
            description,
            required_skills_json,
            preferred_skills_json,
            min_experience_years,
            education_requirements,
            other_conditions,
            weights_json

        FROM jobs

        WHERE id = ?
    """

    with get_db_connection() as connection:

        row = connection.execute(
            query,
            (job_id,)
        ).fetchone()

    if row is None:
        return None

    return {

        "Job_ID": row["id"],

        "Job_Title": row["title"],

        "Job_Description": row["description"],

        "Required_Skills": parse_job_json(
            row["required_skills_json"]
        ),

        "Preferred_Skills": parse_job_json(
            row["preferred_skills_json"]
        ),

        "Required_Experience": row["min_experience_years"],

        "Education_Requirements": row["education_requirements"],

        "Other_Conditions": row["other_conditions"],

        "Weights": parse_job_json(
            row["weights_json"]
        )
    }

# --------------------------------------------------
# 11. PHASE 6 - SAVE PROCESSED JOB
# --------------------------------------------------

def _current_timestamp():
    return datetime.now(timezone.utc).isoformat()


def _json_dumps(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def _clean_value(value, default=None):
    if value is None:
        return default

    try:
        if pd.isna(value):
            return default
    except (TypeError, ValueError):
        pass

    return value


def _extract_minimum_experience(value):
    """
    Extract minimum years from values such as:
    3 years
    3-5 years
    3–5 years
    """

    if value is None:
        return 0.0

    match = re.search(r"\d+(?:\.\d+)?", str(value))

    return float(match.group()) if match else 0.0


def save_processed_job(job_data):
    """
    Save a processed Project 2 job into the shared jobs table.

    Returns:
        str: Job ID
    """

    now = _current_timestamp()

    job_id = job_data.get("job_id")

    if not job_id:
        job_id = f"JOB-{uuid.uuid4().hex[:12].upper()}"

    title = job_data.get("job_title") or "Untitled Job"

    description = job_data.get("cleaned_job_text", "")

    required_skills = job_data.get("required_skills", [])

    required_experience = job_data.get(
        "required_experience"
    )

    qualifications = job_data.get("qualifications")

    other_conditions = {
        "domain": job_data.get("domain"),
        "domain_confidence": job_data.get("domain_confidence"),
        "domain_evidence": job_data.get("domain_evidence", []),
        "number_of_openings": job_data.get("number_of_openings"),
        "source_fields": job_data.get("source_fields", {}),
        "quality_check": job_data.get("quality_check", {})
    }

    with get_db_connection() as connection:

        existing_job = connection.execute(
            "SELECT id FROM jobs WHERE id = ?",
            (job_id,)
        ).fetchone()

        if existing_job:

            connection.execute(
                """
                UPDATE jobs
                SET
                    title = ?,
                    description = ?,
                    required_skills_json = ?,
                    min_experience_years = ?,
                    education_requirements = ?,
                    other_conditions = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    title,
                    description,
                    _json_dumps(required_skills),
                    _extract_minimum_experience(required_experience),
                    qualifications,
                    _json_dumps(other_conditions),
                    now,
                    job_id
                )
            )

        else:

            connection.execute(
                """
                INSERT INTO jobs (
                    id,
                    title,
                    description,
                    required_skills_json,
                    preferred_skills_json,
                    min_experience_years,
                    education_requirements,
                    other_conditions,
                    weights_json,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    title,
                    description,
                    _json_dumps(required_skills),
                    _json_dumps([]),
                    _extract_minimum_experience(required_experience),
                    qualifications,
                    _json_dumps(other_conditions),
                    _json_dumps({}),
                    now,
                    now
                )
            )

    #print(f"Job saved successfully. Job ID: {job_id}")

    return job_id


# --------------------------------------------------
# 12. PHASE 6 - SAVE TALENT POOL MATCHES
# --------------------------------------------------

def _as_text(value):
    value = _clean_value(value, "")

    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(item) for item in value)

    if isinstance(value, dict):
        return _json_dumps(value)

    return str(value).strip()


def _as_list(value):
    value = _clean_value(value, [])

    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value if str(item).strip()]

    if isinstance(value, str):
        return [
            item.strip()
            for item in re.split(r"[,;\n|]+", value)
            if item.strip()
        ]

    return []


def save_talent_pool_matches(results, job_id):
    """
    Save all evaluated candidate matches.

    Existing recruiter decisions and notes are preserved
    when the same candidate/job match is updated.
    """

    if results is None or results.empty:
        print("No candidate matches available to save.")
        return 0

    now = _current_timestamp()

    saved_count = 0
    updated_count = 0

    with get_db_connection() as connection:

        # Verify Phase 6 migration.
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(applications)"
            ).fetchall()
        }

        if "record_type" not in columns:
            raise RuntimeError(
                "Phase 6 migration is incomplete. "
                "Run python -m src.phase6_database_migration"
            )

        for _, row in results.iterrows():

            candidate_id = _as_text(
                row.get("Candidate_ID")
            )

            if not candidate_id:
                print("Skipping result without Candidate_ID.")
                continue

            ranking_score = _clean_value(
                row.get("Ranking_Score")
            )

            if ranking_score is None:
                ranking_score = _clean_value(
                    row.get("Final_Score"), 0
                )

            score_breakdown = {
                "ranking_score": ranking_score,
                "keyword_score": _clean_value(
                    row.get("Keyword_Score")
                ),
                "semantic_similarity": _clean_value(
                    row.get("Semantic_Similarity")
                ),
                "final_score": _clean_value(
                    row.get("Final_Score")
                ),
                "domain_match": _clean_value(
                    row.get("Domain_Match")
                ),
                "domain_match_status": _clean_value(
                    row.get("Domain_Match_Status")
                )
            }

            matched_skills = _as_list(
                row.get("Matched_Keywords")
            )

            missing_skills = _as_list(
                row.get("Missing_JD_Requirements")
            )

            experience_evidence = _as_text(
                row.get("Evidence_Sentences")
            )

            explanation = _as_text(
                row.get("Match_Explanation")
            )

            ranking_explanation = _as_text(
                row.get("Ranking_Explanation")
            )

            if ranking_explanation:
                explanation = (
                    f"{explanation}\n\n"
                    f"Ranking explanation: {ranking_explanation}"
                ).strip()

            recommendation = _as_text(
                row.get("Recommendation_Status")
            )

            recommendation_reason = _as_text(
                row.get("Recommendation_Reason")
            )

            if recommendation_reason:
                recommendation = (
                    f"{recommendation}: {recommendation_reason}"
                    if recommendation
                    else recommendation_reason
                )

            existing = connection.execute(
                """
                SELECT id
                FROM applications
                WHERE candidate_id = ?
                  AND job_id = ?
                  AND record_type = 'TALENT_POOL_MATCH'
                """,
                (candidate_id, job_id)
            ).fetchone()

            if existing:

                connection.execute(
                    """
                    UPDATE applications
                    SET
                        matching_score = ?,
                        score_breakdown_json = ?,
                        matched_skills_json = ?,
                        missing_skills_json = ?,
                        experience_evidence = ?,
                        matching_explanation = ?,
                        review_recommendation = ?,
                        processing_outcome = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        float(ranking_score or 0),
                        _json_dumps(score_breakdown),
                        _json_dumps(matched_skills),
                        _json_dumps(missing_skills),
                        experience_evidence,
                        explanation,
                        recommendation,
                        "COMPLETED",
                        now,
                        existing["id"]
                    )
                )

                updated_count += 1

            else:

                match_id = (
                    f"MATCH-{uuid.uuid4().hex[:12].upper()}"
                )

                connection.execute(
                    """
                    INSERT INTO applications (
                        id,
                        candidate_id,
                        job_id,
                        matching_score,
                        score_breakdown_json,
                        matched_skills_json,
                        missing_skills_json,
                        experience_evidence,
                        matching_explanation,
                        review_recommendation,
                        processing_outcome,
                        recruiter_decision,
                        processed_at,
                        updated_at,
                        record_type
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        match_id,
                        candidate_id,
                        job_id,
                        float(ranking_score or 0),
                        _json_dumps(score_breakdown),
                        _json_dumps(matched_skills),
                        _json_dumps(missing_skills),
                        experience_evidence,
                        explanation,
                        recommendation,
                        "COMPLETED",
                        "PENDING_REVIEW",
                        now,
                        now,
                        "TALENT_POOL_MATCH"
                    )
                )

                saved_count += 1

    print("\n========== DATABASE MATCH SUMMARY ==========")
    print("New matches saved:", saved_count)
    print("Existing matches updated:", updated_count)
    print("Total processed:", saved_count + updated_count)

    return saved_count + updated_count