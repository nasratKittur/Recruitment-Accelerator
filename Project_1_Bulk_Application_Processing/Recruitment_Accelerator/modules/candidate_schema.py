"""
Structured Candidate Profile Schema and Validation Module.
Defines strictly typed Pydantic models for candidate profiles, employment, education,
skills (explicit vs derived), and ensures missing values are null or empty lists (no fabrication).
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, EmailStr, field_validator
import json

class EmploymentItem(BaseModel):
    """Represents a single employment history entry."""
    company_name: Optional[str] = Field(default=None, description="Name of company or organization")
    job_title: Optional[str] = Field(default=None, description="Role or title held")
    start_date: Optional[str] = Field(default=None, description="Start date (e.g. 'Jan 2020', '2019')")
    end_date: Optional[str] = Field(default=None, description="End date (e.g. 'Dec 2022', 'Present')")
    description: Optional[str] = Field(default=None, description="Key duties and achievements")
    duration_months: Optional[int] = Field(default=None, description="Estimated duration in months")

class EducationItem(BaseModel):
    """Represents an education or academic degree entry."""
    degree: Optional[str] = Field(default=None, description="Degree earned (e.g. 'B.S. Computer Science')")
    institution: Optional[str] = Field(default=None, description="University, college or institution")
    graduation_year: Optional[str] = Field(default=None, description="Year of graduation or expected")
    field_of_study: Optional[str] = Field(default=None, description="Major, field or discipline")

class CandidateProfile(BaseModel):
    """
    Structured, validated candidate profile according to recruitment schema.
    Strictly forbids data hallucination; missing details remain null or empty lists.
    """
    candidate_id: str = Field(description="Unique candidate identifier")
    candidate_name: Optional[str] = Field(default=None, description="Full name of the candidate")
    email: Optional[str] = Field(default=None, description="Primary email address")
    phone: Optional[str] = Field(default=None, description="Contact phone number")
    phone_status: Optional[str] = Field(default="NOT_FOUND", description="Validation status of phone: VALID, POSSIBLE, INVALID, NOT_FOUND")
    location: Optional[str] = Field(default=None, description="City, State, or Country of residence")
    professional_summary: Optional[str] = Field(default=None, description="Brief career synopsis")

    employment_history: List[EmploymentItem] = Field(default_factory=list, description="Chronological work history")
    education: List[EducationItem] = Field(default_factory=list, description="Academic qualifications")

    skills_explicit: List[str] = Field(default_factory=list, description="Skills explicitly stated in text")
    skills_derived: List[str] = Field(default_factory=list, description="Skills inferred from projects/roles")
    keywords: List[str] = Field(default_factory=list, description="Key domain and technical keywords")

    certifications: List[str] = Field(default_factory=list, description="Accreditations and certifications")
    licences: List[str] = Field(default_factory=list, description="Professional licences held")
    training: List[str] = Field(default_factory=list, description="Vocational or technical courses")
    volunteer_experience: List[str] = Field(default_factory=list, description="Community or volunteer work")
    languages: List[str] = Field(default_factory=list, description="Languages spoken or written")

    total_experience_years: Optional[float] = Field(
        default=None,
        description="Total experience in years, only when supported by dates"
    )
    extraction_notes: Optional[str] = Field(default=None, description="Notes on extraction quality or warnings")
    source_filename: str = Field(default="unknown_file", description="Original filename of the resume")
    #source_evidence: Dict[str, str] = Field(default_factory=dict, description="Source snippet evidence for extracted data")
    source_evidence: Dict[str, Any] = Field(default_factory=dict, description="Source evidence and metadata, including file information and extraction details")

    @field_validator("phone_status", mode="before")
    @classmethod
    def clean_phone_status(cls, v: Any) -> str:
        if not v or not isinstance(v, str):
            return "NOT_FOUND"
        normalized = v.strip().upper()
        if normalized in {"VALID", "POSSIBLE", "INVALID", "NOT_FOUND"}:
            return normalized
        return "POSSIBLE"

    @field_validator("email", mode="before")
    @classmethod
    def clean_email(cls, v: Any) -> Optional[str]:
        if not v or not isinstance(v, str):
            return None
        cleaned = v.strip().lower()
        if "@" in cleaned and "." in cleaned:
            return cleaned
        return None

    @field_validator("skills_explicit", "skills_derived", "keywords", "certifications", "licences", "training", "volunteer_experience", "languages", mode="before")
    @classmethod
    def ensure_unique_list(cls, v: Any) -> List[str]:
        if not v:
            return []
        if isinstance(v, str):
            items = [item.strip() for item in v.split(",") if item.strip()]
        elif isinstance(v, (list, tuple, set)):
            items = [str(item).strip() for item in v if item and str(item).strip()]
        else:
            items = []
        # Deduplicate while preserving order
        seen = set()
        deduped = []
        for it in items:
            it_lower = it.lower()
            if it_lower not in seen:
                seen.add(it_lower)
                deduped.append(it)
        return deduped

    def to_dict(self) -> Dict[str, Any]:
        """Converts model to Python dictionary."""
        return self.model_dump()

    def to_json(self, indent: int = 2) -> str:
        """Serializes candidate profile to formatted JSON string."""
        return json.dumps(self.to_dict(), indent=indent, default=str)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CandidateProfile":
        """Constructs and validates a CandidateProfile from a raw dictionary."""
        return cls.model_validate(data)
