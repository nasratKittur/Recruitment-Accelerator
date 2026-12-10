"""
Candidate Matching Page.
Evaluates candidate profiles against selected job descriptions using Sentence Transformers,
displays explainable scores, matched vs missing skills, and recruiter selection decisions.
"""

import streamlit as st
import pandas as pd
from typing import List, Dict, Any

from modules.database import DatabaseManager
from modules.job_matcher import JobMatcher, MATCHING_DISCLAIMER
from modules.report_generator import ReportGenerator


def render_candidate_matching(db: DatabaseManager):
    """Renders the Candidate Matching and Alignment Evaluation page."""
    st.title("Job Description & Candidate Matching")
    st.markdown(
        "Evaluate candidate qualifications against role criteria using explainable AI scoring. "
        "Semantic similarity is measured with **Sentence Transformers (all-MiniLM-L6-v2)**."
    )

    # Prominent Fairness Disclaimer
    st.info(f"**Safety & Compliance Notice:** {MATCHING_DISCLAIMER}")

    jobs = db.get_all_jobs()
    candidates = db.get_all_candidates()

    if not jobs:
        st.warning("No job descriptions found. Please create a job under 'Job Management' first.")
        return

    if not candidates:
        st.warning("No candidates found in database. Please upload resumes under 'Resume Upload' first.")
        return

    # 1. Job Selector
    job_options = {f"{j.get('title', 'Untitled')} ({j['id']})": j for j in jobs}
    selected_job_key = st.selectbox("Select Target Job Opening", options=list(job_options.keys()))
    selected_job = job_options[selected_job_key]

    with st.expander(f"Job Criteria Summary: {selected_job.get('title')}", expanded=False):
        c1, c2 = st.columns(2)
        with c1:
            st.write(f"**Required Skills:** {', '.join(selected_job.get('required_skills', [])) or 'None'}")
            st.write(f"**Minimum Experience:** {selected_job.get('min_experience_years', 0.0)} years")
        with c2:
            st.write(f"**Preferred Skills:** {', '.join(selected_job.get('preferred_skills', [])) or 'None'}")
            st.write(f"**Education Requirement:** {selected_job.get('education_requirements', 'None')}")

    # 2. Candidate Selection Mode
    st.markdown("---")
    st.subheader("Select Candidates to Match")
    mode = st.radio(
        "Matching Mode",
        ["Select Candidates Manually", "Match All Candidates in Database (Deliberate Action)"],
        horizontal=True
    )

    cand_options = {
        f"{c.get('candidate_name', 'Unnamed')} ({c.get('email') or 'No email'}) - ID: {c.get('id') or c.get('candidate_id')}": c
        for c in candidates
    }

    target_candidates = []
    can_proceed = False

    if mode == "Select Candidates Manually":
        selected_cand_keys = st.multiselect(
            "Select Candidate(s) to Evaluate*",
            options=list(cand_options.keys()),
            default=[],
            help="Choose one or more candidate profiles for evaluation."
        )
        target_candidates = [cand_options[k] for k in selected_cand_keys]
        if target_candidates:
            st.info(f"**{len(target_candidates)} candidate profile(s)** explicitly selected for evaluation.")
            can_proceed = True
        else:
            st.warning("Please select at least one candidate profile to evaluate.")
    else:
        st.info(f"Database contains **{len(candidates)} total candidate profile(s)**.")
        confirm_all = st.checkbox(
            f"Confirm: I deliberately want to evaluate all {len(candidates)} candidate(s) against '{selected_job.get('title')}'.",
            value=False
        )
        if confirm_all:
            target_candidates = candidates
            can_proceed = True
        else:
            st.warning("Please confirm the Match All action above to proceed.")

    # 3. Optional Weight Adjustment Expander
    with st.expander("Customize Evaluation Weights (Advanced)"):
        wc1, wc2, wc3, wc4, wc5 = st.columns(5)
        with wc1:
            w_req = st.slider("Required Skills", 0.0, 1.0, 0.40, 0.05)
        with wc2:
            w_pref = st.slider("Preferred Skills", 0.0, 1.0, 0.20, 0.05)
        with wc3:
            w_exp = st.slider("Experience", 0.0, 1.0, 0.25, 0.05)
        with wc4:
            w_edu = st.slider("Education", 0.0, 1.0, 0.10, 0.05)
        with wc5:
            w_sem = st.slider("Semantic", 0.0, 1.0, 0.05, 0.05)

        custom_weights = {
            "required_skills": w_req,
            "preferred_skills": w_pref,
            "experience": w_exp,
            "education": w_edu,
            "semantic_similarity": w_sem
        }

    # 4. Run Matching
    if st.button("Run Candidate Matching Evaluation", type="primary", disabled=not can_proceed):
        matcher = JobMatcher()
        with st.spinner("Analyzing candidate competencies and calculating semantic embeddings..."):
            results = matcher.match_candidates(target_candidates, selected_job, custom_weights)
            st.session_state["matching_results"] = results
            st.session_state["matching_job_id"] = selected_job["id"]

    # 5. Display Results
    results = st.session_state.get("matching_results")
    if results and st.session_state.get("matching_job_id") == selected_job["id"]:
        st.markdown("---")
        st.subheader("Candidate Matching Results")

        # Excel Export of Matching Results
        rep_gen = ReportGenerator(db=db)
        try:
            match_excel = rep_gen.generate_matching_excel(results, selected_job)
            st.download_button(
                label="⬇️ Download Matching Results Report (.xlsx)",
                data=match_excel,
                file_name=f"Matching_Results_{selected_job.get('id')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                help="Download full matching scores and skill alignment breakdown in Excel format."
            )
        except Exception as e:
            st.caption(f"Excel export unavailable: {e}")

        # Sorting and Filtering Controls
        fcol1, fcol2 = st.columns([1, 1])
        with fcol1:
            sort_order = st.selectbox("Sort By", ["Highest Match Score", "Lowest Match Score", "Candidate Name"])
        with fcol2:
            min_filter = st.slider("Filter by Minimum Score (%)", 0.0, 100.0, 0.0, 5.0)

        # Apply filtering & sorting
        filtered = [r for r in results if r.get("matching_score", 0.0) >= min_filter]
        if sort_order == "Highest Match Score":
            filtered.sort(key=lambda x: x.get("matching_score", 0.0), reverse=True)
        elif sort_order == "Lowest Match Score":
            filtered.sort(key=lambda x: x.get("matching_score", 0.0))
        elif sort_order == "Candidate Name":
            filtered.sort(key=lambda x: x.get("candidate_name", "").lower())

        st.write(f"Showing **{len(filtered)} of {len(results)}** candidate result(s):")

        for idx, res in enumerate(filtered):
            cid = res["candidate_id"]
            name = res["candidate_name"]
            score = res["matching_score"]
            rec = res["review_recommendation"]

            # Visual badge color based on score
            badge_icon = "🟢" if score >= 80.0 else ("🟡" if score >= 60.0 else "⚪")

            with st.expander(f"{badge_icon} {idx + 1}. {name} — Match Score: {score:.1f}% ({rec})", expanded=(idx == 0)):
                # Score Progress
                st.progress(score / 100.0, text=f"Overall Alignment: {score:.1f}%")

                col_det1, col_det2 = st.columns(2)
                with col_det1:
                    st.markdown("**Skills Match Breakdown:**")
                    req_matched = res.get("required_skills_matched", [])
                    if req_matched:
                        st.markdown("*Matched Required Skills:*")
                        for m in req_matched:
                            st.write(f"- ✅ **{m['skill']}** ({m.get('match_type')} - {m.get('evidence', '')})")
                    else:
                        st.write("❌ *No required skills matched.*")

                    req_missing = res.get("required_skills_missing", [])
                    if req_missing:
                        st.markdown("*Missing Required Skills:*")
                        st.error(", ".join(req_missing))

                with col_det2:
                    st.markdown("**Experience & Education Comparison:**")
                    st.write(f"- 🕒 **Experience:** {res.get('experience_evidence')}")
                    edu_comp = res.get("education_comparison", {})
                    st.write(f"- 🎓 **Education Status:** `{edu_comp.get('status', 'N/A')}`")
                    st.write(f"- 🧠 **Semantic Relevance:** `{res.get('semantic_similarity', 0.0) * 100:.1f}%`")

                st.markdown(f"**Explanation:** {res.get('matching_explanation')}")

                # Recruiter Decision Action
                st.markdown("---")
                st.markdown("**Recruiter Action & Decision:**")
                dec_col1, dec_col2 = st.columns([2, 1])

                with dec_col1:
                    decision_choice = st.selectbox(
                        "Set Recruiter Decision",
                        options=[
                            "PENDING_REVIEW",
                            "SELECTED_FOR_REVIEW",
                            "SHORTLISTED",
                            "INTERVIEW_SCHEDULED",
                            "ON_HOLD",
                            "NOT_SELECTED"
                        ],
                        key=f"dec_{cid}"
                    )
                with dec_col2:
                    if st.button("Save Decision", key=f"btn_dec_{cid}", type="primary"):
                        # Find application record if exists, or save application record
                        app_rec = db.get_application_by_candidate_and_job(cid, selected_job["id"])
                        if app_rec:
                            db.update_recruiter_decision(app_rec["id"], decision_choice)
                        else:
                            # Create application record
                            aid = f"APP_{selected_job['id']}_{cid}"
                            db.save_application({
                                "id": aid,
                                "candidate_id": cid,
                                "job_id": selected_job["id"],
                                "matching_score": score,
                                "score_breakdown": res.get("score_breakdown", {}),
                                "matched_skills": [m["skill"] for m in req_matched],
                                "missing_skills": req_missing,
                                "experience_evidence": res.get("experience_evidence", ""),
                                "matching_explanation": res.get("matching_explanation", ""),
                                "review_recommendation": rec,
                                "processing_outcome": "SUCCESS",
                                "recruiter_decision": decision_choice,
                                "notes": f"Decision manually updated to {decision_choice}."
                            })
                        st.success(f"Recruiter decision for {name} updated to '{decision_choice}'!")
