"""
Unit Tests for Job Matcher, Semantic Alignment, and Explainable Scoring.
Validates strong match, partial match, missing skills, unverified experience/education,
explicit vs derived skill confidence discounts, bulk matching, and embedding model availability.
"""

import unittest
from typing import Dict, Any

from modules.candidate_schema import CandidateProfile, EmploymentItem, EducationItem
from modules.job_matcher import JobMatcher, EmbeddingModelManager, MATCHING_DISCLAIMER


class TestJobMatcher(unittest.TestCase):
    """Test suite for Job Description matching logic and safety constraints."""

    @classmethod
    def setUpClass(cls):
        cls.embedding_manager = EmbeddingModelManager.get_instance()
        cls.embedding_manager.load_model()
        cls.matcher = JobMatcher(embedding_manager=cls.embedding_manager)

        # Standard synthetic job description
        cls.job_devops = {
            "id": "JOB_TEST_001",
            "title": "Senior DevOps Engineer",
            "description": "Looking for an experienced DevOps engineer to manage AWS infrastructure and Kubernetes clusters.",
            "required_skills": ["AWS", "Docker", "Kubernetes", "Terraform"],
            "preferred_skills": ["Python", "Prometheus"],
            "min_experience_years": 5.0,
            "education_requirements": "Bachelor's degree in Computer Science or related field"
        }

        # Candidate A: Strong Match (All skills explicit, 6 years exp, BS degree)
        cls.cand_strong = CandidateProfile(
            candidate_id="CAND_STRONG_001",
            candidate_name="Sam Taylor",
            email="sam.taylor@test.fake",
            professional_summary="Senior Cloud & DevOps Engineer with 6 years experience in AWS and container orchestration.",
            skills_explicit=["AWS", "Docker", "Kubernetes", "Terraform", "Python"],
            skills_derived=["Agile", "Linux"],
            total_experience_years=6.0,
            employment_history=[
                EmploymentItem(
                    company_name="Cloud Corp",
                    job_title="DevOps Lead",
                    start_date="2018",
                    end_date="Present",
                    description="Managed AWS and Kubernetes."
                )
            ],
            education=[
                EducationItem(degree="Bachelor of Science in Computer Science", institution="State University")
            ]
        )

        # Candidate B: Partial Match (Derived Kubernetes, 3 years exp)
        cls.cand_partial = CandidateProfile(
            candidate_id="CAND_PARTIAL_002",
            candidate_name="Riley Green",
            email="riley@test.fake",
            professional_summary="Junior DevOps engineer with experience in Docker and AWS.",
            skills_explicit=["Docker", "AWS"],
            skills_derived=["Kubernetes", "Terraform"],  # Derived rather than explicit
            total_experience_years=3.0,
            employment_history=[
                EmploymentItem(company_name="Nexus", job_title="Junior DevOps", start_date="2021", end_date="Present")
            ],
            education=[
                EducationItem(degree="Bachelor of Arts in Information Systems", institution="City College")
            ]
        )

        # Candidate C: Unrelated candidate (Low match)
        cls.cand_low = CandidateProfile(
            candidate_id="CAND_LOW_003",
            candidate_name="Casey Miller",
            email="casey@test.fake",
            professional_summary="Graphic Designer with experience in Photoshop and UI mockups.",
            skills_explicit=["Photoshop", "Illustrator", "Figma", "Typography"],
            skills_derived=["Creativity"],
            total_experience_years=4.0
        )

    # -------------------------------------------------------------
    # 1. Job Validation Tests
    # -------------------------------------------------------------
    def test_job_validation(self):
        """Tests that incomplete or empty job descriptions are caught."""
        is_valid, err = self.matcher.validate_job_description({})
        self.assertFalse(is_valid)
        self.assertIn("empty", err.lower())

        is_valid, err = self.matcher.validate_job_description({"title": "DevOps"})
        self.assertFalse(is_valid)

        is_valid, err = self.matcher.validate_job_description(self.job_devops)
        self.assertTrue(is_valid)
        self.assertIsNone(err)

    # -------------------------------------------------------------
    # 2. Strong Match Test
    # -------------------------------------------------------------
    def test_strong_candidate_match(self):
        """Tests that a well-qualified candidate achieves a strong match score (>= 80%)."""
        res = self.matcher.match_candidate(self.cand_strong, self.job_devops)

        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["candidate_id"], "CAND_STRONG_001")
        self.assertGreaterEqual(res["matching_score"], 80.0)
        self.assertIn("Strong Match", res["review_recommendation"])
        self.assertEqual(len(res["required_skills_missing"]), 0)
        self.assertEqual(len(res["required_skills_matched"]), 4)
        self.assertIn("Meets experience requirement", res["experience_evidence"])
        self.assertIn(MATCHING_DISCLAIMER, res["disclaimer"])

    # -------------------------------------------------------------
    # 3. Partial Match Test
    # -------------------------------------------------------------
    def test_partial_candidate_match(self):
        """Tests that a partially matching candidate gets a moderate score and clear missing/derived details."""
        res = self.matcher.match_candidate(self.cand_partial, self.job_devops)

        self.assertEqual(res["status"], "SUCCESS")
        self.assertGreater(res["matching_score"], 40.0)
        self.assertLess(res["matching_score"], 85.0)
        self.assertIn("Partial experience", res["experience_evidence"])

    # -------------------------------------------------------------
    # 4. Low Match Test
    # -------------------------------------------------------------
    def test_low_candidate_match(self):
        """Tests that an unrelated candidate receives a low score with all required skills missing."""
        res = self.matcher.match_candidate(self.cand_low, self.job_devops)

        self.assertEqual(res["status"], "SUCCESS")
        self.assertLess(res["matching_score"], 50.0)
        self.assertIn("Low Match", res["review_recommendation"])
        self.assertEqual(len(res["required_skills_missing"]), 4)

    # -------------------------------------------------------------
    # 5. Explicit vs Derived Skill Confidence Discount
    # -------------------------------------------------------------
    def test_explicit_vs_derived_confidence_discount(self):
        """
        Tests requirement: 'Derived skills must not receive the same confidence as explicitly listed skills.'
        """
        # Candidate 1: explicit Kubernetes
        cand_explicit = CandidateProfile(
            candidate_id="CAND_EXP",
            skills_explicit=["Kubernetes"]
        )
        # Candidate 2: derived Kubernetes
        cand_derived = CandidateProfile(
            candidate_id="CAND_DER",
            skills_derived=["Kubernetes"]
        )

        job_single_skill = {
            "title": "K8s Engineer",
            "required_skills": ["Kubernetes"]
        }

        res_exp = self.matcher.match_candidate(cand_explicit, job_single_skill)
        res_der = self.matcher.match_candidate(cand_derived, job_single_skill)

        score_exp = res_exp["score_breakdown"]["required_skills_score"]
        score_der = res_der["score_breakdown"]["required_skills_score"]

        self.assertGreater(score_exp, score_der, "Explicit skill match must score higher than derived match.")
        self.assertEqual(res_exp["required_skills_matched"][0]["confidence"], 1.0)
        self.assertEqual(res_der["required_skills_matched"][0]["confidence"], 0.70)

    # -------------------------------------------------------------
    # 6. Missing Information Classified as Unknown (No Auto-Reject)
    # -------------------------------------------------------------
    def test_missing_info_neutral_scoring(self):
        """
        Tests requirement: 'Missing information must be classified as unknown, not automatically treated as failure.'
        """
        cand_no_dates = CandidateProfile(
            candidate_id="CAND_NODATES",
            candidate_name="Alex Undated",
            skills_explicit=["AWS", "Docker", "Kubernetes", "Terraform"],
            total_experience_years=None,  # Missing date evidence
            education=[]  # Missing education
        )

        res = self.matcher.match_candidate(cand_no_dates, self.job_devops)

        # Experience score must be 50% neutral (not 0% auto-fail)
        self.assertEqual(res["score_breakdown"]["experience_score"], 50.0)
        self.assertEqual(res["score_breakdown"]["education_score"], 50.0)
        self.assertIn("unverified", res["experience_evidence"].lower())

    # -------------------------------------------------------------
    # 7. Embedding Model Availability & Semantic Matching
    # -------------------------------------------------------------
    def test_embedding_model_loaded_and_semantic_matching(self):
        """
        Verifies that SentenceTransformer is actually loaded and produces
        semantic similarity scores between job and candidate text.
        """
        self.assertTrue(self.embedding_manager.is_loaded)
        self.assertIsNone(self.embedding_manager.load_error)

        res = self.matcher.match_candidate(self.cand_strong, self.job_devops)
        sim = res["semantic_similarity"]

        self.assertGreater(sim, 0.40)
        self.assertLessEqual(sim, 1.0)

    # -------------------------------------------------------------
    # 8. Bulk Matching Compatibility
    # -------------------------------------------------------------
    def test_bulk_matching_resilience(self):
        """Tests matching multiple candidates with error isolation."""
        candidates = [
            self.cand_strong,
            {"invalid_candidate": True},  # Invalid record
            self.cand_partial
        ]

        results = self.matcher.match_candidates(candidates, self.job_devops)

        self.assertEqual(len(results), 3)
        self.assertEqual(results[0]["status"], "SUCCESS")
        self.assertEqual(results[1]["status"], "FAILED")  # Handled cleanly
        self.assertEqual(results[2]["status"], "SUCCESS")


if __name__ == "__main__":
    unittest.main()
