# Database location

Project_1_Bulk_Application_Processing/
└── Recruitment_Accelerator/
    └── data/
        └── recruitment.db

data/
└── backups/
    └── recruitment_phase1_backup.db

-----------------------------------------------------------
# Table names

| Table | Purpose |
|---|---|
| candidates | Stores candidate profiles |
| jobs | Stores job information |
| applications | Stores candidate-job application information and matching details |
| processing_batches | Stores bulk-processing batches |
| processing_logs | Stores processing activity |
| communications | Stores candidate communications |

-----------------------------------------------------------
# python scripts/inspect_database.py

# DATABASE TABLES

============================================================
TABLE: applications
(0, 'id', 'TEXT', 0, None, 1)
(1, 'candidate_id', 'TEXT', 1, None, 0)
(2, 'job_id', 'TEXT', 1, None, 0)
(3, 'batch_id', 'TEXT', 0, None, 0)
(4, 'matching_score', 'REAL', 0, '0.0', 0)
(5, 'score_breakdown_json', 'TEXT', 0, None, 0)
(6, 'matched_skills_json', 'TEXT', 0, None, 0)
(7, 'missing_skills_json', 'TEXT', 0, None, 0)
(8, 'experience_evidence', 'TEXT', 0, None, 0)
(9, 'matching_explanation', 'TEXT', 0, None, 0)
(10, 'review_recommendation', 'TEXT', 0, None, 0)
(11, 'processing_outcome', 'TEXT', 0, "'PENDING'", 0)
(12, 'recruiter_decision', 'TEXT', 0, "'PENDING_REVIEW'", 0)
(13, 'notes', 'TEXT', 0, None, 0)
(14, 'processed_at', 'TEXT', 0, None, 0)
(15, 'updated_at', 'TEXT', 0, None, 0)
TOTAL RECORDS: 607

============================================================
TABLE: candidates
(0, 'id', 'TEXT', 0, None, 1)
(1, 'name', 'TEXT', 0, None, 0)
(2, 'email', 'TEXT', 0, None, 0)
(3, 'phone', 'TEXT', 0, None, 0)
(4, 'location', 'TEXT', 0, None, 0)
(5, 'professional_summary', 'TEXT', 0, None, 0)
(6, 'employment_history_json', 'TEXT', 0, None, 0)
(7, 'education_json', 'TEXT', 0, None, 0)
(8, 'skills_explicit_json', 'TEXT', 0, None, 0)
(9, 'skills_derived_json', 'TEXT', 0, None, 0)
(10, 'keywords_json', 'TEXT', 0, None, 0)
(11, 'certifications_json', 'TEXT', 0, None, 0)
(12, 'licences_json', 'TEXT', 0, None, 0)
(13, 'training_json', 'TEXT', 0, None, 0)
(14, 'volunteer_json', 'TEXT', 0, None, 0)
(15, 'languages_json', 'TEXT', 0, None, 0)
(16, 'total_experience_years', 'REAL', 0, None, 0)
(17, 'extraction_notes', 'TEXT', 0, None, 0)
(18, 'source_filename', 'TEXT', 0, None, 0)
(19, 'source_evidence_json', 'TEXT', 0, None, 0)
(20, 'created_at', 'TEXT', 0, None, 0)
(21, 'updated_at', 'TEXT', 0, None, 0)
(22, 'phone_status', 'TEXT', 0, "'NOT_FOUND'", 0)
TOTAL RECORDS: 57

============================================================
TABLE: communications
(0, 'id', 'TEXT', 0, None, 1)
(1, 'candidate_id', 'TEXT', 1, None, 0)
(2, 'job_id', 'TEXT', 0, None, 0)
(3, 'recipient_email', 'TEXT', 1, None, 0)
(4, 'template_type', 'TEXT', 1, None, 0)
(5, 'subject', 'TEXT', 1, None, 0)
(6, 'body', 'TEXT', 1, None, 0)
(7, 'status', 'TEXT', 0, "'DRAFT'", 0)
(8, 'approved_by_recruiter', 'INTEGER', 0, '0', 0)
(9, 'sent_at', 'TEXT', 0, None, 0)
(10, 'error_message', 'TEXT', 0, None, 0)
TOTAL RECORDS: 232

============================================================
TABLE: jobs
(0, 'id', 'TEXT', 0, None, 1)
(1, 'title', 'TEXT', 1, None, 0)
(2, 'description', 'TEXT', 0, None, 0)
(3, 'required_skills_json', 'TEXT', 0, None, 0)
(4, 'preferred_skills_json', 'TEXT', 0, None, 0)
(5, 'min_experience_years', 'REAL', 0, '0.0', 0)
(6, 'education_requirements', 'TEXT', 0, None, 0)
(7, 'other_conditions', 'TEXT', 0, None, 0)
(8, 'weights_json', 'TEXT', 0, None, 0)
(9, 'created_at', 'TEXT', 0, None, 0)
(10, 'updated_at', 'TEXT', 0, None, 0)
TOTAL RECORDS: 25

============================================================
TABLE: processing_batches
(0, 'id', 'TEXT', 0, None, 1)
(1, 'job_id', 'TEXT', 0, None, 0)
(2, 'total_records', 'INTEGER', 0, '0', 0)
(3, 'successful_records', 'INTEGER', 0, '0', 0)
(4, 'skipped_records', 'INTEGER', 0, '0', 0)
(5, 'failed_records', 'INTEGER', 0, '0', 0)
(6, 'pending_records', 'INTEGER', 0, '0', 0)
(7, 'selected_for_review_records', 'INTEGER', 0, '0', 0)
(8, 'started_at', 'TEXT', 0, None, 0)
(9, 'completed_at', 'TEXT', 0, None, 0)
(10, 'duration_seconds', 'REAL', 0, '0.0', 0)
(11, 'status', 'TEXT', 0, "'IN_PROGRESS'", 0)
(12, 'retry_count', 'INTEGER', 0, '0', 0)
TOTAL RECORDS: 58

============================================================
TABLE: processing_logs
(0, 'id', 'INTEGER', 0, None, 1)
(1, 'batch_id', 'TEXT', 0, None, 0)
(2, 'candidate_id', 'TEXT', 0, None, 0)
(3, 'candidate_identifier', 'TEXT', 0, None, 0)
(4, 'level', 'TEXT', 0, None, 0)
(5, 'stage', 'TEXT', 0, None, 0)
(6, 'message', 'TEXT', 0, None, 0)
(7, 'timestamp', 'TEXT', 0, None, 0)
TOTAL RECORDS: 1033

============================================================
TABLE: sqlite_sequence
(0, 'name', '', 0, None, 0)
(1, 'seq', '', 0, None, 0)
TOTAL RECORDS: 1

-----------------------------------------------------------

# Column names
# Data types
# Primary keys
# Foreign keys
# Record counts
# Indexes
# Important observations