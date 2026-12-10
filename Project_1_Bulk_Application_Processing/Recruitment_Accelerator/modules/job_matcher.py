"""
Job Matcher Module for Explainable Candidate-Job Alignment.
Uses Sentence Transformers (all-MiniLM-L6-v2) with TF-IDF fallback for semantic similarity.
Calculates configurable weighted scores across required skills, preferred skills,
relevant experience, education, and semantic relevance with explicit/derived skills separation.
"""

import os
import re
from typing import Dict, Any, List, Optional, Tuple, Union
import numpy as np

from config.settings import SENTENCE_TRANSFORMER_MODEL, DEFAULT_WEIGHTS
from modules.candidate_schema import CandidateProfile
from utils.logging_config import get_logger

logger = get_logger(__name__)

# Mandatory AI Fairness & Disclaimer
MATCHING_DISCLAIMER = (
    "This matching score is an assistive AI heuristic to prioritize candidate review. "
    "It does not represent a guaranteed probability of hiring success and must not be used "
    "for automated rejection. Final recruitment decisions rest solely with human recruiters."
)

# Standard Degree Hierarchy Levels
DEGREE_LEVELS = {
    "phd": 4, "doctorate": 4, "ph.d": 4,
    "master": 3, "m.s": 3, "ms": 3, "m.tech": 3, "mba": 3, "m.a": 3, "m.sc": 3,
    "bachelor": 2, "b.s": 2, "bs": 2, "b.tech": 2, "b.e": 2, "b.a": 2, "b.sc": 2,
    "associate": 1, "diploma": 1
}


class EmbeddingModelManager:
    """Lazy-loaded singleton for Sentence Transformers embedding model."""

    _instance = None
    _model = None
    _is_loaded = False
    _load_error = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @property
    def is_loaded(self) -> bool:
        return self._is_loaded

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def load_model(self) -> bool:
        """Loads SentenceTransformer with offline cache support and fallback."""
        if self._is_loaded:
            return True

        try:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            from sentence_transformers import SentenceTransformer

            logger.info(f"Loading SentenceTransformer '{SENTENCE_TRANSFORMER_MODEL}'...")
            self._model = SentenceTransformer(SENTENCE_TRANSFORMER_MODEL)
            self._is_loaded = True
            self._load_error = None
            logger.info("SentenceTransformer successfully loaded.")
            return True
        except Exception as e:
            self._is_loaded = False
            self._load_error = f"SentenceTransformer loading failed: {e}. Semantic fallback will be used."
            logger.warning(self._load_error)
            return False

    def encode(self, texts: Union[str, List[str]]) -> Optional[np.ndarray]:
        """Encodes text or list of texts into normalized embedding vectors."""
        if not self._is_loaded:
            self.load_model()
        if not self._is_loaded or self._model is None:
            return None
        try:
            return self._model.encode(texts, convert_to_numpy=True, normalize_embeddings=True)
        except Exception as e:
            logger.warning(f"Error during embedding encoding: {e}")
            return None


class JobMatcher:
    """
    Computes explainable matching scores and detailed alignment breakdowns
    between job descriptions and candidate profiles.
    """

    def __init__(
        self,
        embedding_manager: Optional[EmbeddingModelManager] = None,
        weights: Optional[Dict[str, float]] = None
    ):
        self.embedding_manager = embedding_manager or EmbeddingModelManager.get_instance()
        self.weights = self._normalize_weights(weights or {
            "required_skills": 0.40,
            "preferred_skills": 0.20,
            "experience": 0.25,
            "education": 0.10,
            "semantic_similarity": 0.05
        })

    # ---------------------------------------------------------------------
    # Public Embedding Retrieval API (Step 1 of Embedding Inspector)
    # ---------------------------------------------------------------------
    def get_candidate_embedding(self, candidate: CandidateProfile) -> Optional[np.ndarray]:
        """Return the normalized embedding vector for a candidate.

        The text representation mirrors the one used in semantic similarity calculation:
        - Professional summary
        - Explicit skills list
        - Keywords list
        - Each employment entry formatted as "Role: <title> at <company>. <description>"
        Returns ``None`` if the model is not loaded, encoding fails, or the generated text is empty.
        """
        # Build candidate text (duplicate of logic in _calculate_semantic_similarity)
        cand_parts = []
        if candidate.professional_summary:
            cand_parts.append(candidate.professional_summary)
        if candidate.skills_explicit:
            cand_parts.append("Skills: " + ", ".join(candidate.skills_explicit))
        if candidate.keywords:
            cand_parts.append("Keywords: " + ", ".join(candidate.keywords))
        for job in candidate.employment_history:
            if job.job_title:
                cand_parts.append(
                    f"Role: {job.job_title} at {job.company_name or ''}. {job.description or ''}"
                )
        cand_text = " ".join(cand_parts).strip()
        if not cand_text:
            return None
        return self.embedding_manager.encode(cand_text)

    def get_job_embedding(self, job_dict: Dict[str, Any]) -> Optional[np.ndarray]:
        """Return the normalized embedding vector for a job description.

        The job text is constructed as ``"{title}. {description}"`` just like the
        original semantic similarity implementation. Returns ``None`` on empty
        input or encoding failures.
        """
        job_text = f"{job_dict.get('title', '')}. {job_dict.get('description', '')}".strip()
        if not job_text:
            return None
        return self.embedding_manager.encode(job_text)

    def _normalize_weights(self, raw_weights: Dict[str, float]) -> Dict[str, float]:
        """Ensures weights sum to 1.0 and sets defaults for missing components."""
        std_keys = ["required_skills", "preferred_skills", "experience", "education", "semantic_similarity"]
        cleaned = {}
        for k in std_keys:
            val = float(raw_weights.get(k, DEFAULT_WEIGHTS.get(k, 0.2)))
            cleaned[k] = max(0.0, val)

        total = sum(cleaned.values())
        if total <= 0.0:
            return {k: 0.2 for k in std_keys}
        return {k: round(v / total, 4) for k, v in cleaned.items()}

    def validate_job_description(self, job_dict: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """Validates that a job description dictionary contains essential fields."""
        if not job_dict:
            return False, "Job description cannot be empty."
        title = (job_dict.get("title") or "").strip()
        desc = (job_dict.get("description") or "").strip()
        req_skills = job_dict.get("required_skills", [])

        if not title:
            return False, "Job title is required."
        if not desc and not req_skills:
            return False, "Job description or at least one required skill is required."
        return True, None

    def match_candidate(
        self,
        candidate_input: Union[CandidateProfile, Dict[str, Any]],
        job_dict: Dict[str, Any],
        custom_weights: Optional[Dict[str, float]] = None
    ) -> Dict[str, Any]:
        """
        Matches a single candidate against a job description.
        Returns a comprehensive, explainable matching report.
        """
        # Validate job description
        is_job_valid, job_error = self.validate_job_description(job_dict)
        if not is_job_valid:
            return self._build_error_result("UNKNOWN", "UNKNOWN", f"Invalid job: {job_error}")

        # Normalize candidate to CandidateProfile
        try:
            if isinstance(candidate_input, dict):
                candidate = CandidateProfile.from_dict(candidate_input)
            elif isinstance(candidate_input, CandidateProfile):
                candidate = candidate_input
            else:
                return self._build_error_result("UNKNOWN", "UNKNOWN", f"Unsupported candidate type: {type(candidate_input)}")
        except Exception as e:
            cid = candidate_input.get("candidate_id", "UNKNOWN") if isinstance(candidate_input, dict) else "UNKNOWN"
            return self._build_error_result(cid, "UNKNOWN", f"Candidate schema validation error: {str(e)}")

        weights = self._normalize_weights(custom_weights) if custom_weights else self.weights

        # 1. Required Skills Evaluation
        req_skills = job_dict.get("required_skills", [])
        req_matched, req_missing, req_score = self._evaluate_skills(
            target_skills=req_skills,
            candidate=candidate,
            is_required=True
        )

        # 2. Preferred Skills Evaluation
        pref_skills = job_dict.get("preferred_skills", [])
        pref_matched, pref_missing, pref_score = self._evaluate_skills(
            target_skills=pref_skills,
            candidate=candidate,
            is_required=False
        )

        # 3. Relevant Experience Evaluation
        min_exp = float(job_dict.get("min_experience_years", 0.0) or 0.0)
        exp_score, exp_evidence = self._evaluate_experience(candidate, min_exp)

        # 4. Education Evaluation
        edu_req = job_dict.get("education_requirements", "")
        edu_score, edu_comparison = self._evaluate_education(candidate, edu_req)

        # 5. Semantic Similarity
        semantic_sim = self._calculate_semantic_similarity(candidate, job_dict)

        # 6. Weighted Score Calculation
        subscores = {
            "required_skills": req_score,
            "preferred_skills": pref_score,
            "experience": exp_score,
            "education": edu_score,
            "semantic_similarity": semantic_sim
        }

        # If preferred skills are empty, reallocate its weight to required skills
        active_weights = dict(weights)
        if not pref_skills and active_weights.get("preferred_skills", 0) > 0:
            pref_w = active_weights.pop("preferred_skills")
            active_weights["required_skills"] += pref_w
            subscores.pop("preferred_skills")

        total_weight = sum(active_weights.values())
        overall_score = sum(subscores[k] * active_weights[k] for k in active_weights) / (total_weight or 1.0)
        overall_score_pct = round(max(0.0, min(100.0, overall_score * 100)), 1)

        # 7. Generate Review Recommendation and Narrative Explanation
        recommendation, explanation = self._generate_recommendation(
            score_pct=overall_score_pct,
            req_matched=req_matched,
            req_missing=req_missing,
            pref_matched=pref_matched,
            exp_evidence=exp_evidence,
            edu_comparison=edu_comparison,
            semantic_sim=semantic_sim
        )

        return {
            "candidate_id": candidate.candidate_id,
            "candidate_name": candidate.candidate_name or "Unknown Candidate",
            "matching_score": overall_score_pct,
            "score_breakdown": {
                "required_skills_score": round(req_score * 100, 1),
                "preferred_skills_score": round(pref_score * 100, 1) if pref_skills else None,
                "experience_score": round(exp_score * 100, 1),
                "education_score": round(edu_score * 100, 1),
                "semantic_similarity_score": round(semantic_sim * 100, 1),
                "weights_used": active_weights
            },
            "required_skills_matched": req_matched,
            "required_skills_missing": req_missing,
            "preferred_skills_matched": pref_matched,
            "preferred_skills_missing": pref_missing,
            "experience_evidence": exp_evidence,
            "education_comparison": edu_comparison,
            "semantic_similarity": round(semantic_sim, 4),
            "matching_explanation": explanation,
            "review_recommendation": recommendation,
            "disclaimer": MATCHING_DISCLAIMER,
            "status": "SUCCESS",
            "error_message": None
        }

    def match_candidates(
        self,
        candidates: List[Union[CandidateProfile, Dict[str, Any]]],
        job_dict: Dict[str, Any],
        custom_weights: Optional[Dict[str, float]] = None
    ) -> List[Dict[str, Any]]:
        """
        Bulk matches a list of candidate records against a job description.
        Failure on one candidate does not stop others.
        """
        results = []
        for cand in candidates:
            try:
                res = self.match_candidate(cand, job_dict, custom_weights)
                results.append(res)
            except Exception as e:
                cid = "UNKNOWN"
                name = "UNKNOWN"
                if isinstance(cand, dict):
                    cid = cand.get("candidate_id", "UNKNOWN")
                    name = cand.get("candidate_name", "UNKNOWN")
                elif hasattr(cand, "candidate_id"):
                    cid = cand.candidate_id
                    name = cand.candidate_name or "UNKNOWN"
                logger.error(f"Unexpected error matching candidate '{cid}': {e}", exc_info=True)
                results.append(self._build_error_result(cid, name, str(e)))
        return results

    # -------------------------------------------------------------
    # Internal Matching Helpers
    # -------------------------------------------------------------
    def _evaluate_skills(
        self,
        target_skills: List[str],
        candidate: CandidateProfile,
        is_required: bool
    ) -> Tuple[List[Dict[str, Any]], List[str], float]:
        """
        Compares target skills against candidate explicit and derived skills.
        Explicit match: 1.0 confidence.
        Derived match: 0.70 confidence (discounted).
        Semantic similarity match: scaled by cosine similarity (> 0.78).
        """
        if not target_skills:
            return [], [], 1.0

        matched = []
        missing = []
        earned_score = 0.0

        explicit_set = {s.lower().strip(): s for s in candidate.skills_explicit}
        derived_set = {s.lower().strip(): s for s in candidate.skills_derived}
        keywords_set = {k.lower().strip(): k for k in candidate.keywords}

        # Precompute candidate skill embeddings if semantic model is available
        cand_all_skills = list(candidate.skills_explicit) + list(candidate.skills_derived) + list(candidate.keywords)
        cand_embeddings = self.embedding_manager.encode(cand_all_skills) if cand_all_skills else None

        for skill in target_skills:
            skill_clean = skill.strip().lower()
            if not skill_clean:
                continue

            # 1. Exact or Substring Explicit Match (1.0 weight)
            if skill_clean in explicit_set:
                matched.append({
                    "skill": skill,
                    "match_type": "EXPLICIT",
                    "matched_as": explicit_set[skill_clean],
                    "confidence": 1.0,
                    "evidence": f"Explicitly listed under skills: '{explicit_set[skill_clean]}'"
                })
                earned_score += 1.0
                continue

            # Substring in explicit
            sub_exp = [orig for low, orig in explicit_set.items() if skill_clean in low or low in skill_clean]
            if sub_exp:
                matched.append({
                    "skill": skill,
                    "match_type": "EXPLICIT",
                    "matched_as": sub_exp[0],
                    "confidence": 0.95,
                    "evidence": f"Explicit skill match: '{sub_exp[0]}'"
                })
                earned_score += 0.95
                continue

            # 2. Derived Match (0.70 weight)
            if skill_clean in derived_set:
                matched.append({
                    "skill": skill,
                    "match_type": "DERIVED",
                    "matched_as": derived_set[skill_clean],
                    "confidence": 0.70,
                    "evidence": f"Inferred from experience duties: '{derived_set[skill_clean]}'"
                })
                earned_score += 0.70
                continue

            # 3. Keywords Match (0.80 weight)
            if skill_clean in keywords_set:
                matched.append({
                    "skill": skill,
                    "match_type": "KEYWORD",
                    "matched_as": keywords_set[skill_clean],
                    "confidence": 0.80,
                    "evidence": f"Identified in document keywords: '{keywords_set[skill_clean]}'"
                })
                earned_score += 0.80
                continue

            # 4. Semantic Embedding Match (Cosine Similarity >= 0.78)
            semantic_matched = False
            if cand_embeddings is not None and len(cand_all_skills) > 0:
                skill_vec = self.embedding_manager.encode(skill)
                if skill_vec is not None:
                    # Dot product of normalized vectors
                    sims = np.dot(cand_embeddings, skill_vec)
                    max_idx = int(np.argmax(sims))
                    max_sim = float(sims[max_idx])
                    if max_sim >= 0.78:
                        matched_term = cand_all_skills[max_idx]
                        conf = round(0.85 * max_sim, 2)
                        matched.append({
                            "skill": skill,
                            "match_type": "SEMANTIC",
                            "matched_as": matched_term,
                            "confidence": conf,
                            "evidence": f"Semantically aligned with '{matched_term}' (similarity: {max_sim:.2f})"
                        })
                        earned_score += conf
                        semantic_matched = True

            if not semantic_matched:
                missing.append(skill)

        score_ratio = min(1.0, earned_score / len(target_skills))
        return matched, missing, score_ratio

    def _evaluate_experience(
        self,
        candidate: CandidateProfile,
        min_experience_years: float
    ) -> Tuple[float, str]:
        """Compares total experience years against minimum job requirement."""
        cand_exp = candidate.total_experience_years

        if min_experience_years <= 0.0:
            evidence = (
                f"Candidate has {cand_exp:.1f} years of verified experience (No minimum experience required)."
                if cand_exp is not None else "No minimum experience required for this position."
            )
            return 1.0, evidence

        if cand_exp is None:
            # Missing experience dates: classify as unknown, not auto-fail (0.5 neutral)
            return 0.5, "Experience duration unverified: employment history lacks complete date ranges. Recruiter verification advised."

        if cand_exp >= min_experience_years:
            evidence = f"Meets experience requirement: {cand_exp:.1f} years verified vs {min_experience_years:.1f} years required."
            return 1.0, evidence
        else:
            ratio = max(0.0, cand_exp / min_experience_years)
            evidence = f"Partial experience: {cand_exp:.1f} years verified vs {min_experience_years:.1f} years required."
            return round(ratio, 2), evidence

    def _evaluate_education(
        self,
        candidate: CandidateProfile,
        required_education: str
    ) -> Tuple[float, Dict[str, Any]]:
        """Evaluates degree level against required education."""
        req_clean = (required_education or "").strip().lower()
        if not req_clean or req_clean in {"none", "n/a", "not specified", "any"}:
            return 1.0, {
                "required": required_education or "None",
                "candidate_degrees": [e.degree for e in candidate.education if e.degree],
                "status": "NOT_REQUIRED"
            }

        cand_degrees = [e.degree for e in candidate.education if e.degree]
        if not cand_degrees:
            # Missing education: classify as unknown, not auto-fail
            return 0.5, {
                "required": required_education,
                "candidate_degrees": [],
                "status": "UNKNOWN_NOT_SPECIFIED"
            }

        # Find target level
        target_level = 1
        for kw, lvl in DEGREE_LEVELS.items():
            if kw in req_clean:
                target_level = max(target_level, lvl)

        # Find candidate highest level
        cand_level = 0
        cand_text = " ".join(cand_degrees).lower()
        for kw, lvl in DEGREE_LEVELS.items():
            if kw in cand_text:
                cand_level = max(cand_level, lvl)

        if cand_level >= target_level:
            return 1.0, {
                "required": required_education,
                "candidate_degrees": cand_degrees,
                "status": "MET_REQUIREMENT"
            }
        else:
            return 0.6, {
                "required": required_education,
                "candidate_degrees": cand_degrees,
                "status": "PARTIAL_OR_LOWER_DEGREE"
            }

    def _calculate_semantic_similarity(
        self,
        candidate: CandidateProfile,
        job_dict: Dict[str, Any]
    ) -> float:
        """Calculates global semantic cosine similarity between JD and candidate profile."""
        job_text = f"{job_dict.get('title', '')}. {job_dict.get('description', '')}"
        
        # Build comprehensive candidate representation
        cand_parts = []
        if candidate.professional_summary:
            cand_parts.append(candidate.professional_summary)
        if candidate.skills_explicit:
            cand_parts.append("Skills: " + ", ".join(candidate.skills_explicit))
        if candidate.keywords:
            cand_parts.append("Keywords: " + ", ".join(candidate.keywords))
        for job in candidate.employment_history:
            if job.job_title:
                cand_parts.append(f"Role: {job.job_title} at {job.company_name or ''}. {job.description or ''}")
        
        cand_text = " ".join(cand_parts).strip()
        if not cand_text or not job_text.strip():
            return 0.5

        # 1. Try Sentence Transformers
        emb = self.embedding_manager.encode([job_text, cand_text])
        if emb is not None and len(emb) == 2:
            sim = float(np.dot(emb[0], emb[1]))
            # Rescale similarity from [-1, 1] to [0, 1]
            return round(max(0.0, min(1.0, (sim + 1.0) / 2.0)), 4)

        # 2. Fallback to TF-IDF Cosine Similarity
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.metrics.pairwise import cosine_similarity

            vect = TfidfVectorizer(stop_words="english", max_features=1000)
            mat = vect.fit_transform([job_text, cand_text])
            sim = float(cosine_similarity(mat[0:1], mat[1:2])[0][0])
            return round(max(0.0, min(1.0, sim)), 4)
        except Exception as e:
            logger.debug(f"TF-IDF similarity fallback warning: {e}")
            return 0.5

    def _generate_recommendation(
        self,
        score_pct: float,
        req_matched: List[Dict[str, Any]],
        req_missing: List[str],
        pref_matched: List[Dict[str, Any]],
        exp_evidence: str,
        edu_comparison: Dict[str, Any],
        semantic_sim: float
    ) -> Tuple[str, str]:
        """Constructs human-readable recruiter recommendation and explainable narrative."""
        if score_pct >= 80.0:
            rec = "Strong Match - Recommended for Recruiter Review"
        elif score_pct >= 60.0:
            rec = "Moderate Match - Consider for Review"
        else:
            rec = "Low Match - Does Not Meet Core Criteria (Manual Review Advised)"

        narrative_parts = [
            f"Overall Alignment: {score_pct}%.",
            f"Required Skills: {len(req_matched)} matched, {len(req_missing)} missing ({', '.join(req_missing) if req_missing else 'None'}).",
            f"Experience: {exp_evidence}",
            f"Education: Status is {edu_comparison.get('status', 'NOT_SPECIFIED')}.",
            f"Semantic Relevance: {semantic_sim * 100:.1f}%."
        ]
        if pref_matched:
            narrative_parts.append(f"Preferred Skills Bonus: {len(pref_matched)} matched.")

        return rec, " ".join(narrative_parts)

    def _build_error_result(self, candidate_id: str, candidate_name: str, error_message: str) -> Dict[str, Any]:
        """Returns standard error result without crashing bulk workflows."""
        return {
            "candidate_id": candidate_id,
            "candidate_name": candidate_name,
            "matching_score": 0.0,
            "score_breakdown": {},
            "required_skills_matched": [],
            "required_skills_missing": [],
            "preferred_skills_matched": [],
            "preferred_skills_missing": [],
            "experience_evidence": "Processing halted due to error.",
            "education_comparison": {},
            "semantic_similarity": 0.0,
            "matching_explanation": f"Candidate matching could not complete: {error_message}",
            "review_recommendation": "Error - Manual Verification Required",
            "disclaimer": MATCHING_DISCLAIMER,
            "status": "FAILED",
            "error_message": error_message
        }
