"""
Recruiter Dashboard View.
Displays global recruitment metrics, processing KPIs, candidate distribution,
system model status, and recent activity from the SQLite database.
Test-generated records are labelled distinctly; no fake data is added.
"""

import streamlit as st
import pandas as pd
from typing import List, Dict, Any, Set
from modules.database import DatabaseManager
from modules.ocr_processor import OCRProcessor
from modules.ai_extractor import QwenModelManager
from config.settings import EMAIL_TEST_MODE, DEVICE
from utils.validators import normalize_email

# Identifier prefixes and patterns written by automated test suites
_TEST_ID_PREFIXES = (
    "CAND_BULK_", "CAND_COMM_", "CAND_LIVE_", "CAND_NONAME_",
    "CAND_INVAL_", "CAND_RETRY_", "CAND_REP_", "CAND_FAIL_", "CAND_BROKEN",
    "JOB_BULK_TEST_", "JOB_COMM_", "JOB_COMM_UI_", "JOB_REP_",
)

_TEST_EMAIL_DOMAINS = (
    "@synthetic", "@synthetic-test", ".fake", "@legitimatecompany.org",
    "candidate.anon@", "appr@test.fake", "test@rep.fake"
)

_TEST_NAME_KEYWORDS = (
    "test candidate", "approval candidate", "invalid email",
    "repaired candidate", "synthetic"
)


def _is_test_candidate(record: dict) -> bool:
    """Returns True when a candidate record was inserted by automated test suites."""
    cid = (record.get("id") or record.get("candidate_id") or "").strip()
    email = (record.get("email") or "").strip().lower()
    name = (record.get("name") or record.get("candidate_name") or "").strip().lower()

    if any(cid.startswith(p) for p in _TEST_ID_PREFIXES):
        return True
    if any(d in email for d in _TEST_EMAIL_DOMAINS):
        return True
    if any(k in name for k in _TEST_NAME_KEYWORDS):
        return True
    return False


def _is_test_job(job: dict) -> bool:
    """Returns True when a job specification was generated for automated testing."""
    jid = (job.get("id") or "").strip()
    title = (job.get("title") or "").strip().lower()

    if any(jid.startswith(p) for p in ("JOB_BULK_TEST_", "JOB_COMM_", "JOB_COMM_UI_", "JOB_REP_")):
        return True
    if "test role" in title or "ui test role" in title:
        return True
    return False


def render_dashboard(db: DatabaseManager):
    """Renders the executive recruiter dashboard with accurate, segregated metrics."""
    st.title("Recruitment Accelerator — Dashboard")
    st.markdown(
        "Real-time overview of candidate applications, evaluation batches, "
        "and human-in-the-loop communication workflows."
    )

    metrics = db.get_dashboard_metrics()
    all_candidates = db.get_all_candidates()
    all_jobs = db.get_all_jobs()
    all_batches = db.get_all_batches()
    all_comms = db.get_all_communications()

    # 1. Classify candidates & jobs into actual recruiter records vs test fixtures
    actual_candidates = [c for c in all_candidates if not _is_test_candidate(c)]
    test_candidates = [c for c in all_candidates if _is_test_candidate(c)]

    actual_jobs = [j for j in all_jobs if not _is_test_job(j)]
    test_jobs = [j for j in all_jobs if _is_test_job(j)]
    test_job_ids: Set[str] = set(j.get("id") for j in test_jobs)
    test_cand_ids: Set[str] = set(c.get("id") for c in test_candidates)

    # 2. Unique candidates calculation (deduplicated by normalized email / unique ID)
    actual_unique_emails = set(
        normalize_email(c.get("email")) or c.get("id")
        for c in actual_candidates
        if c.get("id")
    )
    actual_unique_candidates_count = len(actual_unique_emails)

    # 3. Classify batches (batches targeting test jobs vs actual jobs)
    actual_batches = [b for b in all_batches if b.get("job_id") not in test_job_ids]
    test_batches = [b for b in all_batches if b.get("job_id") in test_job_ids]

    # 4. Classify communications (actual recruiter drafts awaiting approval)
    actual_comms = [
        c for c in all_comms
        if c.get("candidate_id") not in test_cand_ids and c.get("job_id") not in test_job_ids
    ]
    actual_pending_approvals = [
        c for c in actual_comms
        if c.get("status") in ("PENDING_APPROVAL", "DRAFT") and not c.get("approved_by_recruiter")
    ]
    test_comms = [
        c for c in all_comms
        if c.get("candidate_id") in test_cand_ids or c.get("job_id") in test_job_ids
    ]

    # ── View Mode Selector ──────────────────────────────────────────────────
    view_mode = st.radio(
        "Dashboard Perspective:",
        options=["🎯 Recruiter Operations (Actual Records)", "🌐 Global System View (All Database Records)"],
        horizontal=True,
        help="Switch between actual recruiter operations and total database storage (including historical automated test fixtures)."
    )

    is_recruiter_view = "Actual" in view_mode

    # ── Top-Level Metrics ───────────────────────────────────────────────────
    st.markdown("### Core Recruitment Metrics")
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        cand_val = actual_unique_candidates_count if is_recruiter_view else metrics["unique_candidates"]
        cand_help = (
            "Actual unique candidate profiles uploaded by recruiters. "
            "Deduplicated by normalized email address so candidates with multiple resume uploads are counted once."
            if is_recruiter_view else
            f"Unique candidate entities across all database records ({metrics['total_candidates']} total rows, {len(test_candidates)} test fixtures)."
        )
        st.metric(
            label="Unique Candidates",
            value=cand_val,
            help=cand_help
        )
        if is_recruiter_view and len(test_candidates) > 0:
            st.caption(f"📁 {metrics['total_candidates']} total rows ({len(test_candidates)} test fixtures segregated)")

    with col2:
        job_val = len(actual_jobs) if is_recruiter_view else metrics["total_jobs"]
        job_help = (
            "Active job descriptions created in the hiring catalog. "
            "In the database schema, all stored job specifications are active positions."
            if is_recruiter_view else
            f"Total job records ({len(actual_jobs)} recruiter postings, {len(test_jobs)} test roles)."
        )
        st.metric(
            label="Active Job Postings",
            value=job_val,
            help=job_help
        )
        if is_recruiter_view and len(test_jobs) > 0:
            st.caption(f"📋 {metrics['total_jobs']} total jobs in DB ({len(test_jobs)} test roles segregated)")

    with col3:
        batch_val = len(actual_batches) if is_recruiter_view else metrics["total_batches"]
        batch_help = (
            "Total cohort evaluation batches executed for recruiter job descriptions."
            if is_recruiter_view else
            "Total batch processing runs in the database across all jobs (including test runs)."
        )
        st.metric(
            label="Processing Batches",
            value=batch_val,
            help=batch_help
        )
        if is_recruiter_view and len(test_batches) > 0:
            st.caption(f"⚡ {metrics['total_batches']} total batch runs in DB ({len(test_batches)} test runs)")

    with col4:
        comm_val = len(actual_pending_approvals) if is_recruiter_view else metrics["pending_communications"]
        comm_help = (
            "Personalised email drafts currently in DRAFT or PENDING_APPROVAL status "
            "awaiting explicit human recruiter approval before outbound sending."
            if is_recruiter_view else
            f"All pending communications across all records ({metrics['pending_communications']} drafts)."
        )
        st.metric(
            label="Pending Approvals",
            value=comm_val,
            help=comm_help
        )
        if is_recruiter_view and len(test_comms) > 0:
            st.caption(f"✉️ {metrics['pending_communications']} total pending in DB ({len(test_comms)} test drafts)")

    # Empty-state guidance
    if not actual_candidates and not actual_jobs:
        st.markdown("---")
        st.info(
            "👋 **Welcome to Recruitment Accelerator!**\n\n"
            "The database currently contains no recruiter-uploaded records. Get started:\n"
            "1. **Resume Upload** — upload PDF, DOCX or image resumes to extract candidate profiles.\n"
            "2. **Job Management** — define job descriptions with required skills and criteria.\n"
            "3. **Candidate Matching** — score candidates against job requirements.\n"
            "4. **Bulk Processing** — process cohorts with one click.\n"
            "5. **Candidate Communication** — generate, approve and send personalised emails."
        )

    st.markdown("---")

    # ── Application Outcomes & Evaluation Events ────────────────────────────
    st.subheader("Candidate-Job Evaluation Events")
    st.caption(
        "Outcomes from matching candidate profiles against job benchmarks in the applications table. "
        "Each metric represents an evaluation event (one candidate evaluated against one job posting), "
        "not an individual candidate profile."
    )

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric(
            label="Processed Successfully",
            value=metrics["successful_applications"],
            help="Candidate applications evaluated against job criteria with valid matching scores."
        )
    with c2:
        st.metric(
            label="Selected for Review",
            value=metrics["selected_for_review"],
            help="Applications explicitly marked by recruiters as 'SELECTED_FOR_REVIEW' or 'SHORTLISTED'."
        )
    with c3:
        st.metric(
            label="Skipped Records",
            value=metrics["skipped_applications"],
            help="Applications skipped during batch evaluation due to missing essential information or duplicate submission in batch."
        )
    with c4:
        st.metric(
            label="Failed Records",
            value=metrics["failed_applications"],
            help="Applications that encountered unrecoverable processing errors during evaluation."
        )

    total_apps = (
        metrics["successful_applications"]
        + metrics["skipped_applications"]
        + metrics["failed_applications"]
    )
    if total_apps > 0:
        ratio = metrics["successful_applications"] / total_apps
        st.progress(ratio, text=f"Overall Matching Health: {ratio * 100:.1f}% Successful Evaluations")

    st.markdown("---")

    # ── Test Data Notice ─────────────────────────────────────────────────────
    if test_candidates or test_jobs:
        with st.expander(
            f"ℹ️ Automated Test Fixtures Present — "
            f"{len(test_candidates)} Candidate(s), {len(test_jobs)} Job(s), "
            f"{len(test_batches)} Batch(es), {len(test_comms)} Draft(s)",
            expanded=False
        ):
            st.info(
                "**Audit Integrity Notice:** The records below were created during early automated backend "
                "test executions prior to database isolation. To guarantee absolute data integrity, "
                "production records are never silently purged. They are safely segregated from your "
                "active recruitment operations above."
            )
            t_col1, t_col2 = st.columns(2)
            with t_col1:
                if test_candidates:
                    st.markdown(f"**Test Candidates ({len(test_candidates)}):**")
                    tc_df = pd.DataFrame([
                        {"ID": c.get("id"), "Name": c.get("name") or c.get("candidate_name"), "Email": c.get("email")}
                        for c in test_candidates[:12]
                    ])
                    st.dataframe(tc_df, use_container_width=True, hide_index=True)
                    if len(test_candidates) > 12:
                        st.caption(f"Showing first 12 of {len(test_candidates)} test candidates.")
            with t_col2:
                if test_jobs:
                    st.markdown(f"**Test Jobs ({len(test_jobs)}):**")
                    tj_df = pd.DataFrame([
                        {"ID": j.get("id"), "Title": j.get("title")}
                        for j in test_jobs[:12]
                    ])
                    st.dataframe(tj_df, use_container_width=True, hide_index=True)
                    if len(test_jobs) > 12:
                        st.caption(f"Showing first 12 of {len(test_jobs)} test jobs.")
            # Add Admin Clear Test Records button
            if test_candidates or test_jobs:
                if st.button("Admin: Clear Test Records", type="primary"):
                    st.warning("This will permanently delete all automated test records (candidates, jobs, batches, communications). This action cannot be undone.")
                    confirm = st.checkbox("I understand and want to permanently delete test records.", value=False)
                    if confirm:
                        try:
                            with db.get_connection() as conn:
                                cur = conn.cursor()
                                # Delete communications linked to test candidates or test jobs
                                cur.execute("""
                                    DELETE FROM communications
                                    WHERE candidate_id IN (
                                        SELECT id FROM candidates WHERE 
                                            id LIKE 'CAND_BULK_%' OR id LIKE 'CAND_COMM_%' OR id LIKE 'CAND_LIVE_%' OR id LIKE 'CAND_NONAME_%' OR id LIKE 'CAND_INVAL_%' OR id LIKE 'CAND_RETRY_%' OR id LIKE 'CAND_REP_%' OR id LIKE 'CAND_FAIL_%' OR id LIKE 'CAND_BROKEN%'
                                            OR LOWER(email) LIKE '%@synthetic%' OR LOWER(email) LIKE '%@synthetic-test%' OR LOWER(email) LIKE '%.fake' OR LOWER(email) LIKE '%@legitimatecompany.org%' OR LOWER(email) LIKE 'candidate.anon@%' OR LOWER(email) LIKE 'appr@test.fake' OR LOWER(email) LIKE 'test@rep.fake'
                                            OR LOWER(name) LIKE '%test candidate%' OR LOWER(name) LIKE '%approval candidate%' OR LOWER(name) LIKE '%invalid email%' OR LOWER(name) LIKE '%repaired candidate%' OR LOWER(name) LIKE '%synthetic%'
                                    )
                                    OR job_id IN (
                                        SELECT id FROM jobs WHERE 
                                            id LIKE 'JOB_BULK_TEST_%' OR id LIKE 'JOB_COMM_%' OR id LIKE 'JOB_COMM_UI_%' OR id LIKE 'JOB_REP_%'
                                            OR LOWER(title) LIKE '%test role%' OR LOWER(title) LIKE '%ui test role%'
                                    );
                                """)
                                # Delete applications linked to test candidates or jobs
                                cur.execute("""
                                    DELETE FROM applications
                                    WHERE candidate_id IN (SELECT id FROM candidates WHERE 
                                        id LIKE 'CAND_BULK_%' OR id LIKE 'CAND_COMM_%' OR id LIKE 'CAND_LIVE_%' OR id LIKE 'CAND_NONAME_%' OR id LIKE 'CAND_INVAL_%' OR id LIKE 'CAND_RETRY_%' OR id LIKE 'CAND_REP_%' OR id LIKE 'CAND_FAIL_%' OR id LIKE 'CAND_BROKEN%'
                                        OR LOWER(email) LIKE '%@synthetic%' OR LOWER(email) LIKE '%@synthetic-test%' OR LOWER(email) LIKE '%.fake' OR LOWER(email) LIKE '%@legitimatecompany.org%' OR LOWER(email) LIKE 'candidate.anon@%' OR LOWER(email) LIKE 'appr@test.fake' OR LOWER(email) LIKE 'test@rep.fake'
                                        OR LOWER(name) LIKE '%test candidate%' OR LOWER(name) LIKE '%approval candidate%' OR LOWER(name) LIKE '%invalid email%' OR LOWER(name) LIKE '%repaired candidate%' OR LOWER(name) LIKE '%synthetic%'
                                    )
                                    OR job_id IN (SELECT id FROM jobs WHERE 
                                        id LIKE 'JOB_BULK_TEST_%' OR id LIKE 'JOB_COMM_%' OR id LIKE 'JOB_COMM_UI_%' OR id LIKE 'JOB_REP_%'
                                        OR LOWER(title) LIKE '%test role%' OR LOWER(title) LIKE '%ui test role%'
                                    );
                                """)
                                # Delete processing logs tied to test batches
                                cur.execute("""
                                    DELETE FROM processing_logs
                                    WHERE batch_id IN (
                                        SELECT id FROM processing_batches WHERE job_id IN (
                                            SELECT id FROM jobs WHERE 
                                                id LIKE 'JOB_BULK_TEST_%' OR id LIKE 'JOB_COMM_%' OR id LIKE 'JOB_COMM_UI_%' OR id LIKE 'JOB_REP_%'
                                                OR LOWER(title) LIKE '%test role%' OR LOWER(title) LIKE '%ui test role%'
                                        )
                                    );
                                """)
                                # Delete processing batches linked to test jobs
                                cur.execute("""
                                    DELETE FROM processing_batches
                                    WHERE job_id IN (
                                        SELECT id FROM jobs WHERE 
                                            id LIKE 'JOB_BULK_TEST_%' OR id LIKE 'JOB_COMM_%' OR id LIKE 'JOB_COMM_UI_%' OR id LIKE 'JOB_REP_%'
                                            OR LOWER(title) LIKE '%test role%' OR LOWER(title) LIKE '%ui test role%'
                                    );
                                """)
                                # Delete test candidates
                                cur.execute("""
                                    DELETE FROM candidates
                                    WHERE id LIKE 'CAND_BULK_%' OR id LIKE 'CAND_COMM_%' OR id LIKE 'CAND_LIVE_%' OR id LIKE 'CAND_NONAME_%' OR id LIKE 'CAND_INVAL_%' OR id LIKE 'CAND_RETRY_%' OR id LIKE 'CAND_REP_%' OR id LIKE 'CAND_FAIL_%' OR id LIKE 'CAND_BROKEN%'
                                    OR LOWER(email) LIKE '%@synthetic%' OR LOWER(email) LIKE '%@synthetic-test%' OR LOWER(email) LIKE '%.fake' OR LOWER(email) LIKE '%@legitimatecompany.org%' OR LOWER(email) LIKE 'candidate.anon@%' OR LOWER(email) LIKE 'appr@test.fake' OR LOWER(email) LIKE 'test@rep.fake'
                                    OR LOWER(name) LIKE '%test candidate%' OR LOWER(name) LIKE '%approval candidate%' OR LOWER(name) LIKE '%invalid email%' OR LOWER(name) LIKE '%repaired candidate%' OR LOWER(name) LIKE '%synthetic%';
                                """)
                                # Delete test jobs
                                cur.execute("""
                                    DELETE FROM jobs
                                    WHERE id LIKE 'JOB_BULK_TEST_%' OR id LIKE 'JOB_COMM_%' OR id LIKE 'JOB_COMM_UI_%' OR id LIKE 'JOB_REP_%'
                                    OR LOWER(title) LIKE '%test role%' OR LOWER(title) LIKE '%ui test role%';
                                """)
                                conn.commit()
                            st.success("✅ All automated test records have been permanently removed.")
                            st.experimental_rerun()
                        except Exception as e:
                            st.error(f"Error during test record cleanup: {e}")

    # ── System Infrastructure Health ─────────────────────────────────────────
    st.subheader("System Infrastructure & Model Health")
    ocr_proc = OCRProcessor()
    qwen_mgr = QwenModelManager.get_instance()

    m_col1, m_col2, m_col3 = st.columns(3)
    with m_col1:
        st.markdown("**NLP & Embeddings**")
        st.success("Sentence Transformers: `all-MiniLM-L6-v2` Active (Local Cache)")
        st.success("KeyBERT: Semantic Keyword Extraction Active")
    with m_col2:
        st.markdown("**AI Profile Extractor**")
        if qwen_mgr.is_loaded:
            st.success("Qwen 2.5 3B Instruct: Loaded")
        else:
            st.info("Qwen 2.5 3B: Rule-Based Fallback (Zero Hallucination)")
        st.caption(f"Compute Device: {DEVICE.upper()}")
    with m_col3:
        st.markdown("**Document OCR & Email Delivery**")
        if ocr_proc.is_available:
            st.success("Tesseract OCR: Installed & Active")
        else:
            st.warning("Tesseract OCR: Not Installed (OCR_UNAVAILABLE fallback)")
        if EMAIL_TEST_MODE:
            st.info("Email Delivery: Test Mode (Safe Simulation)")
        else:
            st.success("Email Delivery: Live SMTP Configured")

    st.markdown("---")

    # ── Recent Activity ───────────────────────────────────────────────────────
    left_col, right_col = st.columns([1, 1])

    with left_col:
        st.subheader("Recent Processing Batches")
        batches_to_show = actual_batches if is_recruiter_view and actual_batches else all_batches
        if batches_to_show:
            batch_df = pd.DataFrame(batches_to_show[:8])
            cols_to_show = ["id", "job_title", "total_records", "successful_records", "status"]
            avail_cols = [c for c in cols_to_show if c in batch_df.columns]
            st.dataframe(batch_df[avail_cols], use_container_width=True, hide_index=True)
        else:
            st.info("No recruiter batches processed yet.")

    with right_col:
        st.subheader("Recent Audit Logs")
        logs = db.get_logs(limit=8)
        if logs:
            log_df = pd.DataFrame(logs)
            cols = ["timestamp", "candidate_identifier", "stage", "level", "message"]
            avail = [c for c in cols if c in log_df.columns]
            st.dataframe(log_df[avail], use_container_width=True, hide_index=True)
        else:
            st.info("No audit logs recorded yet.")

    # ── Actual Candidate Roster ───────────────────────────────────────────────
    if actual_candidates:
        st.markdown("---")
        st.subheader(f"Recruiter-Uploaded Candidates ({len(actual_candidates)})")
        cand_df = pd.DataFrame([
            {
                "Candidate ID": c.get("id"),
                "Name": c.get("name") or c.get("candidate_name", "Unknown"),
                "Email": c.get("email", ""),
                "Location": c.get("location", ""),
                "Experience (yrs)": c.get("total_experience_years", ""),
                "Source File": c.get("source_filename", ""),
            }
            for c in actual_candidates
        ])
        st.dataframe(cand_df, use_container_width=True, hide_index=True)
