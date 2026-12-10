"""Split continuous PDF text into overlapping chunks with page tracking."""

import hashlib
from collections.abc import Sequence

from app.services.pdf_rag.cleaner import clean_text
from app.services.pdf_rag.models import PdfChunk, PdfPage


BREAK_SEPARATORS = ("\n\n", "\n", ". ", "; ", ", ", " ")
PAGE_SEPARATOR = "\n\n"


def chunk_pages(
    pages: Sequence[PdfPage],
    *,
    document_id: str,
    source_path: str,
    title: str,
    chunk_size: int = 800,
    chunk_overlap: int = 100,
) -> tuple[PdfChunk, ...]:
    """Chunk continuous text across pages while recording the page range.

    Pages are joined before splitting so a sentence that crosses a page break
    is not cut in half. Each chunk keeps ``page_start`` and ``page_end`` so a
    citation can point at the exact PDF pages.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be non-negative and smaller than chunk_size")
    if not document_id.strip():
        raise ValueError("document_id must not be blank")

    cleaned_pages = [
        (page.page_number, cleaned)
        for page in pages
        if (cleaned := clean_text(page.text))
    ]
    if not cleaned_pages:
        raise ValueError(f"No usable text found in '{source_path}'")

    pieces: list[str] = []
    page_spans: list[tuple[int, int, int]] = []
    cursor = 0
    for index, (page_number, text) in enumerate(cleaned_pages):
        if index:
            pieces.append(PAGE_SEPARATOR)
            cursor += len(PAGE_SEPARATOR)
        page_start = cursor
        pieces.append(text)
        cursor += len(text)
        page_spans.append((page_number, page_start, cursor))
    full_text = "".join(pieces)

    chunks: list[PdfChunk] = []
    for chunk_index, (start, end) in enumerate(
        _split_spans(full_text, chunk_size=chunk_size, overlap=chunk_overlap)
    ):
        text = full_text[start:end]
        touched_pages = [
            page_number
            for page_number, page_start, page_end in page_spans
            if page_start < end and page_end > start
        ]
        if not touched_pages:
            continue
        chunks.append(
            PdfChunk(
                chunk_id=_create_chunk_id(
                    document_id=document_id,
                    chunk_index=chunk_index,
                    page_start=touched_pages[0],
                    page_end=touched_pages[-1],
                    text=text,
                ),
                document_id=document_id,
                source_path=source_path,
                title=title,
                chunk_index=chunk_index,
                page_start=touched_pages[0],
                page_end=touched_pages[-1],
                text=text,
            )
        )
    if not chunks:
        raise ValueError(f"No usable chunk produced for '{source_path}'")
    return tuple(chunks)


def _split_spans(text: str, *, chunk_size: int, overlap: int) -> list[tuple[int, int]]:
    """Return non-empty character spans, aligned to word boundaries."""
    spans: list[tuple[int, int]] = []
    start = 0
    text_length = len(text)
    while start < text_length:
        maximum_end = min(start + chunk_size, text_length)
        end = maximum_end
        if maximum_end < text_length:
            end = _find_break_position(text, start=start, maximum_end=maximum_end)

        raw_piece = text[start:end]
        left = start + (len(raw_piece) - len(raw_piece.lstrip()))
        right = start + len(raw_piece.rstrip())
        if right > left:
            spans.append((left, right))
        if end >= text_length:
            break

        desired_start = max(end - overlap, start + 1)
        start = _align_overlap_to_word_boundary(
            text,
            desired_start=desired_start,
            previous_start=start,
        )
    return spans


def _align_overlap_to_word_boundary(
    text: str,
    *,
    desired_start: int,
    previous_start: int,
) -> int:
    """Move an overlap start backward so a chunk does not begin mid-word."""
    aligned_start = desired_start
    while (
        aligned_start > previous_start
        and text[aligned_start - 1].isalnum()
        and text[aligned_start].isalnum()
    ):
        aligned_start -= 1
    return aligned_start if aligned_start > previous_start else desired_start


def _find_break_position(text: str, *, start: int, maximum_end: int) -> int:
    minimum_end = start + max(1, int((maximum_end - start) * 0.6))
    for separator in BREAK_SEPARATORS:
        position = text.rfind(separator, minimum_end, maximum_end)
        if position != -1:
            return position + len(separator)
    return maximum_end


def _create_chunk_id(
    *,
    document_id: str,
    chunk_index: int,
    page_start: int,
    page_end: int,
    text: str,
) -> str:
    value = f"{document_id}:{chunk_index}:{page_start}:{page_end}:{text}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()
