"""
Candidate Communication Page.
Handles personalized email draft generation, subject/body customization,
mandatory human recruiter approval gates, and safe SMTP or Test-Mode delivery.
"""

import streamlit as st
import pandas as pd
from typing import List

from modules.database import DatabaseManager
from modules.communication import CommunicationManager, EMAIL_TEMPLATES
from config.settings import EMAIL_TEST_MODE


def render_communication(db: DatabaseManager):
    """Renders the Candidate Communication and Approval Workflow page."""
    st.title("Candidate Communication & Approvals")
    st.markdown(
        "Generate personalized candidate communications, review/edit email drafts, "
        "and enforce mandatory human recruiter approval before message transmission."
    )

    # Prominent Test Mode / Safe Delivery Notice
    if EMAIL_TEST_MODE:
        st.info(
            "🛡️ **Test Mode Simulation Active:** Email delivery is operating in test mode. "
            "Messages will be validated and recorded as simulated deliveries without connecting to external SMTP servers."
        )
    else:
        st.success("✉️ **Live SMTP Active:** Outbound communications will transmit via configured SMTP gateway.")

    comm_mgr = CommunicationManager(db=db)
    jobs = db.get_all_jobs()
    candidates = db.get_all_candidates()

    if not jobs or not candidates:
        st.warning("Both Job Descriptions and Candidates must exist to generate communications.")
        return

    tab_draft, tab_manage, tab_history = st.tabs([
        "Generate New Drafts",
        "Review & Approval Queue",
        "Sent Message History"
    ])

    # -------------------------------------------------------------
    # Tab 1: Generate New Drafts
    # -------------------------------------------------------------
    with tab_draft:
        st.subheader("Generate Personalized Drafts")

        col1, col2 = st.columns(2)
        with col1:
            job_opts = {f"{j.get('title', 'Untitled')} ({j['id']})": j["id"] for j in jobs}
            sel_job_label = st.selectbox("Select Associated Job", options=list(job_opts.keys()), key="comm_job_sel")
            sel_job_id = job_opts[sel_job_label]

            template_opts = {v["name"]: k for k, v in EMAIL_TEMPLATES.items()}
            sel_tmpl_name = st.selectbox("Select Communication Template", options=list(template_opts.keys()))
            sel_tmpl_key = template_opts[sel_tmpl_name]

        with col2:
            company_name = st.text_input(
                "Company / Organization Name",
                value="",
                placeholder="e.g. Acme Corp (optional)"
            )
            sender_name = st.text_input(
                "Recruiter / Sender Name",
                value="",
                placeholder="e.g. Jane Doe, Talent Acquisition (optional)"
            )

        # Candidate Selection
        st.markdown("**Select Recipients:**")
        recip_source = st.radio(
            "Recipient Selection Source",
            ["Select Candidates Individually", "Select from a Processing Batch"],
            horizontal=True
        )

        selected_cand_ids = []

        if recip_source == "Select Candidates Individually":
            cand_map = {
                f"{c.get('candidate_name', 'Unnamed')} ({c.get('email') or 'No email'}) - ID: {c.get('id') or c.get('candidate_id')}": (c.get('id') or c.get('candidate_id'))
                for c in candidates
            }

            selected_cand_labels = st.multiselect(
                "Target Candidates*",
                options=list(cand_map.keys()),
                default=[],
                help="Select candidate profiles to generate drafts for."
            )
            selected_cand_ids = [cand_map[lbl] for lbl in selected_cand_labels]
        else:
            all_batches = db.get_all_batches()
            if not all_batches:
                st.info("No batches found. Run a batch in 'Bulk Processing' first, or select candidates individually.")
            else:
                batch_opts = {
                    f"Batch {b['id']} — {b.get('job_title', 'Role')} ({b.get('total_records', 0)} candidates)": b["id"]
                    for b in all_batches
                }
                sel_b_label = st.selectbox("Select Source Batch", options=list(batch_opts.keys()))
                sel_b_id = batch_opts[sel_b_label]

                batch_apps = db.get_applications_for_batch(sel_b_id)
                # Filter to candidates that have valid emails
                batch_cands = [a for a in batch_apps if a.get("candidate_email")]
                st.caption(f"Found **{len(batch_cands)}** candidate application(s) in batch `{sel_b_id}`.")

                # Optional filter by outcome
                outcome_filter = st.multiselect(
                    "Filter by Processing Outcome (Optional)",
                    options=["SUCCESS", "SKIPPED", "FAILED"],
                    default=["SUCCESS"]
                )
                filtered_batch_apps = [a for a in batch_cands if a.get("processing_outcome") in outcome_filter]
                selected_cand_ids = [a["candidate_id"] for a in filtered_batch_apps]
                st.info(f"**{len(selected_cand_ids)} recipient(s)** selected from batch.")

        st.write(f"Recipients to generate drafts for: **{len(selected_cand_ids)} candidate(s)**")

        if st.button("Generate Personalized Drafts", type="primary", disabled=(len(selected_cand_ids) == 0)):
            drafts = comm_mgr.generate_batch_drafts(
                job_id=sel_job_id,
                candidate_ids=selected_cand_ids,
                template_type=sel_tmpl_key,
                company_name=company_name,
                sender_name=sender_name
            )
            st.success(f"Generated {len(drafts)} personalized draft(s)! Proceed to 'Review & Approval Queue' tab to inspect and approve.")

    # -------------------------------------------------------------
    # Tab 2: Review & Approval Queue
    # -------------------------------------------------------------
    with tab_manage:
        st.subheader("Draft Inspection & Recruiter Approval Queue")
        st.markdown(
            "Every message must receive explicit approval before it can be transmitted. "
            "Emails can be edited directly before granting approval."
        )

        all_comms = db.get_all_communications()
        # Filter active queue
        queue = [c for c in all_comms if c.get("status") in {"DRAFT", "PENDING_APPROVAL", "APPROVED", "FAILED"}]

        if not queue:
            st.info("The approval queue is currently empty. Generate drafts using the 'Generate New Drafts' tab.")
        else:
            st.write(f"**{len(queue)} draft(s) currently awaiting review or transmission.**")

            for idx, item in enumerate(queue):
                cid = item["id"]
                cand_name = item.get("candidate_name") or "Candidate"
                recip = item.get("recipient_email", "N/A")
                status = item.get("status", "DRAFT")
                jtitle = item.get("job_title", "N/A")

                # Badge color
                badge = {
                    "DRAFT": "⚪ DRAFT",
                    "PENDING_APPROVAL": "🟡 PENDING APPROVAL",
                    "APPROVED": "🟢 APPROVED (Ready to Send)",
                    "FAILED": "🔴 FAILED",
                    "SENT": "🔵 SENT",
                    "CANCELLED": "⚫ CANCELLED"
                }.get(status, status)

                with st.expander(f"{idx + 1}. {badge} — {cand_name} ({recip}) — Job: {jtitle}", expanded=(idx == 0)):
                    col_e1, col_e2 = st.columns([2, 1])
                    with col_e1:
                        edit_sub = st.text_input("Subject", value=item.get("subject", ""), key=f"sub_{cid}")
                        edit_body = st.text_area("Message Body", value=item.get("body", ""), height=180, key=f"body_{cid}")
                    with col_e2:
                        st.markdown("**Metadata:**")
                        st.write(f"- Communication ID: `{cid}`")
                        st.write(f"- Template: `{item.get('template_type')}`")
                        st.write(f"- Recipient: `{recip}`")
                        st.write(f"- Current Status: **{status}**")
                        if item.get("error_message"):
                            st.error(f"Error: {item['error_message']}")

                    # Recruiter Actions
                    st.markdown("---")
                    b1, b2, b3, b4 = st.columns(4)

                    with b1:
                        if st.button("Save Draft Edits", key=f"save_edit_{cid}"):
                            comm_mgr.edit_draft(cid, new_subject=edit_sub, new_body=edit_body)
                            st.success("Draft saved!")
                            st.rerun()

                    with b2:
                        if status in {"DRAFT", "PENDING_APPROVAL", "FAILED"}:
                            if st.button("Approve Message", key=f"appr_{cid}", type="primary"):
                                comm_mgr.set_approval_status(cid, "APPROVED")
                                st.success("Message explicitly approved for delivery!")
                                st.rerun()
                        elif status == "APPROVED":
                            if st.button("Revoke Approval", key=f"rev_{cid}"):
                                comm_mgr.set_approval_status(cid, "PENDING_APPROVAL")
                                st.warning("Approval revoked. Reverted to Pending Approval.")
                                st.rerun()

                    with b3:
                        if status == "APPROVED":
                            if st.button("Transmit Email Now", key=f"send_{cid}", type="primary"):
                                res = comm_mgr.send_email(cid)
                                if res.get("status") == "SENT":
                                    st.success(f"Transmission successful! ({res.get('mode')})")
                                else:
                                    st.error(f"Transmission halted: {res.get('message')}")
                                st.rerun()
                        elif status == "FAILED":
                            if st.button("Retry Send", key=f"retry_{cid}"):
                                res = comm_mgr.retry_failed_email(cid)
                                if res.get("status") == "SENT":
                                    st.success("Retry transmission successful!")
                                else:
                                    st.error(f"Retry failed: {res.get('message')}")
                                st.rerun()

                    with b4:
                        if status != "SENT":
                            if st.button("Cancel Draft", key=f"cancel_{cid}"):
                                comm_mgr.set_approval_status(cid, "CANCELLED")
                                st.info("Draft cancelled.")
                                st.rerun()

    # -------------------------------------------------------------
    # Tab 3: Sent Message History
    # -------------------------------------------------------------
    with tab_history:
        st.subheader("Transmission Log & Delivery History")
        all_comms = db.get_all_communications()
        sent_comms = [c for c in all_comms if c.get("status") in {"SENT", "TEST_SENT", "CANCELLED"}]

        if not sent_comms:
            st.info("No sent or completed communications found.")
        else:
            df = pd.DataFrame(sent_comms)
            show_cols = [c for c in ["id", "candidate_name", "recipient_email", "template_type", "status", "sent_at", "subject"] if c in df.columns]
            st.dataframe(df[show_cols], use_container_width=True, hide_index=True)
