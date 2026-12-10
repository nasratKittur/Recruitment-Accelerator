"""
Resume Upload and Extraction Page.
Accepts multi-file uploads (PDF, DOCX, JPG, JPEG, PNG), performs independent document text parsing,
extracts structured candidate profiles via AI/KeyBERT, displays keywords and extraction methods,
prevents duplicate candidate records, isolates failures, provides a batch processing summary,
and enables multi-sheet Excel report downloads.
"""

import streamlit as st
from modules.phone_extractor import mask_phone
from modules.phone_extractor import mask_phone
import pandas as pd
import json
from typing import List, Dict, Any

from modules.database import DatabaseManager
from modules.resume_parser import ResumeParser, BatchResumeProcessor
from modules.ocr_processor import OCRProcessor
from modules.ai_extractor import QwenModelManager
from modules.report_generator import ReportGenerator
from config.settings import MAX_FILE_SIZE_MB

# Consistent 15 MB file size limit across UI, validation, and config
_MAX_MB = MAX_FILE_SIZE_MB


def render_resume_upload(db: DatabaseManager):
    """Renders the Resume Upload and Profile Extraction interface."""
    st.title("Resume Upload & Information Extraction")
    st.markdown(
        f"Upload candidate resumes to extract structured profiles, competencies, and keywords. "
        f"Supported formats: **PDF, DOCX, JPG, JPEG, PNG** — maximum **{_MAX_MB} MB** per file."
    )

    ocr_proc = OCRProcessor()
    qwen_mgr = QwenModelManager.get_instance()

    # ── System Status Banners ────────────────────────────────────────────────
    if not ocr_proc.is_available:
        st.warning(
            "⚠️ **OCR_UNAVAILABLE:** Tesseract is not installed in the system PATH. "
            "Digital PDFs and DOCX files parse normally with full fidelity. "
            "Scanned PDFs and image resumes will be flagged as requiring OCR setup. "
            "To enable OCR: install Tesseract OCR and configure `TESSERACT_CMD` in your `.env` file."
        )

    if not qwen_mgr.is_loaded:
        st.info(
            "ℹ️ **Rule-Based Fallback Active:** Qwen 2.5 3B local weights are not cached. "
            "Candidate profiles are extracted using the deterministic NLP parser (zero hallucination risk; "
            "missing fields remain null)."
        )

    # ── File Uploader ────────────────────────────────────────────────────────
    uploaded_files = st.file_uploader(
        f"Select one or more resume files (max {_MAX_MB} MB each)",
        type=["pdf", "docx", "jpg", "jpeg", "png"],
        accept_multiple_files=True,
        help=f"Accepted formats: PDF, DOCX, JPG, JPEG, PNG. Maximum file size: {_MAX_MB} MB."
    )

    if uploaded_files:
        st.write(f"**{len(uploaded_files)} file(s) staged for processing.**")

        auto_save = st.checkbox(
            "Automatically save successfully extracted, non-duplicate profiles to database",
            value=False,
            help="When checked, profiles that pass extraction and duplicate checks will be automatically saved into SQLite."
        )

        if st.button("Extract & Process Resumes", type="primary"):
            processor = BatchResumeProcessor(db=db)

            progress_bar = st.progress(0.0)
            status_text = st.empty()
            status_text.text(f"Processing 1 of {len(uploaded_files)} file(s)...")

            batch_out = processor.process_batch(uploaded_files, auto_save=auto_save)

            progress_bar.progress(1.0)
            status_text.text("Batch processing complete!")

            st.session_state["batch_summary"] = batch_out["summary"]
            st.session_state["batch_results"] = batch_out["results"]
            st.session_state["staged_profiles"] = [
                r["profile_dict"] for r in batch_out["results"] if r.get("profile_dict")
            ]

    # ── Display Batch Processing Summary ─────────────────────────────────────
    summary = st.session_state.get("batch_summary")
    results = st.session_state.get("batch_results", [])

    if summary:
        st.markdown("---")
        st.subheader("Batch Upload & Processing Summary")

        m1, m2, m3, m4, m5, m6 = st.columns(6)
        with m1:
            st.metric("Total Uploaded", summary.get("total_files", 0), help="Total resume documents uploaded in this batch.")
        with m2:
            st.metric("Successfully Extracted", summary.get("successful", 0), help="Profiles cleanly extracted with no duplicates or errors.")
        with m3:
            st.metric("Needs Review", summary.get("needs_review", 0), help="Profiles with name-similarity or content warnings awaiting recruiter review.")
        with m4:
            st.metric("Duplicates Flagged", summary.get("duplicates_detected", 0), help="Exact files, emails, or phone numbers already present in the database or batch.")
        with m5:
            st.metric("Skipped (OCR)", summary.get("skipped", 0), help="Image-based or scanned documents skipped because Tesseract OCR is unavailable.")
        with m6:
            st.metric("Failed Files", summary.get("failed", 0), help="Corrupted, empty, or unparseable files.")

        # Health progress indicator
        if summary.get("total_files", 0) > 0:
            success_pct = (summary.get("successful", 0) / summary["total_files"]) * 100
            st.caption(f"Batch Clean Extraction Rate: **{success_pct:.1f}%** ({summary.get('successful', 0)}/{summary['total_files']} files)")

    # ── Per-File Results Overview Table ──────────────────────────────────────
    if results:
        st.markdown("---")
        st.subheader("Processing Results by File")

        display_rows = []
        for r in results:
            status_val = r.get("status", "UNKNOWN")
            status_badge = {
                "SUCCESS": "🟢 SUCCESS",
                "DUPLICATE": "⚠️ DUPLICATE",
                "NEEDS_REVIEW": "🔍 NEEDS REVIEW",
                "SKIPPED": "🟡 SKIPPED",
                "FAILED": "🔴 FAILED"
            }.get(status_val, status_val)

            # Combined skill/keyword preview
            skills_preview = ", ".join(r.get("skills_explicit", [])[:3])
            if not skills_preview:
                skills_preview = ", ".join(r.get("keywords", [])[:3]) or "None"

            details_text = r.get("duplicate_reason") or r.get("error_message")
            if not details_text:
                if r.get("saved_to_db"):
                    details_text = f"Saved to database (ID: {r.get('candidate_id')})"
                else:
                    details_text = "Extracted successfully (Ready to save)"

            display_rows.append({
                "Filename": r.get("filename"),
                "Processing Status": status_badge,
                "Candidate Name": r.get("candidate_name") or "N/A",
                "Existing Candidate ID": r.get("existing_candidate_id") or "—",
                "Duplicate Reason / Notes": details_text,
                "Extraction Method": r.get("extraction_method") or "N/A",
                "Extracted Skills / Keywords": skills_preview,
            })

        st.dataframe(pd.DataFrame(display_rows), use_container_width=True, hide_index=True)

        # ── Download Official Batch Report (Excel) ───────────────────────────
        st.markdown("---")
        st.subheader("Batch Reports & Database Persistence")

        rcol1, rcol2 = st.columns([1, 1])
        rep_gen = ReportGenerator(db=db)

        with rcol1:
            try:
                excel_bytes = rep_gen.generate_keyword_excel(results)
                st.download_button(
                    label="⬇️ Download Batch Keyword Report (.xlsx)",
                    data=excel_bytes,
                    file_name="Extracted_Keywords_Report.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    help="Two-sheet workbook: Candidate Summary + per-keyword detail rows covering all uploaded files."
                )
            except Exception as e:
                st.caption(f"Excel export unavailable: {e}")

        # Batch Save All Valid Profiles Button
        unsaved = [
            r for r in results
            if r.get("status") == "SUCCESS" and not r.get("saved_to_db") and r.get("profile_dict")
        ]
        with rcol2:
            if unsaved:
                if st.button(f"💾 Save All Valid Profiles to Database ({len(unsaved)})", type="primary"):
                    saved_count = 0
                    for item in unsaved:
                        p_dict = item["profile_dict"]
                        cand_email = p_dict.get("email")
                        existing = db.find_existing_candidate(email=cand_email, filename=item.get("filename"))
                        if existing:
                            item["status"] = "DUPLICATE"
                            item["error_message"] = f"Candidate already exists in database (ID: {existing.get('id')})."
                            continue
                        clean_dict = {k: v for k, v in p_dict.items() if not k.startswith("_")}
                        new_cid = db.save_candidate(clean_dict)
                        item["saved_to_db"] = True
                        item["candidate_id"] = new_cid
                        saved_count += 1
                    st.success(f"Successfully saved {saved_count} candidate profile(s) to the database!")
                    st.rerun()
            else:
                st.info("All valid profiles in this batch have been saved to the database.")

    # ── Review and Edit Staged Profiles ──────────────────────────────────────
    staged = st.session_state.get("staged_profiles", [])
    if staged:
        st.markdown("---")
        st.subheader(f"Detailed Candidate Profiles ({len(staged)} available for review)")

        for idx, profile_dict in enumerate(staged):
            cid = profile_dict.get("candidate_id")
            cname = profile_dict.get("candidate_name") or "Unnamed Candidate"
            src = profile_dict.get("source_filename", "unknown")
            kd = profile_dict.get("_keyword_data", {})
            extr_method = profile_dict.get("_extraction_method", "")

            # Look up corresponding result item from batch
            res_item = next(
                (r for r in results if r.get("profile_dict") is profile_dict or r.get("filename") == src),
                {}
            )
            item_status = res_item.get("status", "SUCCESS")
            is_dup = item_status == "DUPLICATE"
            is_review = item_status == "NEEDS_REVIEW"
            ex_id = res_item.get("existing_candidate_id")
            ex_name = res_item.get("existing_candidate_name")
            dup_reason = res_item.get("duplicate_reason") or res_item.get("error_message")

            # Check if this profile is already stored in DB
            db_cand = db.get_candidate(cid) if cid else None
            is_in_db = db_cand is not None

            if is_dup:
                header_badge = "⚠️ Duplicate"
            elif is_review:
                header_badge = "🔍 Needs Review"
            elif is_in_db:
                header_badge = "✅ Stored"
            else:
                header_badge = "📝 Staged"

            with st.expander(f"{idx + 1}. [{header_badge}] {cname} — {src} (ID: {cid})", expanded=(idx == 0)):

                # Duplicate / Review Alerts & Instructions
                if is_dup:
                    st.warning(
                        f"⚠️ **Duplicate Candidate Flagged:** {dup_reason}\n\n"
                        f"- Existing Candidate in Database: **{ex_name or 'N/A'}** (ID: `{ex_id or 'N/A'}`)\n"
                        f"- **Recruiter Instructions:** If this is an updated resume for an existing applicant, "
                        f"use the **'🔄 Update Existing Profile'** button below to update their record without creating duplicate entries. "
                        f"Otherwise, no changes have been made to the database."
                    )
                elif is_review:
                    st.info(
                        f"🔍 **Recruiter Review Recommended:** {dup_reason}\n\n"
                        f"- Potential match with: **{ex_name or 'N/A'}** (ID: `{ex_id or 'N/A'}`)\n"
                        f"- Contact details differ. Please review skills and experience below before deciding to save."
                    )

                # Method badge
                method_label = kd.get("extraction_method", "")
                if method_label == "KEYBERT_TRANSFORMERS":
                    st.success("✅ Keyword extraction: **KeyBERT (Sentence Transformers)**")
                elif method_label == "TFIDF_FALLBACK":
                    st.info("ℹ️ Keyword extraction: **TF-IDF Fallback**")
                elif method_label == "NONE":
                    st.warning("⚠️ Keyword extraction: **No text available**")

                if extr_method:
                    st.caption(f"Document parsing method: `{extr_method}`")

                # Profile Fields
                col1, col2 = st.columns(2)
                with col1:
                    name_input = st.text_input("Candidate Name", value=profile_dict.get("candidate_name") or "", key=f"name_{cid}_{idx}")
                    email_input = st.text_input("Email Address", value=profile_dict.get("email") or "", key=f"email_{cid}_{idx}")
                    phone_input = st.text_input("Phone Number", value=mask_phone(profile_dict.get("phone")) if profile_dict.get("phone") else "", key=f"phone_{cid}_{idx}")
                with col2:
                    loc_input = st.text_input("Location", value=profile_dict.get("location") or "", key=f"loc_{cid}_{idx}")
                    exp_val = profile_dict.get("total_experience_years")
                    exp_input = st.number_input(
                        "Total Experience (Years)",
                        value=float(exp_val) if exp_val is not None else 0.0,
                        step=0.5, key=f"exp_{cid}_{idx}"
                    )
                    st.caption(f"Extraction notes: {profile_dict.get('extraction_notes') or 'Clean extraction.'}")

                summary_input = st.text_area(
                    "Professional Summary",
                    value=profile_dict.get("professional_summary") or "",
                    key=f"sum_{cid}_{idx}"
                )

                # Skills Display
                st.markdown("**Extracted Skills:**")
                scol1, scol2 = st.columns(2)
                with scol1:
                    exp_skills = profile_dict.get("skills_explicit", [])
                    st.write(f"Explicit Skills ({len(exp_skills)}):")
                    st.info(", ".join(exp_skills) if exp_skills else "None explicitly listed.")
                with scol2:
                    der_skills = profile_dict.get("skills_derived", [])
                    st.write(f"Derived Skills ({len(der_skills)}) — confidence discounted:")
                    st.info(", ".join(der_skills) if der_skills else "None derived.")

                # Keywords Categorized
                if kd.get("status") == "SUCCESS":
                    st.markdown("**Extracted Keywords:**")
                    kw_col1, kw_col2, kw_col3 = st.columns(3)
                    with kw_col1:
                        tech_kws = kd.get("technical_keywords", [])
                        st.write(f"Technical ({len(tech_kws)}):")
                        st.info(", ".join(tech_kws) if tech_kws else "None.")
                    with kw_col2:
                        soft_kws = kd.get("soft_skills", [])
                        st.write(f"Soft Skills ({len(soft_kws)}):")
                        st.info(", ".join(soft_kws) if soft_kws else "None.")
                    with kw_col3:
                        domain_kws = kd.get("domain_keywords", [])
                        st.write(f"Domain ({len(domain_kws)}):")
                        st.info(", ".join(domain_kws) if domain_kws else "None.")

                # Raw JSON Profile Preview
                with st.expander("View Raw JSON Profile"):
                    display_dict = {k: v for k, v in profile_dict.items() if not k.startswith("_")}
                    st.code(json.dumps(display_dict, indent=2, default=str), language="json")

                # Action Buttons
                st.markdown("---")
                if is_dup and ex_id:
                    st.markdown(f"**Duplicate Actions for '{cname}':**")
                    bcol1, bcol2, bcol3 = st.columns([1, 1, 1])
                    with bcol1:
                        if st.button(f"🔄 Update Existing Profile ({ex_id})", key=f"up_{cid}_{idx}", type="primary"):
                            update_data = {k: v for k, v in profile_dict.items() if not k.startswith("_")}
                            update_data["id"] = ex_id
                            update_data["candidate_id"] = ex_id
                            update_data["candidate_name"] = name_input.strip() or cname
                            update_data["email"] = email_input.strip() or None
                            update_data["phone"] = phone_input.strip() or None
                            update_data["location"] = loc_input.strip() or None
                            update_data["professional_summary"] = summary_input.strip() or None
                            update_data["total_experience_years"] = exp_input if exp_input > 0 else None
                            db.save_candidate(update_data)
                            st.success(f"Candidate profile for {ex_name} (ID: {ex_id}) successfully updated with new resume!")
                            st.rerun()
                    with bcol2:
                        if st.button(f"➕ Save as Separate Profile Anyway", key=f"sep_{cid}_{idx}"):
                            save_dict = {k: v for k, v in profile_dict.items() if not k.startswith("_")}
                            save_dict["candidate_name"] = name_input.strip() or cname
                            save_dict["email"] = email_input.strip() or None
                            save_dict["phone"] = phone_input.strip() or None
                            saved_id = db.save_candidate(save_dict)
                            st.success(f"Saved as separate profile with ID: `{saved_id}`!")
                            st.rerun()
                    with bcol3:
                        st.download_button(
                            label="⬇️ Download JSON",
                            data=json.dumps(display_dict, indent=2, default=str),
                            file_name=f"{cid}_profile.json",
                            mime="application/json",
                            key=f"dl_{cid}_{idx}"
                        )
                elif is_review:
                    st.markdown(f"**Review Actions for '{cname}':**")
                    bcol1, bcol2 = st.columns([1, 1])
                    with bcol1:
                        if st.button(f"💾 Confirm & Save Candidate to Database", key=f"conf_save_{cid}_{idx}", type="primary"):
                            save_dict = {k: v for k, v in profile_dict.items() if not k.startswith("_")}
                            save_dict["candidate_name"] = name_input.strip() or cname
                            save_dict["email"] = email_input.strip() or None
                            save_dict["phone"] = phone_input.strip() or None
                            save_dict["location"] = loc_input.strip() or None
                            save_dict["professional_summary"] = summary_input.strip() or None
                            save_dict["total_experience_years"] = exp_input if exp_input > 0 else None
                            saved_id = db.save_candidate(save_dict)
                            st.success(f"Candidate '{cname}' saved to database with ID: `{saved_id}`!")
                            st.rerun()
                    with bcol2:
                        st.download_button(
                            label="⬇️ Download JSON",
                            data=json.dumps(display_dict, indent=2, default=str),
                            file_name=f"{cid}_profile.json",
                            mime="application/json",
                            key=f"dl_{cid}_{idx}"
                        )
                else:
                    bcol1, bcol2 = st.columns([1, 1])
                    with bcol1:
                        display_dict = {k: v for k, v in profile_dict.items() if not k.startswith("_")}
                        st.download_button(
                            label="⬇️ Download JSON Profile",
                            data=json.dumps(display_dict, indent=2, default=str),
                            file_name=f"{cid}_profile.json",
                            mime="application/json",
                            key=f"dl_{cid}_{idx}"
                        )
                    with bcol2:
                        btn_label = "Update Profile in Database" if is_in_db else "💾 Save Profile to Database"
                        if st.button(btn_label, key=f"save_{cid}_{idx}", type="primary"):
                            profile_dict["candidate_name"] = name_input.strip() or None
                            profile_dict["email"] = email_input.strip() or None
                            profile_dict["phone"] = phone_input.strip() or None
                            profile_dict["location"] = loc_input.strip() or None
                            profile_dict["professional_summary"] = summary_input.strip() or None
                            profile_dict["total_experience_years"] = exp_input if exp_input > 0 else None

                            save_dict = {k: v for k, v in profile_dict.items() if not k.startswith("_")}
                            saved_cid = db.save_candidate(save_dict)
                            st.success(f"Candidate '{cname}' saved to database with ID: `{saved_cid}`!")
                            st.rerun()
