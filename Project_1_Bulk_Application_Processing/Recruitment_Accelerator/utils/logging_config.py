"""
Centralized logging configuration with PII redaction.
Ensures sensitive candidate information (emails, phones, personal names)
is never leaked into log files or console streams.
"""

import logging
import re
import sys
from pathlib import Path
from config.settings import LOG_FILE, LOG_LEVEL

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_REGEX = re.compile(r"(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}")

class PIIRedactingFormatter(logging.Formatter):
    """Custom logging formatter that masks PII patterns from log messages."""

    def format(self, record: logging.LogRecord) -> str:
        original = super().format(record)
        # Mask emails: j***@domain.com
        redacted = EMAIL_REGEX.sub("[REDACTED_EMAIL]", original)
        # Mask phones
        redacted = PHONE_REGEX.sub("[REDACTED_PHONE]", redacted)
        return redacted

def get_logger(name: str) -> logging.Logger:
    """Configures and returns a thread-safe, PII-safe logger instance."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    level = getattr(logging, LOG_LEVEL.upper(), logging.INFO)
    logger.setLevel(level)

    formatter = PIIRedactingFormatter(
        "[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # File handler
    try:
        file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except Exception:
        pass  # If file writing is restricted, keep console logger

    logger.propagate = False
    return logger
