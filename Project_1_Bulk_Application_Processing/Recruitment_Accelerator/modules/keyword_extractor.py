"""
Keyword Extractor Module.
Extracts meaningful keywords, technical competencies, frameworks, and domain concepts
from resume text using KeyBERT with lazy loading, and provides a Scikit-Learn TF-IDF fallback.
"""

import os
import re
from typing import List, Dict, Any, Tuple, Optional, Set
from utils.logging_config import get_logger
from config.settings import KEYBERT_TOP_N, SENTENCE_TRANSFORMER_MODEL

logger = get_logger(__name__)

# Comprehensive technical skills and framework taxonomy
TECHNICAL_TAXONOMY: Set[str] = {
    # Programming Languages
    "python", "java", "c++", "c#", "javascript", "typescript", "golang", "go",
    "rust", "ruby", "php", "swift", "kotlin", "scala", "r", "matlab", "bash", "shell", "sql",
    # Frameworks & Libraries
    "react", "angular", "vue", "next.js", "node.js", "express", "django", "fastapi",
    "flask", "spring", "spring boot", ".net", "asp.net", "laravel", "rails",
    "pytorch", "tensorflow", "keras", "scikit-learn", "pandas", "numpy", "opencv",
    # Cloud, DevOps & Tools
    "aws", "amazon web services", "azure", "gcp", "google cloud", "docker", "kubernetes",
    "terraform", "ansible", "jenkins", "gitlab ci", "github actions", "circleci",
    "git", "linux", "unix", "helm", "prometheus", "grafana", "nginx",
    # Databases & Storage
    "postgresql", "postgres", "mysql", "mongodb", "redis", "oracle", "sqlite",
    "cassandra", "dynamodb", "elasticsearch", "snowflake", "bigquery", "redshift", "kafka",
    # Architecture & Concepts
    "rest api", "graphql", "microservices", "ci/cd", "devops", "cloud computing",
    "machine learning", "deep learning", "nlp", "computer vision", "llm", "etl", "data pipeline"
}

# Soft skills and organizational competencies taxonomy
SOFT_SKILLS_TAXONOMY: Set[str] = {
    "leadership", "management", "communication", "teamwork", "collaboration",
    "problem solving", "critical thinking", "agile", "scrum", "kanban",
    "mentorship", "mentoring", "adaptability", "negotiation", "time management",
    "stakeholder management", "project management", "decision making", "presentation"
}

# Domain & Business Concepts
DOMAIN_TAXONOMY: Set[str] = {
    "fintech", "healthcare", "e-commerce", "saas", "cybersecurity", "analytics",
    "data science", "embedded systems", "iot", "distributed systems", "supply chain",
    "banking", "telecom", "information security", "compliance", "fraud detection"
}


class KeywordExtractor:
    """Extracts and categorizes domain keywords using KeyBERT with TF-IDF fallback."""

    _keybert_model = None

    def __init__(self, top_n: int = KEYBERT_TOP_N, force_fallback: bool = False):
        self.top_n = top_n
        self.force_fallback = force_fallback

    @classmethod
    def _get_keybert_instance(cls):
        """Lazy-loaded KeyBERT singleton with offline fallback protection."""
        if cls._keybert_model is None:
            try:
                # Prioritize local cached models to prevent unnecessary network calls
                os.environ.setdefault("HF_HUB_OFFLINE", "1")
                from keybert import KeyBERT
                from sentence_transformers import SentenceTransformer

                logger.info(f"Loading KeyBERT with model '{SENTENCE_TRANSFORMER_MODEL}'...")
                emb_model = SentenceTransformer(SENTENCE_TRANSFORMER_MODEL)
                cls._keybert_model = KeyBERT(model=emb_model)
                logger.info("KeyBERT model successfully loaded.")
            except Exception as e:
                logger.warning(f"KeyBERT initialization failed ({e}). Fallback TF-IDF will be used.")
                cls._keybert_model = False
        return cls._keybert_model

    def extract_keywords(self, text: Optional[str]) -> Dict[str, Any]:
        """
        Extracts top keywords, technical terms, soft skills, and domain concepts from resume text.
        Returns a standardized dictionary.
        """
        cleaned = (text or "").strip()
        if not cleaned or len(cleaned) < 20:
            return {
                "keywords": [],
                "technical_keywords": [],
                "soft_skills": [],
                "domain_keywords": [],
                "keyword_scores": [],
                "extraction_method": "NONE",
                "status": "EMPTY_TEXT"
            }

        # Try KeyBERT if not forcing fallback
        if not self.force_fallback:
            kb_model = self._get_keybert_instance()
            if kb_model:
                try:
                    # KeyBERT extraction with Maximal Marginal Relevance (MMR) for diversity
                    raw_keywords: List[Tuple[str, float]] = kb_model.extract_keywords(
                        cleaned,
                        keyphrase_ngram_range=(1, 2),
                        stop_words="english",
                        use_mmr=True,
                        diversity=0.5,
                        top_n=self.top_n
                    )
                    return self._structure_results(raw_keywords, cleaned, method="KEYBERT_TRANSFORMERS")
                except Exception as e:
                    logger.warning(f"KeyBERT extraction threw an error ({e}). Falling back to TF-IDF.")

        # Fallback to TF-IDF
        raw_keywords = self._extract_tfidf(cleaned)
        return self._structure_results(raw_keywords, cleaned, method="TFIDF_FALLBACK")

    def _extract_tfidf(self, text: str) -> List[Tuple[str, float]]:
        """Scikit-Learn TF-IDF keyword extraction fallback."""
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            import numpy as np

            vectorizer = TfidfVectorizer(
                ngram_range=(1, 2),
                stop_words="english",
                max_features=self.top_n * 2,
                token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9_.+#-]+\b"
            )
            tfidf_matrix = vectorizer.fit_transform([text])
            feature_names = vectorizer.get_feature_names_out()
            scores = tfidf_matrix.toarray()[0]

            # Sort descending by TF-IDF score
            sorted_indices = np.argsort(scores)[::-1]
            results = []
            for idx in sorted_indices[:self.top_n]:
                term = feature_names[idx].strip()
                if len(term) > 1 and not term.isdigit():
                    results.append((term, round(float(scores[idx]), 4)))
            return results
        except Exception as e:
            logger.error(f"TF-IDF fallback extraction failed: {e}")
            # Extreme fallback: simple word frequency
            words = re.findall(r"\b[a-zA-Z]{3,}\b", text.lower())
            freq: Dict[str, int] = {}
            for w in words:
                freq[w] = freq.get(w, 0) + 1
            sorted_words = sorted(freq.items(), key=lambda x: x[1], reverse=True)[:self.top_n]
            return [(w, float(c)) for w, c in sorted_words]

    def _structure_results(
        self,
        raw_keywords: List[Tuple[str, float]],
        full_text: str,
        method: str
    ) -> Dict[str, Any]:
        """Categorizes raw keywords into technical, soft skills, and domain categories."""
        text_lower = full_text.lower()
        seen: Set[str] = set()
        deduped_keywords: List[str] = []
        scores_list: List[Tuple[str, float]] = []

        for kw, score in raw_keywords:
            clean_kw = kw.strip().lower()
            if clean_kw not in seen and len(clean_kw) > 1:
                seen.add(clean_kw)
                deduped_keywords.append(clean_kw)
                scores_list.append((clean_kw, round(float(score), 4)))

        # Also scan text for known taxonomy terms if not already captured
        tech_found: Set[str] = set()
        soft_found: Set[str] = set()
        domain_found: Set[str] = set()

        for term in TECHNICAL_TAXONOMY:
            # Word boundary regex check
            pattern = r"\b" + re.escape(term) + r"\b"
            if re.search(pattern, text_lower):
                tech_found.add(term)

        for term in SOFT_SKILLS_TAXONOMY:
            pattern = r"\b" + re.escape(term) + r"\b"
            if re.search(pattern, text_lower):
                soft_found.add(term)

        for term in DOMAIN_TAXONOMY:
            pattern = r"\b" + re.escape(term) + r"\b"
            if re.search(pattern, text_lower):
                domain_found.add(term)

        # Merge taxonomy finds into categorized lists
        technical_keywords = sorted(list(tech_found))
        soft_skills = sorted(list(soft_found))
        domain_keywords = sorted(list(domain_found))

        return {
            "keywords": deduped_keywords,
            "technical_keywords": technical_keywords,
            "soft_skills": soft_skills,
            "domain_keywords": domain_keywords,
            "keyword_scores": scores_list,
            "extraction_method": method,
            "status": "SUCCESS"
        }
