"""
Report Generator Module for Recruitment Accelerator.
Generates multi-sheet styled Excel workbooks, formatted CSV exports,
and structured JSON payloads for candidate applications and batch processing runs.
"""

import io
import json
import pandas as pd
from typing import Optional, Dict, Any, List
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from modules.database import DatabaseManager
from utils.logging_config import get_logger

logger = get_logger(__name__)


class ReportGenerator:
    """Generates downloadable Excel, CSV, and JSON reports from database entities."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or DatabaseManager()

    def generate_batch_excel(self, batch_id: str) -> bytes:
        """
        Builds a styled multi-tab Excel workbook containing:
        1. Batch Overview & KPIs
        2. Candidate Evaluation & Score Breakdown
        3. Processing Audit Logs
        """
        batch = self.db.get_batch(batch_id)
        if not batch:
            raise ValueError(f"Batch '{batch_id}' not found.")

        job = self.db.get_job(batch["job_id"]) if batch.get("job_id") else {}
        apps = self.db.get_applications_for_batch(batch_id)
        logs = self.db.get_logs(batch_id=batch_id, limit=500)

        wb = Workbook()

        # Styles
        header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        title_font = Font(name="Calibri", size=14, bold=True, color="1F4E79")
        bold_font = Font(name="Calibri", size=11, bold=True)
        thin_border = Border(
            left=Side(style="thin", color="D9D9D9"),
            right=Side(style="thin", color="D9D9D9"),
            top=Side(style="thin", color="D9D9D9"),
            bottom=Side(style="thin", color="D9D9D9"),
        )

        # ---------------------------------------------------------
        # Sheet 1: Batch Overview
        # ---------------------------------------------------------
        ws_overview = wb.active
        ws_overview.title = "Batch Summary"
        ws_overview.views.sheetView[0].showGridLines = True

        ws_overview["A1"] = "Recruitment Accelerator - Batch Processing Report"
        ws_overview["A1"].font = title_font

        metadata_rows = [
            ("Batch ID", batch.get("id")),
            ("Job Title", job.get("title", "N/A")),
            ("Job ID", batch.get("job_id", "N/A")),
            ("Status", batch.get("status")),
            ("Started At", batch.get("started_at")),
            ("Completed At", batch.get("completed_at")),
            ("Duration (Seconds)", f"{batch.get('duration_seconds', 0.0):.2f}"),
            ("Retry Count", batch.get("retry_count", 0)),
            ("Total Records", batch.get("total_records", 0)),
            ("Successful Records", batch.get("successful_records", 0)),
            ("Skipped Records", batch.get("skipped_records", 0)),
            ("Failed Records", batch.get("failed_records", 0)),
        ]

        for r_idx, (k, v) in enumerate(metadata_rows, start=3):
            ws_overview.cell(row=r_idx, column=1, value=k).font = bold_font
            ws_overview.cell(row=r_idx, column=2, value=str(v) if v is not None else "N/A")

        # ---------------------------------------------------------
        # Sheet 2: Candidate Evaluations
        # ---------------------------------------------------------
        ws_apps = wb.create_sheet(title="Candidates Evaluation")
        ws_apps.views.sheetView[0].showGridLines = True

        headers = [
            "Candidate ID", "Candidate Name", "Email", "Matching Score (%)",
            "Processing Outcome", "Recruiter Decision", "Review Recommendation",
            "Matched Skills", "Missing Skills", "Experience Evidence", "Matching Explanation"
        ]

        for col_idx, h in enumerate(headers, start=1):
            cell = ws_apps.cell(row=1, column=col_idx, value=h)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for r_idx, app in enumerate(apps, start=2):
            row_data = [
                app.get("candidate_id"),
                app.get("candidate_name", "Unknown"),
                app.get("candidate_email", "N/A"),
                app.get("matching_score", 0.0),
                app.get("processing_outcome"),
                app.get("recruiter_decision"),
                app.get("review_recommendation"),
                ", ".join(app.get("matched_skills", [])),
                ", ".join(app.get("missing_skills", [])),
                app.get("experience_evidence"),
                app.get("matching_explanation")
            ]
            for col_idx, val in enumerate(row_data, start=1):
                c = ws_apps.cell(row=r_idx, column=col_idx, value=val)
                c.border = thin_border
                c.alignment = Alignment(vertical="top")

        # ---------------------------------------------------------
        # Sheet 3: Audit Logs
        # ---------------------------------------------------------
        ws_logs = wb.create_sheet(title="Audit Logs")
        ws_logs.views.sheetView[0].showGridLines = True

        log_headers = ["Timestamp", "Candidate Identifier", "Stage", "Level", "Message"]
        for col_idx, h in enumerate(log_headers, start=1):
            cell = ws_logs.cell(row=1, column=col_idx, value=h)
            cell.fill = header_fill
            cell.font = header_font

        for r_idx, log in enumerate(logs, start=2):
            row_data = [
                log.get("timestamp"),
                log.get("candidate_identifier"),
                log.get("stage"),
                log.get("level"),
                log.get("message")
            ]
            for col_idx, val in enumerate(row_data, start=1):
                c = ws_logs.cell(row=r_idx, column=col_idx, value=val)
                c.border = thin_border

        # Auto-adjust column widths across all sheets
        for sheet in wb.worksheets:
            for col in sheet.columns:
                max_len = max(len(str(cell.value or "")) for cell in col)
                col_letter = get_column_letter(col[0].column)
                sheet.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 45)

        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    def generate_batch_csv(self, batch_id: str) -> str:
        """Returns CSV string representation of candidate applications in a batch."""
        apps = self.db.get_applications_for_batch(batch_id)
        if not apps:
            return "Application ID,Candidate ID,Candidate Name,Email,Matching Score (%),Processing Outcome,Recruiter Decision\n"

        rows = []
        for a in apps:
            rows.append({
                "Application ID": a.get("id"),
                "Candidate ID": a.get("candidate_id"),
                "Candidate Name": a.get("candidate_name") or "Unknown",
                "Email": a.get("candidate_email") or "N/A",
                "Matching Score (%)": a.get("matching_score", 0.0),
                "Processing Outcome": a.get("processing_outcome"),
                "Recruiter Decision": a.get("recruiter_decision"),
                "Review Recommendation": a.get("review_recommendation"),
                "Matched Skills": ", ".join(a.get("matched_skills", [])),
                "Missing Skills": ", ".join(a.get("missing_skills", [])),
                "Processed At": a.get("processed_at")
            })

        df = pd.DataFrame(rows)
        return df.to_csv(index=False)

    def generate_keyword_excel(self, extraction_results: list) -> bytes:
        """
        Builds a styled two-sheet Excel workbook for keyword extraction results.

        Sheet 1 — Candidate Keyword Summary:
            Candidate ID, Candidate Name, Resume Filename, Extracted Keywords (joined),
            Technical Keywords, Soft Skills, Domain Keywords, Extraction Method, Status.

        Sheet 2 — Detailed Keyword Extraction:
            One row per keyword with Keyword, Category, Extraction Method, Score (if available).

        Args:
            extraction_results: list of dicts, each containing at minimum:
                candidate_id, candidate_name, source_filename,
                keyword_data (dict returned by KeywordExtractor.extract_keywords()),
                profile_name (optional alias for candidate_name).

        Returns:
            bytes: XLSX workbook content.
        """
        wb = Workbook()
        header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        title_font = Font(name="Calibri", size=14, bold=True, color="1F4E79")
        bold_font = Font(name="Calibri", size=11, bold=True)
        thin_border = Border(
            left=Side(style="thin", color="D9D9D9"),
            right=Side(style="thin", color="D9D9D9"),
            top=Side(style="thin", color="D9D9D9"),
            bottom=Side(style="thin", color="D9D9D9"),
        )

        # ---------------------------------------------------------
        # Sheet 1: Candidate Keyword Summary
        # ---------------------------------------------------------
        ws1 = wb.active
        ws1.title = "Candidate Keyword Summary"
        ws1["A1"] = "Recruitment Accelerator — Extracted Keywords Report"
        ws1["A1"].font = title_font
        ws1.merge_cells("A1:J1")

        summary_headers = [
            "Candidate ID", "Candidate Name", "Resume Filename",
            "Extracted Keywords", "Extraction Status",
            "Technical Keywords", "Soft Skills", "Domain Keywords",
            "Extraction Method", "Error / Notes"
        ]
        for col_idx, h in enumerate(summary_headers, start=1):
            cell = ws1.cell(row=2, column=col_idx, value=h)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for r_idx, result in enumerate(extraction_results, start=3):
            kd = result.get("keyword_data") or {}
            fname = result.get("source_filename") or result.get("filename", "")
            status_val = result.get("status") or kd.get("status", "N/A")
            method_val = result.get("extraction_method") or kd.get("extraction_method", "N/A")
            error_val = result.get("error_message") or result.get("notes") or ""
            row_data = [
                result.get("candidate_id", "") or "",
                result.get("candidate_name") or result.get("profile_name", "Unknown"),
                fname,
                ", ".join(kd.get("keywords", [])),
                status_val,
                ", ".join(kd.get("technical_keywords", [])),
                ", ".join(kd.get("soft_skills", [])),
                ", ".join(kd.get("domain_keywords", [])),
                method_val,
                error_val
            ]
            for col_idx, val in enumerate(row_data, start=1):
                c = ws1.cell(row=r_idx, column=col_idx, value=val or "")
                c.border = thin_border
                c.alignment = Alignment(vertical="top", wrap_text=True)

        # ---------------------------------------------------------
        # Sheet 2: Detailed Keyword Extraction
        # ---------------------------------------------------------
        ws2 = wb.create_sheet(title="Detailed Keyword Extraction")
        detail_headers = [
            "Candidate ID", "Candidate Name", "Resume Filename",
            "Keyword", "Keyword Category", "Keyword Type",
            "Extraction Method", "Confidence"
        ]
        for col_idx, h in enumerate(detail_headers, start=1):
            cell = ws2.cell(row=1, column=col_idx, value=h)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        detail_row = 2
        for result in extraction_results:
            kd = result.get("keyword_data") or {}
            cid = result.get("candidate_id", "")
            cname = result.get("candidate_name") or result.get("profile_name", "Unknown")
            fname = result.get("source_filename") or result.get("filename", "")
            method = result.get("extraction_method") or kd.get("extraction_method", "N/A")

            # Explicit and derived skill sets to determine Keyword Type without fabrication
            explicit_set = set(s.lower().strip() for s in result.get("skills_explicit", []) if isinstance(s, str))
            derived_set = set(s.lower().strip() for s in result.get("skills_derived", []) if isinstance(s, str))

            # Build score lookup dict from keyword_scores list (KeyBERT scores)
            scores_lookup: dict = {}
            for item in kd.get("keyword_scores", []):
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    scores_lookup[str(item[0]).lower()] = item[1]

            # Category sets for classification
            tech_set = set(t.lower() for t in kd.get("technical_keywords", []))
            soft_set = set(s.lower() for s in kd.get("soft_skills", []))
            domain_set = set(d.lower() for d in kd.get("domain_keywords", []))

            # All keywords to include: union of deduped keywords + categorized lists
            all_kws = list(dict.fromkeys(
                kd.get("keywords", [])
                + kd.get("technical_keywords", [])
                + kd.get("soft_skills", [])
                + kd.get("domain_keywords", [])
            ))

            if not all_kws:
                # One row indicating no keywords found
                row_data = [cid, cname, fname, "(none extracted)", "", "", method, ""]
                for col_idx, val in enumerate(row_data, start=1):
                    c = ws2.cell(row=detail_row, column=col_idx, value=val)
                    c.border = thin_border
                detail_row += 1
                continue

            seen_detail: set = set()
            for kw in all_kws:
                kw_lower = kw.lower().strip()
                if not kw_lower or kw_lower in seen_detail:
                    continue
                seen_detail.add(kw_lower)

                # Determine category
                if kw_lower in tech_set:
                    category = "Technical"
                elif kw_lower in soft_set:
                    category = "Soft Skill"
                elif kw_lower in domain_set:
                    category = "Domain"
                else:
                    category = "General"

                # Keyword Type (Explicit vs Derived)
                if kw_lower in explicit_set:
                    kw_type = "Explicit"
                elif kw_lower in derived_set:
                    kw_type = "Derived"
                else:
                    kw_type = ""

                # Confidence (only if actually provided by extractor, never fabricated)
                score_val = scores_lookup.get(kw_lower)
                conf_str = f"{score_val:.4f}" if score_val is not None else ""

                row_data = [cid, cname, fname, kw, category, kw_type, method, conf_str]
                for col_idx, val in enumerate(row_data, start=1):
                    c = ws2.cell(row=detail_row, column=col_idx, value=val)
                    c.border = thin_border
                    c.alignment = Alignment(vertical="top")
                detail_row += 1

        # Auto-adjust column widths
        for sheet in wb.worksheets:
            for col in sheet.columns:
                max_len = max((len(str(cell.value or "")) for cell in col), default=10)
                col_letter = get_column_letter(col[0].column)
                sheet.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 50)

        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    def generate_matching_excel(self, matching_results: List[Dict[str, Any]], job: Dict[str, Any]) -> bytes:
        """
        Builds a styled Excel workbook for candidate matching evaluation results.
        """
        wb = Workbook()
        ws = wb.active
        ws.title = "Matching Evaluation"

        header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        title_font = Font(name="Calibri", size=13, bold=True, color="1F4E79")
        thin_border = Border(
            left=Side(style="thin", color="D9D9D9"),
            right=Side(style="thin", color="D9D9D9"),
            top=Side(style="thin", color="D9D9D9"),
            bottom=Side(style="thin", color="D9D9D9"),
        )

        job_title = job.get("title", "Job Matching Report")
        job_id = job.get("id", "")
        ws["A1"] = f"Candidate Matching Report: {job_title} ({job_id})"
        ws["A1"].font = title_font

        headers = [
            "Candidate ID", "Candidate Name", "Matching Score (%)",
            "Review Recommendation", "Matched Required Skills",
            "Matched Preferred Skills", "Missing Required Skills",
            "Experience Evidence", "Education Status", "Semantic Similarity (%)",
            "Matching Explanation"
        ]
        for col_idx, h in enumerate(headers, start=1):
            cell = ws.cell(row=3, column=col_idx, value=h)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for r_idx, res in enumerate(matching_results, start=4):
            req_matched = [m["skill"] if isinstance(m, dict) else str(m) for m in res.get("required_skills_matched", [])]
            pref_matched = [m["skill"] if isinstance(m, dict) else str(m) for m in res.get("preferred_skills_matched", [])]
            req_missing = res.get("required_skills_missing", [])
            edu_comp = res.get("education_comparison", {})
            edu_status = edu_comp.get("status", "N/A") if isinstance(edu_comp, dict) else str(edu_comp)
            sem_sim = round(float(res.get("semantic_similarity", 0.0)) * 100, 1)

            row_data = [
                res.get("candidate_id", ""),
                res.get("candidate_name", "Unknown"),
                round(float(res.get("matching_score", 0.0)), 1),
                res.get("review_recommendation", "N/A"),
                ", ".join(req_matched),
                ", ".join(pref_matched),
                ", ".join(req_missing),
                res.get("experience_evidence", ""),
                edu_status,
                sem_sim,
                res.get("matching_explanation", "")
            ]
            for col_idx, val in enumerate(row_data, start=1):
                c = ws.cell(row=r_idx, column=col_idx, value=val)
                c.border = thin_border
                c.alignment = Alignment(vertical="top")

        for col in ws.columns:
            max_len = max((len(str(cell.value or "")) for cell in col), default=10)
            col_letter = get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 45)

        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    def generate_candidates_export_csv(self) -> str:
        """Returns CSV string of all candidates in the database."""
        candidates = self.db.get_all_candidates()
        if not candidates:
            return "Candidate ID,Candidate Name,Email,Phone,Location,Experience Years,Source Filename\n"

        rows = []
        for c in candidates:
            rows.append({
                "Candidate ID": c.get("id") or c.get("candidate_id"),
                "Candidate Name": c.get("candidate_name") or c.get("name") or "Unknown",
                "Email": c.get("email") or "N/A",
                "Phone": c.get("phone") or "N/A",
                "Location": c.get("location") or "N/A",
                "Total Experience (Years)": c.get("total_experience_years") or "N/A",
                "Explicit Skills": ", ".join(c.get("skills_explicit", [])),
                "Derived Skills": ", ".join(c.get("skills_derived", [])),
                "Keywords": ", ".join(c.get("keywords", [])),
                "Source Filename": c.get("source_filename", "N/A")
            })

        df = pd.DataFrame(rows)
        return df.to_csv(index=False)
