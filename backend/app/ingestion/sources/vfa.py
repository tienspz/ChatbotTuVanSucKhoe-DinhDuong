"""Cục An toàn thực phẩm adapter (legacy TLS context, public pages only)."""

from __future__ import annotations

from app.ingestion.clean import html_to_text, sections_from_markdown, slugify
from app.ingestion.http import FetchError
from app.ingestion.models import IngestionResult, ProcessedDocument, SourceSpec
from app.ingestion.sources.base import (
    SourceContext,
    extract_anchor_links,
    extract_title,
    matches_keywords,
)
from app.ingestion.sources.legacy_web import build_legacy_fetcher

SOURCE_ID = "vfa"
HOME_URL = "https://vfa.gov.vn"
MAX_PAGES = 3
MIN_TEXT_CHARACTERS = 400
PAGE_KEYWORDS = ("an toàn thực phẩm", "dinh dưỡng", "cảnh báo", "khuyến cáo")


def parse_page(html: str, *, url: str, index: int) -> ProcessedDocument:
    text = html_to_text(html)
    sections = sections_from_markdown(text)
    if not sections or sum(len(section.text) for section in sections) < MIN_TEXT_CHARACTERS:
        raise ValueError(f"Page contains too little readable text: {url}")
    title = extract_title(html, fallback=f"Cục An toàn thực phẩm — trang {index}")
    return ProcessedDocument(
        document_id=f"ing-{SOURCE_ID}-{slugify(title)}-{index}",
        source_id=SOURCE_ID,
        title=title,
        url=url,
        language="vi",
        doc_type="food_safety_guideline",
        audience="consumer",
        license="Vietnamese government public information",
        sections=sections,
        metadata={"publisher": "Cục An toàn thực phẩm", "original_url": url},
    )


def ingest(spec: SourceSpec, context: SourceContext) -> IngestionResult:
    fetcher = build_legacy_fetcher()
    try:
        home = fetcher.get(HOME_URL)
        pages = [HOME_URL]
        for url, text in extract_anchor_links(home.text, base_url=HOME_URL):
            if len(pages) >= MAX_PAGES:
                break
            if text and matches_keywords(text, PAGE_KEYWORDS) and url not in pages:
                pages.append(url)

        documents: list[ProcessedDocument] = []
        errors: list[str] = []
        for index, url in enumerate(pages, start=1):
            try:
                page = home if url == HOME_URL else fetcher.get(url)
                documents.append(parse_page(page.text, url=url, index=index))
            except (FetchError, ValueError) as exc:
                errors.append(f"{url}: {exc}")
    except FetchError as exc:
        return IngestionResult.failed(
            SOURCE_ID,
            str(exc),
            notes="TLS/certificate or network failure; certificate verification was not disabled",
        )
    finally:
        fetcher.close()

    if not documents:
        return IngestionResult.failed(
            SOURCE_ID,
            "No readable page" + (f" ({errors[0]})" if errors else ""),
        )

    note = f"Ingested {len(documents)} public food-safety pages; TLS legacy context used without bypassing verification"
    return IngestionResult(
        source_id=SOURCE_ID,
        status="OK",
        notes=note,
        documents=tuple(documents),
        urls=tuple(document.url for document in documents),
        http_status=home.status_code,
        content_type=home.content_type,
        bytes_written=home.size,
        checksum_sha256=home.sha256,
    )
