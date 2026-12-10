import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager

from dotenv import load_dotenv

import json

import pandas as pd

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

    Returns:
        list[dict]: Candidate records.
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

        candidate = {

            "Candidate_ID": row["id"],

            "Candidate_Name": row["name"],

            "Location": row["location"],

            "Professional_Summary": row["professional_summary"],

            "Skills_Explicit": parse_json_field(
                row["skills_explicit_json"]
            ),

            "Skills_Derived": parse_json_field(
                row["skills_derived_json"]
            ),

            "Extracted_Skills": (
                parse_json_field(row["skills_explicit_json"])
                +
                parse_json_field(row["skills_derived_json"])
            ),

            "Extracted_Keywords": parse_json_field(
                row["keywords_json"]
            ),

            "Years_of_Experience": row["total_experience_years"],

            "Qualifications": parse_json_field(
                row["education_json"]
            ),

            "Employment_History": parse_json_field(
                row["employment_history_json"]
            ),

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
            )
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