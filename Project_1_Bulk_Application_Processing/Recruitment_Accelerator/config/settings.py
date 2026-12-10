"""
Configuration and settings module for the Recruitment Accelerator.
Loads environment variables, defines paths, and manages application settings.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Base Directory: Points to Recruitment_Accelerator root
BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env file from BASE_DIR or parent workspace
env_path = BASE_DIR / ".env"
if not env_path.exists():
    env_path = BASE_DIR.parent / ".env"
load_dotenv(dotenv_path=env_path)

# Data Directories
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
CANDIDATES_DIR = DATA_DIR / "candidates"
REPORTS_DIR = DATA_DIR / "reports"
DATABASE_PATH = DATA_DIR / "recruitment.db"

# Ensure runtime directories exist
for directory in [DATA_DIR, UPLOADS_DIR, CANDIDATES_DIR, REPORTS_DIR]:
    directory.mkdir(parents=True, exist_ok=True)

# File Upload Settings
MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "15"))
ALLOWED_EXTENSIONS = {"pdf", "docx", "jpg", "jpeg", "png"}
RETAIN_ORIGINAL_RESUMES = os.getenv("RETAIN_ORIGINAL_RESUMES", "False").lower() in ("true", "1", "yes")

# AI / ML Settings
LLM_BACKEND = os.getenv("LLM_BACKEND", "auto")  # 'auto', 'transformers', 'ollama', 'heuristic'
QWEN_MODEL_NAME = os.getenv("QWEN_MODEL_NAME", "Qwen/Qwen2.5-3B-Instruct")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
SENTENCE_TRANSFORMER_MODEL = os.getenv("SENTENCE_TRANSFORMER_MODEL", "all-MiniLM-L6-v2")
KEYBERT_TOP_N = int(os.getenv("KEYBERT_TOP_N", "15"))

# Device Selection (CPU Fallback when GPU is unavailable)
FORCE_CPU = os.getenv("FORCE_CPU", "False").lower() in ("true", "1", "yes")

def get_torch_device():
    """Determine whether to use CUDA or fallback to CPU."""
    if FORCE_CPU:
        return "cpu"
    try:
        import torch
        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"

DEVICE = get_torch_device()

# Matching Default Weights
DEFAULT_WEIGHTS = {
    "required_skills": 0.40,
    "preferred_skills": 0.20,
    "experience": 0.25,
    "education": 0.10,
    "other_conditions": 0.05,
}

# Candidate Selection Statuses
PROCESSING_OUTCOMES = {
    "SUCCESS": "Candidate profile was processed successfully and is ready for recruiter review.",
    "SKIPPED": "Candidate was skipped because of missing required information, duplicate records or clearly documented reasons.",
    "FAILED": "An unexpected processing error occurred.",
}

RECRUITER_DECISIONS = [
    "PENDING_REVIEW",
    "SELECTED_FOR_REVIEW",
    "SHORTLISTED",
    "INTERVIEW_SCHEDULED",
    "MORE_INFO_REQUESTED",
    "OFFERED",
    "REJECTED",
]

# Email / Communication Settings
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "")
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "True").lower() in ("true", "1", "yes")
EMAIL_TEST_MODE = os.getenv("EMAIL_TEST_MODE", "True").lower() in ("true", "1", "yes")

# Logging
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_FILE = DATA_DIR / "recruitment_accelerator.log"
