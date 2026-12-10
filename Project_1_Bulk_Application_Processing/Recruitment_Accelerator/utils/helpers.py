"""
Helper functions for ID generation, date calculations, text snippet extraction,
and data formatting across the Recruitment Accelerator.
"""

import uuid
import re
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

def generate_id(prefix: str) -> str:
    """Generates a unique prefixed identifier (e.g., CAND_a1b2c3d4, BATCH_20261117_...)."""
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    short_uid = uuid.uuid4().hex[:8]
    return f"{prefix}_{timestamp}_{short_uid}".upper()

def format_percentage(value: Optional[float]) -> str:
    """Formats float (0.0 to 1.0 or 0 to 100) as human readable percentage."""
    if value is None:
        return "N/A"
    if value <= 1.0:
        return f"{value * 100:.1f}%"
    return f"{value:.1f}%"

def parse_year(date_str: Optional[str]) -> Optional[int]:
    """Extracts a 4-digit year from date strings like 'May 2020', '2019-05', '2021'."""
    if not date_str:
        return None
    match = re.search(r"\b(19\d{2}|20\d{2})\b", str(date_str))
    if match:
        return int(match.group(1))
    return None

def calculate_experience_from_history(employment_history: List[Dict[str, Any]]) -> Optional[float]:
    """
    Calculates total experience in years strictly when supported by clear dates.
    Aggregates duration across valid start and end dates.
    Handles 'Present' / 'Current' by using current year.
    Returns None if dates are insufficient or ambiguous.
    """
    if not employment_history:
        return None

    total_months = 0
    valid_entries_count = 0
    current_year = datetime.now(timezone.utc).year

    for job in employment_history:
        start_raw = job.get("start_date") or job.get("start")
        end_raw = job.get("end_date") or job.get("end")

        start_year = parse_year(start_raw)
        if not start_year or start_year < 1960 or start_year > current_year:
            continue

        if not end_raw or any(w in str(end_raw).lower() for w in ["present", "current", "now", "ongoing"]):
            end_year = current_year
        else:
            end_year = parse_year(end_raw)

        if not end_year or end_year < start_year or end_year > current_year + 1:
            continue

        # Approximate year difference * 12
        # If months are specified, refine:
        diff_years = max(0, end_year - start_year)
        # Assume minimum 6 months if same year
        months = max(6, diff_years * 12)
        total_months += months
        valid_entries_count += 1

    if valid_entries_count == 0:
        return None

    # Return total experience rounded to 1 decimal place
    return round(total_months / 12.0, 1)

def extract_evidence_snippet(text: str, target: str, window: int = 120) -> Optional[str]:
    """Finds target keyword or phrase in text and returns a contextual snippet window."""
    if not text or not target:
        return None
    idx = text.lower().find(target.lower())
    if idx == -1:
        return None
    start = max(0, idx - window // 2)
    end = min(len(text), idx + len(target) + window // 2)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(text) else ""
    return f"{prefix}{text[start:end].strip()}{suffix}"
