"""
Phone Number Extraction, Validation, and Privacy Module.
Extracts phone numbers accurately from resume text and candidate data using Google's phonenumbers library.
Classifies phone numbers strictly as VALID, POSSIBLE, INVALID, or NOT_FOUND without guessing or silent correction.
Normalizes valid numbers to E.164 format and provides privacy masking for logs, summaries, and UI displays.
"""

import re
from typing import Optional, Dict, Any, Tuple
import phonenumbers
from phonenumbers import PhoneNumberFormat, NumberParseException

# Dummy/test patterns that should not be accepted as real candidate contact numbers
DUMMY_DIGIT_PATTERNS = {
    "0000000000", "1234567890", "9999999999", "1111111111",
    "0123456789", "12345678", "00000000", "99999999",
    "5555555555", "123456789", "00000000000"
}


def mask_phone(phone: Optional[str]) -> str:
    """
    Masks a phone number for privacy preservation in logs, summaries, and UI views.
    Preserves country codes and masks internal digits while leaving the last 4 digits visible.
    Examples:
        '+91 9876543210' -> '+91 ******3210'
        '+1 650 253 0000' -> '+1 *** *** 0000'
        '9876543210'     -> '******3210'
    Returns 'N/A' if empty or invalid.
    """
    if not phone or not isinstance(phone, str) or not phone.strip():
        return "N/A"

    raw = phone.strip()
    digits = re.findall(r"\d", raw)
    if not digits:
        return "****"

    if len(digits) <= 4:
        return "*" * len(digits)

    # Check if number has international prefix like '+91 ' or '+1 '
    prefix = ""
    rest = raw
    if raw.startswith("+"):
        match_prefix = re.match(r"^(\+\d{1,3}[\s-]?)", raw)
        if match_prefix:
            prefix = match_prefix.group(1)
            rest = raw[len(prefix):]

    rest_digits = re.findall(r"\d", rest)
    if len(rest_digits) <= 4:
        # Mask all but the last 2 digits
        to_mask = max(1, len(rest_digits) - 2)
    else:
        to_mask = len(rest_digits) - 4

    masked_chars = []
    digits_seen = 0
    for ch in rest:
        if ch.isdigit():
            digits_seen += 1
            if digits_seen <= to_mask:
                masked_chars.append("*")
            else:
                masked_chars.append(ch)
        else:
            masked_chars.append(ch)

    return prefix + "".join(masked_chars)


def parse_and_classify_phone(
    raw_candidate: str,
    default_region: str = "IN"
) -> Dict[str, Any]:
    """
    Parses a phone number string and classifies its status strictly as:
    - VALID: Meets all library criteria for a full, reachable telephone number.
    - POSSIBLE: Has valid length and general structure for the region, but cannot be confirmed as fully assigned/valid.
    - INVALID: Malformed, incorrect length (too short/long), invalid country code, or dummy digits.
    - NOT_FOUND: Empty, None, or no numeric digits present.

    Does not invent or guess missing country codes or digits.
    """
    if not raw_candidate or not isinstance(raw_candidate, str) or not raw_candidate.strip():
        return {
            "raw_input": raw_candidate or "",
            "e164": None,
            "national_format": None,
            "international_format": None,
            "country_code": None,
            "status": "NOT_FOUND",
            "is_valid": False,
            "is_possible": False,
            "validation_detail": "No phone number input provided"
        }

    raw_clean = raw_candidate.strip()
    digits = re.sub(r"\D", "", raw_clean)

    if not digits or len(digits) < 5:
        return {
            "raw_input": raw_clean,
            "e164": None,
            "national_format": None,
            "international_format": None,
            "country_code": None,
            "status": "INVALID",
            "is_valid": False,
            "is_possible": False,
            "validation_detail": "Insufficient digits to constitute a valid phone number"
        }

    # Check for dummy/identical repeated digit sequences
    if digits in DUMMY_DIGIT_PATTERNS or len(set(digits)) == 1:
        return {
            "raw_input": raw_clean,
            "e164": None,
            "national_format": None,
            "international_format": None,
            "country_code": None,
            "status": "INVALID",
            "is_valid": False,
            "is_possible": False,
            "validation_detail": "Identified as dummy or placeholder sequence (all identical or sequential digits)"
        }

    # Attempt parsing with default region first if no '+' prefix, or directly if '+' present
    parsed_obj = None
    try:
        if raw_clean.startswith("+"):
            parsed_obj = phonenumbers.parse(raw_clean, None)
        else:
            # Check if user provided an international prefix like '00' or international notation
            parsed_obj = phonenumbers.parse(raw_clean, default_region)
    except NumberParseException as e:
        return {
            "raw_input": raw_clean,
            "e164": None,
            "national_format": None,
            "international_format": None,
            "country_code": None,
            "status": "INVALID",
            "is_valid": False,
            "is_possible": False,
            "validation_detail": f"Parse failure: {str(e)}"
        }
    except Exception as e:
        return {
            "raw_input": raw_clean,
            "e164": None,
            "national_format": None,
            "international_format": None,
            "country_code": None,
            "status": "INVALID",
            "is_valid": False,
            "is_possible": False,
            "validation_detail": f"Unexpected parse error: {str(e)}"
        }

    # Check validity and possibility
    is_valid = phonenumbers.is_valid_number(parsed_obj)
    is_possible = phonenumbers.is_possible_number(parsed_obj)

    e164_str = None
    national_str = None
    international_str = None
    country_code = parsed_obj.country_code if parsed_obj else None

    if is_valid:
        status = "VALID"
        e164_str = phonenumbers.format_number(parsed_obj, PhoneNumberFormat.E164)
        national_str = phonenumbers.format_number(parsed_obj, PhoneNumberFormat.NATIONAL)
        international_str = phonenumbers.format_number(parsed_obj, PhoneNumberFormat.INTERNATIONAL)
        detail = "Valid telephone number matching national numbering plan"
    elif is_possible:
        # Crucial distinction: possible length/format but cannot be confirmed as valid
        status = "POSSIBLE"
        try:
            national_str = phonenumbers.format_number(parsed_obj, PhoneNumberFormat.NATIONAL)
            international_str = phonenumbers.format_number(parsed_obj, PhoneNumberFormat.INTERNATIONAL)
        except Exception:
            pass
        detail = "Number matches plausible length/structure but failed strict validity check (unallocated prefix or unverified range)"
    else:
        status = "INVALID"
        detail = "Number is impossible according to national numbering plan (incorrect length or invalid prefix)"

    return {
        "raw_input": raw_clean,
        "e164": e164_str,
        "national_format": national_str,
        "international_format": international_str,
        "country_code": country_code,
        "status": status,
        "is_valid": is_valid,
        "is_possible": is_possible,
        "validation_detail": detail
    }


def extract_phone_from_text(
    text: Optional[str],
    default_region: str = "IN"
) -> Dict[str, Any]:
    """
    Extracts candidate phone number from raw resume text using PhoneNumberMatcher
    and contextual regex fallbacks.
    Returns extraction details, classification status (VALID, POSSIBLE, INVALID, NOT_FOUND),
    normalized E.164 (if valid), and evidence snippet.
    """
    not_found_result = {
        "raw_input": None,
        "extracted_number": None,
        "e164": None,
        "national_format": None,
        "international_format": None,
        "country_code": None,
        "status": "NOT_FOUND",
        "is_valid": False,
        "is_possible": False,
        "validation_detail": "No phone number found in document text",
        "evidence_snippet": None
    }

    if not text or not isinstance(text, str) or not text.strip():
        return not_found_result

    # 1. First, search using Google phonenumbers.PhoneNumberMatcher (high precision)
    try:
        matcher = phonenumbers.PhoneNumberMatcher(text, default_region, leniency=phonenumbers.Leniency.POSSIBLE)
        best_candidate = None
        for match in matcher:
            raw_match_str = match.raw_string.strip()
            # Verify candidate has at least 7 digits to avoid matching small numbers/years (e.g. 2020-2024)
            digits_in_match = re.sub(r"\D", "", raw_match_str)
            if len(digits_in_match) < 7:
                continue

            classified = parse_and_classify_phone(raw_match_str, default_region=default_region)
            # Find evidence snippet around match
            start_pos = max(0, match.start - 30)
            end_pos = min(len(text), match.end + 30)
            snippet = text[start_pos:end_pos].strip()

            classified["extracted_number"] = raw_match_str
            classified["evidence_snippet"] = snippet

            # If we found a VALID number, return immediately as highest priority
            if classified["status"] == "VALID":
                return classified

            # Save the first possible or invalid candidate if we haven't found one yet
            if best_candidate is None:
                best_candidate = classified
            elif best_candidate["status"] != "POSSIBLE" and classified["status"] == "POSSIBLE":
                best_candidate = classified

        if best_candidate:
            return best_candidate

    except Exception:
        # Fallback to regex scanner below if matcher encountered unexpected error
        pass

    # 2. Targeted regex fallback for international formats with labels (Phone:, Tel:, Mob:, +XX...)
    labeled_patterns = [
        # Explicit label preceding number
        re.compile(r"(?:phone|tel|mobile|cell|contact|ph|mob)[:.\s#]*([+\d\s().-]{7,25})", re.IGNORECASE),
        # International with leading '+'
        re.compile(r"(\+\d{1,4}[-.\s]?(?:\(?\d{1,5}\)?[-.\s]?)?\d{2,5}[-.\s]?\d{3,5})"),
        # Standard domestic 10-digit formats with dashes/dots/parens
        re.compile(r"(\(?\d{3,4}\)?[-.\s]?\d{3}[-.\s]?\d{4})"),
    ]

    for pat in labeled_patterns:
        for m in pat.finditer(text):
            raw_str = m.group(1).strip() if m.lastindex else m.group(0).strip()
            digits = re.sub(r"\D", "", raw_str)
            # Avoid matching years like 2018-2022 or zipcodes
            if 7 <= len(digits) <= 15:
                # Discard if it looks like a date range (e.g., 2018 - 2022)
                if re.match(r"^(?:19|20)\d{2}\s*[-–]\s*(?:19|20)\d{2}$", raw_str):
                    continue

                classified = parse_and_classify_phone(raw_str, default_region=default_region)
                start_pos = max(0, m.start() - 30)
                end_pos = min(len(text), m.end() + 30)
                snippet = text[start_pos:end_pos].strip()
                classified["extracted_number"] = raw_str
                classified["evidence_snippet"] = snippet
                return classified

    return not_found_result


def normalize_phone_e164(phone: Optional[str], default_region: str = "IN") -> Optional[str]:
    """
    Normalizes a phone number to standard E.164 format (+[country code][number]).
    Returns E.164 string ONLY if the phone number is strictly VALID.
    Returns None if the number is INVALID, POSSIBLE, or NOT_FOUND.
    """
    classified = parse_and_classify_phone(phone, default_region=default_region)
    if classified["status"] == "VALID":
        return classified["e164"]
    return None
