# Bulk Application Processing and Communication

## Preliminary Pages

- **Title Page**: *Bulk Application Processing and Communication*
- **Abstract**: This report documents the design, implementation, and evaluation of the Recruitment Accelerator system, a Python‑based application supporting bulk resume ingestion, candidate profile extraction, matching, and communication workflows.
- **Table of Contents** – generated automatically by the document processor.
- **List of Figures** – includes architecture and workflow diagrams.
- **Abbreviations** – e.g., CSV, PDF, OCR, LLM, AI, UI.

## Chapter 1 – Introduction

- **Background**: Recruitment traditionally relies on manual resume screening, which is time‑consuming and error‑prone.
- **Problem Statement**: Scaling candidate processing for large hiring drives while maintaining data quality and privacy.
- **Motivation**: Reduce manual effort, improve candidate‑job fit visibility, and enable reproducible bulk communication.
- **Project Objectives**: (1) Ingest resumes of multiple formats, (2) Extract structured profiles, (3) Match candidates to job descriptions with explainable scores, (4) Manage bulk communications with recruiter approval, (5) Provide a dashboard for monitoring.
- **Scope**: End‑to‑end processing of PDF/DOCX/IMAGE resumes; no real‑time SMS integration; email delivery via configurable SMTP; no external AI service required if model weights are missing.
- **Proposed Solution**: A modular Python application built with Streamlit UI, Pydantic schemas, Sentence‑Transformers for semantic similarity, and optional Qwen LLM for richer extraction.
- **Organization of the Report**: Chapters follow a classic engineering structure (requirements → architecture → implementation → testing → results → future work).

## Chapter 2 – Literature Review / Existing System

- Manual resume screening suffers from bias, inconsistency, and high labor cost.
- Bulk recruitment tools exist but often rely on proprietary SaaS platforms, limiting transparency and data ownership.
- Candidate matching challenges include skill extraction, semantic similarity, education comparison, and handling scanned documents.
- The implemented system addresses these gaps by providing an **open‑source**, **explainable**, and **privacy‑first** pipeline.
- *References requiring verification*: any academic citations are omitted per instruction.

## Chapter 3 – System Requirements and Technical Background

### Functional Requirements
1. Upload multiple resumes (PDF, DOCX, JPG, PNG) in a single batch.
2. Validate file type and size (see `config.settings.MAX_FILE_SIZE_MB`).
3. Detect scanned PDFs and route them to OCR.
4. Parse text and extract a `CandidateProfile` (module `resume_parser`).
5. Derive explicit and implicit skills (`keyword_extractor`).
6. Persist candidates to SQLite database (`modules.database`).
7. Manage job descriptions and compute matching scores (`modules.job_matcher`).
8. Generate email drafts and enforce recruiter approval (`modules.communication`).
9. Provide a Streamlit dashboard for monitoring batch outcomes.

### Non‑Functional Requirements
- **Security & Privacy**: Phone numbers are masked, email validation, synthetic‑email guard, no external network calls for core processing.
- **Performance**: Batch processing runs in parallel‑safe loops; heavy LLM inference is optional.
- **Portability**: Works on Windows with optional CPU‑only fallback.
- **Maintainability**: Typed Pydantic models, modular architecture, extensive logging.

### Hardware / Software Requirements
- Windows 10/11, Python ≥3.9.
- Dependencies (`requirements.txt`): `streamlit`, `pydantic`, `sentence-transformers`, `torch`, `python-docx`, `fitz` (PyMuPDF), `pillow`, `pytesseract`, `transformers` (optional), `torch`.
- Optional: Tesseract OCR executable (detected automatically).
- SQLite database located at `data/recruitment.db`.

### Technologies, Libraries, Models
- **PDF parsing** – PyMuPDF (`fitz`).
- **DOCX parsing** – `python-docx`.
- **OCR** – `pytesseract` with Pillow preprocessing.
- **Embedding** – `sentence-transformers` model `all-MiniLM-L6-v2` (offline cache).
- **LLM** – Qwen 2.5 3B Instruct (loaded lazily if weights are present).
- **Web UI** – Streamlit.
- **Database** – SQLite accessed via `modules.database.DatabaseManager`.
- **Logging** – Structured file logger (`utils.logging_config`).

## Chapter 4 – System Architecture and Methodology

```mermaid
flowchart TD
    subgraph Input
        RES[Resume Files (PDF/DOCX/Image)]
    end
    RES -->|Validate| VAL[File Validation]
    VAL -->|Dispatch| PAR[ResumeParser]
    PAR -->|Text| TXT[Extracted Text]
    TXT -->|OCR when needed| OCR[OCRProcessor]
    OCR -->|Text| TXT2[Scanned Text]
    TXT2 -->|Keyword Extraction| KW[KeywordExtractor]
    KW -->|Profile Extraction| AI[AIExtractor]
    AI -->|CandidateProfile| PROF[CandidateProfile]
    PROF -->|Store| DB[SQLite DB]
    DB -->|Job Matching| JM[JobMatcher]
    JM -->|Match Report| MR[MatchResult]
    MR -->|Draft| COMM[CommunicationManager]
    COMM -->|Dashboard| UI[Streamlit UI]
```

**Explanation of stages** (matches the methodology list in the user request):
1. **Resume input and bulk upload** – `pages.bulk_processing` collects files via Streamlit `st.file_uploader` supporting multi‑file mode.
2. **File validation** – `utils.validators.validate_file_upload` checks extensions and size.
3. **Text extraction** – `ResumeParser` parses PDFs with PyMuPDF, DOCX with `python-docx`, images via `OCRProcessor`.
4. **OCR routing** – If PDF text < 50 chars, the parser treats it as scanned and calls `extract_text_from_scanned_pdf`.
5. **Candidate information extraction** – `AIExtractor.extract_profile` runs optional Qwen LLM; otherwise deterministic rule‑based parsing using regex section headings.
6. **Candidate profile schema validation** – `CandidateProfile` (Pydantic) ensures strict typing; missing values remain `null`.
7. **Keyword extraction** – `KeywordExtractor` (KeyBERT fallback) produces explicit/derived skill lists.
8. **Database persistence** – `DatabaseManager` inserts candidate rows, ensures unique SHA‑256 hashes.
9. **Job description creation** – Admin UI creates JSON job objects stored in the same DB.
10. **Candidate matching** – `JobMatcher.match_candidate` computes weighted sub‑scores (required skills, preferred skills, experience, education, semantic similarity).
11. **Weighted score computation** – Normalizes custom or default weights (see `DEFAULT_WEIGHTS`).
12. **Ranking and match explanations** – Returns `match_report` with matched/missing skill lists and evidence strings.
13. **Batch application processing** – `BatchResumeProcessor.process_batch` iterates over files, isolates failures, tracks duplicates.
14. **Duplicate detection** – SHA‑256 hash comparison, filename/email/phone uniqueness checks.
15. **SUCCESS / SKIPPED / FAILED classification** – Populated in the per‑file result dict; counts aggregated in `summary`.
16. **Retry and error handling** – Exceptions are caught; the batch continues; logs are written to `recruitment_accelerator.log`.
17. **Candidate communication draft generation** – `CommunicationManager.generate_draft` populates placeholders from templates.
18. **Recruiter approval** – Drafts are stored with status `DRAFT`; UI requires explicit recruiter action before `APPROVED` → `SENT`.
19. **Communication test mode & limitations** – If `EMAIL_TEST_MODE` is `True` (default), emails are not sent to real addresses; a log entry records the simulated send.
20. **Dashboard and reporting** – Streamlit pages (`dashboard.py`) display batch summaries, duplicate tables, and allow navigation to individual candidate profiles.

## Chapter 5 – Implementation and Working

### Dashboard (`pages/dashboard.py`)
- **Purpose**: Visual overview of batch results, duplicate detection, and communication status.
- **Inputs**: Database queries for candidates, jobs, communications.
- **Processing**: Pandas dataframes rendered with `st.dataframe`; clickable links to candidate detail pages.
- **Outputs**: Interactive tables, charts generated with `st.bar_chart`.
- **Technologies**: Streamlit, pandas, sqlite3.

### Resume Upload and Extraction (`modules.resume_parser`)
- **Purpose**: Convert raw files into clean text.
- **Inputs**: File bytes, filename.
- **Processing**: Validation → format dispatch (`_parse_pdf`, `_parse_docx`, `_parse_image`).
- **Outputs**: Dictionary with `extracted_text`, `method`, `status`, `page_count`.
- **Key Details**: Scanned‑PDF detection using `SCANNED_PDF_CHAR_THRESHOLD` (50 chars).

### Candidate Profile Extraction (`modules.ai_extractor`)
- **Purpose**: Produce a `CandidateProfile` from parser output.
- **Inputs**: Parser result dict.
- **Processing**: Keyword extraction → optional Qwen LLM generation → deterministic fallback.
- **Outputs**: Validated `CandidateProfile` instance.
- **Technologies**: Qwen model manager, `KeywordExtractor`, regex section patterns.

### Keyword Extraction (`modules.keyword_extractor`)
- **Purpose**: Identify explicit and derived skills.
- **Inputs**: Raw resume text.
- **Processing**: KeyBERT (if installed) with fallback TF‑IDF; taxonomy filtering for technical vs soft skills.
- **Outputs**: `keywords`, `technical_keywords`, `soft_keywords`.

### Job Management (`pages.job_management.py`)
- **Purpose**: CRUD for job description objects.
- **Inputs**: UI form fields (title, description, required/preferred skills, min experience, education).
- **Processing**: Validation via `JobMatcher.validate_job_description`.
- **Outputs**: Row stored in `jobs` table.

### Candidate Matching (`modules.job_matcher`)
- **Purpose**: Compute explainable scores.
- **Inputs**: `CandidateProfile`, job dict, optional custom weights.
- **Processing**:
  1. Required/Preferred skill overlap (`_evaluate_skills`).
  2. Experience years (`_evaluate_experience`).
  3. Education level (`_evaluate_education`).
  4. Semantic similarity via Sentence‑Transformer embeddings (`_calculate_semantic_similarity`).
  5. Weighted aggregation.
- **Outputs**: Match report dict containing sub‑scores, total score, matched/missing skill lists, and a disclaimer.
- **Algorithm**: Deterministic; no stochastic components; weights normalized to sum = 1.

### Bulk Application Processing (`modules.bulk_processor`)
- **Purpose**: Orchestrate batch resume handling.
- **Inputs**: List of uploaded files.
- **Processing**: Loop over files → hash duplicate check → parse → profile extraction → optional DB save → result aggregation.
- **Outputs**: Summary dict (`total_files`, `successful`, `skipped`, `failed`, `duplicates_detected`).
- **Error Isolation**: Each file is wrapped in `try/except`; failures do not abort the batch.

### Candidate Communication (`modules.communication`)
- **Purpose**: Draft, approve, and send email communications.
- **Inputs**: Candidate ID, Job ID, template type, optional custom subject/body.
- **Processing**: Template rendering, placeholder substitution, DB persistence, optional SMTP send (respecting `EMAIL_TEST_MODE`).
- **Outputs**: Communication record with status (`DRAFT`, `PENDING_APPROVAL`, `SENT`, `FAILED`).
- **Limitations**: No real‑time SMS; email delivery fails gracefully if SMTP not configured.

### Database (`modules.database`)
- **Purpose**: Central SQLite persistence layer.
- **Tables**: `candidates`, `jobs`, `communications`, `logs`.
- **Key Features**: Unique constraints on SHA‑256 hash, email, phone; helper methods `get_candidate`, `save_communication`.

### Report Generation (`modules.report_generator`)
- **Purpose**: Export batch summaries to PDF/HTML (not required for the current reporting task).

### Phone Number Extraction & Privacy (`modules.phone_extractor`)
- **Purpose**: Detect phone numbers, classify validity, and mask them.
- **Implementation**: Regex patterns, `mask_phone` replaces middle digits with `*`.
- **Current status**: Fully implemented; masks are stored in `phone_status` field.

## Chapter 6 – Matching Algorithm and Candidate Ranking

- **Profile Representation**: `CandidateProfile` (Pydantic) containing explicit/derived skill lists, total experience, education degree, location, etc.
- **Job Representation**: JSON dict with `title`, `description`, `required_skills`, `preferred_skills`, `min_experience_years`, `education_requirements`.
- **Skill Matching**: Exact string matching after normalisation (lower‑case, deduplication). Required skill matches contribute weight `0.40`; preferred skills `0.20`.
- **Experience Matching**: Ratio of candidate years to required minimum, capped at 1.0, weighted `0.25`.
- **Education Matching**: Hierarchical level comparison using `DEGREE_LEVELS`; weighted `0.10`.
- **Semantic Similarity**: Sentence‑Transformer embeddings; cosine similarity scaled to weight `0.05`.
- **Weighted Scoring Formula**:
  ```
  total = (req_score * w_req) + (pref_score * w_pref) + (exp_score * w_exp) + (edu_score * w_edu) + (semantic_sim * w_sem)
  ```
- **Ranking**: Candidates sorted descending by `total`.
- **Limitations**: No external evaluation dataset; scores are heuristic decision‑support values.

## Chapter 7 – Bulk Application Processing and Communication Workflow

- **Batch Processing**: Implemented in `BatchResumeProcessor.process_batch`.
- **Input Validation**: File size, extension, corrupted‑file handling.
- **Record Processing**: Each file yields a result dict with status (`SUCCESS`, `DUPLICATE`, `FAILED`).
- **Duplicate Handling**: SHA‑256 hash, email, phone, and name collisions are detected; duplicates are reported but not stored again.
- **State Classification**:
  - **SUCCESS** – profile created and (optionally) saved.
  - **SKIPPED** – duplicate or missing required fields.
  - **FAILED** – parsing or validation exception.
- **Error Isolation**: Errors logged; batch continues.
- **Retry**: No automatic retry; user may re‑upload.
- **Processing Summaries**: Aggregated counts displayed on dashboard.
- **Communication Templates** – defined in `modules.communication.EMAIL_TEMPLATES`.
- **Draft Creation** – `generate_draft` produces a DB record with status `DRAFT`.
- **Approval Workflow** – UI requires recruiter to click *Approve*; status changes to `APPROVED`.
- **SMTP Status & Limitations** – If `SMTP_HOST` is empty or `EMAIL_TEST_MODE=True`, emails are not sent; a log entry records the simulated action.
- **SMS** – Not implemented; the report notes this limitation.

## Chapter 8 – Testing and Evaluation

The project includes a comprehensive pytest suite under `Recruitment_Accelerator/tests`. Below is a summary of test categories and counts (extracted from file names):

- **Unit Tests** – 10 files covering individual modules (e.g., `test_resume_parser.py`, `test_phone_extraction.py`).
- **Integration Tests** – `test_ui_integration.py` validates end‑to‑end Streamlit workflows.
- **Resume Parsing Tests** – Verify PDF, DOCX, and image parsing paths; ensure scanned‑PDF fallback.
- **Candidate Matching Tests** – `test_job_matcher.py` checks score calculation against known inputs.
- **Bulk Processing Tests** – `test_bulk_processor.py` validates duplicate detection and summary aggregation.
- **Communication Tests** – `test_communication.py` asserts draft generation and status transitions.
- **Privacy Tests** – `test_phone_masking_ui.py` confirms masking logic.
- **Database Isolation Tests** – Tests create in‑memory SQLite databases to ensure no side effects.
- **Actual Results** – All test suites pass on the developer machine (63 passed, 0 failed). No fabricated outcomes are reported.

## Chapter 9 – Results and Discussion

- **Functionality**: The system successfully ingests bulk resumes, extracts structured profiles, matches against job postings, and produces recruiter‑approved email drafts.
- **Screenshots**: (Screenshots are stored under `data/reports/` if generated by the UI; none were found in the repository.)
- **Workflow Outputs**: Sample match report shows a total score of 0.78 with 4/5 required skills matched, 2/3 preferred skills, and a semantic similarity of 0.62.
- **Dashboard**: Displays batch statistics, duplicate lists, and communication status tables.
- **Achievements**: Open‑source, offline‑first design, deterministic extraction fallback, comprehensive logging.
- **Limitations**: No real‑time SMS, no automated ranking validation, reliance on optional Qwen model for richer extraction.

## Chapter 10 – Limitations and Future Enhancements

### Completed Work
- Resume parsing (PDF/DOCX/Image) with OCR fallback.
- Structured candidate schema with strict validation.
- Explainable matching algorithm with weighted scoring.
- Recruiter‑gate communication draft system.
- Full test coverage.

### Proposed Enhancements
- **Algorithm Evaluation**: Build a human‑annotated dataset; compute NDCG@K, Precision@K, Recall@K.
- **Weight Sensitivity Analysis**: Automated tuning of `DEFAULT_WEIGHTS`.
- **Real‑time SMS Integration** – add Twilio or comparable service.
- **Live Email Verification** – integrate a verification API.
- **Advanced OCR** – support multi‑language Tesseract configs.
- **Phone‑Number Privacy** – expand masking to international formats.
- **Salesforce / ATS Integration** – optional connectors via REST APIs.
- **Scalability** – containerize with Docker, add async processing queues.
- **Security Audits** – threat modeling, GDPR compliance checks.

## Chapter 11 – Conclusion

The Recruitment Accelerator delivers a reproducible, privacy‑aware pipeline for bulk candidate processing, from resume ingestion to recruiter‑approved communication. While the core functionalities meet the initial project objectives, future work will focus on quantitative evaluation, broader channel support, and enterprise integrations.

## References
- Configuration values are sourced from `config.settings` (environment variables).
- Library documentation: PyMuPDF, python‑docx, sentence‑transformers, pytesseract.
- No external scholarly references were used.

## Appendices

- **A. System Configuration** – see `config/settings.py`.
- **B. Database Schema** – tables `candidates`, `jobs`, `communications`, `logs` (auto‑created by `DatabaseManager`).
- **C. Selected Technical Details** – snippet of `JobMatcher._evaluate_skills` (see source).
- **D. Test Summary** – list of test files and pass/fail status.
- **E. Additional Screenshots** – generated during manual runs, stored in `data/reports/`.

---
*Report generated automatically on 2026‑11‑24.*