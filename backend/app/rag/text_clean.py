"""Conservative text cleaning: remove formatting noise, never medical meaning."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence

BROWSER_HEADER = re.compile(
    r"^Source:\s*https?://\S+\s*\|\s*accessed\s*\d{4}-\d{2}-\d{2}.*$",
    re.IGNORECASE,
)
PAGE_NUMBER_LINE = re.compile(r"^\d+\s*/\s*\d+$")
STANDALONE_NUMBER = re.compile(r"^\d{1,4}$")
BULLET_START = re.compile(r"^\s*(?:[-*•▪◦‣]|\d{1,2}[.)])\s+")
SENTENCE_END = re.compile(r"[.!?;:]\s*$")
HYPHEN_BREAK = re.compile(r"([^\s-])-\n([^\W\d_])")
WHITESPACE = re.compile(r"[ \t\f\v]+")
MULTI_NEWLINE = re.compile(r"\n{3,}")

MIN_PAGE_CHARS = 40
REPEAT_FRACTION = 0.40
HEADER_FOOTER_LINES = 3


def normalize_unicode(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u00a0", " ")
    cleaned = []
    for character in text:
        category = unicodedata.category(character)
        if category in {"Cc", "Cf", "Cs"} and character not in "\n\t":
            continue
        if character in {"\u00ad", "\u200b", "\u200c", "\u200d", "\ufeff"}:
            continue
        cleaned.append(character)
    return "".join(cleaned)


def _normalized_line(line: str) -> str:
    return WHITESPACE.sub(" ", line).strip().casefold()


def _drop_repeating_headers_footers(pages: Sequence[str]) -> list[str]:
    if len(pages) < 5:
        return list(pages)
    counts: Counter[str] = Counter()
    for page in pages:
        lines = [line for line in page.splitlines() if line.strip()]
        candidates = lines[:HEADER_FOOTER_LINES] + lines[-HEADER_FOOTER_LINES:]
        for line in set(_normalized_line(item) for item in candidates):
            if 0 < len(line) < 100:
                counts[line] += 1
    threshold = max(2, int(len(pages) * REPEAT_FRACTION + 0.999))
    noise = {line for line, count in counts.items() if count >= threshold}
    if not noise:
        return list(pages)
    result = []
    for page in pages:
        kept = [line for line in page.splitlines() if _normalized_line(line) not in noise]
        result.append("\n".join(kept))
    return result


def _clean_raw_page(text: str) -> str:
    text = normalize_unicode(text)
    lines = text.splitlines()
    last_index = len(lines) - 1
    kept = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if BROWSER_HEADER.match(stripped):
            continue
        if PAGE_NUMBER_LINE.match(stripped):
            continue
        # A bare number is only treated as a page number near a page edge;
        # a number in the middle of the page may be a real measurement.
        near_edge = index < 3 or index > last_index - 3
        if near_edge and STANDALONE_NUMBER.match(stripped):
            continue
        kept.append(line.rstrip())
    return "\n".join(kept)


def _join_hyphenated_words(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        following = match.group(2)
        if following.islower():
            return match.group(1) + following
        return match.group(0)

    return HYPHEN_BREAK.sub(replace, text)


def _reflow_paragraphs(text: str) -> str:
    """Join wrapped lines but keep headings, bullets and paragraph breaks."""
    output: list[str] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            output.append(" ".join(part.strip() for part in paragraph if part.strip()))
            paragraph.clear()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            output.append("")
            continue
        if line.startswith("|"):
            # Markdown table rows must stay on their own line so column
            # header/value/unit links survive cleaning.
            flush()
            output.append(line)
            continue
        if BULLET_START.match(line):
            flush()
            paragraph.append(line)
            continue
        if paragraph:
            previous = paragraph[-1].strip()
            heading_break = (
                len(previous) < 100
                and not SENTENCE_END.search(previous)
                and not BULLET_START.match(previous)
            )
            if SENTENCE_END.search(previous) or heading_break:
                flush()
        paragraph.append(line)
    flush()
    return "\n".join(output)


def clean_text(text: str) -> str:
    """Clean one page: Unicode, browser noise, hyphen breaks, reflow."""
    text = _clean_raw_page(text)
    text = _join_hyphenated_words(text)
    text = _reflow_paragraphs(text)
    text = WHITESPACE.sub(" ", text)
    text = "\n".join(line.strip() for line in text.splitlines())
    text = MULTI_NEWLINE.sub("\n\n", text)
    return text.strip()


def clean_document_pages(pages: Sequence[tuple[int, str]]) -> list[tuple[int, str]]:
    """Clean every page and drop pages that are effectively empty afterwards."""
    raw = [text for _, text in pages]
    raw = [_clean_raw_page(text) for text in raw]
    raw = _drop_repeating_headers_footers(raw)
    result: list[tuple[int, str]] = []
    for (page_number, _), raw_text in zip(pages, raw, strict=True):
        cleaned = clean_text(raw_text)
        if len(cleaned) >= MIN_PAGE_CHARS:
            result.append((page_number, cleaned))
    return result
