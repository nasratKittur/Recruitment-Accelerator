# Test Phone Masking Utility

"""
Ensures that the `mask_phone` helper correctly masks phone numbers
and never returns the original raw number. This is a unit‑level test
that does not depend on the Streamlit UI rendering.
"""

import re

from modules.phone_extractor import mask_phone


def test_mask_phone_basic():
    # Standard international number
    raw = "+91 9876543210"
    masked = mask_phone(raw)
    # Should preserve country code and last four digits, mask the rest
    assert masked.startswith("+91 ")
    assert masked.endswith("3210")
    # Count asterisks (should be at least 6 for the middle part)
    assert re.search(r"\*{4,}", masked)


def test_mask_phone_short_number():
    # Very short number (<=4 digits) – each digit should be replaced by '*'
    raw = "1234"
    masked = mask_phone(raw)
    assert masked == "****"


def test_mask_phone_none_or_empty():
    assert mask_phone("") == "N/A"
    assert mask_phone(None) == "N/A"


def test_mask_phone_no_digits():
    raw = "---"
    masked = mask_phone(raw)
    # When no digits are found, function returns "****"
    assert masked == "****"
