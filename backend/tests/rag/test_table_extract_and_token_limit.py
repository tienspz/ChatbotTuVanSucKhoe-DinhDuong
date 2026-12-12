from app.rag.chunker import (
    MAX_PASSAGE_TOKENS,
    build_chunks,
    count_tokens,
    detect_segment_language,
    provenance_type_for,
)
from app.rag.pdf_extract import ExtractedPage, ExtractedPdf, _rows_to_markdown


def _pdf(pages: list[tuple[int, str]], *, source_file: str = "WHO_2024_test_en.pdf") -> ExtractedPdf:
    return ExtractedPdf(
        doc_id="doc-1",
        rel_path=f"en/02_dietary_reference/general_nutrition/{source_file}",
        source_file=source_file,
        sha256="0" * 64,
        pages=[ExtractedPage(page=number, text=text) for number, text in pages],
        metadata={"Author": "World Health Organization", "Language": "en"},
        page_count=len(pages),
        chars=sum(len(text) for _, text in pages),
        pages_with_text=len(pages),
        print_html=False,
        garbage_ratio=0.0,
    )


def test_rows_to_markdown_keeps_header_and_units():
    markdown = _rows_to_markdown(
        [
            ["Thực phẩm", "Năng lượng (kcal)", "Đạm (g)"],
            ["Gạo tẻ", "344", "7,9"],
            ["Chuối tiêu", "89", "1,1"],
        ]
    )

    assert markdown.splitlines()[0] == "| Thực phẩm | Năng lượng (kcal) | Đạm (g) |"
    assert set(markdown.splitlines()[1].replace("|", "").strip()) <= {"-", " "}
    assert "| Gạo tẻ | 344 | 7,9 |" in markdown


def test_chunks_never_exceed_the_e5_passage_limit():
    paragraph = "Chế độ ăn lành mạnh cần đa dạng thực phẩm và hạn chế muối. " * 400

    chunks = build_chunks(_pdf([(1, paragraph), (2, paragraph)]))

    assert chunks
    assert all(chunk["token_count"] <= MAX_PASSAGE_TOKENS for chunk in chunks)
    assert all(count_tokens(str(chunk["text"])) <= 512 for chunk in chunks)


def test_long_markdown_table_repeats_the_header_on_every_chunk():
    header = "| Thực phẩm | Năng lượng (kcal) |\n| --- | --- |"
    rows = [f"| Thực phẩm {index} | {100 + index} |" for index in range(400)]
    table = header + "\n" + "\n".join(rows)

    chunks = build_chunks(_pdf([(1, table)]))

    assert len(chunks) > 1
    assert all(str(chunk["text"]).lstrip().startswith("| Thực phẩm |") for chunk in chunks)
    assert all(chunk["has_table"] is True for chunk in chunks)
    assert all(chunk["token_count"] <= MAX_PASSAGE_TOKENS for chunk in chunks)


def test_chunk_metadata_contains_year_issuer_and_provenance():
    chunks = build_chunks(
        _pdf([(1, "Dietary fibre intake helps lower blood cholesterol.")])
    )

    chunk = chunks[0]
    assert chunk["year"] == "2024"
    assert chunk["issuer"] == "World Health Organization"
    assert chunk["provenance_type"] == "official_document"
    assert chunk["page_start"] == 1 and chunk["page_end"] == 1


def test_provenance_and_language_detection():
    scientific = _pdf([(1, "x")], source_file="BMJ_2020_effect_en.pdf")
    assert provenance_type_for(scientific) == "scientific_review"
    assert detect_segment_language("Đây là đoạn văn tiếng Việt có dấu.", "en") == "vi"
    assert detect_segment_language("This is an English sentence only.", "en") == "en"
