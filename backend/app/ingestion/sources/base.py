"""Shared context and helpers for source adapters."""

from __future__ import annotations

import hashlib
import html as html_module
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping
from urllib.parse import urljoin, urlparse

from app.ingestion.http import FetchResult, PoliteFetcher
from app.ingestion.manifest import SourceManifestEntry
from app.ingestion.models import ProcessedDocument
from app.ingestion.paths import IngestionPaths

ANCHOR_PATTERN = re.compile(
    r"<a\b[^>]*?href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
    re.IGNORECASE | re.DOTALL,
)
H1_PATTERN = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.IGNORECASE | re.DOTALL)
TITLE_PATTERN = re.compile(r"<title\b[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
TAG_PATTERN = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class SourceContext:
    paths: IngestionPaths
    fetcher: PoliteFetcher
    previous: SourceManifestEntry | None = None
    api_keys: Mapping[str, str] = field(default_factory=dict)

    def save_raw(self, source_id: str, filename: str, result: FetchResult) -> Path:
        target = self.paths.source_raw_dir(source_id) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(result.content)
        os.replace(temporary, target)
        return target

    def save_text(self, source_id: str, filename: str, text: str) -> Path:
        target = self.paths.source_raw_dir(source_id) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, target)
        return target


def checksum_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def append_metadata(
    document: ProcessedDocument,
    **extra: str | int | float | bool | None,
) -> ProcessedDocument:
    metadata = dict(document.metadata)
    metadata.update(extra)
    return document.model_copy(update={"metadata": metadata})


def strip_markup(value: str) -> str:
    """Remove tags/entities and collapse whitespace in a short HTML fragment."""
    text = TAG_PATTERN.sub(" ", value)
    text = html_module.unescape(text)
    return " ".join(text.split())


def extract_title(html: str, *, fallback: str) -> str:
    """Prefer the page H1, then ``<title>``; never invent a title."""
    for pattern in (H1_PATTERN, TITLE_PATTERN):
        match = pattern.search(html)
        if match:
            title = strip_markup(match.group(1))
            if title:
                return title[:300]
    return fallback


def extract_anchor_links(html: str, *, base_url: str) -> tuple[tuple[str, str], ...]:
    """Return deduplicated ``(absolute_url, anchor_text)`` pairs on the same host."""
    base_host = urlparse(base_url).netloc.lower()
    seen: set[str] = set()
    links: list[tuple[str, str]] = []
    for href, raw_text in ANCHOR_PATTERN.findall(html):
        href = html_module.unescape(href).strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        absolute = urljoin(base_url, href)
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() != base_host:
            continue
        clean_url = absolute.split("#", 1)[0]
        if clean_url in seen:
            continue
        seen.add(clean_url)
        links.append((clean_url, strip_markup(raw_text)))
    return tuple(links)


def matches_keywords(text: str, keywords: tuple[str, ...]) -> bool:
    lowered = text.casefold()
    return any(keyword.casefold() in lowered for keyword in keywords)
