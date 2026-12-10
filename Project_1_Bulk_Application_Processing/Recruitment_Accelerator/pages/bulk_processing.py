"""
Bulk Processing Page.
Orchestrates multi-candidate batch evaluations, live progress tracking,
failure isolation, retry mechanisms, and downloadable Excel/CSV reports.
"""

import streamlit as st
import pandas as pd
from typing import List

from modules.database import DatabaseManager
from modules.bulk_processor import BulkProcessor
from modules.report_generator import ReportGenerator


def render_bulk_processing(db: DatabaseManager):
    """Renders the Bulk Batch Processing and Failure Recovery interface."""
    st.title("Bulk Application Processing")
    st.markdown(
        "Process candidate cohorts en masse against open role criteria with failure isolation, "
        "outcome tracking, and retry capabilities without record duplication."
    )

    jobs = db.get_all_jobs()
    candidates = db.get_all_candidates()

    if not jobs:
        st.warning("No job descriptions found. Please create a job under 'Job Management' first.")
        return

    if not candidates:
        st.warning("No candidates found in database. Please upload resumes under 'Resume Upload' first.")
        return

    tab_run, tab_history = st.tabs(["Launch New Batch", "Batch History & Reports"])

    # -------------------------------------------------------------
    # Tab 1: Launch New Batch
    # -------------------------------------------------------------
    with tab_run:
        st.subheader("Configure Evaluation Cohort")

        # 1. Select Job
        job_options = {f"{j.get('title', 'Untitled')} ({j['id']})": j for j in jobs}
        selected_job_key = st.selectbox("Select Target Job Opening*", options=list(job_options.keys()), key="bulk_job_sel")
        selected_job = job_options[selected_job_key]

        # 2. Select Candidates
        cand_id_map = {
            f"{c.get('candidate_name', 'Unnamed')} ({c.get('email') or 'No email'}) - ID: {c.get('id') or c.get('candidate_id')}": (c.get('id') or c.get('candidate_id'))
            for c in candidates
        }

        col_all1, col_all2 = st.columns([1, 2])
        with col_all1:
            select_all = st.checkbox("Select All Candidates (Deliberate Action)", value=False)

        if select_all:
            selected_cand_ids = list(cand_id_map.values())
            st.info(f"Deliberate selection: All **{len(selected_cand_ids)}** candidate profiles in database selected.")
        else:
            selected_labels = st.multiselect(
                "Select Candidate Profiles to Include in Batch*",
                options=list(cand_id_map.keys()),
                default=[],
                help="Choose specific candidates for this evaluation batch."
            )
            selected_cand_ids = [cand_id_map[lbl] for lbl in selected_labels]

        st.metric(label="Selected Cohort Size", value=f"{len(selected_cand_ids)} Candidate(s)")

        confirm_bulk = False
        if len(selected_cand_ids) > 0:
            confirm_bulk = st.checkbox(
                f"Confirm: Authorize evaluation of {len(selected_cand_ids)} candidate(s) for '{selected_job.get('title')}'.",
                value=False,
                key="confirm_bulk_execution"
            )

        # 3. Process Batch Button
        if st.button("Start Bulk Batch Processing", type="primary", disabled=(len(selected_cand_ids) == 0 or not confirm_bulk)):
            processor = BulkProcessor(db=db)

            # Step 1: Create Batch
            batch_meta = processor.create_batch(selected_job["id"], selected_cand_ids)
            batch_id = batch_meta["batch_id"]

            st.write(f"Initiated Batch ID: `{batch_id}`")
            progress_bar = st.progress(0.0)
            status_placeholder = st.empty()

            # Retrieve target candidate objects
            target_cand_objs = [c for c in candidates if (c.get('id') or c.get('candidate_id')) in selected_cand_ids]

            status_placeholder.text("Processing candidates with semantic similarity & competency matching...")
            summary = processor.process_batch(batch_id, candidates=target_cand_objs)
            progress_bar.progress(1.0)
            status_placeholder.text("Batch processing completed!")

            st.session_state["latest_batch_summary"] = summary
            st.session_state["active_batch_id"] = batch_id

    # 4. Display Active Batch Results
    summary = st.session_state.get("latest_batch_summary")
    active_batch_id = st.session_state.get("active_batch_id")

    if summary and active_batch_id:
        st.markdown("---")
        st.subheader(f"Batch Processing Summary: `{active_batch_id}`")

        k1, k2, k3, k4, k5 = st.columns(5)
        with k1:
            st.metric("Total Records", summary["total_records"])
        with k2:
            st.metric("Successful", summary["successful_records"])
        with k3:
            st.metric("Skipped", summary["skipped_records"])
        with k4:
            st.metric("Failed", summary["failed_records"])
        with k5:
            st.metric("Duration", f"{summary['processing_duration']:.2f}s")

        st.caption(f"Status: **{summary['status']}** | Retry Count: **{summary['retry_count']}**")

        # Results Table
        processor = BulkProcessor(db=db)
        batch_df = processor.get_batch_dataframe(active_batch_id)

        if not batch_df.empty:
            # Mask phone numbers if column present
            if 'Phone' in batch_df.columns:
                from modules.phone_extractor import mask_phone
                batch_df['Phone'] = batch_df['Phone'].apply(mask_phone)
            st.dataframe(batch_df, use_container_width=True, hide_index=True)

        # Failure & Retry Panel
        if summary["failed_records"] > 0:
            st.error(f"**{summary['failed_records']} record(s) failed during processing.**")
            with st.expander("Inspect Failure Logs"):
                st.json(summary.get("error_details", []))

            col_ret1, col_ret2 = st.columns([1, 2])
            with col_ret1:
                if st.button("Retry Failed Records", type="secondary"):
                    retry_summary = processor.retry_failed_records(active_batch_id)
                    st.success(
                        f"Retry executed! Recovered: {retry_summary.get('recovered_records', 0)}, "
                        f"Remaining Failed: {retry_summary.get('remaining_failed', 0)}."
                    )
                    st.rerun()

        # Download Reports
        st.markdown("---")
        st.markdown("**Download Official Batch Reports:**")
        rep_gen = ReportGenerator(db=db)
        dcol1, dcol2 = st.columns(2)

        with dcol1:
            try:
                excel_bytes = rep_gen.generate_batch_excel(active_batch_id)
                st.download_button(
                    label="Download Multi-Tab Excel Report (.xlsx)",
                    data=excel_bytes,
                    file_name=f"{active_batch_id}_report.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
            except Exception as e:
                st.caption(f"Excel export unavailable: {e}")

        with dcol2:
            try:
                csv_str = rep_gen.generate_batch_csv(active_batch_id)
                st.download_button(
                    label="Download Evaluation CSV Report (.csv)",
                    data=csv_str,
                    file_name=f"{active_batch_id}_applications.csv",
                    mime="text/csv"
                )
            except Exception as e:
                st.caption(f"CSV export unavailable: {e}")

    # -------------------------------------------------------------
    # Tab 2: Historical Batches & Reports
    # -------------------------------------------------------------
    with tab_history:
        st.subheader("Historical Processing Batches")
        all_batches = db.get_all_batches()

        if not all_batches:
            st.info("No historical batches found.")
        else:
            for b in all_batches:
                bid = b["id"]
                jtitle = b.get("job_title") or b.get("job_id") or "Unknown Role"
                tot = b.get("total_records", 0)
                succ = b.get("successful_records", 0)
                dur = b.get("duration_seconds", 0.0)
                status = b.get("status", "COMPLETED")

                with st.expander(f"Batch {bid} — {jtitle} (Status: {status})"):
                    st.write(f"- Total: **{tot}** | Success: **{succ}** | Skipped: **{b.get('skipped_records', 0)}** | Failed: **{b.get('failed_records', 0)}**")
                    st.write(f"- Duration: **{dur:.2f}s** | Started: **{b.get('started_at')}**")

                    b_apps = db.get_applications_for_batch(bid)
                    if b_apps:
                        b_df = pd.DataFrame(b_apps)
                        show_cols = [c for c in ["candidate_name", "candidate_email", "matching_score", "processing_outcome", "recruiter_decision"] if c in b_df.columns]
                        st.dataframe(b_df[show_cols], use_container_width=True, hide_index=True)
