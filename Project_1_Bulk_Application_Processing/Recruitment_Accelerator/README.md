# Bulk Application Processing & Communication Accelerator

An enterprise-grade, modular recruitment automation prototype designed for recruiters to parse multi-format resumes, extract structured candidate profiles, perform explainable candidate-job matching, process applicant cohorts in bulk with failure isolation, and communicate with candidates through a mandatory human-approval workflow.

---

## 1. Architecture Overview

```
Recruitment_Accelerator/
├── app.py                      # Streamlit application router & multi-page navigation
├── requirements.txt            # Python dependencies
├── README.md                   # System documentation & usage guide
├── .env.example                # Configuration template
├── .gitignore                  # PII, credentials, and cache exclusion
│
├── config/
│   └── settings.py             # Global constants, paths, and environment settings
│
├── modules/
│   ├── resume_parser.py        # PDF (PyMuPDF), DOCX, and image text extraction
│   ├── ocr_processor.py        # Pillow & Tesseract OCR for scanned documents
│   ├── keyword_extractor.py    # KeyBERT & Scikit-learn TF-IDF keyword categorization
│   ├── ai_extractor.py         # Qwen 2.5 3B Instruct pipeline & deterministic fallback
│   ├── candidate_schema.py     # Strictly typed Pydantic models for Candidate Profiles
│   ├── job_matcher.py          # Sentence Transformers semantic matching & explainable scoring
│   ├── bulk_processor.py       # Batch execution, error isolation, and retry mechanics
│   ├── communication.py        # Personalized email templates & approval workflow
│   ├── database.py             # SQLite relational schema, indexing, and connection management
│   └── report_generator.py     # Multi-tab styled Excel and CSV report exports
│
├── pages/
│   ├── dashboard.py            # Recruiter executive dashboard & KPI metrics
│   ├── resume_extraction.py    # Multi-file resume uploader & profile editor
│   ├── job_management.py       # Job description creation and criteria catalog
│   ├── candidate_matching.py   # Explainable candidate evaluation & decision interface
│   ├── bulk_processing.py      # Batch launch, progress monitoring, and retry tools
│   └── communication.py        # Email queue, draft editor, approval gate, and delivery
│
├── utils/
│   ├── validators.py           # File validation, email format, and synthetic domain blocker
│   ├── helpers.py              # ID generator, date parser, and experience calculator
│   └── logging_config.py       # PII-redacting logger (masks emails and phones)
│
├── data/
│   ├── uploads/                # Ephemeral upload processing
│   ├── candidates/             # Candidate document storage
│   ├── reports/                # Exported audit reports
│   └── recruitment.db          # SQLite persistent database
│
└── tests/
    ├── test_resume_parser.py   # Tests PDF, DOCX, images, scanned PDFs, corrupted files
    ├── test_candidate_schema.py# Tests KeyBERT, profile extraction, skills separation
    ├── test_job_matcher.py     # Tests strong/partial matches, confidence discounts, fairness
    ├── test_bulk_processor.py  # Tests cohort execution, duplicate detection, failure isolation
    └── test_communication.py   # Tests 5 email templates, approval gates, mock SMTP, retries
```

---

## 2. Key Technology Stack

- **Frontend & Navigation:** Streamlit 1.49.1
- **Document Text Extraction:** PyMuPDF (`pymupdf` / `fitz`) 2.1 & python-docx 1.2.0
- **OCR Engine:** Pillow 11.0 & pytesseract 0.3.13 (with graceful fallback when Tesseract is uninstalled)
- **Keyword Extraction:** KeyBERT 0.9.0 with Scikit-learn TF-IDF fallback
- **Semantic Vector Alignment:** Sentence Transformers 6.3.0 (`all-MiniLM-L6-v2`)
- **Structured LLM Extraction:** Hugging Face Transformers 5.23.0 (`Qwen/Qwen2.5-3B-Instruct` lazy-loader with high-fidelity deterministic NLP fallback)
- **Data Layer:** SQLite3 with context-managed connections and foreign key constraints
- **Reporting:** openpyxl 3.1.5 and pandas 2.3.3

---

## 3. Installation & Setup

### A. Clone and Set Up Virtual Environment
```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate

pip install -r requirements.txt
```

### B. Environment Configuration
Copy the template configuration file:
```bash
cp .env.example .env
```
Key configuration settings in `.env`:
- `EMAIL_TEST_MODE=True`: Keeps email delivery in safe simulation mode (no external network socket transmission).
- `FORCE_CPU=False`: Set to `True` if you wish to enforce CPU execution.
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`: Outbound email gateway settings (leave blank for automatic Test Mode simulation).

### C. OCR Setup (Optional for Scanned Documents)
- Digital PDFs and Word (.docx) files require **no external binaries**.
- For pure images (`.png`, `.jpg`) or image-only scanned PDFs:
  1. Download the Tesseract installer for Windows (e.g. from [UB-Mannheim Tesseract Wiki](https://github.com/UB-Mannheim/tesseract/wiki)).
  2. Install to `C:\Program Files\Tesseract-OCR` or add to your Windows `PATH`.
  3. If uninstalled, the application operates normally on digital documents and provides actionable setup guidance on scanned files without crashing.

---

## 4. Running the Application

Start the interactive recruiter dashboard:
```bash
streamlit run app.py
```
Or from the inner directory:
```bash
cd Recruitment_Accelerator
streamlit run app.py
```

The application will launch on your local browser at `http://localhost:8501`.

---

## 5. Running the Automated Test Suite

Execute the complete 41-test automated suite across all modules:
```bash
# Windows PowerShell
$env:PYTHONPATH="Recruitment_Accelerator"; python -m unittest discover -s Recruitment_Accelerator/tests -p "test_*.py"

# Linux / macOS
PYTHONPATH=Recruitment_Accelerator python -m unittest discover -s Recruitment_Accelerator/tests -p "test_*.py"
```

---

## 6. Ethical AI, Fairness & Human-in-the-Loop Principles

1. **Assisted Ranking, Not Automated Rejection:** Matching scores reflect calculated alignment against job criteria; candidates are **never automatically rejected** based on AI scores.
2. **Strict Skills Separation:** Explicitly claimed skills receive full confidence (`1.0`); skills derived from role duties receive a discounted confidence score (`0.70`).
3. **Neutral Missing-Data Policy:** If date ranges or education details are missing from a resume, they are flagged as `UNKNOWN` and assigned neutral value rather than penalized as a failure.
4. **Mandatory Communication Approval Gate:** Every outbound candidate email requires explicit human recruiter approval. Messages can be edited at any time, and transmissions are protected against duplicate sending.
