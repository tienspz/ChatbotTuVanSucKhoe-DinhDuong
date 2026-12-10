"""Viện Dinh dưỡng Quốc gia: discover and ingest public guidance pages."""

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

SOURCE_ID = "vien_dinh_duong"
HOME_URL = "https://viendinhduong.vn"
MAX_PAGES = 4
MIN_TEXT_CHARACTERS = 400
PAGE_KEYWORDS = (
    "lời khuyên dinh dưỡng",
    "dinh dưỡng hợp lý",
    "nhu cầu dinh dưỡng",
    "tháp dinh dưỡng",
    "chế độ ăn",
    "khuyến nghị dinh dưỡng",
    "dinh dưỡng và sức khỏe",
    "an toàn thực phẩm",
)


def candidate_pages(html: str, *, limit: int = MAX_PAGES) -> tuple[str, ...]:
    """Select same-host guidance links by their visible Vietnamese anchor text."""
    candidates: list[str] = []
    for url, text in extract_anchor_links(html, base_url=HOME_URL):
        if not text or not matches_keywords(f"{text} {url}", PAGE_KEYWORDS):
            continue
        if url.rstrip("/") == HOME_URL.rstrip("/"):
            continue
        if url not in candidates:
            candidates.append(url)
        if len(candidates) >= limit:
            break
    return tuple(candidates)


def parse_article(html: str, *, url: str, index: int) -> ProcessedDocument:
    text = html_to_text(html)
    sections = sections_from_markdown(text)
    if not sections or sum(len(section.text) for section in sections) < MIN_TEXT_CHARACTERS:
        raise ValueError(f"Page contains too little readable text: {url}")
    title = extract_title(html, fallback=f"Viện Dinh dưỡng — bài {index}")
    return ProcessedDocument(
        document_id=f"ing-{SOURCE_ID}-{slugify(title)}-{index}",
        source_id=SOURCE_ID,
        title=title,
        url=url,
        language="vi",
        doc_type="nutrition_guideline",
        audience="consumer",
        license="Public web content; non-commercial research use with attribution",
        sections=sections,
        metadata={
            "publisher": "Viện Dinh dưỡng Quốc gia",
            "original_url": url,
        },
    )


def ingest(spec: SourceSpec, context: SourceContext) -> IngestionResult:
    try:
        home = context.fetcher.get(HOME_URL)
    except FetchError as exc:
        return IngestionResult.failed(SOURCE_ID, str(exc), notes="Homepage fetch failed")

    context.save_raw(SOURCE_ID, "homepage.html", home)
    pages = candidate_pages(home.text)
    if not pages:
        return IngestionResult.skipped(
            SOURCE_ID,
            "No matching public guidance links were discovered on the homepage",
        )

    documents: list[ProcessedDocument] = []
    local_paths: list[str] = [str(context.paths.source_raw_dir(SOURCE_ID) / "homepage.html")]
    errors: list[str] = []
    for index, url in enumerate(pages, start=1):
        try:
            result = context.fetcher.get(url)
        except FetchError as exc:
            errors.append(f"{url}: {exc}")
            continue
        raw_path = context.save_raw(SOURCE_ID, f"page-{index}-{slugify(url.rsplit('/', 1)[-1])}.html", result)
        local_paths.append(str(raw_path))
        try:
            document = parse_article(result.text, url=url, index=index)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if any(existing.document_id == document.document_id for existing in documents):
            document = document.model_copy(
                update={"document_id": f"{document.document_id}-{index}"}
            )
        documents.append(document)

    if not documents:
        return IngestionResult.failed(
            SOURCE_ID,
            "Every discovered page failed text extraction" + (f" ({'; '.join(errors[:2])})" if errors else ""),
        )

    note = f"Ingested {len(documents)} public guidance pages discovered from {HOME_URL}"
    if errors:
        note += f"; skipped {len(errors)} page(s)"
    return IngestionResult(
        source_id=SOURCE_ID,
        status="OK",
        notes=note,
        documents=tuple(documents),
        urls=tuple(document.url for document in documents),
        local_paths=tuple(local_paths),
        http_status=home.status_code,
        content_type=home.content_type,
        bytes_written=home.size,
        checksum_sha256=home.sha256,
    )
