import re
import unicodedata

from app.services.document.errors import EmptyDocumentError
from app.services.document.models import DocumentSection, LoadedDocument


HORIZONTAL_WHITESPACE_PATTERN = re.compile(r"[^\S\n]+")
EXCESSIVE_NEWLINES_PATTERN = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:
    """Apply conservative normalization while preserving Vietnamese content."""
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\ufeff", "")
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = HORIZONTAL_WHITESPACE_PATTERN.sub(" ", normalized)
    normalized = "\n".join(line.strip() for line in normalized.split("\n"))
    normalized = EXCESSIVE_NEWLINES_PATTERN.sub("\n\n", normalized)
    return normalized.strip()


def clean_document(document: LoadedDocument) -> LoadedDocument:
    """Clean all extracted sections and discard sections without usable text."""
    cleaned_sections = tuple(
        DocumentSection(text=cleaned_text, metadata=section.metadata)
        for section in document.sections
        if (cleaned_text := clean_text(section.text))
    )
    if not cleaned_sections:
        raise EmptyDocumentError(
            f"No usable text was extracted from '{document.document_name}'."
        )

    return document.model_copy(update={"sections": cleaned_sections})
