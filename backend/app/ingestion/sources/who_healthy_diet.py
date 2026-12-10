"""WHO healthy-diet fact sheet adapter."""

from __future__ import annotations

from app.ingestion.clean import html_to_text, sections_from_markdown, slugify
from app.ingestion.http import FetchError
from app.ingestion.models import IngestionResult, ProcessedDocument, SourceSpec
from app.ingestion.sources.base import SourceContext, extract_title

SOURCE_ID = "who_healthy_diet"
FACT_SHEET_URL = "https://www.who.int/news-room/fact-sheets/detail/healthy-diet"
MIN_TEXT_CHARACTERS = 500


def parse_who_html(html: str) -> ProcessedDocument:
    """Parse the rendered WHO fact sheet without inventing missing fields."""
    text = html_to_text(html)
    sections = sections_from_markdown(text)
    if not sections or sum(len(section.text) for section in sections) < MIN_TEXT_CHARACTERS:
        raise ValueError("WHO page did not contain enough readable text")

    title = extract_title(html, fallback="Healthy diet — WHO fact sheet")
    return ProcessedDocument(
        document_id=f"ing-{SOURCE_ID}-{slugify(title)}",
        source_id=SOURCE_ID,
        title=title,
        url=FACT_SHEET_URL,
        language="en",
        doc_type="factsheet",
        audience="consumer",
        license="CC BY-NC-SA 3.0 IGO",
        sections=sections,
        metadata={
            "publisher": "World Health Organization",
            "source_kind": "fact_sheet",
            "original_url": FACT_SHEET_URL,
        },
    )


def ingest(spec: SourceSpec, context: SourceContext) -> IngestionResult:
    try:
        result = context.fetcher.get(FACT_SHEET_URL)
    except FetchError as exc:
        return IngestionResult.failed(SOURCE_ID, str(exc), notes="WHO fact sheet fetch failed")

    raw_path = context.save_raw(SOURCE_ID, "healthy-diet.html", result)
    try:
        document = parse_who_html(result.text)
    except ValueError as exc:
        return IngestionResult.failed(
            SOURCE_ID,
            str(exc),
            notes=f"Downloaded {result.size} bytes but text extraction was insufficient",
        )

    return IngestionResult(
        source_id=SOURCE_ID,
        status="OK",
        notes="WHO healthy diet fact sheet extracted from public page",
        documents=(document,),
        urls=(FACT_SHEET_URL,),
        local_paths=(str(raw_path),),
        http_status=result.status_code,
        content_type=result.content_type,
        bytes_written=result.size,
        checksum_sha256=result.sha256,
    )
