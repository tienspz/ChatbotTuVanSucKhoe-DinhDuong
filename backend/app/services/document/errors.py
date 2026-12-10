class DocumentIngestionError(Exception):
    """Base error for expected document ingestion failures."""


class DocumentNotFoundError(DocumentIngestionError):
    """Raised when the requested document does not exist."""


class UnsupportedFileTypeError(DocumentIngestionError):
    """Raised when a document format is not enabled."""


class DocumentTooLargeError(DocumentIngestionError):
    """Raised when a document exceeds the configured size limit."""


class EmptyDocumentError(DocumentIngestionError):
    """Raised when no usable text can be extracted from a document."""


class DocumentParsingError(DocumentIngestionError):
    """Raised when a supported document cannot be parsed."""
