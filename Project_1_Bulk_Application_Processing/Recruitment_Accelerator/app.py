"""
Bulk Application Processing & Communication Accelerator.
Main Streamlit Application Router & Unified Dashboard.
"""

import sys
from pathlib import Path

# Add project root to Python search path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

# Configure page settings
st.set_page_config(
    page_title="Recruitment Accelerator",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Consolidate navigation: hide default Streamlit auto-discovered page list
st.markdown(
    """
    <style>
    [data-testid="stSidebarNav"] { display: none !important; }
    </style>
    """,
    unsafe_allow_html=True
)

from modules.database import DatabaseManager
from pages.dashboard import render_dashboard
from pages.resume_extraction import render_resume_upload
from pages.job_management import render_job_management
from pages.candidate_matching import render_candidate_matching
from pages.bulk_processing import render_bulk_processing
from pages.communication import render_communication
from modules.report_generator import ReportGenerator


def main():
    """Main application navigation and routing controller."""
    db = DatabaseManager()

    # Sidebar Header
    st.sidebar.title("🎯 Recruitment Accelerator")
    st.sidebar.caption("Bulk Processing & Communication Engine")

    # Navigation Menu
    pages = [
        "Dashboard",
        "Resume Upload",
        "Job Management",
        "Candidate Matching",
        "Bulk Processing",
        "Candidate Communication"
    ]

    selected_page = st.sidebar.radio(
        "Navigation",
        options=pages,
        index=0
    )

    st.sidebar.markdown("---")

    # Candidate Quick Search & Global Export in Sidebar
    st.sidebar.subheader("Candidate Quick Search")
    search_q = st.sidebar.text_input("Search by Name or Skill", placeholder="e.g. Python, Austin")
    if search_q:
        matched_cands = db.get_all_candidates(search_query=search_q)
        st.sidebar.caption(f"Found {len(matched_cands)} match(es)")
        for c in matched_cands[:4]:
            cname = c.get("candidate_name") or c.get("name") or "Unknown"
            cskills = ", ".join(c.get("skills_explicit", [])[:3])
            st.sidebar.write(f"- **{cname}** ({cskills})")

    st.sidebar.markdown("---")
    rep_gen = ReportGenerator(db=db)
    cand_csv = rep_gen.generate_candidates_export_csv()
    st.sidebar.download_button(
        label="Export All Candidates (.csv)",
        data=cand_csv,
        file_name="all_candidates_export.csv",
        mime="text/csv"
    )

    st.sidebar.markdown("---")
    st.sidebar.markdown(
        "**Recruitment Accelerator**  \n"
        "*AI-Assisted Recruitment & Candidate Management*  \n"
        "Human-in-the-Loop Recruitment System"
    )

    # Page Routing
    if selected_page == "Dashboard":
        render_dashboard(db)
    elif selected_page == "Resume Upload":
        render_resume_upload(db)
    elif selected_page == "Job Management":
        render_job_management(db)
    elif selected_page == "Candidate Matching":
        render_candidate_matching(db)
    elif selected_page == "Bulk Processing":
        render_bulk_processing(db)
    elif selected_page == "Candidate Communication":
        render_communication(db)


if __name__ == "__main__":
    main()
