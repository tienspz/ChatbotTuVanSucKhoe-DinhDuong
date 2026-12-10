"""Extract text from PDF files with pypdf."""

import hashlib
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.services.pdf_rag.cleaner import clean_text
from app.services.pdf_rag.errors import (
    PdfEncryptedError,
    PdfNoTextLayerError,
    PdfNotFoundError,
    PdfRagError,
)
from app.services.pdf_rag.models import PdfDocument, PdfPage


MINIMUM_EXTRACTED_CHARACTERS = 20


def extract_pdf(path: Path, *, source_path: str | None = None) -> PdfDocument:
    """Read every page of a PDF and return its text with page numbers.

    A PDF without a text layer is rejected explicitly so a scanned document
    never enters the vector index as empty content.
    """
    resolved = path.resolve()
    if not resolved.is_file():
        raise PdfNotFoundError(f"PDF does not exist: {path}")

    sha256 = _file_sha256(resolved)
    try:
        reader = PdfReader(resolved)
        if reader.is_encrypted:
            raise PdfEncryptedError(f"PDF is encrypted: {path.name}")
        pages = tuple(
            PdfPage(
                page_number=page_number,
                text=clean_text(page.extract_text() or ""),
            )
            for page_number, page in enumerate(reader.pages, start=1)
        )
    except PdfEncryptedError:
        raise
    except (PdfReadError, OSError, ValueError) as exc:
        raise PdfRagError(f"Could not read PDF '{path.name}': {exc}") from exc

    extracted_characters = sum(len(page.text) for page in pages)
    if extracted_characters < MINIMUM_EXTRACTED_CHARACTERS:
        raise PdfNoTextLayerError(
            f"PDF '{path.name}' has no usable text layer; OCR is required."
        )

    metadata_title = None
    if reader.metadata is not None:
        metadata_title = (reader.metadata.title or "").strip() or None

    return PdfDocument(
        document_id=f"pdf-{sha256[:16]}",
        source_path=source_path or path.name,
        title=metadata_title or clean_text(path.stem),
        sha256=sha256,
        page_count=len(pages),
        pages=pages,
    )


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
