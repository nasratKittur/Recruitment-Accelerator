"""
Input validation and sanitation utilities.
Validates file extensions, file sizes, email formats, and protects against
sending communications to synthetic/test domains.
"""

import re
from typing import Tuple, Optional
from config.settings import ALLOWED_EXTENSIONS, MAX_FILE_SIZE_MB

# Standard RFC-compliant relaxed email regex
EMAIL_PATTERN = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")

# Synthetic / Mock domain blacklist for candidate communication safety
SYNTHETIC_EMAIL_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "test.com",
    "sample.com",
    "synthetic.ai",
    "synthetic.test",
    "mock.com",
    "domain.com",
    "fake.email",
    "placeholder.com",
}

def validate_file_upload(filename: str, file_size_bytes: int) -> Tuple[bool, Optional[str]]:
    """
    Validates uploaded file extension and size constraints.
    Returns (is_valid, error_message).
    """
    if not filename:
        return False, "File name cannot be empty."

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS)).upper()
        return False, f"Unsupported file extension '.{ext}'. Supported formats: {allowed}."

    max_bytes = MAX_FILE_SIZE_MB * 1024 * 1024
    if file_size_bytes > max_bytes:
        size_mb = file_size_bytes / (1024 * 1024)
        return False, f"File size ({size_mb:.1f} MB) exceeds maximum allowed limit of {MAX_FILE_SIZE_MB} MB."

    if file_size_bytes == 0:
        return False, "Uploaded file is empty (0 bytes)."

    return True, None

def validate_email(email: Optional[str]) -> bool:
    """Validates if an email address string is well-formed."""
    if not email or not isinstance(email, str):
        return False
    return bool(EMAIL_PATTERN.match(email.strip()))

def is_synthetic_email(email: Optional[str]) -> bool:
    """
    Checks if the email belongs to a synthetic, mock, or example domain.
    Prevents outbound communications to synthetic test datasets.
    """
    if not email or not isinstance(email, str):
        return True
    clean_email = email.strip().lower()
    if "@" not in clean_email:
        return True
    domain = clean_email.split("@")[-1]
    return domain in SYNTHETIC_EMAIL_DOMAINS or "example" in domain or "test" in domain

def sanitize_text(text: Optional[str]) -> str:
    """Removes null bytes and cleans control characters from extracted text."""
    if not text:
        return ""
    # Remove null bytes and non-printable control chars except \n, \r, \t
    cleaned = text.replace("\x00", "")
    cleaned = "".join(ch for ch in cleaned if ch.isprintable() or ch in ("\n", "\r", "\t"))
    return cleaned.strip()

def normalize_email(email: Optional[str]) -> Optional[str]:
    """
    Normalizes an email address by trimming whitespace and converting to lowercase.
    Returns None if email is empty or invalid.
    """
    if not email or not isinstance(email, str):
        return None
    cleaned = email.strip().lower()
    return cleaned if "@" in cleaned and len(cleaned) >= 5 else None

def normalize_phone_validated(phone: Optional[str], default_region: str = "IN") -> Optional[str]:
    """
    Normalizes a phone number using strict E.164 format via the phonenumbers library.
    Returns normalized E.164 string ONLY if the phone number is strictly VALID.
    Returns None if the phone is INVALID, POSSIBLE/UNVERIFIED, or NOT_FOUND.
    Used for reliable duplicate candidate matching and verification.
    """
    if not phone or not isinstance(phone, str) or not phone.strip():
        return None
    try:
        from modules.phone_extractor import normalize_phone_e164
        return normalize_phone_e164(phone, default_region=default_region)
    except Exception:
        # Fallback to standard digit normalization if phone_extractor cannot be imported
        return normalize_phone(phone)


def normalize_phone(phone: Optional[str]) -> Optional[str]:
    """
    Normalizes a phone number to digits only, validates minimum length (>= 8 digits),
    and filters out placeholder or dummy numbers (e.g., all identical digits, 1234567890).
    """
    if not phone or not isinstance(phone, str):
        return None
    # Strip all non-digit characters
    digits = re.sub(r"\D", "", phone.strip())
    # Reject numbers too short to represent unique candidate phone numbers
    if len(digits) < 8:
        return None
    # Reject common test/dummy phone numbers
    dummy_patterns = {
        "0000000000", "1234567890", "9999999999", "1111111111",
        "0123456789", "12345678", "00000000", "99999999",
        "5555555555", "123456789"
    }
    if digits in dummy_patterns or len(set(digits)) == 1:
        return None
    return digits

def phones_match(phone1: Optional[str], phone2: Optional[str]) -> bool:
    """
    Compares two phone numbers for identity after validation and normalization.
    Prioritizes strict E.164 equivalence when numbers are valid.
    Falls back to matching 10-digit national suffixes for legacy unvalidated records.
    """
    if not phone1 or not phone2:
        return False

    # Check strict E.164 match first if both numbers are valid
    try:
        from modules.phone_extractor import normalize_phone_e164
        e1 = normalize_phone_e164(phone1)
        e2 = normalize_phone_e164(phone2)
        if e1 and e2:
            return e1 == e2
    except Exception:
        pass

    p1 = normalize_phone(phone1)
    p2 = normalize_phone(phone2)
    if not p1 or not p2:
        return False
    if p1 == p2:
        return True
    # If both numbers have >= 10 digits, compare the last 10 digits
    if len(p1) >= 10 and len(p2) >= 10 and p1[-10:] == p2[-10:]:
        return True
    return False
