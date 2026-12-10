import unicodedata

from app.services.pdf_rag.cleaner import clean_text


def test_clean_text_normalizes_vietnamese_text_to_nfc() -> None:
    decomposed = "Cha\u0300o mu\u0300a he\u0300, dinh du\u031b\u00f5ng ca\u0302n ba\u0306\u0300ng."
    cleaned = clean_text(decomposed)

    assert unicodedata.is_normalized("NFC", cleaned)
    assert "Chào" in cleaned


def test_clean_text_collapses_horizontal_whitespace_but_keeps_paragraphs() -> None:
    cleaned = clean_text("Dòng   một\tcó   khoảng trắng.\r\n\r\n\r\n\r\nDòng hai.")

    assert cleaned == "Dòng một có khoảng trắng.\n\nDòng hai."


def test_clean_text_removes_zero_width_and_control_characters() -> None:
    cleaned = clean_text("Chất\u200b xơ\ufeff rất\u2060 tốt.\x00")

    assert cleaned == "Chất xơ rất tốt."


def test_clean_text_returns_empty_string_for_blank_input() -> None:
    assert clean_text("   \n\t\r\n  ") == ""
