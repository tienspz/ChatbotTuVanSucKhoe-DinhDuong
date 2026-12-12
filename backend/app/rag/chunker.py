"""Structure-aware chunking with exact physical page mapping.

Chunks keep the original language, never exceed the E5 passage limit and keep
Markdown table rows attached to their column header.
"""

from __future__ import annotations

import bisect
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

from app.rag.config import CHUNK_OVERLAP, CHUNK_SIZE, EMBED_MODEL, MIN_CHUNK
from app.rag.pdf_extract import ExtractedPdf
from app.rag.text_clean import clean_document_pages

NL = "\n"
BOUNDARIES = ("\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ")
MAX_PASSAGE_TOKENS = 480
HARD_TOKEN_LIMIT = 512
PASSAGE_PREFIX = "passage: "

VIETNAMESE_DIACRITICS = re.compile(
    "[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]"
)
PROVENANCE_ISSUERS = {
    "who": "official_document",
    "fao": "official_document",
    "efsa": "official_document",
    "usda": "official_document",
    "hhs": "official_document",
    "nhs": "official_document",
    "cdc": "official_document",
    "nih": "official_document",
    "ods": "official_document",
    "medlineplus": "official_document",
    "nlm": "official_document",
    "boyte": "official_document",
    "bộ y tế": "official_document",
    "vien_dinh_duong": "official_document",
    "viện dinh dưỡng": "official_document",
}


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


@lru_cache(maxsize=1)
def _tokenizer():
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(EMBED_MODEL)


def count_tokens(text: str) -> int:
    """Count E5 tokens including the ``passage: `` prefix used at index time."""
    return len(_tokenizer().encode(PASSAGE_PREFIX + text, add_special_tokens=False))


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
    """Choose a paragraph/line/table-row/sentence boundary close to target_end."""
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
    # Never start in the middle of a Markdown table row: overlap must not
    # detach a value from its row/column header.
    line_start = text.rfind(NL, 0, candidate) + 1
    if text[line_start:].lstrip().startswith("|"):
        next_line = text.find(NL, candidate)
        if next_line != -1 and next_line + 1 <= cut:
            candidate = next_line + 1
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


def _table_header(lines: Sequence[str]) -> str | None:
    if len(lines) >= 2 and lines[0].startswith("|") and set(lines[1].replace("|", "").strip()) <= {"-", " "}:
        return lines[0] + "\n" + lines[1]
    return None


def _hard_split(text: str, limit: int = MAX_PASSAGE_TOKENS) -> list[str]:
    """Split text into pieces whose ``passage: `` token length is <= limit."""
    pieces: list[str] = []
    remaining = text
    while remaining:
        if count_tokens(remaining) <= limit:
            pieces.append(remaining)
            break
        # Binary search the largest prefix that fits.
        low, high = 1, len(remaining)
        while low < high:
            middle = (low + high + 1) // 2
            if count_tokens(remaining[:middle]) <= limit:
                low = middle
            else:
                high = middle - 1
        cut = low
        boundary = -1
        for separator in BOUNDARIES:
            position = remaining.rfind(separator, int(cut * 0.6), cut)
            if position > boundary:
                boundary = position + len(separator)
        if boundary > 0:
            cut = boundary
        piece = remaining[:cut].strip()
        if piece:
            pieces.append(piece)
        remaining = remaining[cut:].strip()
    return pieces


def _split_table_piece(piece: str) -> list[str]:
    """Split an oversized Markdown table, repeating the header on every part."""
    lines = piece.split("\n")
    header = _table_header(lines)
    if header is None:
        return _hard_split(piece)
    header_index = next(
        index
        for index in range(len(lines) - 1)
        if lines[index].strip().startswith("|")
        and lines[index + 1].strip().startswith("|")
    )
    preamble = [line for line in lines[:header_index] if line.strip()]
    body = [line for line in lines[header_index + 2:] if line.strip()]
    parts: list[str] = []
    buffer: list[str] = []
    for row in body:
        candidate = header + "\n" + "\n".join([*buffer, row])
        if buffer and count_tokens(candidate) > MAX_PASSAGE_TOKENS:
            parts.append(header + "\n" + "\n".join(buffer))
            buffer = [row]
        else:
            buffer.append(row)
    if buffer:
        parts.append(header + "\n" + "\n".join(buffer))
    return [part for part in parts if part.strip()]


def _enforce_token_limit(pieces: Sequence[TextChunk], text: str) -> list[TextChunk]:
    """Guarantee ``token_count <= MAX_PASSAGE_TOKENS`` for every chunk."""
    limited: list[TextChunk] = []
    last_header: str | None = None
    for piece in pieces:
        lines = piece.text.split("\n")
        header = _table_header(lines)
        if header:
            last_header = header
        elif piece.text.lstrip().startswith("|") and last_header and header is None:
            # Continuation piece of a long table: re-attach the column header so
            # values keep their column/unit meaning.
            piece = TextChunk(
                start=piece.start,
                end=piece.end,
                text=last_header + "\n" + piece.text,
            )
        if count_tokens(piece.text) <= MAX_PASSAGE_TOKENS:
            limited.append(piece)
            continue
        offset = piece.start
        for sub_text in _split_table_piece(piece.text):
            located = text.find(sub_text, offset)
            if located == -1:
                located = offset
            start = located
            end = located + len(sub_text)
            limited.append(TextChunk(start=start, end=end, text=sub_text))
            offset = end
    return limited


def _page_at(offset: int, ranges: Sequence[PageRange]) -> int:
    starts = [item.start for item in ranges]
    index = bisect.bisect_right(starts, max(0, offset)) - 1
    index = max(0, min(index, len(ranges) - 1))
    return ranges[index].page


def detect_segment_language(text: str, document_language: str) -> str:
    """Return the language of one segment, allowing mixed bilingual pages."""
    sample = text[:2000]
    letters = [character for character in sample if character.isalpha()]
    if not letters:
        return document_language
    vietnamese_ratio = len(VIETNAMESE_DIACRITICS.findall(sample)) / len(letters)
    ascii_ratio = sum(1 for character in letters if unicodedata.name(character, "").startswith("LATIN")) / len(letters)
    if vietnamese_ratio >= 0.02:
        return "vi"
    if document_language == "vi" and ascii_ratio > 0.5:
        return "mixed"
    return document_language if document_language in {"en", "vi"} else "unknown"


def provenance_type_for(doc: ExtractedPdf) -> str:
    haystack = f"{doc.source_file} {doc.rel_path} {doc.metadata.get('Author', '')}".casefold()
    for marker, provenance in PROVENANCE_ISSUERS.items():
        if marker in haystack:
            return provenance
    if any(marker in haystack for marker in ("bmj", "plos", "nutrients", "britishjournal", "bmcmedicine")):
        return "scientific_review"
    return "derived_from_official_web"


def issuer_for(doc: ExtractedPdf) -> str:
    author = doc.metadata.get("Author", "").strip()
    if author:
        return author
    publisher = doc.metadata.get("Publisher", "").strip()
    if publisher:
        return publisher
    return doc.title


def year_for(doc: ExtractedPdf) -> str:
    match = re.search(r"(19|20)\d{2}", doc.source_file)
    if match:
        return match.group(0)
    value = doc.metadata.get("Year", "").strip()
    return value if re.fullmatch(r"(19|20)\d{2}", value) else ""


def build_chunks(doc: ExtractedPdf) -> list[dict[str, object]]:
    pages = clean_document_pages([(page.page, page.text) for page in doc.pages])
    text, ranges = _build_document_text(pages)
    pieces = _enforce_token_limit(split_into_chunks(text), text)
    if not pieces:
        return []

    provenance = provenance_type_for(doc)
    issuer = issuer_for(doc)
    year = year_for(doc)
    records: list[dict[str, object]] = []
    total = len(pieces)
    for index, piece in enumerate(pieces):
        page_start = _page_at(piece.start, ranges)
        page_end = _page_at(max(piece.start, piece.end - 1), ranges)
        if page_end < page_start:
            page_end = page_start
        token_count = count_tokens(piece.text)
        if token_count > HARD_TOKEN_LIMIT:  # defensive: never index an over-limit chunk
            continue
        records.append(
            {
                "chunk_id": f"{doc.doc_id}::p{page_start}-{page_end}::c{index}",
                "doc_id": doc.doc_id,
                "chunk_index": index,
                "n_chunks_doc": total,
                "text": piece.text,
                "char_count": len(piece.text),
                "token_count": token_count,
                "has_table": "\n|" in piece.text or piece.text.lstrip().startswith("|"),
                "page_start": page_start,
                "page_end": page_end,
                "source_file": doc.source_file,
                "rel_path": doc.rel_path,
                "title": doc.title,
                "author": doc.metadata.get("Author", ""),
                "issuer": issuer,
                "year": year,
                "source_url": doc.metadata.get("SourceURL", ""),
                "retrieved_date": doc.metadata.get("RetrievedDate", ""),
                "license": doc.metadata.get("License", ""),
                "language": detect_segment_language(piece.text, doc.language),
                "segment_language": detect_segment_language(piece.text, doc.language),
                "doctype": doc.doctype,
                "topic": doc.topic,
                "sha256": doc.sha256,
                "publisher": issuer,
                "provenance_type": provenance,
            }
        )
    return records
