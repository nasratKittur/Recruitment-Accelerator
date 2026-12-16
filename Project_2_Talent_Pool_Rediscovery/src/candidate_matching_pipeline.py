import json
import re
import sqlite3
from pathlib import Path

import pandas as pd

from src.embedding_store import cosine_similarity

from src.vector_database import (
    get_candidate_embedding,
    get_job_embedding,
    get_vector_database_summary,
)

from src.vector_search import retrieve_top_candidates

from src.matching import match_candidate
from src.ranking import rank_candidates
from src.candidate_evidence import (
    check_missing_jd_requirements,
    explain_candidate_match,
)

from src.domain_classifier import classify_candidate

from src.database import (
    DATABASE_PATH,
    load_candidates_from_database,
    save_processed_job,
    save_talent_pool_matches,
)

print("Shared database:", DATABASE_PATH)

# --------------------------------------------------
# FILE PATHS
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[1]

JD_FILE = PROJECT_ROOT / "results" / "jd_output.json"

OUTPUT_FILE = (
    PROJECT_ROOT / "results" / "candidate_matching_results.csv"
)

ROLE_TITLE_ENDINGS = {
    "accountant",
    "administrator",
    "agent",
    "analyst",
    "assistant",
    "associate",
    "consultant",
    "coordinator",
    "developer",
    "director",
    "driver",
    "engineer",
    "executive",
    "manager",
    "officer",
    "operator",
    "representative",
    "specialist",
    "supervisor",
    "technician",
}

# --------------------------------------------------
# VECTOR SEARCH CONFIGURATION
# --------------------------------------------------

TOP_K_CANDIDATES = 100

# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def clean_text(value):
    """Convert values, including structured JSON data, into clean text."""

    if value is None:
        return ""

    if isinstance(value, dict):
        return " ".join(
            clean_text(item)
            for item in value.values()
            if item is not None
        )

    if isinstance(value, (list, tuple, set)):
        return ", ".join(
            clean_text(item)
            for item in value
            if item is not None
        )

    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass

    text = str(value).strip()

    if text.casefold() in {"nan", "none", "null", "n/a", "na"}:
        return ""

    return text

def normalize_column_name(name):
    """Normalize column names to support naming variations."""

    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def find_column(data, possible_names):
    """Find a column using alternative names."""

    normalized_columns = {
        normalize_column_name(column): column
        for column in data.columns
    }

    for name in possible_names:
        column = normalized_columns.get(
            normalize_column_name(name)
        )

        if column is not None:
            return column

    return None


def get_field(row, column):
    """Safely retrieve a candidate field."""

    if column is None:
        return ""

    return clean_text(row.get(column, ""))


def split_items(value):
    """Split comma-, semicolon-, pipe-, or line-separated values."""

    text = clean_text(value)

    if not text:
        return []

    return [
        item.strip()
        for item in re.split(r"[,;\n|]+", text)
        if item.strip()
    ]


def is_role_title_keyword(value):
    """Identify role labels that should not count as skill evidence."""
    words = clean_text(value).casefold().split()
    return bool(words) and (
        words[-1] in ROLE_TITLE_ENDINGS
        or (len(words) == 1 and words[0] in {"bookkeeper", "receptionist"})
    )


def combine_unique_items(*groups):
    """Combine lists while removing duplicate items."""

    combined = []
    seen = set()

    for group in groups:
        for item in group:
            item = clean_text(item)

            if not item:
                continue

            key = item.casefold()

            if key not in seen:
                combined.append(item)
                seen.add(key)

    return combined


def make_profile_text(values):
    """Combine available candidate information into profile text."""

    cleaned_values = []

    for value in values:
        value = clean_text(value)

        if value:
            cleaned_values.append(value)

    return " ".join(cleaned_values)

# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------
def extract_candidate_job_title(employment_history):
    """
    Extract a reliable job title from candidate employment history.

    Rejects:
    - Date-related records
    - Location-related records
    - Job responsibility descriptions
    - Sentence-like records

    Assumes employment history is ordered newest first.
    """

    if isinstance(employment_history, str):

        try:
            employment_history = json.loads(
                employment_history
            )

        except json.JSONDecodeError:
            return ""

    if not isinstance(employment_history, list):
        return ""

    action_words = {
        "designed",
        "developed",
        "implemented",
        "optimized",
        "deployed",
        "managed",
        "created",
        "maintained",
        "worked",
        "responsible",
        "assisted",
        "performed",
        "built",
        "configured",
        "automated",
        "supported",
        "led",
        "handled",
        "conducted",
    }

    date_pattern = re.compile(
        r"\b(19|20)\d{2}\b|present|current|"
        r"jan|feb|mar|apr|may|jun|jul|aug|"
        r"sep|oct|nov|dec",
        re.IGNORECASE,
    )

    location_pattern = re.compile(
        r"\b(hyderabad|bengaluru|bangalore|pune|"
        r"mumbai|delhi|chennai|ahmedabad)\b",
        re.IGNORECASE,
    )

    for record in employment_history:

        if not isinstance(record, dict):
            continue

        title = clean_text(
            record.get("job_title")
        )

        if not title:
            continue

        first_word = title.split()[0].casefold()

        # Reject responsibility descriptions.
        if first_word in action_words:
            continue

        # Reject dates.
        if date_pattern.search(title):
            continue

        # Reject location information.
        if location_pattern.search(title):
            continue

        # Reject sentence-like descriptions.
        if title.endswith("."):
            continue

        # Reject unusually long descriptions.
        if len(title.split()) > 10:
            continue

        # Remove company name or additional information.
        for separator in [" – ", " - ", " | "]:

            if separator in title:
                title = title.split(separator)[0].strip()
                break

        if title:
            return title

    return ""


# --------------------------------------------------
# LOAD PROCESSED JOB DESCRIPTION
# --------------------------------------------------

def load_processed_jd(file_path):
    """Load the processed JD generated by jd_pipeline.py."""

    if not file_path.is_file():
        raise FileNotFoundError(
            f"Processed JD not found: {file_path}\n"
            "Run: python -m src.jd_pipeline"
        )

    with file_path.open("r", encoding="utf-8") as file:
        jd = json.load(file)

    job_title = clean_text(jd.get("job_title"))
    jd_text = clean_text(jd.get("cleaned_job_text"))

    if not jd_text:
        raise ValueError(
            "The processed JD contains no usable job description."
        )

    required_skills = jd.get("required_skills", [])
    extracted_keywords = jd.get("keywords", [])

    if not isinstance(required_skills, list):
        required_skills = split_items(required_skills)

    if not isinstance(extracted_keywords, list):
        extracted_keywords = split_items(extracted_keywords)

    required_skills = [
        clean_text(item)
        for item in required_skills
        if clean_text(item)
    ]

    extracted_keywords = [
        clean_text(item)
        for item in extracted_keywords
        if clean_text(item)
    ]

    combined_keywords = combine_unique_items(
        required_skills,
        extracted_keywords,
    )

    if not combined_keywords:
        raise ValueError(
            "No JD keywords or required skills were found."
        )

    return (
        jd,
        job_title,
        jd_text,
        combined_keywords,
        required_skills,
    )


# --------------------------------------------------
# MAIN PIPELINE
# --------------------------------------------------

def main():

    print("\n===== TALENT POOL REDISCOVERY AGENT =====")

    # The recruiter enters and processes the JD separately using
    # src/jd_pipeline.py. This pipeline reads that processed JSON file
    # and retrieves candidate records from the shared SQLite database.
    try:
        print("\nLoading processed job description from JSON...")

        (
            jd,
            job_title,
            jd_text,
            jd_keywords,
            required_skills,
        ) = load_processed_jd(JD_FILE)

        # --------------------------------------------------
        # ENSURE JOB EXISTS IN SHARED DATABASE
        # --------------------------------------------------

        job_id = save_processed_job(jd)

        # Keep the generated ID in the processed JD JSON.
        jd["job_id"] = job_id

        JD_FILE.write_text(
            json.dumps(jd, indent=4, ensure_ascii=False),
            encoding="utf-8",
        )

        print("\nJob information:")
        print("Job ID:", job_id)
        print("Job title:", job_title)

        print("\nLoading candidates from shared SQLite database...")
        candidates = load_candidates_from_database()

        if candidates is None or candidates.empty:
            raise ValueError(
                "No candidates were retrieved from the shared database."
            )

        print("Candidate DataFrame created successfully.")
        print("Shared database:", DATABASE_PATH)
        print("Candidate source: Shared SQLite Database")
        print("Candidate records loaded:", len(candidates))

        # --------------------------------------------------
        # CANDIDATE PROFILE ENRICHMENT
        # --------------------------------------------------

        print("\nExtracting candidate job titles...")

        candidates["Candidate_Job_Title"] = candidates[
            "Employment_History"
        ].apply(extract_candidate_job_title)

        print(
            "Candidate job titles extracted:",
            candidates["Candidate_Job_Title"].astype(bool).sum()
        )

        print(
            "Candidates without identifiable job titles:",
            (~candidates["Candidate_Job_Title"].astype(bool)).sum()
        )

        candidates["Title_Derived_Keyword"] = candidates[
            "Candidate_Job_Title"
        ].apply(clean_text)

    except (
        FileNotFoundError,
        ValueError,
        json.JSONDecodeError,
        ImportError,
        sqlite3.Error,
    ) as error:
        print(f"Input loading error: {error}")
        return

    print(f"Processed JD: {JD_FILE.name}")
    print(f"Job title: {job_title or 'Not specified'}")
    print(f"Domain: {jd.get('domain', 'Not specified')}")
    print(f"JD keywords and skills: {len(jd_keywords)}")

    #print(f"Candidate dataset: {CANDIDATE_FILE.name}")
    

    missing_jd_requirements = check_missing_jd_requirements(
        jd.get("quality_check", {})
    )
    if missing_jd_requirements:
        print(
            "JD quality warning: missing required fields: "
            + ", ".join(missing_jd_requirements)
        )

    # --------------------------------------------------
    # IDENTIFY CANDIDATE DATA COLUMNS
    # --------------------------------------------------

    id_col = find_column(
        candidates,
        [
            "Candidate_ID",
            "Candidate ID",
            "Contact ID",
            "Id",
            "ID",
        ],
    )

    name_col = find_column(
        candidates,
        [
            "Candidate_Name",
            "Candidate Name",
            "Full Name",
            "Name",
        ],
    )

    title_col = find_column(
        candidates,
        [
            "Candidate_Job_Title",
            "Final_Job_Title",
            "Extracted_Job_Title",
            "Job Title",
            "Title",
            "Source_Title",
        ],
    )

    keyword_matched_title_col = find_column(
        candidates,
        [
            "Title_Derived_Keyword",
            "CV_Keyword_Matched_Title",
        ],
    )

    skills_col = find_column(
        candidates,
        [
            "Extracted_Skills",
            "Skills",
            "Required Skills",
            "Candidate Skills",
        ],
    )

    keywords_col = find_column(
        candidates,
        [
            "Extracted_Keywords",
            "Keywords",
            "Key Skills",
        ],
    )

    # --------------

    # Candidate domain classification
    candidate_domain_col = find_column(
        candidates,
        ["Candidate_Domain", "Domain", "Professional_Domain"]
    )

    if candidate_domain_col is None:
        candidates["Candidate_Domain"] = None
        candidate_domain_col = "Candidate_Domain"

    # Use one consistent variable throughout the pipeline
    domain_col = candidate_domain_col

    experience_col = find_column(
        candidates,
        [
            "Years_of_Experience",
            "Years of Experience",
            "Experience",
        ],
    )

    qualification_col = find_column(
        candidates,
        [
            "Extracted_Qualifications",
            "Qualifications",
            "Education",
            "Degree",
        ],
    )

    # Additional fields, when available, can help semantic matching.
    profile_text_col = find_column(
        candidates,
        [
            "CV_Text",
            "Resume_Text",
            "Resume",
            "CV",
            "Candidate_Profile",
            "Profile_Text",
            "Profile_Summary",
            "Professional_Summary",
            "Description",
            "Extracted_Text",
        ],
    )

    employment_history_col = find_column(
        candidates,
        [
            "Employment_History",
            "Employment History",
            "Work Experience",
            "Experience Details",
        ],
    )

    education_col = find_column(
        candidates,
        [
            "Education",
            "Educational Background",
            "education",
        ],
    )

    certifications_col = find_column(
        candidates,
        [
            "Certifications",
            "Certificates",
        ],
    )

    licences_col = find_column(
        candidates,
        [
            "Licences",
            "Licenses",
        ],
    )

    training_col = find_column(
        candidates,
        [
            "Training",
            "Training Details",
        ],
    )

    languages_col = find_column(
        candidates,
        [
            "Languages",
            "Language Skills",
        ],
    )

    usable_columns = [
        title_col,
        skills_col,
        keywords_col,
        domain_col,
        experience_col,
        qualification_col,
        profile_text_col,
        employment_history_col, 
        education_col,
        certifications_col,
        licences_col,
        training_col,
        languages_col
    ]

    if not any(column is not None for column in usable_columns):
        print(
            "Cannot identify candidate information in this dataset."
        )
        print(
            "Available columns:",
            candidates.columns.tolist(),
        )
        return

    print("\nCandidate fields identified:")
    print(f"  Job title: {title_col}")
    print(f"  Title-derived keyword: {keyword_matched_title_col}")
    print(f"  Skills: {skills_col}")
    print(f"  Keywords: {keywords_col}")
    print(f"  Domain: {domain_col}")
    print(f"  Experience: {experience_col}")
    print(f"  Qualifications: {qualification_col}")
    print(f"  Profile/resume text: {profile_text_col}")
    print(f"  Employment history: {employment_history_col}")
    print(f"  Education: {education_col}")
    print(f"  Certifications: {certifications_col}")
    print(f"  Licences: {licences_col}")
    print(f"  Training: {training_col}")
    print(f"  Languages: {languages_col}")

    # --------------------------------------------------
    # LOAD OR GENERATE JOB EMBEDDING
    # --------------------------------------------------

    print("\nLoading job embedding...")

    try:

        jd_embedding = get_job_embedding(
            job_id=job_id,
            jd_text=jd_text
        )

        print(
            "Job embedding dimension:",
            jd_embedding.size
        )

    except Exception as error:

        print(f"Could not generate job embedding: {error}")
        return
    
    # --------------------------------------------------
    # FIRST PASS: PREPARE ALL CANDIDATE EMBEDDINGS
    # --------------------------------------------------

    print("\nPreparing candidate embeddings for vector search...")

    current_candidate_ids = set()

    # First-pass counters: candidate embedding preparation
    candidates_with_embeddings = 0
    skipped_embedding_candidates = 0

    for index, candidate in candidates.iterrows():

        candidate_id = get_field(candidate, id_col)

        if not candidate_id:
            skipped_embedding_candidates += 1
            continue

        candidate_name = get_field(candidate, name_col)
        candidate_title = get_field(candidate, title_col)
        candidate_skills = get_field(candidate, skills_col)
        candidate_keywords_text = get_field(candidate, keywords_col)

        candidate_experience = get_field(candidate, experience_col)
        candidate_qualifications = get_field(candidate, qualification_col)

        candidate_original_profile = get_field(candidate, profile_text_col)
        candidate_employment_history = get_field(
            candidate, employment_history_col
        )

        candidate_education = get_field(candidate, education_col)
        candidate_certifications = get_field(candidate, certifications_col)
        candidate_licences = get_field(candidate, licences_col)
        candidate_training = get_field(candidate, training_col)
        candidate_languages = get_field(candidate, languages_col)

        candidate_job_title = clean_text(
            get_field(candidate, title_col)
        )

        # Infer candidate domain.
        existing_candidate_domain = get_field(candidate, domain_col)

        candidate_domain_result = classify_candidate(
            candidate_job_title=candidate_job_title,
            professional_summary=candidate_original_profile,
            employment_history=candidate_employment_history,
            skills=candidate_skills,
            keywords=candidate_keywords_text,
            qualifications=candidate_qualifications,
        )

        inferred_candidate_domain = candidate_domain_result.domain

        # Prefer an existing database domain.
        candidate_domain = (
            existing_candidate_domain
            if existing_candidate_domain
            else inferred_candidate_domain
        )

        # Build the same profile text used by the matching process.
        profile_text = make_profile_text(
            [
                candidate_title,
                candidate_skills,
                candidate_keywords_text,
                candidate_domain,
                candidate_experience,
                candidate_qualifications,
                candidate_original_profile,
                candidate_employment_history,
                candidate_education,
                candidate_certifications,
                candidate_licences,
                candidate_training,
                candidate_languages,
            ]
        )

        if not profile_text:
            skipped_embedding_candidates += 1
            continue

        # Generate a new vector or reuse the existing cached vector.
        get_candidate_embedding(
            candidate_id=candidate_id,
            profile_text=profile_text,
        )

        current_candidate_ids.add(str(candidate_id))
        candidates_with_embeddings += 1

        if candidates_with_embeddings % 100 == 0:
            print(
                "Candidate embeddings prepared:",
                candidates_with_embeddings,
            )

    print("\nCandidate embedding preparation completed.")
    print("Candidates with embeddings:", candidates_with_embeddings)
    print("Candidates skipped during embedding preparation:",
        skipped_embedding_candidates,
    )

    # --------------------------------------------------
    # REMOVE VECTORS FOR CANDIDATES NO LONGER IN SQLITE
    # --------------------------------------------------

    from src.vector_database import candidate_collection

    stored_ids = set(
        candidate_collection.get(include=[])["ids"]
    )

    stale_ids = stored_ids - current_candidate_ids

    if stale_ids:
        candidate_collection.delete(ids=list(stale_ids))
        print("Stale candidate vectors removed:", len(stale_ids))

    # --------------------------------------------------
    # SECOND PASS: RETRIEVE TOP-K CANDIDATES
    # --------------------------------------------------

    print(f"\nRetrieving Top {TOP_K_CANDIDATES} candidates from ChromaDB...")

    retrieved_candidates = retrieve_top_candidates(
        jd_embedding=jd_embedding,
        top_k=TOP_K_CANDIDATES,
    )

    top_candidate_ids = {
        str(item["Candidate_ID"])
        for item in retrieved_candidates
    }

    print("Candidates retrieved by vector search:", len(top_candidate_ids))

    results = []

    # Second-pass counters: detailed candidate matching
    candidates_evaluated = 0
    skipped_matching_candidates = 0

    total_candidates = len(candidates)

    # --------------------------------------------------
    # MATCH EACH CANDIDATE
    # --------------------------------------------------

    for index, candidate in candidates.iterrows():

        candidate_id = get_field(candidate, id_col)

        if str(candidate_id) not in top_candidate_ids:
            continue

        candidate_name = get_field(candidate, name_col)
        candidate_title = get_field(candidate, title_col)
        candidate_keyword_matched_title = get_field(
            candidate,
            keyword_matched_title_col,
        )

        candidate_skills = get_field(candidate, skills_col)
        candidate_keywords_text = get_field(
            candidate,
            keywords_col,
        )

        candidate_domain = get_field(candidate, domain_col)

        candidate_experience = get_field(
            candidate,
            experience_col,
        )

        candidate_qualifications = get_field(
            candidate,
            qualification_col,
        )

        candidate_original_profile = get_field(
            candidate,
            profile_text_col,
        )

        candidate_employment_history = get_field(
            candidate,
            employment_history_col,
        )

        candidate_education = get_field(
            candidate,
            education_col,
        )

        candidate_certifications = get_field(
            candidate,
            certifications_col,
        )

        candidate_licences = get_field(
            candidate,
            licences_col,
        )

        candidate_training = get_field(
            candidate,
            training_col,
        )

        candidate_languages = get_field(
            candidate,
            languages_col,
        )

        candidate_job_title = clean_text(
            get_field(candidate, title_col)
        )

        # --------------------------------------------------
        # CANDIDATE DOMAIN CLASSIFICATION
        # --------------------------------------------------

        # Retrieve an existing domain if the database provides one.
        existing_candidate_domain = get_field(
            candidate,
            domain_col,
        )

        # Infer domain using available candidate information.
        candidate_domain_result = classify_candidate(
            candidate_job_title=candidate_job_title,
            professional_summary=candidate_original_profile,
            employment_history=candidate_employment_history,
            skills=candidate_skills,
            keywords=candidate_keywords_text,
            qualifications=candidate_qualifications,
        )

        # -------------------
        inferred_candidate_domain = candidate_domain_result.domain
        candidate_domain_confidence = candidate_domain_result.confidence
        candidate_domain_evidence = candidate_domain_result.matched_keywords

        # Store inferred domain in candidate DataFrame
        candidates.at[index, "Candidate_Domain"] = inferred_candidate_domain


        # Prefer an existing domain field when populated.
        if existing_candidate_domain:
            candidate_domain = existing_candidate_domain

            # This indicates a recorded domain, not a calibrated
            # statistical confidence.
            candidate_domain_confidence = None

            candidate_domain_evidence = (
                "Existing candidate domain field"
            )

        else:
            candidate_domain = inferred_candidate_domain

        # Prepare domain evidence for diagnostics and reporting.
        if isinstance(candidate_domain_evidence, str):
            candidate_domain_evidence_text = (
                candidate_domain_evidence
            )
        else:
            candidate_domain_evidence_text = ", ".join(
                candidate_domain_evidence
            )

        # Build the candidate profile using available fields.
        profile_text = make_profile_text(
            [
                candidate_title,
                candidate_skills,
                candidate_keywords_text,
                candidate_domain,
                candidate_experience,
                candidate_qualifications,
                candidate_original_profile,
                candidate_employment_history,
                candidate_education,
                candidate_certifications,
                candidate_licences,
                candidate_training,
                candidate_languages,
            ]
        )

        # Skip candidates with no usable profile information.
        if not profile_text:
            skipped_matching_candidates += 1
            continue

        candidates_evaluated += 1

        # Use extracted skills and keywords for keyword scoring.
        # Do not treat the entire profile as a list of verified skills.
        extracted_keyword_items = [
            item
            for item in split_items(candidate_keywords_text)
            if not is_role_title_keyword(item)
        ]
        title_terms = {
            " ".join(value.casefold().split())
            for value in (candidate_title, candidate_keyword_matched_title)
            if value
        }
        extracted_keyword_items = [
            keyword
            for keyword in extracted_keyword_items
            if " ".join(keyword.casefold().split()) not in title_terms
        ]
        candidate_keywords = combine_unique_items(
            split_items(candidate_skills),
            extracted_keyword_items,
        )

        # Match only the candidate's skill and extracted-keyword fields.
        # Exclude role labels supplied as title-derived keywords.
        candidate_evidence_profile_text = make_profile_text(
            [
                candidate_skills,
                ", ".join(candidate_keywords),
                candidate_original_profile,
                candidate_employment_history,
                candidate_education,
                candidate_certifications,
                candidate_licences,
                candidate_training,
                candidate_languages,
            ]
        )

        # --------------------------------------------------
        # LOAD OR GENERATE CANDIDATE EMBEDDING
        # --------------------------------------------------

        candidate_embedding = get_candidate_embedding(
            candidate_id=candidate_id,
            profile_text=profile_text
        )

        semantic_similarity = cosine_similarity(
            jd_embedding,
            candidate_embedding
        )

        # Temporary Diagnostic
        # This prints information for the first five candidates with usable profiles.
        if candidates_evaluated <= 5:
            print("\nCandidate diagnostic:")
            print("Candidate:", candidate_name)
            print("Skills:", candidate_skills)
            print("Keywords:", candidate_keywords)
            print("Inferred/recorded domain:", candidate_domain)
            print(
                "Domain confidence:",
                candidate_domain_confidence,
            )
            print(
                "Domain evidence:",
                candidate_domain_evidence_text,
            )
            print("Profile:", profile_text[:300])
            print("Semantic similarity:", semantic_similarity)
            
        # --------------------------------------------------
        # KEYWORD MATCHING AND FINAL SCORE
        # --------------------------------------------------

        match_result = match_candidate(
            required_skills or jd_keywords,
            candidate_keywords,
            semantic_similarity,
        )

        # --------------------------------------------------
        # DOMAIN ALIGNMENT
        # --------------------------------------------------

        required_domain = clean_text(jd.get("domain"))
        candidate_domain_clean = clean_text(candidate_domain)
        unknown_domains = {
            "",
            "unknown",
            "unclassified",
            "not specified",
            "needs review",
            "none",
            "nan",
            "null",
            "n/a",
            "na",
        }
        if (
            required_domain.casefold() in unknown_domains
            or candidate_domain_clean.casefold() in unknown_domains
        ):
            domain_match = False
            domain_match_status = "Unknown"
        elif (
            required_domain.casefold() in candidate_domain_clean.casefold()
            or candidate_domain_clean.casefold() in required_domain.casefold()
        ):
            domain_match = True
            domain_match_status = "Match"
        else:
            domain_match = False
            domain_match_status = "No match"

        # --------------------------------------------------
        # EVIDENCE, EXPLANATIONS, AND POTENTIAL GAPS
        # --------------------------------------------------

        evidence_result = explain_candidate_match(
            profile_text=candidate_evidence_profile_text,
            jd_keywords=jd_keywords,
            candidate_keywords=candidate_keywords,
            jd_quality=jd.get("quality_check", {}),
            required_skills=required_skills,
            candidate_title=candidate_title,
            candidate_experience=candidate_experience,
            candidate_qualifications=candidate_qualifications,
        )

        # --------------------------------------------------
        # STORE CANDIDATE RESULT
        # --------------------------------------------------
    
        result = {
            "Candidate_ID": candidate_id,
            "Candidate_Name": candidate_name,
            "Candidate_Domain": (
                candidate_domain
                if candidate_domain.casefold()
                not in {"", "not specified", "needs review", "unknown"}
                else "Unknown"
            ),
            "Required_Domain": clean_text(jd.get("domain")),
            "Years_of_Experience": (
                candidate_experience
                if candidate_experience.casefold()
                not in {"", "not specified", "unknown"}
                else "Unknown"
            ),
            "Required_Experience": clean_text(
                jd.get("required_experience")
            ),
            "Qualifications": (
                candidate_qualifications
                if candidate_qualifications.casefold()
                not in {"", "not specified", "unknown"}
                else "Not verified"
            ),
            "Domain_Match": domain_match,
            "Domain_Match_Status": domain_match_status,
            "Matched_Keywords": ", ".join(
                match_result.get("matched_keywords", [])
            ),
            "Keyword_Score": match_result["keyword_score"],
            "Semantic_Similarity": (
                match_result["semantic_similarity"]
            ),
            "Final_Score": match_result["final_score"],
            **evidence_result,
        }

        results.append(result)

    print("\n===== CANDIDATE PROCESSING SUMMARY =====")

    print("Total candidates in shared database:", total_candidates)

    print(
        "Candidates with embeddings:",
        candidates_with_embeddings,
    )

    print(
        "Candidates skipped during embedding preparation:",
        skipped_embedding_candidates,
    )

    print(
        "Candidates retrieved by vector search:",
        len(top_candidate_ids),
    )

    print(
        "Candidates evaluated in detailed matching:",
        candidates_evaluated,
    )

    print(
        "Candidates skipped during detailed matching:",
        skipped_matching_candidates,
    )

    # --------------------------------------------------
    # RANK CANDIDATES
    # --------------------------------------------------

    if not results:
        if candidates_evaluated:
            print(
                "\nNo suitable candidates met the matching criteria."
            )
        else:
            print(
                "\nNo candidates had usable profile information."
            )
        return

    ranked_results = rank_candidates(results)

    evaluated_df = (
        pd.DataFrame(ranked_results)
        .sort_values("Ranking_Score", ascending=False, kind="stable")
        .reset_index(drop=True)
    )


    print("\n===== TOP 10 CANDIDATES BEFORE THRESHOLD =====")

    print(
        evaluated_df[
            [
                "Candidate_ID",
                "Candidate_Name",
                "Keyword_Score",
                "Semantic_Similarity",
                "Final_Score",
                "Ranking_Score",
            ]
        ].head(10).to_string(index=False)
    )
    #

    displayed_df = evaluated_df.loc[
        evaluated_df["Ranking_Score"] >= 40.00
    ].copy()
    displayed_df = (
        displayed_df
        .sort_values("Ranking_Score", ascending=False, kind="stable")
        .reset_index(drop=True)
    )

    # --------------------------------------------------
    # SAVE ONLY QUALIFIED MATCHES TO SHARED DATABASE
    # --------------------------------------------------

    print("\nSaving qualified candidate matches to SQLite...")

    database_summary = save_talent_pool_matches(
        results=displayed_df,
        job_id=job_id,
    )

    print("\nDatabase persistence completed.")
    print("Qualified matches saved/updated:", database_summary)

    displayed_ranks = range(1, len(displayed_df) + 1)
    displayed_df["Rank"] = displayed_ranks
    if "Recommendation_Status" not in displayed_df.columns:
        displayed_df["Recommendation_Status"] = "Needs Review"

    export_columns = [
        "Candidate_ID",
        "Candidate_Name",
        "Candidate_Domain",
        "Domain_Match",
        "Keyword_Score",
        "Semantic_Similarity",
        "Final_Score",
        "Matched_Keywords",
        "Evidence_Sentences",
        "Match_Explanation",
        "Missing_JD_Requirements",
        "JD_Quality_Warning",
        "Required_Experience",
        "Years_of_Experience",
        "Experience_Match_Status",
        "Recommendation_Status",
        "Recommendation_Reason",
        "Review_Flags",
        "Ranking_Explanation",
        "Recruiter_Review_Priority",
        "Domain_Match_Status",
    ]
    export_df = displayed_df[export_columns].copy()
    export_df["Rank"] = range(1, len(export_df) + 1)
    export_df["Ranking_Score_Percentage"] = displayed_df[
        "Ranking_Score"
    ].map(lambda score: f"{float(score):.2f}%")
    total_evaluated = len(evaluated_df)
    displayed_count = len(displayed_df)
    excluded_count = total_evaluated - displayed_count
    highest_displayed_score = (
        float(displayed_df["Ranking_Score"].max())
        if displayed_count
        else None
    )
    lowest_displayed_score = (
        float(displayed_df["Ranking_Score"].min())
        if displayed_count
        else None
    )

    # --------------------------------------------------
    # SAVE RESULTS
    # --------------------------------------------------

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    try:
        export_df.to_csv(
            OUTPUT_FILE,
            index=False,
            encoding="utf-8-sig",
        )

    except PermissionError:
        print(
            "\nERROR: Cannot save the results CSV. "
            "Close candidate_matching_results.csv in Excel "
            "and run the program again."
        )
        return

    # --------------------------------------------------
    # CHROMADB SUMMARY
    # --------------------------------------------------

    print("\n========== CHROMADB SUMMARY ==========")

    vector_summary = get_vector_database_summary()

    print(
        "Candidate vectors:",
        vector_summary["candidate_vectors"]
    )

    print(
        "Job vectors:",
        vector_summary["job_vectors"]
    )

    print(
        "ChromaDB storage:",
        vector_summary["storage_path"]
    )

    # --------------------------------------------------
    # DISPLAY TOP 10 CANDIDATES
    # --------------------------------------------------

    if displayed_count:
        print("\n===== CANDIDATES MEETING 40% REVIEW SCORE THRESHOLD =====")
    else:
        print(
            "\nNo candidates met the 40.00% recruiter-review score threshold."
        )

    print(
        export_df
        .head(10)
        .to_string(index=False)
    )

    print(f"\nAll results saved to: {OUTPUT_FILE}")
    print(
        "\nRanking score is a weighted comparison index, not a "
        "probability of suitability or hiring."
    )
    print("\n===== RECRUITER-REVIEW REPORT SUMMARY =====")
    print("Total candidates evaluated:", total_evaluated)
    print("Displayed in Excel (score >= 40%):", displayed_count)
    print("Excluded from Excel (score < 40%):", excluded_count)
    if displayed_count:
        print(f"Highest displayed score: {highest_displayed_score:.2f}%")
        print(f"Lowest displayed score: {lowest_displayed_score:.2f}%")

    print(
        "\nOpen the CSV in Excel to view the explanations "
        "and potential gaps for all candidates."
    )

    print(
        "\nReminder: Potential gaps mean a requirement was not "
        "identified in the available candidate data. They do not "
        "prove that the candidate lacks that skill."
    )


if __name__ == "__main__":
    main()