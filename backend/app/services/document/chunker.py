import hashlib

from app.services.document.models import DocumentChunk, LoadedDocument


BREAK_SEPARATORS = ("\n\n", "\n", ". ", "; ", ", ", " ")


def chunk_document(
    document: LoadedDocument,
    *,
    chunk_size: int,
    chunk_overlap: int,
) -> tuple[DocumentChunk, ...]:
    """Split logical sections into bounded, overlapping character chunks."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be non-negative and smaller than chunk_size")

    chunks: list[DocumentChunk] = []
    for section_index, section in enumerate(document.sections):
        for local_index, text in enumerate(
            _split_text(section.text, chunk_size=chunk_size, overlap=chunk_overlap)
        ):
            chunk_index = len(chunks)
            chunks.append(
                DocumentChunk(
                    chunk_id=_create_chunk_id(
                        document_id=document.document_id,
                        section_index=section_index,
                        local_index=local_index,
                        text=text,
                    ),
                    chunk_index=chunk_index,
                    text=text,
                    metadata=section.metadata,
                )
            )
    return tuple(chunks)


def _split_text(text: str, *, chunk_size: int, overlap: int) -> list[str]:
    if len(text) <= chunk_size:
        return [text] if text else []

    pieces: list[str] = []
    start = 0
    text_length = len(text)
    while start < text_length:
        maximum_end = min(start + chunk_size, text_length)
        end = maximum_end
        if maximum_end < text_length:
            end = _find_break_position(text, start=start, maximum_end=maximum_end)

        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= text_length:
            break

        desired_start = max(end - overlap, start + 1)
        start = _align_overlap_to_word_boundary(
            text,
            desired_start=desired_start,
            previous_start=start,
        )

    return pieces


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

    # A single token may be longer than the chunk size. In that case, keep the
    # configured character overlap so the loop always makes progress.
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
    section_index: int,
    local_index: int,
    text: str,
) -> str:
    value = f"{document_id}:{section_index}:{local_index}:{text}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()
