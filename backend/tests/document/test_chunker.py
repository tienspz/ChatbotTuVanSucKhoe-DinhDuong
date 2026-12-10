from app.services.document.chunker import chunk_document
from app.services.document.cleaner import clean_text
from app.services.document.models import (
    DocumentMetadata,
    DocumentSection,
    LoadedDocument,
)


def _document(text: str) -> LoadedDocument:
    metadata = DocumentMetadata(
        document_id="document-1",
        document_name="dinh-duong.txt",
        source="https://example.org/dinh-duong",
        file_type="txt",
        section="Hướng dẫn dinh dưỡng",
    )
    return LoadedDocument(
        document_id=metadata.document_id,
        document_name=metadata.document_name,
        source=metadata.source,
        file_type=metadata.file_type,
        sections=(DocumentSection(text=text, metadata=metadata),),
    )


def test_chunk_size_behavior() -> None:
    chunks = chunk_document(
        _document("0123456789ABCDEFGHIJ"),
        chunk_size=10,
        chunk_overlap=0,
    )

    assert [chunk.text for chunk in chunks] == ["0123456789", "ABCDEFGHIJ"]
    assert all(len(chunk.text) <= 10 for chunk in chunks)


def test_chunk_overlap_behavior() -> None:
    chunks = chunk_document(
        _document("0123456789ABCDEFGHIJ"),
        chunk_size=10,
        chunk_overlap=3,
    )

    assert chunks[0].text[-3:] == chunks[1].text[:3]
    assert chunks[0].text == "0123456789"
    assert chunks[1].text == "789ABCDEFG"


def test_chunk_overlap_does_not_start_in_the_middle_of_a_word() -> None:
    chunks = chunk_document(
        _document("Dinh dưỡng cân bằng dành cho người trưởng thành."),
        chunk_size=24,
        chunk_overlap=5,
    )

    assert [chunk.text for chunk in chunks] == [
        "Dinh dưỡng cân bằng",
        "bằng dành cho người",
        "người trưởng thành.",
    ]


def test_chunk_metadata_is_preserved() -> None:
    source_document = _document("Hướng dẫn về khẩu phần ăn cân bằng.")

    chunks = chunk_document(source_document, chunk_size=100, chunk_overlap=10)

    assert len(chunks) == 1
    assert chunks[0].metadata == source_document.sections[0].metadata
    assert chunks[0].chunk_index == 0
    assert len(chunks[0].chunk_id) == 64


def test_chunk_ids_are_deterministic() -> None:
    source_document = _document("Hướng dẫn về khẩu phần ăn cân bằng.")

    first = chunk_document(source_document, chunk_size=100, chunk_overlap=10)
    second = chunk_document(source_document, chunk_size=100, chunk_overlap=10)

    assert [chunk.chunk_id for chunk in first] == [chunk.chunk_id for chunk in second]


def test_cleaning_preserves_vietnamese_unicode() -> None:
    decomposed_text = "Chế độ   dinh dưỡng\r\n\r\n\r\nNgười lớn"

    cleaned = clean_text(decomposed_text)

    assert cleaned == "Chế độ dinh dưỡng\n\nNgười lớn"
