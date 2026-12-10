"""Conservative text cleaning for Vietnamese PDF content."""

import re
import unicodedata


ZERO_WIDTH_CHARACTERS = "\ufeff\u200b\u200c\u200d\u2060"
SOFT_HYPHEN = "\u00ad"
CONTROL_CHARACTER_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
HORIZONTAL_WHITESPACE_PATTERN = re.compile(r"[^\S\n]+")
EXCESSIVE_NEWLINES_PATTERN = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:
    """Normalize a PDF page while preserving Vietnamese wording and paragraphs.

    The cleaner deliberately avoids rewriting content: it only normalizes
    Unicode, removes invisible control characters, and collapses whitespace.
    """
    if not text:
        return ""

    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.replace(SOFT_HYPHEN, "")
    for character in ZERO_WIDTH_CHARACTERS:
        normalized = normalized.replace(character, "")
    normalized = CONTROL_CHARACTER_PATTERN.sub("", normalized)
    normalized = normalized.replace("\t", " ")
    normalized = HORIZONTAL_WHITESPACE_PATTERN.sub(" ", normalized)
    normalized = "\n".join(line.strip() for line in normalized.split("\n"))
    normalized = EXCESSIVE_NEWLINES_PATTERN.sub("\n\n", normalized)
    return normalized.strip()
