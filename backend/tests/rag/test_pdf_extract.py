import pymupdf

from app.rag.pdf_extract import extract_pdf


def test_extract_pdf_keeps_page_text_and_reads_pdf_info_metadata(tmp_path):
    pdf_path = tmp_path / "guide.pdf"
    document = pymupdf.open()
    first_page = document.new_page()
    first_page.insert_text((72, 72), "First page nutrition guidance.")
    second_page = document.new_page()
    second_page.insert_text((72, 72), "Second page nutrition guidance.")
    document.set_metadata({"title": "Nutrition guide", "author": "Public Health"})
    document.save(pdf_path)
    document.close()

    extracted = extract_pdf(pdf_path, data_dir=tmp_path)

    assert extracted.page_count == 2
    assert [(page.page, page.text) for page in extracted.pages] == [
        (1, "First page nutrition guidance."),
        (2, "Second page nutrition guidance."),
    ]
    assert extracted.metadata["Title"] == "Nutrition guide"
    assert extracted.metadata["Author"] == "Public Health"
