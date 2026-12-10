"""
Isolated Unit Tests for Phone Number Extraction, Validation, and Privacy.
Tests:
1. Accurate phone number extraction from raw resume text using phonenumbers library.
2. International phone number formats (IN, US, UK, AU, etc.).
3. E.164 normalization for valid numbers.
4. Strict four-state status classification: VALID, POSSIBLE, INVALID, NOT_FOUND.
5. Distinction between POSSIBLE (valid length/pattern, unverified range) vs INVALID.
6. Rejection of dummy/placeholder and all-identical sequences as INVALID.
7. Preservation of extracted raw text and extraction evidence snippet.
8. Privacy masking (mask_phone) in logs, summaries, and views.
9. Integration with AIExtractor, CandidateProfile schema, and safe DB migration.
10. Validated duplicate detection (only VALID normalized numbers match; unverified/invalid do not).
"""

import unittest
import tempfile
import os
import shutil
from pathlib import Path

from modules.phone_extractor import (
    parse_and_classify_phone,
    extract_phone_from_text,
    mask_phone,
    normalize_phone_e164
)
from modules.candidate_schema import CandidateProfile
from modules.database import DatabaseManager
from modules.ai_extractor import AIExtractor
from utils.validators import normalize_phone_validated, phones_match


class TestPhoneExtractionAndValidation(unittest.TestCase):
    """Test suite for phone number extraction, validation, and privacy protection."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = Path(self.temp_dir) / "test_phone_recruitment.db"
        self.db = DatabaseManager(db_path=self.db_path)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    # -------------------------------------------------------------
    # 1. Status Classification: VALID, POSSIBLE, INVALID, NOT_FOUND
    # -------------------------------------------------------------
    def test_classify_valid_international_numbers(self):
        """Valid numbers across diverse regions normalize to E.164 and receive VALID status."""
        test_cases = [
            ("+91 9876543210", "IN", "VALID", "+919876543210"),
            ("9876543210", "IN", "VALID", "+919876543210"),
            ("+1 (650) 253-0000", "US", "VALID", "+16502530000"),
            ("(650) 253-0000", "US", "VALID", "+16502530000"),
            ("+44 20 7946 0991", "GB", "VALID", "+442079460991"),
            ("+61 2 9374 4000", "AU", "VALID", "+61293744000"),
            ("+49 30 20000", "DE", "VALID", "+493020000"),
        ]
        for raw, region, expected_status, expected_e164 in test_cases:
            with self.subTest(raw=raw, region=region):
                res = parse_and_classify_phone(raw, default_region=region)
                self.assertEqual(res["status"], expected_status)
                self.assertTrue(res["is_valid"])
                self.assertEqual(res["e164"], expected_e164)

    def test_classify_possible_unverified_distinction(self):
        """
        A number that has possible length/structure but is unassigned/unverified
        must be classified as POSSIBLE and NOT silently marked as INVALID or VALID.
        """
        # 987654321 in IN has 9 digits: possible length for some types, but not a valid 10-digit mobile/landline
        res = parse_and_classify_phone("987654321", default_region="IN")
        self.assertEqual(res["status"], "POSSIBLE")
        self.assertFalse(res["is_valid"])
        self.assertTrue(res["is_possible"])
        self.assertIsNone(res["e164"])  # Never emit E.164 for non-valid numbers

    def test_classify_invalid_numbers(self):
        """Malformed numbers, impossible lengths, dummy digits, or repeated digits are INVALID."""
        invalid_cases = [
            "12345",              # Too short
            "1234567890",         # Dummy sequence
            "0000000000",         # Dummy sequence
            "9999999999",         # All identical digits
            "5555555555",         # Dummy sequence
            "abcdefghij",         # Non-digits
            "+999 123456789",     # Invalid country code
        ]
        for inv in invalid_cases:
            with self.subTest(input=inv):
                res = parse_and_classify_phone(inv, default_region="IN")
                self.assertEqual(res["status"], "INVALID")
                self.assertFalse(res["is_valid"])
                self.assertIsNone(res["e164"])

    def test_classify_not_found(self):
        """Empty, None, or whitespace-only inputs return NOT_FOUND without throwing."""
        for empty_val in [None, "", "   ", "\n\t"]:
            with self.subTest(input=empty_val):
                res = parse_and_classify_phone(empty_val)
                self.assertEqual(res["status"], "NOT_FOUND")
                self.assertFalse(res["is_valid"])
                self.assertFalse(res["is_possible"])
                self.assertIsNone(res["e164"])

    # -------------------------------------------------------------
    # 2. Text Extraction & Evidence Snippet Preservation
    # -------------------------------------------------------------
    def test_extract_phone_from_resume_text(self):
        """Accurately extracts phone numbers embedded in natural resume text."""
        resume_text = """
        SARAH CONNOR
        Senior Systems Engineer | Cloud Security Specialist
        Email: sarah.connor@skydefense.org
        Mobile: +1 415-555-2671 | Location: San Francisco, CA
        
        EXPERIENCE
        Cyberdyne Systems - Lead DevSecOps (2020 - Present)
        """
        extracted = extract_phone_from_text(resume_text, default_region="US")
        self.assertEqual(extracted["status"], "VALID")
        self.assertEqual(extracted["e164"], "+14155552671")
        self.assertIn("Mobile:", extracted.get("evidence_snippet", ""))
        self.assertIn("+1 415-555-2671", extracted.get("evidence_snippet", ""))

    def test_extract_phone_international_formats(self):
        """Extracts various international formats from resume headers."""
        sample_in = "Priya Sharma\nEmail: priya@tech.in\nPhone: +91 98765 43210\nBengaluru, India"
        ext_in = extract_phone_from_text(sample_in, default_region="IN")
        self.assertEqual(ext_in["status"], "VALID")
        self.assertEqual(ext_in["e164"], "+919876543210")

        sample_uk = "David Clark | +44 20 7946 0991 | London, UK"
        ext_uk = extract_phone_from_text(sample_uk, default_region="GB")
        self.assertEqual(ext_uk["status"], "VALID")
        self.assertEqual(ext_uk["e164"], "+442079460991")

    def test_extract_no_fabrication_when_absent(self):
        """When text contains no phone number, returns NOT_FOUND with no hallucinated number."""
        text_no_phone = """
        Jane Doe
        Product Designer
        Email: jane@designstudio.co
        Skills: Figma, User Research, Prototyping
        """
        ext = extract_phone_from_text(text_no_phone)
        self.assertEqual(ext["status"], "NOT_FOUND")
        self.assertIsNone(ext["e164"])
        self.assertIsNone(ext["extracted_number"])

    # -------------------------------------------------------------
    # 3. Privacy Masking
    # -------------------------------------------------------------
    def test_mask_phone_privacy(self):
        """Verifies masking protects PII while leaving non-identifying country code / last 4 digits."""
        self.assertEqual(mask_phone("+91 9876543210"), "+91 ******3210")
        self.assertEqual(mask_phone("+1 650 253 0000"), "+1 *** *** 0000")
        self.assertEqual(mask_phone("9876543210"), "******3210")
        self.assertEqual(mask_phone(""), "N/A")
        self.assertEqual(mask_phone(None), "N/A")
        self.assertEqual(mask_phone("123"), "***")

    # -------------------------------------------------------------
    # 4. Schema & AI Extractor Integration
    # -------------------------------------------------------------
    def test_ai_extractor_phone_integration(self):
        """AIExtractor properly records phone, phone_status, and evidence snippet."""
        extractor = AIExtractor()
        parser_payload = {
            "filename": "candidate_test.pdf",
            "file_type": "pdf",
            "extracted_text": (
                "Kavita Patel\n"
                "Email: kavita.patel@example.com\n"
                "Contact: +91 9123456789\n"
                "Location: Mumbai, India\n\n"
                "Summary:\nExperienced full stack developer."
            ),
            "extraction_method": "PYMUPDF",
            "status": "SUCCESS",
            "page_count": 1
        }
        profile = extractor.extract_profile(parser_payload)
        self.assertIsInstance(profile, CandidateProfile)
        self.assertEqual(profile.phone_status, "VALID")
        self.assertEqual(profile.phone, "+919123456789")
        self.assertIn("phone", profile.source_evidence)
        self.assertEqual(profile.source_evidence.get("phone_status"), "VALID")

    def test_schema_phone_status_validation(self):
        """CandidateProfile validates phone_status values."""
        cp = CandidateProfile(
            candidate_id="CAND_1",
            phone="+919876543210",
            phone_status="VALID"
        )
        self.assertEqual(cp.phone_status, "VALID")

        # Unknown status defaults to POSSIBLE
        cp2 = CandidateProfile(
            candidate_id="CAND_2",
            phone_status="UNKNOWN_STATUS"
        )
        self.assertEqual(cp2.phone_status, "POSSIBLE")

    # -------------------------------------------------------------
    # 5. Database Persistence & Safe Migration
    # -------------------------------------------------------------
    def test_db_safe_migration_and_persistence(self):
        """Database safely persists candidate phone_status and retrieves it."""
        cand_dict = {
            "candidate_id": "CAND_PHONE_TEST_01",
            "candidate_name": "Alan Turing",
            "email": "alan.turing@bletchley.org",
            "phone": "+44 20 7946 0991",
            "phone_status": "VALID",
            "location": "Bletchley, UK"
        }
        saved_id = self.db.save_candidate(cand_dict)
        self.assertEqual(saved_id, "CAND_PHONE_TEST_01")

        retrieved = self.db.get_candidate("CAND_PHONE_TEST_01")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.get("phone"), "+44 20 7946 0991")
        self.assertEqual(retrieved.get("phone_status"), "VALID")

    # -------------------------------------------------------------
    # 6. Validated Duplicate Detection
    # -------------------------------------------------------------
    def test_duplicate_detection_uses_validated_phone(self):
        """Duplicate detection only matches on valid numbers; unverified or invalid do not match."""
        # Valid numbers match even with formatting differences
        valid_p1 = "+91 98765 43210"
        valid_p2 = "9876543210"
        self.assertEqual(normalize_phone_validated(valid_p1), "+919876543210")
        self.assertEqual(normalize_phone_validated(valid_p2), "+919876543210")
        self.assertTrue(phones_match(valid_p1, valid_p2))

        # Invalid/dummy numbers return None under validated normalization
        self.assertIsNone(normalize_phone_validated("1234567890"))
        self.assertIsNone(normalize_phone_validated("9999999999"))
        self.assertIsNone(normalize_phone_validated("12345"))

        # Incomplete/possible number does not produce E.164
        self.assertIsNone(normalize_phone_validated("987654321"))


if __name__ == "__main__":
    unittest.main()
