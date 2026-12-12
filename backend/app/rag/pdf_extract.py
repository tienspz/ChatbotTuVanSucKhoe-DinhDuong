"""Extract text and the 11 trusted metadata fields from every PDF in data/."""

from __future__ import annotations
import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import pymupdf
from pypdf import PdfReader
from app.rag.config import DATA_DIR, DOC_ID_LENGTH
METADATA_FIELDS = (

    "Title",
    "Author",
    "Subject",
    "Keywords",
    "SourceURL",
    "RetrievedDate",
    "License",
    "Language",
    "PairID",
    "DocType",
    "Topic",
)

BROWSER_HEADER = re.compile(

    r"^Source:\s*https?://\S+\s*\|\s*accessed\s*\d{4}-\d{2}-\d{2}",

    re.IGNORECASE,

)

GARBAGE_RATIO_THRESHOLD = 0.15

@dataclass

class ExtractedPage:

    page: int

    text: str

@dataclass

class ExtractedPdf:

    doc_id: str

    rel_path: str

    source_file: str

    sha256: str

    pages: list[ExtractedPage]

    metadata: dict[str, str]

    page_count: int

    chars: int

    pages_with_text: int

    print_html: bool

    garbage_ratio: float

    table_pages: int = 0

    warnings: list[str] = field(default_factory=list)

    error: str | None = None

    @property

    def language(self) -> str:

        value = self.metadata.get("Language", "").strip().lower()

        if value in {"en", "vi"}:

            return value

        parts = Path(self.rel_path).parts

        return parts[0].lower() if parts and parts[0].lower() in {"en", "vi"} else "unknown"

    @property

    def doctype(self) -> str:

        value = self.metadata.get("DocType", "").strip()

        if value:

            return value

        parts = Path(self.rel_path).parts

        return parts[1] if len(parts) > 2 else "unknown"

    @property

    def topic(self) -> str:

        value = self.metadata.get("Topic", "").strip()

        if value:

            return value

        parts = Path(self.rel_path).parts

        return parts[2] if len(parts) > 3 else "general_nutrition"

    @property

    def title(self) -> str:

        value = self.metadata.get("Title", "").strip()

        return value or Path(self.source_file).stem

def sha256_file(path: Path) -> str:

    digest = hashlib.sha256()

    with path.open("rb") as handle:

        for block in iter(lambda: handle.read(1024 * 1024), b""):

            digest.update(block)

    return digest.hexdigest()

def discover_pdfs(data_dir: Path = DATA_DIR) -> list[Path]:

    """Return every PDF below data/ sorted by relative path for reproducibility."""
    return sorted(

        (path for path in data_dir.rglob("*") if path.is_file() and path.suffix.lower() == ".pdf"),

        key=lambda path: path.relative_to(data_dir).as_posix().casefold(),

    )

def read_metadata(path: Path) -> dict[str, str]:

    """Read the 11 Info dictionary fields with pypdf; never fail the batch."""
    metadata: dict[str, str] = {}

    try:

        reader = PdfReader(str(path))

        raw = reader.metadata or {}

        for field_name in METADATA_FIELDS:

            value = raw.get(f"/{field_name}")

            metadata[field_name] = str(value).strip() if value is not None else ""

    except Exception:

        metadata = {field_name: "" for field_name in METADATA_FIELDS}

    return metadata

def _garbage_ratio(text: str) -> float:

    if not text:

        return 0.0

    good = 0

    for character in text:

        if character.isalnum() or character.isspace() or character in ".,;:!?()[]{}'\"%-–—/…”“‘’•·":

            good += 1

    return 1.0 - (good / len(text))

def _rows_to_markdown(rows: list[list[str | None]]) -> str:

    """Render a PyMuPDF table as a Markdown table, keeping header and units."""
    cleaned: list[list[str]] = []

    for row in rows or []:

        cells = [

            re.sub(r"\s+", " ", str(cell)).strip() if cell is not None else ""

            for cell in row

        ]

        if any(cells):

            cleaned.append(cells)

    if len(cleaned) < 2:

        return ""

    width = max(len(row) for row in cleaned)

    padded = [row + [""] * (width - len(row)) for row in cleaned]

    header = "| " + " | ".join(padded[0]) + " |"

    separator = "| " + " | ".join(["---"] * width) + " |"

    body = ["| " + " | ".join(row) + " |" for row in padded[1:]]

    return "\n".join([header, separator, *body])

def _page_text_with_tables(page: Any) -> tuple[str, bool]:

    """Extract page text, replacing detected table areas with Markdown tables."""
    items: list[tuple[float, str]] = []

    table_boxes: list[tuple[float, float, float, float]] = []

    has_table = False

    try:

        found = page.find_tables()

        for table in getattr(found, "tables", []):

            markdown = _rows_to_markdown(table.extract())

            if not markdown:

                continue

            bbox = tuple(float(value) for value in table.bbox)

            table_boxes.append(bbox)  # type: ignore[arg-type]

            items.append((bbox[1], markdown))

            has_table = True

    except Exception:

        has_table = False

        table_boxes = []

        items = []

    def inside_table(block: Sequence[float]) -> bool:

        center_x = (block[0] + block[2]) / 2

        center_y = (block[1] + block[3]) / 2

        return any(

            box[0] <= center_x <= box[2] and box[1] <= center_y <= box[3]

            for box in table_boxes

        )

    for block in page.get_text("blocks", sort=True):

        if len(block) >= 7 and block[6] != 0:

            continue

        if table_boxes and inside_table(block):

            continue

        text = str(block[4]).strip()

        if text:

            items.append((float(block[1]), text))

    items.sort(key=lambda item: item[0])

    return "\n".join(text for _, text in items), has_table

def extract_pdf(path: Path, data_dir: Path = DATA_DIR) -> ExtractedPdf:

    """Extract one PDF page by page.  Errors are returned, never raised."""
    rel_path = path.relative_to(data_dir).as_posix()

    source_file = path.name

    digest = sha256_file(path)

    doc_id = digest[:DOC_ID_LENGTH]

    metadata = read_metadata(path)

    warnings: list[str] = []

    pages: list[ExtractedPage] = []

    print_html = False

    table_pages = 0

    try:

        with pymupdf.open(str(path)) as document:

            page_count = document.page_count

            for index, page in enumerate(document, start=1):

                blocks = page.get_text("blocks", sort=True)

                lines = []

                for block in blocks:

                    # block tuple: x0, y0, x1, y1, text, block_no, block_type

                    if len(block) >= 7 and block[6] != 0:

                        continue

                    text = str(block[4]).strip()

                    if text:

                        lines.append(text)

                text = "\n".join(lines)

                if BROWSER_HEADER.search(text):

                    print_html = True

                if text.strip():

                    pages.append(ExtractedPage(page=index, text=text))

                else:

                    warnings.append(f"page {index}: no extractable text")

    except Exception as exc:  # corrupt/encrypted PDF: keep the batch going

        return ExtractedPdf(

            doc_id=doc_id,

            rel_path=rel_path,

            source_file=source_file,

            sha256=digest,

            pages=[],

            metadata=metadata,

            page_count=0,

            chars=0,

            pages_with_text=0,

            print_html=False,

            garbage_ratio=0.0,

            warnings=[f"extract error: {type(exc).__name__}: {exc}"],

            error=f"{type(exc).__name__}: {exc}",

        )

    characters = sum(len(page.text) for page in pages)

    combined = "\n".join(page.text for page in pages)

    ratio = _garbage_ratio(combined)

    if metadata.get("Language", "").lower() == "vi" and ratio > GARBAGE_RATIO_THRESHOLD:

        warnings.append(f"high garbage-character ratio: {ratio:.3f}")

    return ExtractedPdf(

        doc_id=doc_id,

        rel_path=rel_path,

        source_file=source_file,

        sha256=digest,

        pages=pages,

        metadata=metadata,

        page_count=page_count,

        chars=characters,

        pages_with_text=len(pages),

        print_html=print_html,

        garbage_ratio=ratio,

        table_pages=table_pages,

        warnings=warnings,

    )

