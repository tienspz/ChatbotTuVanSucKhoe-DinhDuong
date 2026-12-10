"""Unicode-safe text cleaning, HTML extraction and JSONL helpers."""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable

from app.ingestion.models import DocumentSection, ProcessedDocument

SKIP_TAGS = {
    "script",
    "style",
    "noscript",
    "nav",
    "header",
    "footer",
    "aside",
    "form",
    "button",
    "svg",
    "iframe",
    "canvas",
    "template",
}
BLOCK_TAGS = {
    "p",
    "div",
    "section",
    "article",
    "main",
    "br",
    "tr",
    "table",
    "ul",
    "ol",
    "blockquote",
    "figure",
    "figcaption",
    "pre",
    "hr",
}
HEADING_TAGS = {"h1": "#", "h2": "##", "h3": "###", "h4": "####", "h5": "#####", "h6": "######"}
BOILERPLATE_LINES = {
    "skip to main content",
    "skip to content",
    "menu",
    "search",
    "share",
    "print",
    "back to top",
    "home",
}
CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
MARKDOWN_HEADING_PATTERN = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*$")


class _HTMLExtractor(HTMLParser):
    """Small dependency-free main-content extractor with nav/footer removal."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._body: list[str] = []
        self._main: list[str] = []
        self._main_depth = 0
        self._skip_stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self._skip_stack:
            if tag == self._skip_stack[-1]:
                self._skip_stack.append(tag)
            return
        if tag in SKIP_TAGS:
            self._skip_stack.append(tag)
            return
        if tag in {"main", "article"}:
            self._main_depth += 1
        if tag in HEADING_TAGS:
            self._emit("\n\n" + HEADING_TAGS[tag] + " ")
        elif tag == "li":
            self._emit("\n- ")
        elif tag in BLOCK_TAGS:
            self._emit("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._skip_stack:
            if tag == self._skip_stack[-1]:
                self._skip_stack.pop()
            return
        if tag in {"main", "article"}:
            self._main_depth = max(0, self._main_depth - 1)
        if tag in HEADING_TAGS or tag in BLOCK_TAGS:
            self._emit("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_stack:
            return
        collapsed = re.sub(r"\s+", " ", data)
        if collapsed.strip():
            self._emit(collapsed)

    def _emit(self, text: str) -> None:
        self._body.append(text)
        if self._main_depth > 0:
            self._main.append(text)

    def result(self) -> str:
        body = "".join(self._body)
        main = "".join(self._main)
        if len(main.strip()) >= 200 and len(main.strip()) >= len(body.strip()) * 0.15:
            return clean_text(main)
        return clean_text(body)


def html_to_text(html: str) -> str:
    """Extract readable text, prefer ``main``/``article`` and drop navigation chrome."""
    if not html or not html.strip():
        return ""
    parser = _HTMLExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        # HTMLParser is tolerant, but a malformed document must never break ingestion.
        return clean_text(re.sub(r"<[^>]+>", " ", html))
    return parser.result()


def clean_text(text: str) -> str:
    """Normalize Vietnamese text while preserving headings, lists and paragraphs."""
    if not text:
        return ""
    value = unicodedata.normalize("NFC", text)
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = value.replace("\xa0", " ").replace("\u3000", " ")
    value = ZERO_WIDTH.sub("", value)
    value = CONTROL_CHARACTERS.sub("", value)
    value = re.sub(r"-\n(?=[A-Za-zÀ-ỹ0-9])", "", value)
    value = re.sub(r"(?<=[a-zà-ỹ0-9,])\n(?=[a-zà-ỹ])", " ", value)
    value = re.sub(r"[ \t]+", " ", value)
    lines = [line.strip() for line in value.split("\n")]
    value = "\n".join(lines)
    value = _remove_repeated_lines(value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip() + ("\n" if value.strip() else "")


def _remove_repeated_lines(text: str) -> str:
    lines = text.split("\n")
    counts = Counter(line for line in lines if line and not line.startswith("#"))
    removable = {
        line
        for line, count in counts.items()
        if count >= 3 and len(line) <= 100 and line.casefold() not in BOILERPLATE_LINES
    }
    if not removable:
        return text
    kept: list[str] = []
    previous_blank = False
    for line in lines:
        if line in removable:
            continue
        if not line:
            if previous_blank:
                continue
            previous_blank = True
        else:
            previous_blank = False
        kept.append(line)
    return "\n".join(kept)


def sections_from_markdown(text: str) -> tuple[DocumentSection, ...]:
    """Split Markdown-ish text into sections, keeping the heading separately.

    ``ProcessedDocument.plain_text`` writes headings back out, so the clean TXT
    consumed by the existing loader keeps the same structure.
    """
    source = clean_text(text)
    sections: list[DocumentSection] = []
    heading: str | None = None
    body: list[str] = []

    def flush() -> None:
        content = "\n".join(body).strip()
        if content:
            sections.append(DocumentSection(heading=heading, text=content))
        body.clear()

    for line in source.splitlines():
        match = MARKDOWN_HEADING_PATTERN.match(line)
        if match:
            flush()
            heading = match.group(1).strip()
            continue
        body.append(line)
    flush()

    if not sections:
        content = source.strip()
        if content:
            sections.append(DocumentSection(text=content))
    return tuple(sections)


def slugify(value: str, *, fallback: str = "document") -> str:
    """ASCII, URL-safe slug with Vietnamese diacritics removed."""
    text = unicodedata.normalize("NFC", value)
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(character for character in text if unicodedata.category(character) != "Mn")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return (text[:80] or fallback).strip("-")


def write_documents_jsonl(path: Path, documents: Iterable[ProcessedDocument]) -> int:
    """Atomically write documents as UTF-8 JSONL; return the number of records."""
    resolved = path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    temporary = resolved.with_suffix(resolved.suffix + ".tmp")
    count = 0
    with temporary.open("w", encoding="utf-8", newline="\n") as target:
        for document in documents:
            target.write(document.model_dump_json())
            target.write("\n")
            count += 1
    temporary.replace(resolved)
    return count


def read_documents_jsonl(path: Path) -> tuple[ProcessedDocument, ...]:
    documents: list[ProcessedDocument] = []
    with path.open("r", encoding="utf-8-sig") as source:
        for line_number, line in enumerate(source, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                documents.append(ProcessedDocument.model_validate_json(stripped))
            except Exception as exc:
                raise ValueError(f"Invalid document JSONL at line {line_number}: {exc}") from exc
    return tuple(documents)
