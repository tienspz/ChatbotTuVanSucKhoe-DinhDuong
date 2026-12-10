from pathlib import Path

from app.ingestion.clean import (
    clean_text,
    html_to_text,
    read_documents_jsonl,
    sections_from_markdown,
    slugify,
    write_documents_jsonl,
)
from app.ingestion.models import DocumentSection, ProcessedDocument


def _document(text: str = "Nội dung tiếng Việt có dấu.") -> ProcessedDocument:
    return ProcessedDocument(
        document_id="doc-1",
        source_id="test-source",
        title="Tiêu đề",
        url="https://example.org/doc",
        language="vi",
        doc_type="factsheet",
        audience="consumer",
        license="CC0",
        sections=(DocumentSection(heading="Mục", text=text),),
    )


def test_clean_text_normalizes_nfc_and_whitespace() -> None:
    decomposed = "Ca\u0301c châ\u0301t dinh du\u031bơ\u0303ng"
    result = clean_text(f"  {decomposed}\r\n\r\n\r\n  cần thiết  ")

    assert result == "Các chất dinh dưỡng\n\ncần thiết\n"
    assert "\u0301" not in result


def test_clean_text_removes_repeated_header_and_footer_lines() -> None:
    text = "\n".join(
        "Trang chủ | Liên hệ" if index % 3 == 0 else f"Nội dung đoạn {index}"
        for index in range(9)
    )

    result = clean_text(text)

    assert "Trang chủ | Liên hệ" not in result
    assert "Nội dung đoạn 1" in result


def test_html_to_text_prefers_main_and_drops_navigation() -> None:
    html = """
    <html><body>
      <nav>Menu không mong muốn</nav>
      <main>
        <h1>Dinh dưỡng hợp lý</h1>
        <p>Ăn đa dạng thực phẩm &amp; uống đủ nước.</p>
        <ul><li>Rau xanh</li><li>Trái cây</li></ul>
        <script>alert('x')</script>
      </main>
      <footer>Bản quyền</footer>
    </body></html>
    """

    result = html_to_text(html)

    assert "Dinh dưỡng hợp lý" in result
    assert "Ăn đa dạng thực phẩm & uống đủ nước." in result
    assert "Rau xanh" in result
    assert "Menu không mong muốn" not in result
    assert "Bản quyền" not in result
    assert "alert" not in result


def test_slugify_handles_vietnamese() -> None:
    assert slugify("Tháp dinh dưỡng cho người Việt") == "thap-dinh-duong-cho-nguoi-viet"


def test_jsonl_round_trip_utf8_and_bom(tmp_path: Path) -> None:
    path = tmp_path / "documents.jsonl"
    count = write_documents_jsonl(path, [_document(), _document("Dòng hai")])

    assert count == 2
    assert read_documents_jsonl(path)[0].title == "Tiêu đề"
    assert "Dòng hai" in read_documents_jsonl(path)[1].plain_text()


def test_processed_document_plain_text_preserves_heading() -> None:
    text = _document().plain_text()

    assert "## Mục" in text
    assert "Nội dung tiếng Việt" in text


def test_sections_from_markdown_keeps_heading_out_of_body() -> None:
    sections = sections_from_markdown(
        "# Tiêu đề\n\nĐoạn mở đầu.\n\n## Khuyến nghị\n\nĂn đa dạng thực phẩm.\n"
    )

    assert len(sections) == 2
    assert sections[0].heading == "Tiêu đề"
    assert sections[0].text == "Đoạn mở đầu."
    assert sections[1].heading == "Khuyến nghị"
    assert sections[1].text == "Ăn đa dạng thực phẩm."


def test_sections_from_markdown_returns_plain_block_without_headings() -> None:
    sections = sections_from_markdown("Chỉ có một đoạn văn ngắn.")

    assert len(sections) == 1
    assert sections[0].heading is None
    assert sections[0].text == "Chỉ có một đoạn văn ngắn."
