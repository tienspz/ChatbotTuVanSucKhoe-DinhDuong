import re
from pathlib import Path
from typing import Callable

from docx import Document as OpenDocx
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from app.services.document.errors import (
    DocumentNotFoundError,
    DocumentParsingError,
    DocumentTooLargeError,
    EmptyDocumentError,
    UnsupportedFileTypeError,
)
from app.services.document.hashing import compute_file_sha256
from app.services.document.models import (
    DocumentMetadata,
    DocumentSection,
    FileType,
    FolderLoadingResult,
    LoadedDocument,
    TrustedDocumentMetadata,
)


SUPPORTED_FILE_TYPES: dict[str, FileType] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
}
MARKDOWN_HEADING_PATTERN = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*$")


def load_document(
    file_path: Path,
    *,
    source: str | None = None,
    document_id: str | None = None,
    trusted_metadata: TrustedDocumentMetadata | None = None,
    allowed_extensions: tuple[str, ...] = (".pdf", ".docx", ".txt"),
    max_size_bytes: int | None = None,
) -> LoadedDocument:
    """Validate and extract a supported document without cleaning or chunking it."""
    path = file_path.resolve()
    if not path.is_file():
        raise DocumentNotFoundError(f"Document does not exist: {file_path}")

    extension = path.suffix.lower()
    normalized_allowed = {value.lower() for value in allowed_extensions}
    if extension not in normalized_allowed or extension not in SUPPORTED_FILE_TYPES:
        raise UnsupportedFileTypeError(
            f"Unsupported document type '{extension or '<none>'}'."
        )

    file_size = path.stat().st_size
    if max_size_bytes is not None and file_size > max_size_bytes:
        raise DocumentTooLargeError(
            f"Document '{path.name}' exceeds the configured size limit."
        )
    if file_size == 0:
        raise EmptyDocumentError(f"Document '{path.name}' is empty.")

    resolved_document_id = (
        trusted_metadata.document_id
        if trusted_metadata is not None
        else document_id or compute_file_sha256(path)
    )
    resolved_source = (
        trusted_metadata.source_url if trusted_metadata is not None else source
    )
    file_type = SUPPORTED_FILE_TYPES[extension]
    metadata_factory = _metadata_factory(
        document_id=resolved_document_id,
        document_name=path.name,
        source=resolved_source,
        file_type=file_type,
        trusted_metadata=trusted_metadata,
    )

    loader: Callable[[Path, Callable[..., DocumentMetadata]], list[DocumentSection]]
    loader = {
        "pdf": _load_pdf,
        "docx": _load_docx,
        "txt": _load_txt,
    }[file_type]

    try:
        sections = loader(path, metadata_factory)
    except EmptyDocumentError:
        raise
    except Exception as exc:
        raise DocumentParsingError(f"Could not parse '{path.name}'.") from exc

    if not any(section.text.strip() for section in sections):
        raise EmptyDocumentError(
            f"No usable text was extracted from '{path.name}'."
        )

    return LoadedDocument(
        document_id=resolved_document_id,
        document_name=path.name,
        source=resolved_source,
        file_type=file_type,
        sections=tuple(sections),
        **_semantic_metadata(trusted_metadata),
    )


def _metadata_factory(
    *,
    document_id: str,
    document_name: str,
    source: str | None,
    file_type: FileType,
    trusted_metadata: TrustedDocumentMetadata | None,
) -> Callable[..., DocumentMetadata]:
    def create_metadata(
        *,
        page_number: int | None = None,
        section: str | None = None,
    ) -> DocumentMetadata:
        return DocumentMetadata(
            document_id=document_id,
            document_name=document_name,
            source=source,
            file_type=file_type,
            page_number=page_number,
            section=section,
            **_semantic_metadata(trusted_metadata),
        )

    return create_metadata


def _semantic_metadata(
    trusted_metadata: TrustedDocumentMetadata | None,
) -> dict[str, str | None]:
    if trusted_metadata is None:
        return {}
    return trusted_metadata.model_dump(exclude={"document_id"})


def _load_pdf(
    path: Path,
    metadata_factory: Callable[..., DocumentMetadata],
) -> list[DocumentSection]:
    reader = PdfReader(path)
    return [
        DocumentSection(
            text=page.extract_text() or "",
            metadata=metadata_factory(page_number=page_number),
        )
        for page_number, page in enumerate(reader.pages, start=1)
    ]


def _load_docx(
    path: Path,
    metadata_factory: Callable[..., DocumentMetadata],
) -> list[DocumentSection]:
    document = OpenDocx(path)
    sections: list[DocumentSection] = []
    current_section: str | None = None
    current_items: list[str] = []

    def flush_section() -> None:
        if current_items:
            sections.append(
                DocumentSection(
                    text="\n\n".join(current_items),
                    metadata=metadata_factory(section=current_section),
                )
            )
            current_items.clear()

    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if not text:
                continue
            style_name = block.style.name if block.style is not None else ""
            if style_name.startswith("Heading"):
                flush_section()
                current_section = text
            current_items.append(text)
        elif isinstance(block, Table):
            table_text = _table_to_text(block)
            if table_text:
                current_items.append(table_text)

    flush_section()
    return sections


def _table_to_text(table: Table) -> str:
    rows = []
    for row in table.rows:
        cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _load_txt(
    path: Path,
    metadata_factory: Callable[..., DocumentMetadata],
) -> list[DocumentSection]:
    text = path.read_text(encoding="utf-8-sig")
    sections: list[DocumentSection] = []
    current_section: str | None = None
    current_lines: list[str] = []

    def flush_section() -> None:
        if current_lines:
            sections.append(
                DocumentSection(
                    text="\n".join(current_lines),
                    metadata=metadata_factory(section=current_section),
                )
            )
            current_lines.clear()

    for line in text.splitlines():
        heading_match = MARKDOWN_HEADING_PATTERN.match(line)
        if heading_match:
            flush_section()
            current_section = heading_match.group(1).strip()
        current_lines.append(line)

    flush_section()
    return sections


def load_folder(
    folder_path: Path,
    *,
    allowed_extensions: tuple[str, ...] = (".pdf", ".docx", ".txt"),
    recursive: bool = True,
    max_size_bytes: int | None = None,
) -> FolderLoadingResult:
    """Quét và nạp toàn bộ các tài liệu trong một thư mục."""
    path = folder_path.resolve()
    if not path.is_dir():
        raise DocumentNotFoundError(
            f"Thư mục không tồn tại hoặc không phải thư mục: {folder_path}"
        )

    normalized_allowed = {ext.lower() for ext in allowed_extensions}
    pattern = "**/*" if recursive else "*"
    all_entries = [p for p in path.glob(pattern) if p.is_file()]

    loaded_docs: list[LoadedDocument] = []
    skipped: list[tuple[str, str]] = []

    for file_entry in sorted(all_entries):
        ext = file_entry.suffix.lower()
        if ext not in normalized_allowed:
            skipped.append((file_entry.name, f"Định dạng không hỗ trợ: {ext or '<none>'}"))
            continue
        try:
            doc = load_document(
                file_entry,
                allowed_extensions=allowed_extensions,
                max_size_bytes=max_size_bytes,
            )
            loaded_docs.append(doc)
        except Exception as exc:
            skipped.append((file_entry.name, f"{type(exc).__name__}: {exc}"))

    return FolderLoadingResult(
        folder_path=str(path),
        documents=tuple(loaded_docs),
        total_files_scanned=len(all_entries),
        loaded_count=len(loaded_docs),
        skipped_count=len(skipped),
        skipped_details=tuple(skipped),
    )
