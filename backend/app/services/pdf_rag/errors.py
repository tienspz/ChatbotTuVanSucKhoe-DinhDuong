"""Domain errors for the PDF-only RAG pipeline."""


class PdfRagError(Exception):
    """Base class for PDF pipeline failures."""


class PdfNotFoundError(PdfRagError):
    """The requested PDF does not exist."""


class PdfEncryptedError(PdfRagError):
    """The PDF is password protected and cannot be extracted."""


class PdfNoTextLayerError(PdfRagError):
    """The PDF has no extractable text layer (it probably needs OCR)."""
