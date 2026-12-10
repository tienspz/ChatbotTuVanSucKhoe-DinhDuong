"""Export public-domain MedlinePlus health-topic summaries to validated PDFs."""

from __future__ import annotations

import argparse
import csv
import html
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from lxml import html as lxml_html
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright


PROJECT_ROOT = Path(__file__).resolve().parents[2]
INDEX_URL = "https://medlineplus.gov/foodandnutrition.html"
ROBOTS_URL = "https://medlineplus.gov/robots.txt"
SOURCE_NAME = "MedlinePlus, National Library of Medicine"
USER_AGENT = "HealthNutritionBot-Research/1.0"
DEFAULT_CSV = (
    PROJECT_ROOT
    / "artifacts"
    / "ingestion_data"
    / "raw"
    / "medlineplus"
    / "medlineplus_food_nutrition_urls.csv"
)
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "raw" / "medlineplus" / "pdf"
DEFAULT_TEXT_INPUT = (
    PROJECT_ROOT
    / "artifacts"
    / "ingestion_data"
    / "raw"
    / "health-nutrition"
    / "documents"
    / "ingested"
    / "medlineplus"
)
DEFAULT_METADATA_JSONL = (
    PROJECT_ROOT
    / "artifacts"
    / "ingestion_data"
    / "processed"
    / "documents"
    / "medlineplus.jsonl"
)
MANIFEST_FIELDS = (
    "title",
    "url",
    "filename",
    "so_trang",
    "so_ky_tu",
    "ngay_tai",
    "trang_thai",
    "ghi_chu",
)
MINIMUM_TEXT_LENGTH = 80
BLOCKED_PAGE_TERMS = (
    "access denied",
    "captcha",
    "verify you are human",
    "too many requests",
    "403 forbidden",
)
logger = logging.getLogger("medlineplus_pdf")


@dataclass(frozen=True)
class Topic:
    title: str
    url: str
    filename: str


@dataclass(frozen=True)
class PdfQuality:
    valid: bool
    page_count: int
    character_count: int
    reason: str = ""


@dataclass(frozen=True)
class ManifestRow:
    title: str
    url: str
    filename: str
    page_count: int
    character_count: int
    download_date: str
    status: str
    note: str

    def as_csv_row(self) -> dict[str, str | int]:
        return {
            "title": self.title,
            "url": self.url,
            "filename": self.filename,
            "so_trang": self.page_count,
            "so_ky_tu": self.character_count,
            "ngay_tai": self.download_date,
            "trang_thai": self.status,
            "ghi_chu": self.note,
        }


class RateLimitedClient:
    """Make sequential HTTP requests and enforce a minimum inter-request delay."""

    def __init__(self, delay_seconds: float) -> None:
        self.delay_seconds = delay_seconds
        self.last_request_at: float | None = None
        self.client = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=httpx.Timeout(60.0),
            follow_redirects=True,
        )

    def close(self) -> None:
        self.client.close()

    def get(self, url: str) -> httpx.Response:
        if self.last_request_at is not None:
            elapsed = time.monotonic() - self.last_request_at
            remaining = self.delay_seconds - elapsed
            if remaining > 0:
                time.sleep(remaining)
        try:
            response = self.client.get(url)
        finally:
            self.last_request_at = time.monotonic()
        return response


class PdfRenderer:
    """Render self-contained HTML without making browser requests to the source site."""

    def __init__(self, browser_executable: Path | None = None) -> None:
        self.browser_executable = browser_executable or find_browser_executable()
        self._playwright = None
        self._browser = None
        self._page = None

    def __enter__(self) -> PdfRenderer:
        self._playwright = sync_playwright().start()
        launch_options: dict[str, object] = {"headless": True}
        if self.browser_executable is not None:
            launch_options["executable_path"] = str(self.browser_executable)
        self._browser = self._playwright.chromium.launch(**launch_options)
        self._page = self._browser.new_page()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        if self._browser is not None:
            self._browser.close()
        if self._playwright is not None:
            self._playwright.stop()

    def render(self, document_html: str, output_path: Path) -> None:
        if self._page is None:
            raise RuntimeError("PDF renderer has not been started.")
        self._page.set_content(document_html, wait_until="networkidle", timeout=60_000)
        self._page.emulate_media(media="print")
        self._page.pdf(
            path=str(output_path),
            format="A4",
            margin={
                "top": "14mm",
                "right": "14mm",
                "bottom": "14mm",
                "left": "14mm",
            },
            print_background=True,
            prefer_css_page_size=True,
        )


def find_browser_executable() -> Path | None:
    configured_path = os.environ.get("CHROME_PATH")
    candidates = [Path(configured_path)] if configured_path else []
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    program_files_x86 = Path(
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    )
    local_app_data = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates.extend(
        [
            program_files / "Google" / "Chrome" / "Application" / "chrome.exe",
            program_files_x86
            / "Microsoft"
            / "Edge"
            / "Application"
            / "msedge.exe",
            program_files / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            local_app_data
            / "Google"
            / "Chrome"
            / "Application"
            / "chrome.exe",
            local_app_data
            / "Microsoft"
            / "Edge"
            / "Application"
            / "msedge.exe",
        ]
    )
    return next((candidate for candidate in candidates if candidate.is_file()), None)


def check_robots(client: RateLimitedClient) -> RobotFileParser:
    response = client.get(ROBOTS_URL)
    if response.status_code in {403, 429}:
        raise RuntimeError(
            f"robots.txt returned HTTP {response.status_code}; no pages were fetched."
        )
    if response.status_code != 200:
        raise RuntimeError(
            f"Could not verify robots.txt (HTTP {response.status_code}); "
            "no pages were fetched."
        )

    parser = RobotFileParser(ROBOTS_URL)
    parser.parse(response.text.splitlines())
    return parser


def _topic_from_url(title: str, url: str) -> Topic:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.netloc.lower() != "medlineplus.gov"
        or parsed.query
        or parsed.fragment
        or not re.fullmatch(r"/[a-z0-9-]+\.html", parsed.path)
    ):
        raise ValueError(f"Only canonical MedlinePlus topic URLs are allowed: {url}")
    slug = Path(parsed.path).stem
    return Topic(title=title.strip(), url=url, filename=f"{slug}.pdf")


def discover_topics(index_html: bytes) -> list[Topic]:
    """Extract unique English topic pages from the Food and Nutrition list."""
    try:
        tree = lxml_html.fromstring(index_html)
    except (lxml_html.ParserError, ValueError) as exc:
        raise ValueError(f"Could not parse the MedlinePlus topic index: {exc}") from exc

    content = tree.xpath('//*[@id="mplus-content"]')
    if not content:
        raise ValueError("The MedlinePlus topic index has no #mplus-content region.")

    topics: list[Topic] = []
    seen_urls: set[str] = set()
    topic_links = content[0].xpath(
        './/li[contains(concat(" ", normalize-space(@class), " "), " item ")]//a[@href]'
    )
    for anchor in topic_links:
        url = urljoin(INDEX_URL, anchor.get("href", "").strip())
        parsed = urlsplit(url)
        title = " ".join(anchor.text_content().split())
        if (
            not title
            or parsed.scheme != "https"
            or parsed.netloc.lower() != "medlineplus.gov"
            or parsed.path.startswith("/spanish/")
            or not parsed.path.endswith(".html")
        ):
            continue
        if url in seen_urls:
            continue
        topic = _topic_from_url(title, url)
        topics.append(topic)
        seen_urls.add(url)

    if not topics:
        raise ValueError("No English topic pages were found in the MedlinePlus index.")
    return topics


def write_topics_csv(csv_path: Path, topics: list[Topic]) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=("title", "url", "filename"))
        writer.writeheader()
        for topic in topics:
            writer.writerow(
                {"title": topic.title, "url": topic.url, "filename": topic.filename}
            )


def read_topics_csv(csv_path: Path) -> list[Topic]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not reader.fieldnames or not {"title", "url", "filename"}.issubset(
            reader.fieldnames
        ):
            raise ValueError("The topic CSV must include title,url,filename columns.")

        topics: list[Topic] = []
        seen_urls: set[str] = set()
        seen_filenames: set[str] = set()
        for line_number, row in enumerate(reader, start=2):
            title = (row.get("title") or "").strip()
            url = (row.get("url") or "").strip()
            filename = (row.get("filename") or "").strip()
            if not title or not url or not filename:
                raise ValueError(f"Topic CSV row {line_number} has an empty field.")
            topic = _topic_from_url(title, url)
            if filename != topic.filename:
                raise ValueError(
                    f"Topic CSV row {line_number} filename must be {topic.filename}."
                )
            if url in seen_urls or filename in seen_filenames:
                raise ValueError(f"Topic CSV row {line_number} is a duplicate.")
            topics.append(topic)
            seen_urls.add(url)
            seen_filenames.add(filename)

    if not topics:
        raise ValueError(f"The topic CSV has no rows: {csv_path}")
    return topics


def _normalized_text(value: str) -> str:
    return "".join(character.casefold() for character in value if character.isalnum())


def validate_pdf(path: Path, expected_title: str) -> PdfQuality:
    if not path.is_file() or path.stat().st_size == 0:
        return PdfQuality(False, 0, 0, "PDF is missing or empty.")
    try:
        reader = PdfReader(path, strict=True)
        text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    except (OSError, PdfReadError, ValueError) as exc:
        return PdfQuality(False, 0, 0, f"PDF could not be opened: {exc}")

    page_count = len(reader.pages)
    character_count = len(text)
    if page_count < 1:
        return PdfQuality(False, page_count, character_count, "PDF has no pages.")
    if character_count < MINIMUM_TEXT_LENGTH:
        return PdfQuality(
            False,
            page_count,
            character_count,
            f"Extracted text is shorter than {MINIMUM_TEXT_LENGTH} characters.",
        )

    normalized_text = _normalized_text(text)
    normalized_title = _normalized_text(expected_title)
    if not normalized_title or normalized_title not in normalized_text:
        return PdfQuality(False, page_count, character_count, "Page title is missing.")
    lowered_text = text.casefold()
    blocked_term = next(
        (term for term in BLOCKED_PAGE_TERMS if term in lowered_text), None
    )
    if blocked_term:
        return PdfQuality(
            False, page_count, character_count, f"Blocked-page text detected: {blocked_term}."
        )
    return PdfQuality(True, page_count, character_count)


def _pdf_has_exact_section(path: Path, section_title: str, expected_text: str) -> bool:
    try:
        reader = PdfReader(path, strict=True)
        extracted_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except (OSError, PdfReadError, ValueError):
        return False
    normalized_text = _normalized_text(extracted_text)
    normalized_section = _normalized_text(section_title)
    expected = _normalized_text(expected_text)
    section_start = normalized_text.find(normalized_section)
    if section_start < 0:
        return False
    section_content = normalized_text[section_start + len(normalized_section) :]
    return bool(expected) and section_content == expected


def _summary_fragment(document: lxml_html.HtmlElement) -> tuple[str, str]:
    title_nodes = document.xpath("//h1")
    title = " ".join(title_nodes[0].text_content().split()) if title_nodes else ""
    summaries = document.xpath('//*[@id="topic-summary"]')
    if not title:
        raise ValueError("The MedlinePlus page does not contain a title.")
    if not summaries:
        raise ValueError("The page has no public-domain #topic-summary section.")

    summary = summaries[0]
    summary_text = " ".join(summary.text_content().split())
    if not summary_text:
        raise ValueError("The MedlinePlus page summary is empty.")

    for element in summary.xpath(
        ".//script|.//style|.//iframe|.//object|.//embed|.//img|.//svg|"
        ".//video|.//audio|.//form"
    ):
        parent = element.getparent()
        if parent is not None:
            parent.remove(element)
    for element in summary.iter():
        for attribute in list(element.attrib):
            if (
                attribute.lower().startswith("on")
                or attribute.lower() in {"href", "src", "srcset", "style"}
            ):
                del element.attrib[attribute]
    fragment = lxml_html.tostring(summary, encoding="unicode", method="html")
    return title, fragment


def _plain_text_fragment(text: str) -> str:
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    rendered: list[str] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if lines and all(line.startswith("- ") for line in lines):
            items = "".join(
                f"<li>{html.escape(line[2:])}</li>" for line in lines
            )
            rendered.append(f"<ul>{items}</ul>")
        else:
            rendered.append(
                f"<p>{'<br>'.join(html.escape(line) for line in lines)}</p>"
            )
    return "\n".join(rendered)


def build_document_html(
    *,
    title: str,
    url: str,
    download_date: str,
    section_title: str,
    content_html: str,
) -> str:
    escaped_title = html.escape(title)
    escaped_url = html.escape(url)
    escaped_date = html.escape(download_date)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="author" content="U.S. National Library of Medicine">
  <meta name="source" content="{escaped_url}">
  <meta name="date" content="{escaped_date}">
  <title>{escaped_title}</title>
  <style>
    @page {{ size: A4; margin: 14mm; }}
    body {{ color: #17212b; font: 11pt/1.5 Arial, Helvetica, sans-serif; }}
    header {{ border-bottom: 1px solid #8a969f; margin-bottom: 1.2em; padding-bottom: .7em; }}
    h1 {{ font-size: 20pt; line-height: 1.2; margin: 0 0 .5em; }}
    h2 {{ font-size: 14pt; margin-top: 1.2em; }}
    .source {{ color: #33424e; font-size: 9pt; overflow-wrap: anywhere; }}
    p {{ margin: .55em 0; }}
    ul, ol {{ padding-left: 1.4em; }}
    table {{ border-collapse: collapse; max-width: 100%; }}
    th, td {{ border: 1px solid #8a969f; padding: .3em .45em; }}
  </style>
</head>
<body>
  <header>
    <h1>{escaped_title}</h1>
    <p class="source">Nguồn: {SOURCE_NAME}<br>
    URL gốc: {escaped_url}<br>
    Ngày tải: {escaped_date}</p>
  </header>
  <main>
    <h2>{html.escape(section_title)}</h2>
    {content_html}
  </main>
</body>
</html>"""


def _set_pdf_metadata(path: Path, *, title: str, source_url: str) -> None:
    reader = PdfReader(path, strict=True)
    writer = PdfWriter()
    writer.append_pages_from_reader(reader)
    writer.add_metadata(
        {
            "/Title": title,
            "/Author": "U.S. National Library of Medicine",
            "/Subject": source_url,
            "/Keywords": "MedlinePlus, National Library of Medicine, health topic",
        }
    )
    temporary_path = path.with_name(f".{path.stem}.metadata.tmp.pdf")
    try:
        with temporary_path.open("wb") as file:
            writer.write(file)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _render_validated_pdf(
    renderer: PdfRenderer,
    *,
    document_html: str,
    output_path: Path,
    title: str,
    source_url: str,
) -> PdfQuality:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_name(
        f".{output_path.stem}.{os.getpid()}.tmp.pdf"
    )
    try:
        renderer.render(document_html, temporary_path)
        _set_pdf_metadata(temporary_path, title=title, source_url=source_url)
        quality = validate_pdf(temporary_path, title)
        if not quality.valid:
            raise ValueError(quality.reason)
        os.replace(temporary_path, output_path)
        return quality
    finally:
        temporary_path.unlink(missing_ok=True)


def _download_topic(
    client: RateLimitedClient,
    robots: RobotFileParser,
    renderer: PdfRenderer,
    topic: Topic,
    output_dir: Path,
    retries: int,
    download_date: str,
) -> ManifestRow:
    if not robots.can_fetch(USER_AGENT, topic.url):
        return ManifestRow(
            topic.title,
            topic.url,
            topic.filename,
            0,
            0,
            download_date,
            "FAILED",
            "Disallowed by MedlinePlus robots.txt; URL was not fetched.",
        )

    output_path = output_dir / topic.filename
    existing_quality = validate_pdf(output_path, topic.title)
    if existing_quality.valid:
        return ManifestRow(
            topic.title,
            topic.url,
            topic.filename,
            existing_quality.page_count,
            existing_quality.character_count,
            download_date,
            "OK",
            "Existing PDF validated; network request skipped.",
        )

    last_error = "No download attempt completed."
    for attempt in range(1, retries + 1):
        try:
            response = client.get(topic.url)
        except httpx.RequestError as exc:
            last_error = f"Network error: {type(exc).__name__}: {exc}"
        else:
            if response.status_code in {403, 429}:
                return ManifestRow(
                    topic.title,
                    topic.url,
                    topic.filename,
                    0,
                    0,
                    download_date,
                    "FAILED",
                    f"HTTP {response.status_code}; access stopped without retry or bypass.",
                )
            if response.status_code >= 500:
                last_error = f"HTTP {response.status_code}."
            elif response.status_code >= 400:
                return ManifestRow(
                    topic.title,
                    topic.url,
                    topic.filename,
                    0,
                    0,
                    download_date,
                    "FAILED",
                    f"HTTP {response.status_code}.",
                )
            else:
                final = urlsplit(str(response.url))
                if final.netloc.lower() != "medlineplus.gov":
                    return ManifestRow(
                        topic.title,
                        topic.url,
                        topic.filename,
                        0,
                        0,
                        download_date,
                        "FAILED",
                        "The page redirected away from medlineplus.gov.",
                    )
                blocked_term = next(
                    (
                        term
                        for term in BLOCKED_PAGE_TERMS
                        if term in response.text.casefold()
                    ),
                    None,
                )
                if blocked_term:
                    return ManifestRow(
                        topic.title,
                        topic.url,
                        topic.filename,
                        0,
                        0,
                        download_date,
                        "FAILED",
                        f"Blocked-page content detected ({blocked_term}); no retry or bypass.",
                    )
                try:
                    document = lxml_html.fromstring(response.content)
                    title, summary_fragment = _summary_fragment(document)
                    document_html = build_document_html(
                        title=title,
                        url=topic.url,
                        download_date=download_date,
                        section_title="Summary",
                        content_html=summary_fragment,
                    )
                    quality = _render_validated_pdf(
                        renderer,
                        document_html=document_html,
                        output_path=output_path,
                        title=title,
                        source_url=topic.url,
                    )
                except (
                    lxml_html.ParserError,
                    OSError,
                    PdfReadError,
                    PlaywrightError,
                    ValueError,
                ) as exc:
                    last_error = f"{type(exc).__name__}: {exc}"
                else:
                    note = ""
                    if title != topic.title:
                        note = f"Index title differs from page heading: {topic.title}."
                    return ManifestRow(
                        title,
                        topic.url,
                        topic.filename,
                        quality.page_count,
                        quality.character_count,
                        download_date,
                        "OK",
                        note,
                    )

        if attempt < retries:
            backoff = min(2**attempt, 30)
            logger.warning(
                "%s attempt %s/%s failed (%s); retrying after %s seconds.",
                topic.url,
                attempt,
                retries,
                last_error,
                backoff,
            )
            time.sleep(backoff)

    return ManifestRow(
        topic.title,
        topic.url,
        topic.filename,
        0,
        0,
        download_date,
        "FAILED",
        f"Failed after {retries} attempts: {last_error}",
    )


def _read_local_text_metadata(metadata_path: Path) -> dict[str, dict[str, str]]:
    metadata: dict[str, dict[str, str]] = {}
    with metadata_path.open("r", encoding="utf-8-sig") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid MedlinePlus JSONL row {line_number}: {exc}"
                ) from exc
            if row.get("source_id") != "medlineplus":
                continue
            document_id = row.get("document_id")
            title = row.get("title")
            url = row.get("url")
            if not isinstance(document_id, str) or not isinstance(title, str):
                raise ValueError(
                    f"MedlinePlus JSONL row {line_number} has invalid metadata."
                )
            if not isinstance(url, str):
                continue
            _topic_from_url(title, url)
            metadata[document_id] = {"title": title, "url": url}
    return metadata


def _extract_local_summary(text: str) -> str:
    lines = text.splitlines()
    headings = [
        (index, match.group(1).strip().casefold())
        for index, line in enumerate(lines)
        if (match := re.fullmatch(r"\s*#{1,6}\s+(.+?)\s*#*\s*", line))
    ]
    if not headings:
        raise ValueError("No section headings were found in the TXT file.")

    navigation_headings = {
        "basics",
        "learn more",
        "see, play and learn",
        "research",
        "resources",
        "for you",
    }
    stop_headings = {
        "start here",
        "diagnosis and tests",
        "treatments and therapies",
        "related issues",
        "specifics",
        "genetics",
        "videos and tutorials",
        "test your knowledge",
        "statistics and research",
        "learn more",
        "see, play and learn",
        "research",
        "resources",
        "clinical trials",
        "journal articles references and abstracts from medline/pubmed (national library of medicine)",
        "find an expert",
        "patient handouts",
        "children",
        "older adults",
    }
    for_you_index = next(
        (index for index, heading in reversed(headings) if heading == "for you"),
        None,
    )

    def bounded_content_start() -> int:
        content_headings = [
            (index, heading)
            for index, heading in headings
            if heading not in navigation_headings
        ]
        if len(content_headings) < 2:
            raise ValueError("No topic summary content followed the TXT navigation.")
        start = content_headings[0][0]
        stop = next(
            (
                index
                for index, heading in headings
                if index > start and heading in stop_headings
            ),
            None,
        )
        if stop is None or sum(
            start <= index < stop for index, _ in content_headings
        ) < 2:
            raise ValueError("No bounded topic summary section was found in the TXT file.")
        return start

    if for_you_index is None:
        summary_index = next(
            (index for index, heading in headings if heading == "summary"), None
        )
        start_index = (
            summary_index if summary_index is not None else bounded_content_start()
        )
    else:
        start_index = next(
            (
                index
                for index, heading in headings
                if index > for_you_index and heading not in navigation_headings
            ),
            None,
        )
        if start_index is None:
            start_index = bounded_content_start()

    next_section_index = next(
        (
            index
            for index, heading in headings
            if index > start_index and heading in stop_headings
        ),
        len(lines),
    )
    content_lines: list[str] = []
    content_lines.extend(lines[start_index + 1 : next_section_index])
    summary = "\n".join(content_lines).strip()
    if not summary:
        raise ValueError("The TXT Summary section is empty.")
    return summary


def export_local_text_summaries(
    renderer: PdfRenderer,
    *,
    text_dir: Path,
    metadata_path: Path,
    output_dir: Path,
    download_date: str,
) -> list[ManifestRow]:
    metadata_by_id = _read_local_text_metadata(metadata_path)
    rows: list[ManifestRow] = []
    for text_path in sorted(text_dir.glob("ing-medlineplus-*.txt")):
        document_id = text_path.stem
        metadata = metadata_by_id.get(document_id)
        if metadata is None:
            rows.append(
                ManifestRow(
                    text_path.stem,
                    "",
                    f"local_text/{text_path.stem}.pdf",
                    0,
                    0,
                    download_date,
                    "FAILED",
                    "No matching MedlinePlus title and source URL in processed metadata.",
                )
            )
            continue

        topic = _topic_from_url(metadata["title"], metadata["url"])
        relative_filename = f"local_text/{topic.filename}"
        output_path = output_dir / relative_filename
        try:
            summary = _extract_local_summary(text_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, ValueError) as exc:
            rows.append(
                ManifestRow(
                    topic.title,
                    topic.url,
                    relative_filename,
                    0,
                    0,
                    download_date,
                    "FAILED",
                    f"{type(exc).__name__}: {exc}",
                )
            )
            continue

        existing_quality = validate_pdf(output_path, topic.title)
        if existing_quality.valid and _pdf_has_exact_section(
            output_path, "Summary (existing TXT)", summary
        ):
            rows.append(
                ManifestRow(
                    topic.title,
                    topic.url,
                    relative_filename,
                    existing_quality.page_count,
                    existing_quality.character_count,
                    download_date,
                    "OK",
                    "Existing local TXT Summary PDF validated.",
                )
            )
            continue

        try:
            document_html = build_document_html(
                title=topic.title,
                url=topic.url,
                download_date=download_date,
                section_title="Summary (existing TXT)",
                content_html=_plain_text_fragment(summary),
            )
            quality = _render_validated_pdf(
                renderer,
                document_html=document_html,
                output_path=output_path,
                title=topic.title,
                source_url=topic.url,
            )
        except (
            OSError,
            PdfReadError,
            PlaywrightError,
            UnicodeError,
            ValueError,
        ) as exc:
            rows.append(
                ManifestRow(
                    topic.title,
                    topic.url,
                    relative_filename,
                    0,
                    0,
                    download_date,
                    "FAILED",
                    f"{type(exc).__name__}: {exc}",
                )
            )
        else:
            rows.append(
                ManifestRow(
                    topic.title,
                    topic.url,
                    relative_filename,
                    quality.page_count,
                    quality.character_count,
                    download_date,
                    "OK",
                    "Converted the existing local TXT Summary; no web request made.",
                )
            )
    return rows


def merge_topic_pdfs(
    renderer: PdfRenderer,
    *,
    topics: list[Topic],
    output_dir: Path,
    download_date: str,
) -> ManifestRow:
    title = "Food and Nutrition: MedlinePlus"
    filename = "medlineplus_food_nutrition_all.pdf"
    output_path = output_dir / filename
    existing_quality = validate_pdf(output_path, title)
    if existing_quality.valid:
        return ManifestRow(
            title,
            INDEX_URL,
            filename,
            existing_quality.page_count,
            existing_quality.character_count,
            download_date,
            "OK",
            "Existing merged PDF validated; merge skipped.",
        )

    pdf_paths = [
        output_dir / topic.filename
        for topic in topics
        if validate_pdf(output_dir / topic.filename, topic.title).valid
    ]
    if not pdf_paths:
        return ManifestRow(
            title,
            INDEX_URL,
            filename,
            0,
            0,
            download_date,
            "FAILED",
            "No validated topic PDFs were available to merge.",
        )

    cover_html = build_document_html(
        title=title,
        url=INDEX_URL,
        download_date=download_date,
        section_title="Food and Nutrition",
        content_html=(
            f"<p>Combined collection of {len(pdf_paths)} MedlinePlus public-domain "
            "health-topic summaries.</p>"
            f"<p>Source: {html.escape(SOURCE_NAME)}.</p>"
        ),
    )
    cover_path = output_dir / ".medlineplus-cover.tmp.pdf"
    temporary_path = output_dir / ".medlineplus-merged.tmp.pdf"
    try:
        renderer.render(cover_html, cover_path)
        _set_pdf_metadata(cover_path, title=title, source_url=INDEX_URL)
        writer = PdfWriter()
        writer.append(str(cover_path))
        for pdf_path in pdf_paths:
            writer.append(str(pdf_path))
        writer.add_metadata(
            {
                "/Title": title,
                "/Author": "U.S. National Library of Medicine",
                "/Subject": INDEX_URL,
                "/Keywords": "MedlinePlus, Food and Nutrition, public-domain summaries",
            }
        )
        with temporary_path.open("wb") as file:
            writer.write(file)
        quality = validate_pdf(temporary_path, title)
        if not quality.valid:
            return ManifestRow(
                title,
                INDEX_URL,
                filename,
                quality.page_count,
                quality.character_count,
                download_date,
                "FAILED",
                f"Merged PDF quality check failed: {quality.reason}",
            )
        os.replace(temporary_path, output_path)
        return ManifestRow(
            title,
            INDEX_URL,
            filename,
            quality.page_count,
            quality.character_count,
            download_date,
            "OK",
            f"Merged {len(pdf_paths)} validated topic PDFs with a cover page.",
        )
    finally:
        cover_path.unlink(missing_ok=True)
        temporary_path.unlink(missing_ok=True)


def _read_existing_manifest(manifest_path: Path) -> dict[str, ManifestRow]:
    if not manifest_path.is_file():
        return {}
    existing: dict[str, ManifestRow] = {}
    with manifest_path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not reader.fieldnames or not set(MANIFEST_FIELDS).issubset(
            reader.fieldnames
        ):
            raise ValueError(f"Existing manifest has an invalid schema: {manifest_path}")
        for line_number, row in enumerate(reader, start=2):
            try:
                manifest_row = ManifestRow(
                    title=row["title"],
                    url=row["url"],
                    filename=row["filename"],
                    page_count=int(row["so_trang"]),
                    character_count=int(row["so_ky_tu"]),
                    download_date=row["ngay_tai"],
                    status=row["trang_thai"],
                    note=row["ghi_chu"],
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    f"Invalid manifest row {line_number}: {exc}"
                ) from exc
            existing[manifest_row.filename] = manifest_row
    return existing


def write_manifest(
    manifest_path: Path,
    rows: list[ManifestRow],
    previous_rows: dict[str, ManifestRow],
) -> None:
    merged = dict(previous_rows)
    merged.update({row.filename: row for row in rows})
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        for row in sorted(merged.values(), key=lambda item: (item.url, item.filename)):
            writer.writerow(row.as_csv_row())


def _positive_number(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def _delay_number(value: str) -> float:
    number = float(value)
    if number < 2:
        raise argparse.ArgumentTypeError("must be at least 2 seconds")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--delay", type=_delay_number, default=2.0)
    parser.add_argument("--retries", type=_positive_number, default=3)
    parser.add_argument("--merge", action="store_true")
    parser.add_argument("--limit", type=_positive_number)
    parser.add_argument(
        "--local-text",
        action="store_true",
        help="Also export the Summary sections in the existing MedlinePlus TXT files.",
    )
    parser.add_argument(
        "--text-dir",
        type=Path,
        default=DEFAULT_TEXT_INPUT,
        help="Existing MedlinePlus TXT directory used with --local-text.",
    )
    parser.add_argument(
        "--metadata-jsonl",
        type=Path,
        default=DEFAULT_METADATA_JSONL,
        help="Processed MedlinePlus JSONL metadata used with --local-text.",
    )
    parser.add_argument(
        "--browser-executable",
        type=Path,
        help="Chrome/Chromium executable; otherwise use CHROME_PATH or the installed Playwright browser.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.retries > 3:
        print("--retries cannot exceed 3.", file=sys.stderr)
        return 2
    if args.browser_executable is not None and not args.browser_executable.is_file():
        print(
            f"Browser executable does not exist: {args.browser_executable}",
            file=sys.stderr,
        )
        return 2

    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "manifest.csv"
    try:
        previous_rows = _read_existing_manifest(manifest_path)
        client = RateLimitedClient(args.delay)
        try:
            robots = check_robots(client)
            if not robots.can_fetch(USER_AGENT, INDEX_URL):
                raise RuntimeError(
                    "The Food and Nutrition index is disallowed by robots.txt."
                )
            if args.csv.is_file():
                topics = read_topics_csv(args.csv)
            else:
                response = client.get(INDEX_URL)
                if response.status_code in {403, 429}:
                    raise RuntimeError(
                        f"Index access stopped after HTTP {response.status_code}."
                    )
                if response.status_code != 200:
                    raise RuntimeError(
                        f"Could not fetch the topic index (HTTP {response.status_code})."
                    )
                topics = discover_topics(response.content)
                write_topics_csv(args.csv, topics)
                logger.info("Wrote %s source URLs to %s.", len(topics), args.csv)

            if args.limit is not None:
                topics = topics[: args.limit]
            if not topics:
                raise ValueError("No topics were selected for export.")

            download_date = datetime.now(timezone.utc).date().isoformat()
            rows: list[ManifestRow] = []
            with PdfRenderer(args.browser_executable) as renderer:
                for index, topic in enumerate(topics, start=1):
                    logger.info("[%s/%s] %s", index, len(topics), topic.title)
                    row = _download_topic(
                        client,
                        robots,
                        renderer,
                        topic,
                        args.out,
                        args.retries,
                        download_date,
                    )
                    rows.append(row)
                    logger.info(
                        "%s: %s (%s pages, %s characters) %s",
                        row.status,
                        row.filename,
                        row.page_count,
                        row.character_count,
                        row.note,
                    )

                if args.local_text:
                    rows.extend(
                        export_local_text_summaries(
                            renderer,
                            text_dir=args.text_dir,
                            metadata_path=args.metadata_jsonl,
                            output_dir=args.out,
                            download_date=download_date,
                        )
                    )

                if args.merge:
                    rows.append(
                        merge_topic_pdfs(
                            renderer,
                            topics=topics,
                            output_dir=args.out,
                            download_date=download_date,
                        )
                    )

            write_manifest(manifest_path, rows, previous_rows)
        finally:
            client.close()
    except (
        httpx.RequestError,
        OSError,
        PdfReadError,
        PlaywrightError,
        RuntimeError,
        ValueError,
    ) as exc:
        logger.error("%s: %s", type(exc).__name__, exc)
        return 1

    current_failures = [row for row in rows if row.status != "OK"]
    successful = len(rows) - len(current_failures)
    print(f"PDF results: {successful} OK, {len(current_failures)} FAILED.")
    print(f"Output directory: {args.out}")
    print(f"Manifest: {manifest_path}")
    if current_failures:
        for row in current_failures:
            print(f"FAILED {row.filename}: {row.note}")
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    raise SystemExit(main())
