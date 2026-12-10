"""
Job Management Page.
Allows recruiters to create, configure, and inspect Job Descriptions,
including required/preferred skill criteria, experience floors, and education prerequisites.
"""

import streamlit as st
import pandas as pd
from typing import List

from modules.database import DatabaseManager
from modules.job_matcher import JobMatcher
from utils.helpers import generate_id


def render_job_management(db: DatabaseManager):
    """Renders the Job Description creation and inspection interface."""
    st.title("Job Description Management")
    st.markdown("Define and manage hiring criteria, required technical proficiencies, and candidate benchmarks.")

    tab_create, tab_view = st.tabs(["Create New Job Description", "Existing Job Catalog"])

    # -------------------------------------------------------------
    # Tab 1: Create Job Description
    # -------------------------------------------------------------
    with tab_create:
        st.subheader("Add Job Specification")
        with st.form("create_job_form", clear_on_submit=False):
            job_title = st.text_input("Job Title*", placeholder="e.g. Senior Backend Python Engineer")
            job_desc = st.text_area(
                "Job Overview & Responsibilities*",
                placeholder="Describe key duties, project context, and daily responsibilities...",
                height=150
            )

            col1, col2 = st.columns(2)
            with col1:
                req_skills_raw = st.text_area(
                    "Required Skills* (Comma-separated)",
                    placeholder="Python, PostgreSQL, Docker, AWS, FastAPI",
                    help="Mandatory competencies evaluated with highest priority."
                )
                min_exp = st.number_input(
                    "Minimum Required Experience (Years)",
                    min_value=0.0,
                    max_value=30.0,
                    value=0.0,
                    step=0.5
                )

            with col2:
                pref_skills_raw = st.text_area(
                    "Preferred Skills (Comma-separated)",
                    placeholder="Kubernetes, Terraform, GraphQL, Redis",
                    help="Desirable competencies that confer bonus alignment."
                )
                edu_req = st.selectbox(
                    "Minimum Education Requirement",
                    options=[
                        "None / Any",
                        "High School / Diploma",
                        "Bachelor's degree in Computer Science or related field",
                        "Master's degree in Computer Science or related field",
                        "Ph.D. / Doctorate"
                    ],
                    index=0
                )

            other_conditions = st.text_input(
                "Other Conditions / Work Mode",
                placeholder="e.g. Remote (US time zones), Hybrid Austin, TX"
            )

            submitted = st.form_submit_button("Save Job Description", type="primary")

            if submitted:
                # Validate required fields before anything else
                if not job_title.strip():
                    st.error("Job Title is required.")
                elif not job_desc.strip():
                    st.error("Job Overview & Responsibilities is required.")
                else:
                    # Parse comma-separated skills
                    req_skills = [s.strip() for s in req_skills_raw.split(",") if s.strip()]
                    pref_skills = [s.strip() for s in pref_skills_raw.split(",") if s.strip()]

                    job_id = generate_id("JOB")
                    job_dict = {
                        "id": job_id,
                        "title": job_title.strip(),
                        "description": job_desc.strip(),
                        "required_skills": req_skills,
                        "preferred_skills": pref_skills,
                        "min_experience_years": min_exp,
                        "education_requirements": edu_req,
                        "other_conditions": other_conditions.strip(),
                        "weights": {
                            "required_skills": 0.40,
                            "preferred_skills": 0.20,
                            "experience": 0.25,
                            "education": 0.10,
                            "semantic_similarity": 0.05
                        }
                    }

                    matcher = JobMatcher()
                    is_valid, err = matcher.validate_job_description(job_dict)

                    if not is_valid:
                        st.error(f"Cannot save job: {err}")
                    else:
                        db.save_job(job_dict)
                        st.success(f"Job Description '{job_title}' successfully created with ID: {job_id}!")

    # -------------------------------------------------------------
    # Tab 2: Existing Job Catalog
    # -------------------------------------------------------------
    with tab_view:
        st.subheader("Registered Job Catalog")
        jobs = db.get_all_jobs()

        if not jobs:
            st.info("No job descriptions found. Create a job using the 'Create New Job Description' tab.")
        else:
            for j in jobs:
                jid = j["id"]
                title = j.get("title", "Untitled Role")
                req = j.get("required_skills", [])
                pref = j.get("preferred_skills", [])
                exp = j.get("min_experience_years", 0.0)
                edu = j.get("education_requirements", "None")

                with st.expander(f"{title} (ID: {jid}) - Min Exp: {exp:.1f} yrs"):
                    st.markdown(f"**Overview:**\n{j.get('description', 'No description provided.')}")
                    c1, c2 = st.columns(2)
                    with c1:
                        st.markdown(f"**Required Skills ({len(req)}):**")
                        st.info(", ".join(req) if req else "None specified.")
                        st.write(f"**Education:** {edu}")
                    with c2:
                        st.markdown(f"**Preferred Skills ({len(pref)}):**")
                        st.info(", ".join(pref) if pref else "None specified.")
                        st.write(f"**Created At:** {j.get('created_at', 'N/A')}")
