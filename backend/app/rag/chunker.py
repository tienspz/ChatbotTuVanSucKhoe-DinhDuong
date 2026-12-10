"""Structure-aware chunking with exact physical page mapping."""

from __future__ import annotations

import bisect
from collections.abc import Sequence
from dataclasses import dataclass

from app.rag.config import CHUNK_OVERLAP, CHUNK_SIZE, MIN_CHUNK
from app.rag.pdf_extract import ExtractedPdf
from app.rag.text_clean import clean_document_pages

BOUNDARIES = ("\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ")


@dataclass(frozen=True)
class TextChunk:
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class PageRange:
    start: int
    end: int
    page: int


def _build_document_text(
    pages: Sequence[tuple[int, str]],
) -> tuple[str, list[PageRange]]:
    parts: list[str] = []
    ranges: list[PageRange] = []
    offset = 0
    for page_number, text in pages:
        if parts:
            parts.append("\n\n")
            offset += 2
        start = offset
        parts.append(text)
        offset += len(text)
        ranges.append(PageRange(start=start, end=offset, page=page_number))
    return "".join(parts), ranges


def _find_cut(text: str, start: int, target_end: int) -> int:
    """Choose a paragraph/line/sentence boundary close to target_end."""
    earliest = start + int(CHUNK_SIZE * 0.55)
    for separator in BOUNDARIES:
        position = text.rfind(separator, earliest, target_end)
        if position != -1:
            cut = position + len(separator)
            if cut > start:
                return cut
    return target_end


def _next_start(text: str, start: int, cut: int) -> int:
    candidate = max(start + 1, cut - CHUNK_OVERLAP)
    # Do not start in the middle of a word.
    while candidate < cut and not text[candidate - 1].isspace() and not text[candidate].isspace():
        candidate += 1
    return min(candidate, cut)


def split_into_chunks(text: str) -> list[TextChunk]:
    if not text.strip():
        return []
    chunks: list[TextChunk] = []
    start = 0
    length = len(text)
    while start < length:
        target_end = min(start + CHUNK_SIZE, length)
        if target_end >= length:
            cut = length
        else:
            cut = _find_cut(text, start, target_end)
        piece = text[start:cut].strip()
        if piece:
            left_trim = len(text[start:cut]) - len(text[start:cut].lstrip())
            right_end = cut - (len(text[start:cut]) - len(text[start:cut].rstrip()))
            chunks.append(TextChunk(start=start + left_trim, end=right_end, text=piece))
        if cut >= length:
            break
        start = _next_start(text, start, cut)
    if len(chunks) > 1 and len(chunks[-1].text) < MIN_CHUNK:
        last = chunks.pop()
        previous = chunks[-1]
        merged_text = text[previous.start:last.end].strip()
        chunks[-1] = TextChunk(start=previous.start, end=last.end, text=merged_text)
    return chunks


def _page_at(offset: int, ranges: Sequence[PageRange]) -> int:
    starts = [item.start for item in ranges]
    index = bisect.bisect_right(starts, max(0, offset)) - 1
    index = max(0, min(index, len(ranges) - 1))
    return ranges[index].page


def build_chunks(doc: ExtractedPdf) -> list[dict[str, object]]:
    pages = clean_document_pages([(page.page, page.text) for page in doc.pages])
    text, ranges = _build_document_text(pages)
    pieces = split_into_chunks(text)
    if not pieces:
        return []

    records: list[dict[str, object]] = []
    total = len(pieces)
    for index, piece in enumerate(pieces):
        page_start = _page_at(piece.start, ranges)
        page_end = _page_at(max(piece.start, piece.end - 1), ranges)
        if page_end < page_start:
            page_end = page_start
        records.append(
            {
                "chunk_id": f"{doc.doc_id}::p{page_start}-{page_end}::c{index}",
                "doc_id": doc.doc_id,
                "chunk_index": index,
                "n_chunks_doc": total,
                "text": piece.text,
                "char_count": len(piece.text),
                "page_start": page_start,
                "page_end": page_end,
                "source_file": doc.source_file,
                "rel_path": doc.rel_path,
                "title": doc.title,
                "author": doc.metadata.get("Author", ""),
                "source_url": doc.metadata.get("SourceURL", ""),
                "retrieved_date": doc.metadata.get("RetrievedDate", ""),
                "license": doc.metadata.get("License", ""),
                "language": doc.language,
                "doctype": doc.doctype,
                "topic": doc.topic,
                "sha256": doc.sha256,
                "publisher": doc.metadata.get("Author", ""),
                "provenance_type": "pdf_source",
            }
        )
    return records
