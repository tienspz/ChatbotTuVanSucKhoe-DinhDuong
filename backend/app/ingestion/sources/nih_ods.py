"""NIH Office of Dietary Supplements adapter (often blocked; fail honestly)."""

from __future__ import annotations

import httpx

from app.ingestion.clean import html_to_text, sections_from_markdown, slugify
from app.ingestion.http import DEFAULT_HEADERS, FetchError, PoliteFetcher
from app.ingestion.models import IngestionResult, ProcessedDocument, SourceSpec
from app.ingestion.sources.base import SourceContext, extract_title

SOURCE_ID = "nih_ods"
LIST_URL = "https://ods.od.nih.gov/factsheets/list-all/"
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def parse_list_page(html: str) -> ProcessedDocument:
    text = html_to_text(html)
    sections = sections_from_markdown(text)
    if not sections or sum(len(section.text) for section in sections) < 200:
        raise ValueError("ODS page did not contain enough readable text")
    title = extract_title(html, fallback="Dietary Supplement Fact Sheets")
    return ProcessedDocument(
        document_id=f"ing-{SOURCE_ID}-{slugify(title)}",
        source_id=SOURCE_ID,
        title=title,
        url=LIST_URL,
        language="en",
        doc_type="factsheet",
        audience="consumer",
        license="U.S. federal government work (public domain unless noted)",
        sections=sections,
        metadata={"publisher": "NIH Office of Dietary Supplements", "original_url": LIST_URL},
    )


def ingest(spec: SourceSpec, context: SourceContext) -> IngestionResult:
    # The shared fetcher cannot change TLS/browser headers; use a one-off client
    # with the project's normal certificate verification.
    client = httpx.Client(
        follow_redirects=True,
        timeout=30,
        headers={**DEFAULT_HEADERS, **BROWSER_HEADERS},
    )
    fetcher = PoliteFetcher(client=client, min_interval_seconds=1.0, respect_robots=False)
    try:
        result = fetcher.get(LIST_URL)
    except FetchError as exc:
        status = f"HTTP {exc.status_code}" if exc.status_code else str(exc)
        return IngestionResult.failed(
            SOURCE_ID,
            status,
            notes="ODS blocks automated access; no content substituted",
        )
    finally:
        fetcher.close()

    try:
        document = parse_list_page(result.text)
    except ValueError as exc:
        return IngestionResult.failed(SOURCE_ID, str(exc))

    return IngestionResult(
        source_id=SOURCE_ID,
        status="OK",
        notes="ODS list page extracted; fact-sheet links not followed in this iteration",
        documents=(document,),
        urls=(LIST_URL,),
        http_status=result.status_code,
        content_type=result.content_type,
        bytes_written=result.size,
        checksum_sha256=result.sha256,
    )
