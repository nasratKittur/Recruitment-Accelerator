"""
Explainable domain classification for job descriptions and candidate profiles.

Job Description:
    JD -> Domain Classification -> Keyword Extraction

Candidate:
    Candidate Profile -> Domain Classification

The classifier is rule-based and returns supporting evidence
so recruiters can understand why a domain was assigned.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
import re
from typing import Any


# --------------------------------------------------
# DATA STRUCTURE
# --------------------------------------------------

@dataclass(frozen=True)
class DomainClassification:
    domain: str
    confidence: float
    matched_keywords: tuple[str, ...]


# --------------------------------------------------
# DOMAIN KEYWORDS
# --------------------------------------------------

DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {

    "Software Development": (
        "software engineer",
        "software developer",
        "software development",
        "python developer",
        "java developer",
        "javascript developer",
        "full stack developer",
        "frontend developer",
        "backend developer",
        "web developer",
        "mobile developer",
        "application developer",
        "programmer",
        "systems programmer",
        "rust",
        "python",
        "java",
        "javascript",
        "typescript",
        "react",
        "node.js",
        "django",
        "flask",
        "fastapi",
        "dotnet",
        "asp.net",
        "c#",
        "software architecture",
        "api development",
        "microservices",
    ),

    "DevOps & Cloud Engineering": (
        "devops",
        "devops engineer",
        "cloud engineer",
        "cloud computing",
        "site reliability engineer",
        "sre",
        "platform engineer",
        "infrastructure engineer",
        "aws",
        "azure",
        "gcp",
        "kubernetes",
        "docker",
        "terraform",
        "jenkins",
        "ansible",
        "prometheus",
        "grafana",
        "ci/cd",
        "continuous integration",
        "continuous deployment",
        "linux administration",
        "infrastructure automation",
    ),

    "Data & Analytics": (
        "data analyst",
        "business analyst",
        "data scientist",
        "data engineer",
        "business intelligence",
        "bi developer",
        "analytics engineer",
        "machine learning engineer",
        "data science",
        "data analytics",
        "power bi",
        "tableau",
        "sql",
        "pandas",
        "numpy",
        "machine learning",
        "deep learning",
        "artificial intelligence",
        "data visualization",
    ),

    "CRM & Salesforce": (
        "salesforce developer",
        "salesforce administrator",
        "salesforce consultant",
        "salesforce architect",
        "salesforce",
        "apex",
        "lightning web components",
        "sales cloud",
        "service cloud",
        "crm developer",
        "crm administrator",
        "crm consultant",
        "dynamics 365",
        "microsoft dynamics",
        "hubspot",
    ),

    "Project Management & Agile": (
        "scrum master",
        "project manager",
        "program manager",
        "agile coach",
        "agile project manager",
        "delivery manager",
        "product owner",
        "project coordinator",
        "scrum",
        "kanban",
        "sprint planning",
        "retrospectives",
        "agile methodology",
        "project management",
        "risk management",
        "stakeholder management",
    ),

    "UI/UX & Product Design": (
        "ui designer",
        "ux designer",
        "ui ux designer",
        "ui/ux designer",
        "product designer",
        "visual designer",
        "interaction designer",
        "user experience",
        "user interface",
        "user research",
        "wireframing",
        "prototyping",
        "figma",
        "design systems",
        "usability testing",
    ),

    "Finance": (
        "accountant",
        "accounting",
        "financial analyst",
        "finance manager",
        "bookkeeping",
        "bookkeeper",
        "payroll",
        "audit",
        "taxation",
        "budgeting",
        "accounts payable",
        "accounts receivable",
    ),

    "Human Resources": (
        "human resources",
        "hr manager",
        "hr business partner",
        "talent acquisition",
        "recruitment",
        "recruiter",
        "people and culture",
        "employee relations",
        "workforce planning",
        "learning and development",
    ),

    "Sales": (
        "sales representative",
        "sales executive",
        "account executive",
        "business development",
        "sales manager",
        "lead generation",
        "territory sales",
        "account management",
    ),

    "Marketing": (
        "marketing manager",
        "digital marketing",
        "content marketing",
        "seo",
        "social media",
        "brand manager",
        "campaign manager",
        "google ads",
        "performance marketing",
    ),

    "Administration & Operations": (
        "executive assistant",
        "administrative assistant",
        "office manager",
        "office administrator",
        "personal assistant",
        "operations manager",
        "operations coordinator",
        "receptionist",
        "customer service",
    ),

    "Healthcare": (
        "registered nurse",
        "clinical",
        "healthcare",
        "medical",
        "patient care",
        "pharmacist",
        "physiotherapist",
        "aged care",
    ),

    "Engineering": (
        "mechanical engineer",
        "civil engineer",
        "electrical engineer",
        "structural engineer",
        "engineering manager",
        "autocad",
        "construction engineer",
    ),

    "Education": (
        "teacher",
        "educator",
        "lecturer",
        "curriculum",
        "school",
        "university",
        "training facilitator",
    ),
}


# --------------------------------------------------
# JOB DESCRIPTION FIELDS
# --------------------------------------------------

JOB_TEXT_FIELDS = (
    "Name",
    "Advertised_Title__c",
    "Job_Summary__c",
    "Rzlt__Key_Skills__c",
    "Rzlt__Required_Experience__c",
    "Client_Industry__c",
)


# --------------------------------------------------
# TEXT NORMALIZATION
# --------------------------------------------------

def _normalise_text(value: object) -> str:

    if value is None:
        return ""

    if isinstance(value, float) and math.isnan(value):
        return ""

    return str(value).strip()


def _extract_text(value: Any) -> str:

    if value is None:
        return ""

    if isinstance(value, str):
        return value.strip()

    if isinstance(value, Mapping):
        return " ".join(
            _extract_text(v)
            for v in value.values()
        )

    if isinstance(value, (list, tuple, set)):
        return " ".join(
            _extract_text(item)
            for item in value
        )

    return str(value).strip()


# --------------------------------------------------
# DOMAIN CLASSIFICATION ENGINE
# --------------------------------------------------

def classify_domain(text: str) -> DomainClassification:
    """
    Identify the strongest domain using keyword evidence.

    The classifier uses unique keyword matches and
    returns Unclassified when evidence is insufficient.
    """

    normalized = _normalise_text(text).casefold()

    if not normalized:
        return DomainClassification(
            "Unclassified",
            0.0,
            (),
        )

    scores: dict[str, list[str]] = {}

    for domain, keywords in DOMAIN_KEYWORDS.items():

        matches = []

        for keyword in keywords:

            pattern = (
                rf"(?<!\w)"
                rf"{re.escape(keyword.casefold())}"
                rf"(?!\w)"
            )

            if re.search(pattern, normalized):
                matches.append(keyword)

        if matches:
            scores[domain] = matches

    if not scores:
        return DomainClassification(
            "Unclassified",
            0.0,
            (),
        )

    # Select the domain with the most matching terms.
    domain, matches = max(
        scores.items(),
        key=lambda item: len(item[1]),
    )

    confidence = min(
        0.95,
        round(0.40 + 0.15 * len(matches), 2),
    )

    return DomainClassification(
        domain,
        confidence,
        tuple(matches),
    )


# --------------------------------------------------
# JOB CLASSIFICATION
# --------------------------------------------------

def build_job_text(job: Mapping[str, Any]) -> str:

    return "\n".join(
        value
        for field in JOB_TEXT_FIELDS
        if (value := _normalise_text(job.get(field)))
    )


def classify_job(job: Mapping[str, Any]) -> DomainClassification:

    return classify_domain(
        build_job_text(job)
    )


# --------------------------------------------------
# CANDIDATE CLASSIFICATION
# --------------------------------------------------

def build_candidate_text(
    professional_summary: Any = "",
    employment_history: Any = None,
    skills: Any = None,
    keywords: Any = None,
    qualifications: Any = None,
    candidate_job_title: Any = None,
) -> str:
    """
    Combine candidate profile information.

    Candidate job title is included because it is often
    the strongest indicator of professional domain.
    """

    fields = [
        candidate_job_title,
        professional_summary,
        employment_history,
        skills,
        keywords,
        qualifications,
    ]

    return "\n".join(
        text
        for value in fields
        if (text := _extract_text(value))
    )


def classify_candidate(
    professional_summary: Any = "",
    employment_history: Any = None,
    skills: Any = None,
    keywords: Any = None,
    qualifications: Any = None,
    candidate_job_title: Any = None,
) -> DomainClassification:
    """
    Infer candidate domain using job title and profile evidence.
    """

    candidate_text = build_candidate_text(
        professional_summary=professional_summary,
        employment_history=employment_history,
        skills=skills,
        keywords=keywords,
        qualifications=qualifications,
        candidate_job_title=candidate_job_title,
    )

    return classify_domain(candidate_text)


# --------------------------------------------------
# MANUAL TEST
# --------------------------------------------------

def main() -> None:

    test_candidates = [

        {
            "title": "Senior Python Developer",
            "skills": ["Python", "Django", "FastAPI"],
        },

        {
            "title": "DevOps Engineer",
            "skills": ["AWS", "Docker", "Kubernetes", "Terraform"],
        },

        {
            "title": "Scrum Master",
            "skills": ["Agile Coaching", "Jira", "Kanban"],
        },

        {
            "title": "UI/UX Designer",
            "skills": ["Figma", "Prototyping", "User Research"],
        },

        {
            "title": "Rust Systems Programmer",
            "skills": ["Rust", "Linux", "Systems Programming"],
        },

        {
            "title": "Salesforce Developer",
            "skills": ["Apex", "LWC", "SOQL"],
        },
    ]

    print("\n===== DOMAIN CLASSIFICATION TEST =====")

    for candidate in test_candidates:

        result = classify_candidate(
            candidate_job_title=candidate["title"],
            skills=candidate["skills"],
        )

        print(f"\nCandidate: {candidate['title']}")
        print(f"Domain: {result.domain}")
        print(f"Confidence: {result.confidence}")
        print(f"Evidence: {list(result.matched_keywords)}")


if __name__ == "__main__":
    main()