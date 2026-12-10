"""MedlinePlus bulk XML adapter (English health topics)."""

from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree

from app.ingestion.clean import html_to_text, sections_from_markdown, slugify
from app.ingestion.http import FetchError
from app.ingestion.models import IngestionResult, ProcessedDocument, SourceSpec
from app.ingestion.sources.base import (
    SourceContext,
    extract_anchor_links,
    extract_title,
    matches_keywords,
)

SOURCE_ID = "medlineplus"
XML_PAGE_URL = "https://medlineplus.gov/xml.html"
HTML_INDEX_URL = "https://medlineplus.gov/foodandnutrition.html"
ZIP_PATTERN = re.compile(
    r"https://medlineplus\.gov/xml/mplus_topics_compressed_(\d{4}-\d{2}-\d{2})\.zip",
    re.IGNORECASE,
)
TOPIC_LIMIT = 30
HTML_TOPIC_LIMIT = 20
MIN_SUMMARY_CHARACTERS = 80
MIN_HTML_TOPIC_CHARACTERS = 400
HTML_TOPIC_KEYWORDS = (
    "nutrition",
    "vitamin",
    "mineral",
    "calcium",
    "iron",
    "fiber",
    "sodium",
    "obesity",
    "food safety",
    "diet",
    "folate",
    "potassium",
    "protein",
    "carbohydrate",
    "fat",
    "cholesterol",
)
RELEVANT_KEYWORDS = (
    "nutrition",
    "diet",
    "dietary",
    "vitamin",
    "mineral",
    "obesity",
    "weight",
    "diabetes",
    "hypertension",
    "cholesterol",
    "heart disease",
    "food safety",
    "foodborne",
    "fiber",
    "protein",
    "calcium",
    "iron",
    "folate",
    "sodium",
    "breastfeeding",
    "pregnancy",
    "eating disorder",
    "child nutrition",
    "malnutrition",
    "metabolic syndrome",
)


class MedlinePlusError(ValueError):
    """Raised when the bulk archive or a topic cannot be parsed."""


def discover_latest_zip(html: str) -> str:
    matches = ZIP_PATTERN.findall(html)
    if not matches:
        raise MedlinePlusError("No MedlinePlus topic archive link found on the XML page")
    latest = max(matches)
    return f"https://medlineplus.gov/xml/mplus_topics_compressed_{latest}.zip"


def _topic_text(topic: ElementTree.Element, tag: str) -> str:
    value = topic.findtext(tag)
    return (value or "").strip()


def _topic_title(topic: ElementTree.Element) -> str:
    return (topic.get("title") or topic.findtext("title") or "").strip()


def topic_is_relevant(topic: ElementTree.Element) -> bool:
    title = _topic_title(topic)
    meta = topic.get("meta-desc", "")
    summary = _topic_text(topic, "full-summary")
    haystack = " ".join((title, meta, summary)).casefold()
    return any(keyword in haystack for keyword in RELEVANT_KEYWORDS)


def parse_topic(topic: ElementTree.Element) -> ProcessedDocument | None:
    title = _topic_title(topic)
    url = topic.get("url", "").strip()
    raw_summary = _topic_text(topic, "full-summary")
    if not title or not url.startswith("https://medlineplus.gov/"):
        return None

    summary_text = html_to_text(raw_summary)
    if len(summary_text.strip()) < MIN_SUMMARY_CHARACTERS:
        return None

    also_called = [
        (element.text or "").strip()
        for element in topic.findall("also-called")
        if (element.text or "").strip()
    ]
    blocks: list[str] = []
    if also_called:
        blocks.append("## Also called")
        blocks.append(", ".join(also_called))
    blocks.append("## Summary")
    blocks.append(summary_text)
    sections = sections_from_markdown("\n\n".join(blocks))
    if not sections:
        return None

    topic_id = topic.get("id", "").strip() or slugify(title)
    return ProcessedDocument(
        document_id=f"ing-{SOURCE_ID}-{slugify(topic_id)}-{slugify(title)}",
        source_id=SOURCE_ID,
        title=title,
        url=url,
        language="en",
        doc_type="health_topic",
        audience="consumer",
        license="MedlinePlus content is public domain unless otherwise noted",
        sections=sections,
        metadata={
            "publisher": "U.S. National Library of Medicine",
            "medlineplus_id": topic_id,
            "original_url": url,
        },
    )


def select_topics(xml_bytes: bytes, *, limit: int = TOPIC_LIMIT) -> tuple[ProcessedDocument, ...]:
    try:
        root = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as exc:
        raise MedlinePlusError(f"Invalid MedlinePlus XML: {exc}") from exc

    documents: list[ProcessedDocument] = []
    seen_urls: set[str] = set()
    for topic in root.iter("health-topic"):
        if len(documents) >= limit:
            break
        if topic.get("language", "English").casefold() != "english":
            continue
        if not topic_is_relevant(topic):
            continue
        document = parse_topic(topic)
        if document is None or document.url in seen_urls:
            continue
        seen_urls.add(document.url)
        documents.append(document)
    return tuple(documents)


def extract_xml_from_zip(content: bytes) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            candidates = [name for name in archive.namelist() if name.lower().endswith(".xml")]
            if not candidates:
                raise MedlinePlusError("MedlinePlus archive contains no XML file")
            return archive.read(candidates[0])
    except zipfile.BadZipFile as exc:
        raise MedlinePlusError(f"Invalid MedlinePlus ZIP archive: {exc}") from exc


def discover_html_topics(html: str, *, limit: int = HTML_TOPIC_LIMIT) -> tuple[tuple[str, str], ...]:
    """Select allowed MedlinePlus topic pages from the Food and Nutrition index."""
    selected: list[tuple[str, str]] = []
    seen: set[str] = set()
    for url, text in extract_anchor_links(html, base_url=HTML_INDEX_URL):
        if url in seen or "/xml/" in url or "/spanish/" in url or "/ency/" in url:
            continue
        if not text or not matches_keywords(text, HTML_TOPIC_KEYWORDS):
            continue
        seen.add(url)
        selected.append((url, text))
        if len(selected) >= limit:
            break
    return tuple(selected)


def parse_html_topic(html: str, *, url: str, index: int) -> ProcessedDocument:
    text = html_to_text(html)
    sections = sections_from_markdown(text)
    if not sections or sum(len(section.text) for section in sections) < MIN_HTML_TOPIC_CHARACTERS:
        raise MedlinePlusError(f"Topic page contains too little readable text: {url}")
    title = extract_title(html, fallback=f"MedlinePlus topic {index}")
    return ProcessedDocument(
        document_id=f"ing-{SOURCE_ID}-html-{slugify(title)}-{index}",
        source_id=SOURCE_ID,
        title=title,
        url=url,
        language="en",
        doc_type="health_topic",
        audience="consumer",
        license="MedlinePlus content is public domain unless otherwise noted",
        sections=sections,
        metadata={
            "publisher": "U.S. National Library of Medicine",
            "original_url": url,
            "acquisition": "html_fallback",
        },
    )


def _ingest_html_fallback(context: SourceContext, bulk_error: Exception) -> IngestionResult:
    try:
        index = context.fetcher.get(HTML_INDEX_URL)
    except FetchError as exc:
        return IngestionResult.failed(
            SOURCE_ID,
            f"Bulk XML unavailable ({bulk_error}); HTML fallback also failed: {exc}",
            notes="MedlinePlus remains FAILED; no content substituted",
        )

    index_path = context.save_raw(SOURCE_ID, "food-and-nutrition.html", index)
    topics = discover_html_topics(index.text)
    if not topics:
        return IngestionResult.failed(
            SOURCE_ID,
            f"Bulk XML unavailable ({bulk_error}); no topic links discovered in HTML fallback",
        )

    documents: list[ProcessedDocument] = []
    local_paths: list[str] = [str(index_path)]
    errors: list[str] = []
    for page_index, (url, _) in enumerate(topics, start=1):
        try:
            page = context.fetcher.get(url)
        except FetchError as exc:
            errors.append(f"{url}: {exc}")
            continue
        raw_path = context.save_raw(SOURCE_ID, f"topic-{page_index}-{slugify(url.rsplit('/', 1)[-1])}.html", page)
        local_paths.append(str(raw_path))
        try:
            documents.append(parse_html_topic(page.text, url=url, index=page_index))
        except MedlinePlusError as exc:
            errors.append(str(exc))

    if not documents:
        return IngestionResult.failed(
            SOURCE_ID,
            f"Bulk XML unavailable ({bulk_error}); HTML fallback produced no readable topics",
        )

    note = (
        f"Bulk XML blocked by robots.txt; ingested {len(documents)} allowed HTML topic pages "
        "discovered from the Food and Nutrition index"
    )
    if errors:
        note += f"; skipped {len(errors)} page(s)"
    return IngestionResult(
        source_id=SOURCE_ID,
        status="OK",
        notes=note,
        documents=tuple(documents),
        urls=tuple(document.url for document in documents),
        local_paths=tuple(local_paths),
        http_status=index.status_code,
        content_type=index.content_type,
        bytes_written=index.size,
        checksum_sha256=index.sha256,
    )


def ingest(spec: SourceSpec, context: SourceContext) -> IngestionResult:
    try:
        page = context.fetcher.get(XML_PAGE_URL)
        zip_url = discover_latest_zip(page.text)
        archive = context.fetcher.get(zip_url)
    except (FetchError, MedlinePlusError) as exc:
        return _ingest_html_fallback(context, exc)

    raw_path = context.save_raw(SOURCE_ID, zip_url.rsplit("/", 1)[-1], archive)
    try:
        documents = select_topics(extract_xml_from_zip(archive.content))
    except MedlinePlusError as exc:
        return _ingest_html_fallback(context, exc)

    if not documents:
        return _ingest_html_fallback(
            context,
            MedlinePlusError("No relevant English nutrition/health topics found in the archive"),
        )

    return IngestionResult(
        source_id=SOURCE_ID,
        status="OK",
        notes=f"Selected {len(documents)} nutrition/health-related English topics from bulk XML",
        documents=documents,
        urls=tuple(document.url for document in documents),
        local_paths=(str(raw_path),),
        http_status=archive.status_code,
        content_type=archive.content_type,
        bytes_written=archive.size,
        checksum_sha256=archive.sha256,
    )
