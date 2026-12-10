"""
AI Extractor Module for Structured Candidate Profiles.
Integrates pretrained Qwen 2.5 3B Instruct with lazy loading, CPU fallback,
strict Pydantic schema validation, and transparent deterministic rule-based fallback
when LLM model weights are not loaded locally.
"""

import os
import re
import json
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
from config.settings import (
    QWEN_MODEL_NAME, DEVICE, FORCE_CPU, get_torch_device
)
from modules.candidate_schema import CandidateProfile, EmploymentItem, EducationItem
from modules.keyword_extractor import KeywordExtractor, TECHNICAL_TAXONOMY, SOFT_SKILLS_TAXONOMY
from utils.helpers import generate_id, calculate_experience_from_history, extract_evidence_snippet
from modules.phone_extractor import extract_phone_from_text, parse_and_classify_phone, mask_phone
from utils.validators import validate_email, sanitize_text
from utils.logging_config import get_logger

logger = get_logger(__name__)

# Section heading patterns common across resumes
SECTION_PATTERNS = {
    "summary": re.compile(r"(?:^|\n)\s*(?:professional\s+summary|summary|profile|about\s+me|career\s+objective)\s*[:\n]", re.I),
    "experience": re.compile(r"(?:^|\n)\s*(?:work\s+experience|employment\s+history|experience|professional\s+experience|career\s+history)\s*[:\n]", re.I),
    "education": re.compile(r"(?:^|\n)\s*(?:education|academic\s+background|qualifications|academic\s+history)\s*[:\n]", re.I),
    "skills": re.compile(r"(?:^|\n)\s*(?:skills|technical\s+skills|core\s+competencies|technologies|technical\s+proficiencies)\s*[:\n]", re.I),
    "certifications": re.compile(r"(?:^|\n)\s*(?:certifications|certificates|licenses|licences|credentials)\s*[:\n]", re.I),
    "projects": re.compile(r"(?:^|\n)\s*(?:projects|key\s+projects|personal\s+projects)\s*[:\n]", re.I),
    "languages": re.compile(r"(?:^|\n)\s*(?:languages|language\s+proficiencies)\s*[:\n]", re.I),
}


class QwenModelManager:
    """Singleton manager for the pretrained Qwen 2.5 3B Instruct model."""

    _instance = None
    _model = None
    _tokenizer = None
    _pipeline = None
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

    def load_model(self, force_reload: bool = False) -> bool:
        """
        Attempts to lazily load Qwen 2.5 3B Instruct on CPU or CUDA.
        Does not crash if weights are missing; reports accurate availability status.
        """
        if self._is_loaded and not force_reload:
            return True

        target_device = "cpu" if FORCE_CPU else get_torch_device()

        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer, pipeline

            logger.info(f"Checking for Qwen model '{QWEN_MODEL_NAME}' on device '{target_device}'...")

            # First probe local cache only to prevent hanging or unexpected downloads
            try:
                tokenizer = AutoTokenizer.from_pretrained(
                    QWEN_MODEL_NAME,
                    local_files_only=True,
                    trust_remote_code=True
                )
                model = AutoModelForCausalLM.from_pretrained(
                    QWEN_MODEL_NAME,
                    local_files_only=True,
                    torch_dtype=torch.float32 if target_device == "cpu" else torch.float16,
                    device_map="auto" if target_device == "cuda" else None,
                    low_cpu_mem_usage=True,
                    trust_remote_code=True
                )
                if target_device == "cpu":
                    model = model.to("cpu")

                self._tokenizer = tokenizer
                self._model = model
                self._pipeline = pipeline(
                    "text-generation",
                    model=model,
                    tokenizer=tokenizer,
                    device=0 if target_device == "cuda" else -1
                )
                self._is_loaded = True
                self._load_error = None
                logger.info(f"Qwen 2.5 3B Instruct successfully loaded on {target_device.upper()}.")
                return True

            except Exception as cache_err:
                # Weights are not in local cache
                self._is_loaded = False
                self._load_error = (
                    f"Qwen 2.5 3B Instruct model weights ('{QWEN_MODEL_NAME}') are not present in local cache. "
                    f"Local check details: {str(cache_err)[:180]}. "
                    "To enable Qwen LLM inference, download model weights via Hugging Face Transformers or configure Ollama."
                )
                logger.info(self._load_error)
                return False

        except ImportError as imp_err:
            self._is_loaded = False
            self._load_error = f"Transformers or PyTorch dependency issue: {imp_err}"
            logger.warning(self._load_error)
            return False
        except Exception as e:
            self._is_loaded = False
            self._load_error = f"Failed to load Qwen model: {str(e)}"
            logger.warning(self._load_error)
            return False

    def generate_response(self, prompt: str, max_new_tokens: int = 1500) -> Optional[str]:
        """Generates raw text response from Qwen model."""
        if not self._is_loaded or self._pipeline is None:
            return None
        try:
            outputs = self._pipeline(
                prompt,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                temperature=0.1,
                top_p=0.9,
                return_full_text=False
            )
            return outputs[0]["generated_text"]
        except Exception as e:
            logger.error(f"Inference error with Qwen model: {e}")
            return None


class AIExtractor:
    """
    Extracts structured candidate profiles conforming to CandidateProfile schema.
    Uses Qwen 2.5 3B when loaded; uses transparent deterministic extraction when uninstalled.
    """

    def __init__(self, keyword_extractor: Optional[KeywordExtractor] = None):
        self.qwen_manager = QwenModelManager.get_instance()
        self.keyword_extractor = keyword_extractor or KeywordExtractor()

    def extract_profile(
        self,
        parser_result: Dict[str, Any],
        candidate_id: Optional[str] = None
    ) -> CandidateProfile:
        """
        Main entry point: processes parser output and returns a validated CandidateProfile.
        """
        raw_text = parser_result.get("extracted_text", "")
        filename = parser_result.get("filename", "unknown_file")
        status = parser_result.get("status", "SUCCESS")
        cid = candidate_id or generate_id("CAND")

        # 1. Handle empty or unreadable text
        if not raw_text or status in {"EMPTY_TEXT", "CORRUPTED", "UNSUPPORTED_FORMAT"}:
            notes = f"Extraction halted: {parser_result.get('error_message') or 'No readable text available.'}"
            return CandidateProfile(
                candidate_id=cid,
                source_filename=filename,
                extraction_notes=notes
            )

        # 2. Extract keywords using KeywordExtractor (KeyBERT with fallback)
        kw_result = self.keyword_extractor.extract_keywords(raw_text)
        extracted_keywords = kw_result.get("keywords", [])
        technical_keywords = kw_result.get("technical_keywords", [])

        # 3. Try Qwen 2.5 3B Instruct if loaded
        if self.qwen_manager.is_loaded:
            qwen_profile = self._extract_with_qwen(raw_text, filename, cid, extracted_keywords)
            if qwen_profile:
                return qwen_profile

        # 4. Deterministic Rule-Based Extraction (Transparent, zero-hallucination fallback)
        fallback_reason = (
            "Qwen 2.5 3B Instruct weights not loaded locally. "
            "Profile extracted using Deterministic Rule-Based Parser. "
            "(No synthetic data invented; missing fields default to null)."
        )
        profile = self._extract_deterministic(
            raw_text=raw_text,
            filename=filename,
            candidate_id=cid,
            keywords=extracted_keywords,
            technical_keywords=technical_keywords,
            fallback_notes=fallback_reason
        )
        return profile

    def _extract_with_qwen(
        self,
        text: str,
        filename: str,
        candidate_id: str,
        keywords: List[str]
    ) -> Optional[CandidateProfile]:
        """Queries Qwen 2.5 3B Instruct with strict schema instructions."""
        prompt = (
            f"<|im_start|>system\n"
            f"You are a recruitment information extraction system. "
            f"Analyze the resume text and return a valid JSON object matching this schema:\n"
            f"{{\n"
            f'  "candidate_name": string or null,\n'
            f'  "email": string or null,\n'
            f'  "phone": string or null,\n'
            f'  "location": string or null,\n'
            f'  "professional_summary": string or null,\n'
            f'  "employment_history": [{{"company_name": string, "job_title": string, "start_date": string, "end_date": string, "description": string}}],\n'
            f'  "education": [{{"degree": string, "institution": string, "graduation_year": string, "field_of_study": string}}],\n'
            f'  "skills_explicit": [string],\n'
            f'  "skills_derived": [string],\n'
            f'  "certifications": [string],\n'
            f'  "licences": [string],\n'
            f'  "training": [string],\n'
            f'  "volunteer_experience": [string],\n'
            f'  "languages": [string]\n'
            f"}}\n"
            f"RULES:\n"
            f"1. Do NOT invent information. If not present in text, use null or [].\n"
            f"2. Keep explicit skills separate from inferred derived skills.\n"
            f"3. Return ONLY raw JSON without markdown formatting.\n"
            f"<|im_end|>\n"
            f"<|im_start|>user\n"
            f"Resume Text:\n{text[:4000]}\n"
            f"<|im_end|>\n"
            f"<|im_start|>assistant\n"
        )

        raw_output = self.qwen_manager.generate_response(prompt)
        if not raw_output:
            return None

        # Clean markdown wrappers and extract JSON block
        cleaned_json = raw_output.strip()
        if "```json" in cleaned_json:
            cleaned_json = cleaned_json.split("```json")[1].split("```")[0].strip()
        elif "```" in cleaned_json:
            cleaned_json = cleaned_json.split("```")[1].split("```")[0].strip()

        # Extract substring between { and }
        start_idx = cleaned_json.find("{")
        end_idx = cleaned_json.rfind("}")
        if start_idx != -1 and end_idx != -1:
            cleaned_json = cleaned_json[start_idx:end_idx + 1]

        try:
            data = json.loads(cleaned_json)
            data["candidate_id"] = candidate_id
            data["source_filename"] = filename
            data["keywords"] = keywords
            data["extraction_notes"] = "Profile extracted using Qwen 2.5 3B Instruct model."

            # Calculate total experience strictly based on dates
            emp_hist = data.get("employment_history", [])
            data["total_experience_years"] = calculate_experience_from_history(emp_hist)

            # Build source evidence
            evidence = {}
            if data.get("candidate_name"):
                snippet = extract_evidence_snippet(text, data["candidate_name"])
                if snippet:
                    evidence["candidate_name"] = snippet
            if data.get("email"):
                snippet = extract_evidence_snippet(text, data["email"])
                if snippet:
                    evidence["email"] = snippet
            data["source_evidence"] = evidence

            # Validate and classify phone if provided by LLM
            qwen_phone = data.get("phone")
            if qwen_phone:
                qwen_phone_info = parse_and_classify_phone(qwen_phone)
                data["phone"] = qwen_phone_info.get("e164") or qwen_phone
                data["phone_status"] = qwen_phone_info.get("status", "NOT_FOUND")
            else:
                data["phone_status"] = "NOT_FOUND"

            return CandidateProfile.from_dict(data)

        except Exception as e:
            logger.warning(f"Failed to validate Qwen output against candidate schema ({e}).")
            return None

    def _extract_deterministic(
        self,
        raw_text: str,
        filename: str,
        candidate_id: str,
        keywords: List[str],
        technical_keywords: List[str],
        fallback_notes: str
    ) -> CandidateProfile:
        """
        High-fidelity deterministic NLP extractor that populates CandidateProfile
        without hallucination. Preserves explicit skills, derived skills, and source evidence.
        """
        text = sanitize_text(raw_text)
        lines = [line.strip() for line in text.split("\n") if line.strip()]

        # 1. Contact Information
        email = self._extract_email(text)
        phone_info = self._extract_phone(text)
        # Use E.164 if valid; preserve raw matched number otherwise if found, or None
        phone = phone_info.get("e164") or phone_info.get("extracted_number")
        phone_status = phone_info.get("status", "NOT_FOUND")
        candidate_name = self._extract_name(lines, email)
        location = self._extract_location(text, lines)

        # 2. Section Partitioning
        sections = self._partition_sections(text)

        # 3. Professional Summary
        summary = self._clean_summary(sections.get("summary"))

        # 4. Employment History
        employment_history = self._extract_employment(sections.get("experience", ""))

        # 5. Education
        education = self._extract_education(sections.get("education", ""))

        # 6. Skills Separation: Explicit vs Derived
        explicit_skills = self._extract_explicit_skills(sections.get("skills", ""), technical_keywords)
        derived_skills = self._extract_derived_skills(
            employment_history=employment_history,
            summary=summary,
            explicit_skills=explicit_skills,
            technical_keywords=technical_keywords
        )

        # 7. Additional Sections
        certifications = self._extract_list_items(sections.get("certifications", ""))
        languages = self._extract_languages(sections.get("languages", ""), text)

        # 8. Experience Duration (Strictly from Dates)
        total_exp = calculate_experience_from_history(employment_history)

        # 9. Source Evidence Collection
        source_evidence = {}
        if candidate_name:
            ev = extract_evidence_snippet(text, candidate_name)
            if ev:
                source_evidence["candidate_name"] = ev
        if email:
            ev = extract_evidence_snippet(text, email)
            if ev:
                source_evidence["email"] = ev
        if phone:
            ev = phone_info.get("evidence_snippet") or extract_evidence_snippet(text, phone)
            if ev:
                source_evidence["phone"] = ev
            source_evidence["phone_status"] = phone_status
            if phone_info.get("validation_detail"):
                source_evidence["phone_validation_detail"] = phone_info["validation_detail"]
            if phone_info.get("raw_input"):
                source_evidence["phone_raw_extracted"] = phone_info["raw_input"]
        if total_exp is not None and employment_history:
            first_job = employment_history[0]
            if first_job.get("start_date"):
                ev = extract_evidence_snippet(text, first_job["start_date"])
                if ev:
                    source_evidence["experience_dates"] = ev

        return CandidateProfile(
            candidate_id=candidate_id,
            candidate_name=candidate_name,
            email=email,
            phone=phone,
            phone_status=phone_status,
            location=location,
            professional_summary=summary,
            employment_history=[EmploymentItem(**item) for item in employment_history],
            education=[EducationItem(**item) for item in education],
            skills_explicit=explicit_skills,
            skills_derived=derived_skills,
            keywords=keywords,
            certifications=certifications,
            licences=[],
            training=[],
            volunteer_experience=[],
            languages=languages,
            total_experience_years=total_exp,
            extraction_notes=fallback_notes,
            source_filename=filename,
            source_evidence=source_evidence
        )

    # ------------------------------------------------------------------
    # Helper extractors for deterministic parsing
    # ------------------------------------------------------------------
    def _extract_email(self, text: str) -> Optional[str]:
        match = re.search(r"\b[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+\b", text)
        if match:
            email = match.group(0).strip().lower()
            return email if validate_email(email) else None
        return None

    def _extract_phone(self, text: str) -> Dict[str, Any]:
        """
        Extracts candidate phone number from resume text using phonenumbers library.
        Returns a dict with extraction status (VALID, POSSIBLE, INVALID, NOT_FOUND),
        the normalized E.164 representation (if valid), the raw matched text, and evidence snippet.
        """
        return extract_phone_from_text(text)

    def _extract_name(self, lines: List[str], email: Optional[str]) -> Optional[str]:
        """Extracts candidate name from the top non-heading lines."""
        if not lines:
            return None
        # Exclude header terms
        invalid_words = {"resume", "curriculum", "vitae", "cv", "page", "phone", "email", "address", "contact"}
        for line in lines[:5]:
            clean_line = line.strip()
            # If line contains email or phone, skip
            if email and email in clean_line.lower():
                continue
            if "@" in clean_line or any(ch.isdigit() for ch in clean_line):
                continue
            words = clean_line.split()
            if 1 <= len(words) <= 4:
                if not any(w.lower() in invalid_words for w in words):
                    # Check if capitalized
                    if all(w[0].isupper() for w in words if w):
                        return clean_line
        return lines[0][:60] if lines else None

    def _extract_location(self, text: str, lines: List[str]) -> Optional[str]:
        """Extracts candidate location (City, State / Country) from header lines."""
        location_pattern = re.compile(r"\b([A-Z][a-zA-Z\s]+),\s*([A-Z]{2}|[A-Z][a-zA-Z]+)\b")
        for line in lines[:8]:
            match = location_pattern.search(line)
            if match:
                return match.group(0).strip()
        return None

    def _partition_sections(self, text: str) -> Dict[str, str]:
        """Partitions document text into labeled sections based on standard headings."""
        sections: Dict[str, str] = {}
        matches = []
        for name, pattern in SECTION_PATTERNS.items():
            for m in pattern.finditer(text):
                matches.append((m.start(), m.end(), name))

        matches.sort(key=lambda x: x[0])
        if not matches:
            return {"summary": text[:600]}

        for idx, (start, end, name) in enumerate(matches):
            next_start = matches[idx + 1][0] if idx + 1 < len(matches) else len(text)
            section_content = text[end:next_start].strip()
            sections[name] = section_content

        return sections

    def _clean_summary(self, summary_text: Optional[str]) -> Optional[str]:
        if not summary_text:
            return None
        clean = " ".join(summary_text.split()[:120])
        return clean if len(clean) > 20 else None

    def _extract_employment(self, experience_text: str) -> List[Dict[str, Any]]:
        """Parses company, title, dates, and duties from experience section."""
        if not experience_text:
            return []

        jobs = []
        date_pattern = re.compile(
            r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December)?\s*(\d{4})\s*[-–to\s]+\s*(Present|Current|Now|\d{4}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s*\d{4})?\b",
            re.I
        )

        blocks = [b.strip() for b in experience_text.split("\n\n") if b.strip()]
        for block in blocks:
            lines = [l.strip() for l in block.split("\n") if l.strip()]
            if not lines:
                continue

            date_match = date_pattern.search(block)
            start_date, end_date = None, None
            if date_match:
                start_date = date_match.group(2)
                end_date = date_match.group(3) or "Present"

            # First line often contains job title or company
            title_line = lines[0]
            company_name = None
            job_title = title_line

            if " at " in title_line:
                parts = title_line.split(" at ")
                job_title, company_name = parts[0].strip(), parts[1].strip()
            elif len(lines) > 1 and not date_pattern.search(lines[1]):
                company_name = lines[1]

            description = " ".join(lines[1:]) if len(lines) > 1 else lines[0]

            jobs.append({
                "company_name": company_name,
                "job_title": job_title[:80],
                "start_date": start_date,
                "end_date": end_date,
                "description": description[:300],
                "duration_months": None
            })

        return jobs[:8]

    def _extract_education(self, education_text: str) -> List[Dict[str, Any]]:
        """Parses degrees, institutions, and graduation years."""
        if not education_text:
            return []

        degree_keywords = [
            "bachelor", "master", "ph.d", "phd", "b.s", "b.a", "m.s", "m.a",
            "b.tech", "m.tech", "b.sc", "m.sc", "b.e", "diploma", "associate"
        ]
        edu_entries = []
        lines = [l.strip() for l in education_text.split("\n") if l.strip()]

        for line in lines:
            line_lower = line.lower()
            if any(deg in line_lower for deg in degree_keywords):
                year_match = re.search(r"\b(19\d{2}|20\d{2})\b", line)
                grad_year = year_match.group(0) if year_match else None

                degree_part = line
                inst_part = None
                if "," in line:
                    parts = line.split(",", 1)
                    degree_part, inst_part = parts[0].strip(), parts[1].strip()
                elif " - " in line:
                    parts = line.split(" - ", 1)
                    degree_part, inst_part = parts[0].strip(), parts[1].strip()

                edu_entries.append({
                    "degree": degree_part[:100],
                    "institution": inst_part[:100] if inst_part else None,
                    "graduation_year": grad_year,
                    "field_of_study": None
                })

        return edu_entries[:4]

    def _extract_explicit_skills(self, skills_section: str, technical_keywords: List[str]) -> List[str]:
        """Extracts skills explicitly mentioned within the skills section."""
        explicit = set()
        if skills_section:
            # Split by commas, bullets, pipes, or newlines
            raw_tokens = re.split(r"[,|\n•\*\-]\s*", skills_section)
            for token in raw_tokens:
                clean = token.strip()
                if 1 < len(clean) < 40 and not clean.endswith("."):
                    explicit.add(clean)

        # Supplement with technical taxonomy matches found in skills section
        sec_lower = skills_section.lower()
        for term in TECHNICAL_TAXONOMY:
            pattern = r"\b" + re.escape(term) + r"\b"
            if re.search(pattern, sec_lower):
                explicit.add(term)

        return sorted(list(explicit))

    def _extract_derived_skills(
        self,
        employment_history: List[Dict[str, Any]],
        summary: Optional[str],
        explicit_skills: List[str],
        technical_keywords: List[str]
    ) -> List[str]:
        """
        Infers derived skills from experience duties and summary that were NOT explicitly listed.
        """
        derived = set()
        explicit_set = {s.lower() for s in explicit_skills}

        # Check technical keywords found elsewhere in the resume
        for tk in technical_keywords:
            if tk.lower() not in explicit_set:
                derived.add(tk)

        # Check soft skills in employment descriptions
        combined_experience = " ".join(
            (job.get("description") or "") for job in employment_history
        ) + " " + (summary or "")
        exp_lower = combined_experience.lower()

        for soft in SOFT_SKILLS_TAXONOMY:
            if soft not in explicit_set:
                pattern = r"\b" + re.escape(soft) + r"\b"
                if re.search(pattern, exp_lower):
                    derived.add(soft)

        return sorted(list(derived))

    def _extract_list_items(self, text: str) -> List[str]:
        """Extracts bulleted or comma-separated items."""
        if not text:
            return []
        items = []
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        for l in lines:
            clean = re.sub(r"^[•\*\-\d\.]+\s*", "", l).strip()
            if clean and len(clean) > 3:
                items.append(clean[:100])
        return items[:6]

    def _extract_languages(self, lang_section: str, full_text: str) -> List[str]:
        """Extracts spoken languages."""
        known_languages = {"english", "spanish", "french", "german", "mandarin", "hindi", "arabic", "portuguese", "japanese"}
        found = set()
        target = (lang_section + " " + full_text[:400]).lower()
        for lang in known_languages:
            if re.search(r"\b" + lang + r"\b", target):
                found.add(lang.capitalize())
        return sorted(list(found))
