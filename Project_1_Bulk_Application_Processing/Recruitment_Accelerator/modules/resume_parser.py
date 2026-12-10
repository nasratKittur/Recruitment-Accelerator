"""
Resume Parser Module for Multi-Format Candidate Resumes.
Extracts clean text from PDF (PyMuPDF), DOCX (python-docx), and Images/Scanned PDFs (via OCRProcessor).
Provides unified error handling, validation, and scanned-document detection.
"""

import io
import os
import re
import hashlib
from pathlib import Path
from typing import Union, Dict, Any, Optional, List, Tuple, Set
import fitz  # PyMuPDF
import docx

from modules.ocr_processor import OCRProcessor
from utils.validators import (
    validate_file_upload, sanitize_text, normalize_email, normalize_phone, normalize_phone_validated, phones_match
)
from utils.logging_config import get_logger

logger = get_logger(__name__)

# Minimum characters expected from a digital PDF before considering it scanned
SCANNED_PDF_CHAR_THRESHOLD = 50


class ResumeParser:
    """Multi-format resume text parser with automatic scanned PDF detection."""

    def __init__(self, ocr_processor: Optional[OCRProcessor] = None):
        self.ocr_processor = ocr_processor or OCRProcessor()

    def parse(
        self,
        file_input: Union[str, Path, bytes, io.BytesIO],
        filename: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Unified entry point to parse a resume from a file path or in-memory bytes.
        Returns a standardized dictionary with extraction details.
        """
        # Determine filename and raw bytes
        if isinstance(file_input, (str, Path)):
            path_obj = Path(file_input)
            filename = filename or path_obj.name
            try:
                with open(path_obj, "rb") as f:
                    file_bytes = f.read()
            except Exception as e:
                return self._build_result(
                    filename=filename,
                    file_type="unknown",
                    extracted_text="",
                    method="FAILED",
                    status="CORRUPTED",
                    error_message=f"Cannot read file from disk: {str(e)}"
                )
        elif isinstance(file_input, io.BytesIO):
            filename = filename or "uploaded_file"
            file_bytes = file_input.getvalue()
        elif isinstance(file_input, bytes):
            filename = filename or "uploaded_file"
            file_bytes = file_input
        else:
            return self._build_result(
                filename=str(filename or "unknown"),
                file_type="unknown",
                extracted_text="",
                method="FAILED",
                status="FAILED",
                error_message=f"Unsupported file input type: {type(file_input)}"
            )

        # 1. Validate file extension and size
        is_valid, validation_error = validate_file_upload(filename, len(file_bytes))
        if not is_valid:
            status = "EMPTY_TEXT" if "empty" in (validation_error or "").lower() else "UNSUPPORTED_FORMAT"
            return self._build_result(
                filename=filename,
                file_type=self._get_extension(filename),
                extracted_text="",
                method="VALIDATION",
                status=status,
                error_message=validation_error
            )

        file_ext = self._get_extension(filename)

        # 2. Dispatch to specific format parser
        try:
            if file_ext == "pdf":
                return self._parse_pdf(file_bytes, filename)
            elif file_ext == "docx":
                return self._parse_docx(file_bytes, filename)
            elif file_ext in {"jpg", "jpeg", "png"}:
                return self._parse_image(file_bytes, filename, file_ext)
            else:
                return self._build_result(
                    filename=filename,
                    file_type=file_ext,
                    extracted_text="",
                    method="DISPATCH",
                    status="UNSUPPORTED_FORMAT",
                    error_message=f"File extension '.{file_ext}' is not supported."
                )
        except Exception as e:
            logger.error(f"Unexpected exception parsing '{filename}': {e}", exc_info=True)
            return self._build_result(
                filename=filename,
                file_type=file_ext,
                extracted_text="",
                method="FAILED",
                status="CORRUPTED",
                error_message=f"File processing error: {str(e)}"
            )

    def _parse_pdf(self, file_bytes: bytes, filename: str) -> Dict[str, Any]:
        """Parses PDF using PyMuPDF; falls back to OCR if scanned or image-based."""
        try:
            doc = fitz.open(stream=file_bytes, filetype="pdf")
        except Exception as e:
            logger.warning(f"Failed to open PDF '{filename}': {e}")
            return self._build_result(
                filename=filename,
                file_type="pdf",
                extracted_text="",
                method="PYMUPDF",
                status="CORRUPTED",
                error_message=f"Corrupted or invalid PDF format: {str(e)}"
            )

        page_count = len(doc)
        if page_count == 0:
            doc.close()
            return self._build_result(
                filename=filename,
                file_type="pdf",
                extracted_text="",
                method="PYMUPDF",
                status="EMPTY_TEXT",
                page_count=0,
                error_message="PDF contains 0 pages."
            )

        extracted_pages = []
        for i in range(page_count):
            try:
                page = doc.load_page(i)
                text = page.get_text() or ""
                extracted_pages.append(text.strip())
            except Exception as e:
                logger.warning(f"Error reading page {i+1} in '{filename}': {e}")

        doc.close()

        full_text = "\n\n".join(filter(None, extracted_pages)).strip()
        cleaned_text = sanitize_text(full_text)

        # Check if text is sparse or empty (Scanned PDF detection)
        if len(cleaned_text) < SCANNED_PDF_CHAR_THRESHOLD:
            logger.info(
                f"PDF '{filename}' yielded only {len(cleaned_text)} characters across {page_count} pages. "
                "Classifying as scanned document and routing to OCR processor."
            )
            ocr_res = self.ocr_processor.extract_text_from_scanned_pdf(file_bytes, filename=filename)
            
            # If OCR succeeded
            if ocr_res.get("status") == "SUCCESS":
                return self._build_result(
                    filename=filename,
                    file_type="pdf",
                    extracted_text=sanitize_text(ocr_res["extracted_text"]),
                    method="OCR_SCANNED_PDF",
                    status="SUCCESS",
                    page_count=page_count,
                    error_message=None
                )
            else:
                # Retain OCR status (e.g. OCR_UNAVAILABLE or EMPTY_TEXT) with clear error message
                return self._build_result(
                    filename=filename,
                    file_type="pdf",
                    extracted_text=cleaned_text,
                    method="OCR_SCANNED_PDF",
                    status=ocr_res.get("status", "EMPTY_TEXT"),
                    page_count=page_count,
                    error_message=ocr_res.get("error_message") or "Document appears scanned, but OCR did not detect readable text."
                )

        return self._build_result(
            filename=filename,
            file_type="pdf",
            extracted_text=cleaned_text,
            method="PYMUPDF",
            status="SUCCESS",
            page_count=page_count,
            error_message=None
        )

    def _parse_docx(self, file_bytes: bytes, filename: str) -> Dict[str, Any]:
        """Parses Word document (.docx) using python-docx."""
        try:
            doc = docx.Document(io.BytesIO(file_bytes))
        except Exception as e:
            logger.warning(f"Failed to read DOCX '{filename}': {e}")
            return self._build_result(
                filename=filename,
                file_type="docx",
                extracted_text="",
                method="PYTHON_DOCX",
                status="CORRUPTED",
                error_message=f"Corrupted or invalid DOCX file: {str(e)}"
            )

        text_parts = []
        # Paragraphs
        for p in doc.paragraphs:
            if p.text and p.text.strip():
                text_parts.append(p.text.strip())

        # Tables (often used for skills, dates, and experience in resumes)
        for table in doc.tables:
            for row in table.rows:
                row_cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_cells:
                    text_parts.append(" | ".join(row_cells))

        full_text = "\n\n".join(text_parts).strip()
        cleaned_text = sanitize_text(full_text)

        if not cleaned_text:
            return self._build_result(
                filename=filename,
                file_type="docx",
                extracted_text="",
                method="PYTHON_DOCX",
                status="EMPTY_TEXT",
                page_count=1,
                error_message="Word document contains no readable text."
            )

        return self._build_result(
            filename=filename,
            file_type="docx",
            extracted_text=cleaned_text,
            method="PYTHON_DOCX",
            status="SUCCESS",
            page_count=1,
            error_message=None
        )

    def _parse_image(self, file_bytes: bytes, filename: str, file_ext: str) -> Dict[str, Any]:
        """Parses image formats (.jpg, .jpeg, .png) via OCR processor."""
        ocr_res = self.ocr_processor.extract_text_from_image(file_bytes, filename=filename)
        return self._build_result(
            filename=filename,
            file_type=file_ext,
            extracted_text=sanitize_text(ocr_res.get("extracted_text", "")),
            method=ocr_res.get("extraction_method", "OCR_IMAGE"),
            status=ocr_res.get("status", "FAILED"),
            page_count=1,
            error_message=ocr_res.get("error_message")
        )

    def _get_extension(self, filename: str) -> str:
        """Helper to extract normalized file extension."""
        return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    def _build_result(
        self,
        filename: str,
        file_type: str,
        extracted_text: str,
        method: str,
        status: str,
        page_count: int = 0,
        error_message: Optional[str] = None
    ) -> Dict[str, Any]:
        """Builds a standardized, consistent result payload."""
        words = len(extracted_text.split()) if extracted_text else 0
        chars = len(extracted_text) if extracted_text else 0
        return {
            "filename": filename,
            "file_type": file_type,
            "extracted_text": extracted_text,
            "extraction_method": method,
            "status": status,
            "page_count": page_count,
            "character_count": chars,
            "word_count": words,
            "error_message": error_message,
        }


class BatchResumeProcessor:
    """
    Coordinates multi-file resume validation, parsing, profile extraction,
    keyword extraction, duplicate detection, database storage, and batch summary generation.
    Provides complete failure isolation so that corrupted or invalid files do not halt batch processing.
    """

    def __init__(
        self,
        parser: Optional[ResumeParser] = None,
        ai_extractor: Optional[Any] = None,
        keyword_extractor: Optional[Any] = None,
        db: Optional[Any] = None
    ):
        self.parser = parser or ResumeParser()

        if ai_extractor is None:
            from modules.ai_extractor import AIExtractor
            self.ai_extractor = AIExtractor(keyword_extractor=keyword_extractor)
        else:
            self.ai_extractor = ai_extractor

        if keyword_extractor is None:
            from modules.keyword_extractor import KeywordExtractor
            self.keyword_extractor = KeywordExtractor()
        else:
            self.keyword_extractor = keyword_extractor

        self.db = db

    def process_batch(
        self,
        files: List[Any],
        auto_save: bool = False
    ) -> Dict[str, Any]:
        """
        Processes a collection of uploaded resume files independently.

        Args:
            files: List of file representations (Streamlit UploadedFile, (filename, bytes) tuples,
                   dicts with filename/bytes, or file paths).
            auto_save: When True and self.db is configured, automatically persists valid,
                       non-duplicate profiles into the candidate database.

        Returns:
            Dict containing:
                "summary": {
                    "total_files": int,
                    "successful": int,
                    "skipped": int,
                    "failed": int,
                    "duplicates_detected": int
                },
                "results": List[Dict[str, Any]] (per-file details)
        """
        results: List[Dict[str, Any]] = []
        seen_hashes_in_batch: Dict[str, str] = {}
        seen_filenames_in_batch: Set[str] = set()
        seen_emails_in_batch: Dict[str, str] = {}
        seen_phones_in_batch: Dict[str, str] = {}
        seen_names_in_batch: Dict[str, str] = {}
        seen_texts_in_batch: Dict[str, str] = {}

        successful_count = 0
        skipped_count = 0
        failed_count = 0
        duplicates_count = 0
        needs_review_count = 0

        for file_item in files:
            fname, fbytes = self._extract_file_payload(file_item)

            # Compute SHA-256 hash for exact file content identification
            fhash = hashlib.sha256(fbytes).hexdigest() if fbytes else ""

            item_res: Dict[str, Any] = {
                "filename": fname,
                "file_hash": fhash,
                "status": "FAILED",
                "candidate_name": None,
                "candidate_id": None,
                "existing_candidate_id": None,
                "existing_candidate_name": None,
                "duplicate_reason": None,
                "needs_review": False,
                "email": None,
                "phone": None,
                "location": None,
                "extraction_method": "NONE",
                "skills_explicit": [],
                "skills_derived": [],
                "keywords": [],
                "keyword_data": {},
                "error_message": None,
                "saved_to_db": False,
                "profile_dict": None
            }

            try:
                # 1. Exact file content duplicate check within batch (SHA-256)
                # NOTE: We only register a hash AFTER successful parsing (see step 11).
                # Corrupted/invalid files share content hashes but must each be FAILED
                # independently — do NOT skip them as DUPLICATE before validation.
                if fhash and fhash in seen_hashes_in_batch:
                    item_res["status"] = "DUPLICATE"
                    item_res["extraction_method"] = "EXACT_HASH_CHECK"
                    item_res["duplicate_reason"] = (
                        f"Duplicate file: exact duplicate file content matches '{seen_hashes_in_batch[fhash]}' "
                        f"within this upload batch (SHA-256: {fhash[:12]}...)."
                    )
                    item_res["error_message"] = item_res["duplicate_reason"]
                    duplicates_count += 1
                    skipped_count += 1
                    results.append(item_res)
                    continue
                # Hash is registered below (step 11) only after successful extraction.

                # 2. In-batch duplicate filename check
                fname_lower = (fname or "").strip().lower()
                if fname_lower in seen_filenames_in_batch:
                    item_res["status"] = "DUPLICATE"
                    item_res["extraction_method"] = "DUPLICATE_CHECK"
                    item_res["duplicate_reason"] = f"Duplicate file '{fname}' detected within the current upload batch."
                    item_res["error_message"] = item_res["duplicate_reason"]
                    duplicates_count += 1
                    skipped_count += 1
                    results.append(item_res)
                    continue
                seen_filenames_in_batch.add(fname_lower)

                # 3. File size and extension validation
                is_valid, val_err = validate_file_upload(fname, len(fbytes))
                if not is_valid:
                    item_res["status"] = "FAILED"
                    item_res["extraction_method"] = "VALIDATION"
                    item_res["error_message"] = val_err
                    failed_count += 1
                    results.append(item_res)
                    continue

                # 4. Parse resume text
                parse_res = self.parser.parse(fbytes, filename=fname)
                parse_status = parse_res.get("status")
                item_res["extraction_method"] = parse_res.get("extraction_method", "UNKNOWN")

                if parse_status == "OCR_UNAVAILABLE":
                    item_res["status"] = "SKIPPED"
                    item_res["error_message"] = (
                        parse_res.get("error_message") or
                        "Document appears scanned or image-based, but Tesseract OCR is not installed."
                    )
                    skipped_count += 1
                    results.append(item_res)
                    continue

                if parse_status in {"EMPTY_TEXT", "CORRUPTED", "UNSUPPORTED_FORMAT"}:
                    item_res["status"] = "FAILED"
                    item_res["error_message"] = parse_res.get("error_message") or f"Text extraction failed ({parse_status})."
                    failed_count += 1
                    results.append(item_res)
                    continue

                # 5. Extract structured CandidateProfile & Keywords
                raw_text = parse_res.get("extracted_text", "")
                profile = self.ai_extractor.extract_profile(parse_res)
                profile_dict = profile.to_dict()

                keyword_data = self.keyword_extractor.extract_keywords(raw_text)
                profile_dict["_keyword_data"] = keyword_data
                profile_dict["_extraction_method"] = parse_res.get("extraction_method", "")
                profile_dict["file_hash"] = fhash
                profile_dict["source_evidence"] = {
                    "file_hash": fhash,
                    "file_size": len(fbytes),
                    "extraction_method": parse_res.get("extraction_method", ""),
                    "page_count": parse_res.get("page_count", 1)
                }

                cand_name = profile_dict.get("candidate_name")
                cand_email = profile_dict.get("email")
                cand_phone = profile_dict.get("phone")
                cand_id = profile_dict.get("candidate_id")

                item_res["candidate_name"] = cand_name
                item_res["candidate_id"] = cand_id
                item_res["email"] = cand_email
                item_res["phone"] = cand_phone
                item_res["location"] = profile_dict.get("location")
                item_res["skills_explicit"] = profile_dict.get("skills_explicit", [])
                item_res["skills_derived"] = profile_dict.get("skills_derived", [])
                item_res["keywords"] = profile_dict.get("keywords", []) or keyword_data.get("keywords", [])
                item_res["keyword_data"] = keyword_data
                item_res["profile_dict"] = profile_dict

                # 6. Normalized Email duplicate check within batch
                clean_email = normalize_email(cand_email)
                if clean_email and clean_email in seen_emails_in_batch:
                    item_res["status"] = "DUPLICATE"
                    item_res["duplicate_reason"] = (
                        f"Candidate email '{cand_email}' appears in multiple files within this upload batch "
                        f"(matches '{seen_emails_in_batch[clean_email]}')."
                    )
                    item_res["error_message"] = item_res["duplicate_reason"]
                    duplicates_count += 1
                    skipped_count += 1
                    results.append(item_res)
                    continue
                if clean_email:
                    seen_emails_in_batch[clean_email] = fname

                # 7. Normalized Phone duplicate check within batch (only on verified VALID numbers)
                norm_p = normalize_phone_validated(cand_phone)
                if norm_p and norm_p in seen_phones_in_batch:
                    item_res["status"] = "DUPLICATE"
                    item_res["duplicate_reason"] = (
                        f"Candidate phone number '{cand_phone}' appears in multiple files within this upload batch "
                        f"(matches '{seen_phones_in_batch[norm_p]}')."
                    )
                    item_res["error_message"] = item_res["duplicate_reason"]
                    duplicates_count += 1
                    skipped_count += 1
                    results.append(item_res)
                    continue
                if norm_p:
                    seen_phones_in_batch[norm_p] = fname

                # 8. Database Duplicate & Warning Check (Priority: Hash -> Email -> Phone -> Filename -> Name)
                if self.db is not None:
                    existing = self.db.find_existing_candidate(
                        email=cand_email,
                        filename=fname,
                        phone=cand_phone,
                        name=cand_name,
                        file_hash=fhash
                    )
                    if existing:
                        m_type = existing.get("_match_type")
                        ex_id = existing.get("id") or existing.get("candidate_id")
                        ex_name = existing.get("candidate_name") or existing.get("name") or "Existing Candidate"
                        item_res["existing_candidate_id"] = ex_id
                        item_res["existing_candidate_name"] = ex_name

                        if m_type in {"FILE_HASH", "EMAIL", "PHONE", "FILENAME"}:
                            item_res["status"] = "DUPLICATE"
                            item_res["duplicate_reason"] = existing.get("_match_reason") or (
                                f"Candidate already exists in database ({ex_name}, ID: {ex_id})."
                            )
                            item_res["error_message"] = item_res["duplicate_reason"]
                            duplicates_count += 1
                            skipped_count += 1
                            results.append(item_res)
                            continue
                        elif m_type == "NAME_WARNING":
                            # Name warning only: do NOT auto-merge or discard, flag for recruiter review
                            item_res["needs_review"] = True
                            item_res["status"] = "NEEDS_REVIEW"
                            item_res["duplicate_reason"] = existing.get("_match_reason")
                            item_res["error_message"] = item_res["duplicate_reason"]
                            needs_review_count += 1
                            skipped_count += 1
                            results.append(item_res)
                            continue

                # 9. In-batch Name Check (Warning only - Never auto-merge)
                if cand_name:
                    clean_name = cand_name.strip().lower()
                    if clean_name and len(clean_name) >= 3 and clean_name in seen_names_in_batch:
                        item_res["needs_review"] = True
                        item_res["status"] = "NEEDS_REVIEW"
                        item_res["duplicate_reason"] = (
                            f"Potential name match with file '{seen_names_in_batch[clean_name]}' within this batch. "
                            f"Contact details differ; review recommended."
                        )
                        item_res["error_message"] = item_res["duplicate_reason"]
                        needs_review_count += 1
                        skipped_count += 1
                        results.append(item_res)
                        continue
                    if clean_name and clean_name not in {"unknown", "candidate", "test candidate", "empty profile"}:
                        seen_names_in_batch[clean_name] = fname

                # 10. Optional Resume Content Similarity Check
                # Requires >=20 shared unique words to prevent false positives
                # from template-similar resumes (same scaffold structure).
                if raw_text and len(raw_text) > 150:
                    for prev_fname, prev_text in seen_texts_in_batch.items():
                        # Fast token-level overlap comparison (4+ character words only)
                        w1 = set(re.findall(r"\b[a-zA-Z]{4,}\b", raw_text.lower()))
                        w2 = set(re.findall(r"\b[a-zA-Z]{4,}\b", prev_text.lower()))
                        shared = w1 & w2
                        if w1 and w2 and len(shared) >= 20:
                            jaccard = len(shared) / len(w1 | w2)
                            if jaccard >= 0.90:
                                item_res["needs_review"] = True
                                item_res["status"] = "NEEDS_REVIEW"
                                item_res["duplicate_reason"] = (
                                    f"High resume text similarity ({jaccard*100:.1f}%) with '{prev_fname}' in this batch. "
                                    f"Review recommended."
                                )
                                item_res["error_message"] = item_res["duplicate_reason"]
                                needs_review_count += 1
                                skipped_count += 1
                                break
                    if item_res.get("needs_review"):
                        results.append(item_res)
                        continue
                    seen_texts_in_batch[fname] = raw_text

                # 11. Mark successful extraction; register hash now (only valid files dedup)
                item_res["status"] = "SUCCESS"
                successful_count += 1
                if fhash:
                    seen_hashes_in_batch[fhash] = fname

                # 12. Optional automatic database persistence
                if auto_save and self.db is not None:
                    save_payload = {k: v for k, v in profile_dict.items() if not k.startswith("_")}
                    saved_cid = self.db.save_candidate(save_payload)
                    item_res["saved_to_db"] = True
                    item_res["candidate_id"] = saved_cid

                results.append(item_res)

            except Exception as e:
                logger.error(f"Unexpected error processing file '{fname}': {e}", exc_info=True)
                item_res["status"] = "FAILED"
                item_res["error_message"] = f"Unexpected processing error: {str(e)}"
                failed_count += 1
                results.append(item_res)

        summary = {
            "total_files": len(files),
            "successful": successful_count,
            "skipped": skipped_count,
            "failed": failed_count,
            "duplicates_detected": duplicates_count,
            "needs_review": needs_review_count
        }

        return {
            "summary": summary,
            "results": results
        }

    def _extract_file_payload(self, file_item: Any) -> Tuple[str, bytes]:
        """Extracts filename and content bytes from various supported file representations."""
        if hasattr(file_item, "name") and hasattr(file_item, "getvalue"):
            return file_item.name, file_item.getvalue()
        elif hasattr(file_item, "name") and hasattr(file_item, "read"):
            pos = file_item.tell() if hasattr(file_item, "tell") else None
            content = file_item.read()
            if pos is not None and hasattr(file_item, "seek"):
                file_item.seek(pos)
            return file_item.name, content
        elif isinstance(file_item, tuple) and len(file_item) == 2:
            fname = str(file_item[0])
            content = file_item[1] if isinstance(file_item[1], bytes) else bytes(file_item[1])
            return fname, content
        elif isinstance(file_item, dict):
            fname = file_item.get("filename") or file_item.get("name") or "unknown_file"
            content = file_item.get("content") or file_item.get("bytes") or b""
            return fname, content if isinstance(content, bytes) else bytes(content)
        elif isinstance(file_item, (str, Path)):
            path_obj = Path(file_item)
            with open(path_obj, "rb") as f:
                return path_obj.name, f.read()
        else:
            return "unknown_file", b""
