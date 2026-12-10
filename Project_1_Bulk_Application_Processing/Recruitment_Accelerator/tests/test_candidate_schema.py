"""
Unit Tests for Keyword Extractor, AI Extractor, and Candidate Schema Validation.
Uses synthetic resume data, validates schema compliance, checks explicit vs derived skills separation,
verifies Qwen lazy-loading/fallback reporting, and tests error resilience.
"""

import unittest
from typing import Dict, Any

from modules.candidate_schema import CandidateProfile, EmploymentItem, EducationItem
from modules.keyword_extractor import KeywordExtractor
from modules.ai_extractor import AIExtractor, QwenModelManager


class TestAIAndKeywordExtraction(unittest.TestCase):
    """Test suite for Keyword Extractor, AI Profile Extractor, and Schema Validation."""

    @classmethod
    def setUpClass(cls):
        cls.keyword_extractor = KeywordExtractor()
        cls.ai_extractor = AIExtractor(keyword_extractor=cls.keyword_extractor)
        cls.qwen_manager = QwenModelManager.get_instance()

        # Synthetic test resume with known sections, skills, and dates
        cls.synthetic_resume_text = (
            "Devon Vance\n"
            "Email: devon.vance@test-synthetic.fake | Phone: (555) 234-5678\n"
            "Location: Austin, TX\n\n"
            "Professional Summary:\n"
            "Results-driven Senior Cloud Engineer with over 6 years of experience "
            "specializing in distributed architecture, Kubernetes orchestration, and CI/CD automation.\n\n"
            "Work Experience:\n"
            "Senior DevOps Engineer at CloudScale Technologies\n"
            "Jan 2021 - Present\n"
            "Designed and implemented multi-region Kubernetes clusters on AWS using Terraform. "
            "Championed agile leadership and mentored junior engineers on cloud security best practices.\n\n"
            "DevOps Specialist at Nexus Systems\n"
            "Jun 2018 - Dec 2020\n"
            "Managed Dockerized microservices, PostgreSQL databases, and Prometheus monitoring.\n\n"
            "Education:\n"
            "B.S. in Computer Science, University of Texas, 2018\n\n"
            "Skills:\n"
            "AWS, Docker, Kubernetes, Terraform, Python, Bash, PostgreSQL\n\n"
            "Languages:\n"
            "English, Spanish\n"
        )

    # -------------------------------------------------------------
    # 1. Keyword Extractor Tests
    # -------------------------------------------------------------
    def test_keyword_extraction_keybert(self):
        """Tests that KeyBERT extracts relevant domain and technical keywords."""
        res = self.keyword_extractor.extract_keywords(self.synthetic_resume_text)

        self.assertEqual(res["status"], "SUCCESS")
        self.assertIn(res["extraction_method"], ["KEYBERT_TRANSFORMERS", "TFIDF_FALLBACK"])
        self.assertGreater(len(res["keywords"]), 0)
        
        # Verify deduplication
        self.assertEqual(len(res["keywords"]), len(set(res["keywords"])))

        # Verify taxonomy classification
        self.assertTrue(any("kubernetes" in k or "aws" in k or "docker" in k for k in res["technical_keywords"]))
        self.assertTrue(any("leadership" in s or "agile" in s for s in res["soft_skills"]))

    def test_keyword_extraction_tfidf_fallback(self):
        """Tests that forcing the TF-IDF fallback produces valid structured keywords."""
        fallback_extractor = KeywordExtractor(force_fallback=True)
        res = fallback_extractor.extract_keywords(self.synthetic_resume_text)

        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["extraction_method"], "TFIDF_FALLBACK")
        self.assertGreater(len(res["keywords"]), 0)
        self.assertGreater(len(res["keyword_scores"]), 0)

    def test_keyword_extraction_empty_text(self):
        """Tests that empty or very short text returns an empty result cleanly."""
        res = self.keyword_extractor.extract_keywords("   ")
        self.assertEqual(res["status"], "EMPTY_TEXT")
        self.assertEqual(res["keywords"], [])
        self.assertEqual(res["technical_keywords"], [])

    # -------------------------------------------------------------
    # 2. Qwen Model Manager & Fallback Status Tests
    # -------------------------------------------------------------
    def test_qwen_model_manager_status(self):
        """
        Verifies that QwenModelManager reports accurate loading status.
        Does not claim Qwen inference works when weights are not present.
        """
        is_loaded = self.qwen_manager.load_model()
        self.assertIsInstance(is_loaded, bool)

        if not is_loaded:
            self.assertFalse(self.qwen_manager.is_loaded)
            self.assertIsNotNone(self.qwen_manager.load_error)
            self.assertIn("Qwen", self.qwen_manager.load_error)

    # -------------------------------------------------------------
    # 3. AI Extractor Profile Extraction Tests
    # -------------------------------------------------------------
    def test_profile_extraction_from_resume(self):
        """Tests end-to-end profile extraction from a parsed resume dictionary."""
        parser_payload = {
            "filename": "devon_vance_resume.pdf",
            "file_type": "pdf",
            "extracted_text": self.synthetic_resume_text,
            "status": "SUCCESS",
            "extraction_method": "PYMUPDF"
        }

        profile = self.ai_extractor.extract_profile(parser_payload, candidate_id="CAND_TEST_001")

        # Validate CandidateProfile instance
        self.assertIsInstance(profile, CandidateProfile)
        self.assertEqual(profile.candidate_id, "CAND_TEST_001")
        self.assertEqual(profile.source_filename, "devon_vance_resume.pdf")

        # Validate extracted fields
        self.assertIn("Devon Vance", profile.candidate_name)
        self.assertEqual(profile.email, "devon.vance@test-synthetic.fake")
        self.assertIsNotNone(profile.phone)
        self.assertIn("Austin", profile.location)
        self.assertIsNotNone(profile.professional_summary)

        # Validate work history and dates
        self.assertGreater(len(profile.employment_history), 0)
        self.assertIsNotNone(profile.total_experience_years)
        self.assertGreaterEqual(profile.total_experience_years, 4.0)

        # Validate education
        self.assertGreater(len(profile.education), 0)
        self.assertTrue(any("Computer Science" in (e.degree or "") or "B.S" in (e.degree or "") for e in profile.education))

        # Validate skills separation (explicit vs derived)
        self.assertGreater(len(profile.skills_explicit), 0)
        self.assertIn("kubernetes", [s.lower() for s in profile.skills_explicit])
        self.assertIn("aws", [s.lower() for s in profile.skills_explicit])

        # Verify source evidence snippets
        self.assertIn("candidate_name", profile.source_evidence)
        self.assertIn("email", profile.source_evidence)

    # -------------------------------------------------------------
    # 4. Explicit vs Derived Skills Separation
    # -------------------------------------------------------------
    def test_skills_separation(self):
        """Verifies that explicitly listed skills are not duplicated in derived skills."""
        parser_payload = {
            "filename": "skills_test.pdf",
            "file_type": "pdf",
            "extracted_text": self.synthetic_resume_text,
            "status": "SUCCESS"
        }
        profile = self.ai_extractor.extract_profile(parser_payload)

        explicit_set = {s.lower() for s in profile.skills_explicit}
        derived_set = {s.lower() for s in profile.skills_derived}

        # Explicit and derived sets must not intersect
        intersection = explicit_set.intersection(derived_set)
        self.assertEqual(len(intersection), 0, f"Overlapping skills detected: {intersection}")

    # -------------------------------------------------------------
    # 5. Missing Information & Zero-Hallucination Behavior
    # -------------------------------------------------------------
    def test_missing_information_defaults(self):
        """Tests that a sparse resume returns null or empty lists without inventing data."""
        sparse_text = (
            "Morgan Reed\n"
            "Email: morgan@reed.fake\n"
            "Skills: Python\n"
        )
        parser_payload = {
            "filename": "sparse.pdf",
            "file_type": "pdf",
            "extracted_text": sparse_text,
            "status": "SUCCESS"
        }
        profile = self.ai_extractor.extract_profile(parser_payload)

        self.assertEqual(profile.candidate_name, "Morgan Reed")
        self.assertEqual(profile.email, "morgan@reed.fake")
        # Missing fields must remain None or empty list (not fabricated)
        self.assertIsNone(profile.phone)
        self.assertIsNone(profile.professional_summary)
        self.assertEqual(profile.employment_history, [])
        self.assertEqual(profile.education, [])
        self.assertIsNone(profile.total_experience_years)

    # -------------------------------------------------------------
    # 6. Schema Serialization and Deserialization
    # -------------------------------------------------------------
    def test_schema_json_serialization(self):
        """Tests Pydantic to_dict and to_json methods."""
        profile = CandidateProfile(
            candidate_id="CAND_SERIALIZE_001",
            candidate_name="Taylor Swift",
            email="taylor@music.fake",
            skills_explicit=["Vocals", "Songwriting"]
        )
        json_str = profile.to_json()
        self.assertIn("CAND_SERIALIZE_001", json_str)
        self.assertIn("taylor@music.fake", json_str)

        reconstructed = CandidateProfile.from_dict(profile.to_dict())
        self.assertEqual(reconstructed.candidate_id, profile.candidate_id)
        self.assertEqual(reconstructed.skills_explicit, profile.skills_explicit)


if __name__ == "__main__":
    unittest.main()
