"""
OCR Processor Module for Scanned PDFs and Image Resumes.
Uses Pillow and pytesseract with multi-location Tesseract detection,
scanned PDF rasterization via PyMuPDF, and actionable fallback reporting.
"""

import os
import shutil
from pathlib import Path
from typing import Union, Optional, Dict, Any, List
from PIL import Image, ImageOps, ImageFilter
import io

from utils.logging_config import get_logger

logger = get_logger(__name__)

# Common Windows installation paths for Tesseract OCR
WINDOWS_TESSERACT_PATHS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
    os.path.expandvars(r"%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe"),
    os.path.expandvars(r"%USERPROFILE%\AppData\Local\Programs\Tesseract-OCR\tesseract.exe"),
]

TESSERACT_NOT_INSTALLED_MSG = (
    "Tesseract OCR executable was not detected on the system. "
    "To extract text from images or scanned PDFs: "
    "1. Download and install Tesseract OCR (e.g. from https://github.com/UB-Mannheim/tesseract/wiki). "
    "2. Add the installation folder to your Windows system PATH, or set TESSERACT_PATH in your .env file."
)


class OCRProcessor:
    """Handles optical character recognition for images and scanned documents."""

    def __init__(self, custom_tesseract_path: Optional[str] = None):
        self.tesseract_cmd: Optional[str] = None
        self.is_available: bool = False
        self._detect_tesseract(custom_tesseract_path)

    def _detect_tesseract(self, custom_path: Optional[str] = None):
        """Scans environment and common system paths to locate tesseract.exe."""
        try:
            import pytesseract
        except ImportError:
            logger.warning("pytesseract library is not installed.")
            self.is_available = False
            return

        # 1. Custom path from caller or environment variable
        env_path = os.getenv("TESSERACT_PATH")
        candidates = []
        if custom_path:
            candidates.append(custom_path)
        if env_path:
            candidates.append(env_path)

        # 2. System PATH
        path_binary = shutil.which("tesseract")
        if path_binary:
            candidates.append(path_binary)

        # 3. Common Windows locations
        candidates.extend(WINDOWS_TESSERACT_PATHS)

        # Check existence
        for p in candidates:
            if p and os.path.isfile(p):
                try:
                    pytesseract.pytesseract.tesseract_cmd = p
                    # Quick execution probe to verify it actually runs
                    version = pytesseract.get_tesseract_version()
                    self.tesseract_cmd = p
                    self.is_available = True
                    logger.info(f"Tesseract OCR detected at '{p}' (version: {version})")
                    return
                except Exception as e:
                    logger.warning(f"Candidate tesseract at '{p}' failed probe: {e}")

        self.is_available = False
        self.tesseract_cmd = None
        logger.info("Tesseract executable not found. OCR features will report actionable instruction.")

    def preprocess_image(self, image: Image.Image) -> Image.Image:
        """Preprocesses image to enhance OCR contrast and readability."""
        try:
            # Convert to grayscale
            gray = ImageOps.grayscale(image)
            # Normalize contrast
            autocontrast = ImageOps.autocontrast(gray)
            return autocontrast
        except Exception as e:
            logger.debug(f"Image preprocessing warning (falling back to original): {e}")
            return image

    def extract_text_from_image(
        self,
        image_input: Union[str, Path, bytes, Image.Image],
        filename: str = "image.png"
    ) -> Dict[str, Any]:
        """
        Performs OCR on an image file, bytes, or PIL Image.
        Returns a standardized dictionary.
        """
        if not self.is_available:
            return {
                "filename": filename,
                "extracted_text": "",
                "extraction_method": "OCR_UNAVAILABLE",
                "status": "OCR_UNAVAILABLE",
                "error_message": TESSERACT_NOT_INSTALLED_MSG,
                "character_count": 0,
                "word_count": 0,
            }

        import pytesseract

        try:
            if isinstance(image_input, (str, Path)):
                img = Image.open(image_input)
            elif isinstance(image_input, bytes):
                img = Image.open(io.BytesIO(image_input))
            elif isinstance(image_input, Image.Image):
                img = image_input
            else:
                return {
                    "filename": filename,
                    "extracted_text": "",
                    "extraction_method": "OCR",
                    "status": "FAILED",
                    "error_message": f"Unsupported image input type: {type(image_input)}",
                    "character_count": 0,
                    "word_count": 0,
                }

            processed_img = self.preprocess_image(img)
            text = pytesseract.image_to_string(processed_img, config="--oem 3 --psm 6")
            cleaned_text = text.strip()

            if not cleaned_text:
                return {
                    "filename": filename,
                    "extracted_text": "",
                    "extraction_method": "TESSERACT_OCR",
                    "status": "EMPTY_TEXT",
                    "error_message": "Image OCR completed, but no readable text was detected.",
                    "character_count": 0,
                    "word_count": 0,
                }

            return {
                "filename": filename,
                "extracted_text": cleaned_text,
                "extraction_method": "TESSERACT_OCR",
                "status": "SUCCESS",
                "error_message": None,
                "character_count": len(cleaned_text),
                "word_count": len(cleaned_text.split()),
            }

        except Exception as e:
            logger.error(f"Error during image OCR on '{filename}': {e}")
            return {
                "filename": filename,
                "extracted_text": "",
                "extraction_method": "TESSERACT_OCR",
                "status": "FAILED",
                "error_message": f"OCR processing failure: {str(e)}",
                "character_count": 0,
                "word_count": 0,
            }

    def extract_text_from_scanned_pdf(
        self,
        pdf_input: Union[str, Path, bytes],
        filename: str = "scanned.pdf",
        dpi: int = 150
    ) -> Dict[str, Any]:
        """
        Renders pages of a scanned PDF into images and runs OCR on each page.
        """
        if not self.is_available:
            return {
                "filename": filename,
                "extracted_text": "",
                "extraction_method": "OCR_UNAVAILABLE",
                "status": "OCR_UNAVAILABLE",
                "error_message": TESSERACT_NOT_INSTALLED_MSG,
                "character_count": 0,
                "word_count": 0,
            }

        try:
            import fitz  # PyMuPDF
        except ImportError:
            return {
                "filename": filename,
                "extracted_text": "",
                "extraction_method": "OCR",
                "status": "FAILED",
                "error_message": "PyMuPDF is required to rasterize scanned PDF pages for OCR.",
                "character_count": 0,
                "word_count": 0,
            }

        try:
            if isinstance(pdf_input, bytes):
                doc = fitz.open(stream=pdf_input, filetype="pdf")
            else:
                doc = fitz.open(str(pdf_input))

            page_texts: List[str] = []
            total_pages = len(doc)

            for page_num in range(total_pages):
                page = doc.load_page(page_num)
                pix = page.get_pixmap(dpi=dpi)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

                page_res = self.extract_text_from_image(
                    img, filename=f"{filename} (Page {page_num + 1})"
                )
                if page_res.get("extracted_text"):
                    page_texts.append(f"--- Page {page_num + 1} ---\n{page_res['extracted_text']}")

            doc.close()

            full_text = "\n\n".join(page_texts).strip()
            if not full_text:
                return {
                    "filename": filename,
                    "extracted_text": "",
                    "extraction_method": "TESSERACT_OCR_PDF",
                    "status": "EMPTY_TEXT",
                    "error_message": "OCR ran on all PDF pages, but no readable text was detected.",
                    "character_count": 0,
                    "word_count": 0,
                }

            return {
                "filename": filename,
                "extracted_text": full_text,
                "extraction_method": "TESSERACT_OCR_PDF",
                "status": "SUCCESS",
                "error_message": None,
                "character_count": len(full_text),
                "word_count": len(full_text.split()),
            }

        except Exception as e:
            logger.error(f"Error during scanned PDF OCR on '{filename}': {e}")
            return {
                "filename": filename,
                "extracted_text": "",
                "extraction_method": "TESSERACT_OCR_PDF",
                "status": "FAILED",
                "error_message": f"Scanned PDF OCR error: {str(e)}",
                "character_count": 0,
                "word_count": 0,
            }
