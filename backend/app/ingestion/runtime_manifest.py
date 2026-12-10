"""Merge ingested clean documents into the existing runtime dataset manifest."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from app.ingestion.models import ProcessedDocument, SourceSpec
from app.ingestion.paths import IngestionPaths

GENERATED_PREFIX = "ing-"
SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")
SOURCE_REGION = {
    "who_healthy_diet": "Toàn cầu",
    "medlineplus": "Hoa Kỳ",
    "usda_fdc": "Hoa Kỳ",
    "nih_ods": "Hoa Kỳ",
    "vien_dinh_duong": "Việt Nam",
    "moh": "Việt Nam",
    "vfa": "Việt Nam",
}
AUDIENCE_LABEL = {
    "consumer": "Người tiêu dùng",
    "professional": "Chuyên gia",
}


@dataclass(frozen=True)
class GeneratedFile:
    relative_path: str
    absolute_path: Path
    sha256: str
    size: int


@dataclass(frozen=True)
class MergeReport:
    added: int
    removed: int
    total_generated: int
    manifest_path: Path


def generated_document_prefix(source_id: str) -> str:
    return f"{GENERATED_PREFIX}{source_id}-"


def _safe_filename(document_id: str) -> str:
    cleaned = SAFE_FILENAME.sub("-", document_id).strip("-._")
    return (cleaned[:180] or "document") + ".txt"


def write_generated_documents(
    paths: IngestionPaths,
    documents_by_source: dict[str, tuple[ProcessedDocument, ...]],
) -> dict[str, GeneratedFile]:
    """Write deterministic clean TXT files and return their manifest metadata."""
    files: dict[str, GeneratedFile] = {}
    for source_id, documents in documents_by_source.items():
        for document in documents:
            if document.document_id in files:
                raise ValueError(f"Duplicate generated document_id: {document.document_id}")
            relative = PurePosixPath(
                "raw",
                "health-nutrition",
                "documents",
                "ingested",
                source_id,
                _safe_filename(document.document_id),
            )
            target = paths.data_dir.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            content = document.plain_text().encode("utf-8")
            temporary = target.with_suffix(target.suffix + ".tmp")
            temporary.write_bytes(content)
            os.replace(temporary, target)
            files[document.document_id] = GeneratedFile(
                relative_path=relative.as_posix(),
                absolute_path=target,
                sha256=hashlib.sha256(content).hexdigest(),
                size=len(content),
            )
    return files


def runtime_document_type(spec: SourceSpec, document: ProcessedDocument) -> str:
    if spec.source_id == "vfa":
        return "food_safety_guideline"
    if spec.source_id in {"medlineplus", "nih_ods", "moh"}:
        return "health_guideline"
    if spec.source_id in {"who_healthy_diet", "vien_dinh_duong"}:
        return "nutrition_guideline"
    return "other"


def _build_entry(
    document: ProcessedDocument,
    *,
    spec: SourceSpec,
    generated: GeneratedFile,
) -> dict[str, object]:
    publisher = str(document.metadata.get("publisher") or spec.name)
    region = SOURCE_REGION.get(spec.source_id)
    parsed = urlparse(document.url)
    return {
        "file": generated.relative_path,
        "document_id": document.document_id,
        "title": document.title,
        "document_type": runtime_document_type(spec, document),
        "provenance": {
            "provenance_type": "official_web",
            "source_url": document.url,
            "source_domain": parsed.netloc,
            "verified_source": True,
            "original_official_document_available": False,
        },
        "version": None,
        "published_date": document.published_date,
        "effective_date": None,
        "status": "active",
        "issuing_authority": publisher,
        "applicability": {
            "publisher": publisher,
            "audience": AUDIENCE_LABEL.get(document.audience, document.audience),
            "region": region,
        },
        "sha256": generated.sha256,
        "notes": (
            f"Tự động thu thập từ {document.url}; giấy phép: {document.license}; "
            f"ngôn ngữ: {document.language}."
        ),
    }


def merge_runtime_manifest(
    manifest_path: Path,
    *,
    documents_by_source: dict[str, tuple[ProcessedDocument, ...]],
    specs_by_source: dict[str, SourceSpec],
    generated_files: dict[str, GeneratedFile],
) -> MergeReport:
    """Replace only the generated entries of sources that succeeded in this run.

    Entries from sources not run, or from a source that failed this run, are left
    untouched so the last known good corpus is never silently deleted.
    """
    resolved = manifest_path.resolve()
    payload = json.loads(resolved.read_text(encoding="utf-8-sig"))
    existing = payload.get("documents")
    if not isinstance(existing, list):
        raise ValueError(f"Runtime manifest has no documents list: {manifest_path}")

    prefixes = tuple(generated_document_prefix(source_id) for source_id in documents_by_source)
    removed = 0
    kept: list[dict[str, object]] = []
    for entry in existing:
        document_id = str(entry.get("document_id", ""))
        if any(document_id.startswith(prefix) for prefix in prefixes):
            removed += 1
            continue
        kept.append(entry)

    added_entries: list[dict[str, object]] = []
    for source_id, documents in documents_by_source.items():
        spec = specs_by_source[source_id]
        for document in documents:
            generated = generated_files[document.document_id]
            added_entries.append(_build_entry(document, spec=spec, generated=generated))

    added_entries.sort(key=lambda entry: str(entry["document_id"]))
    payload["documents"] = kept + added_entries

    temporary = resolved.with_suffix(resolved.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, resolved)
    return MergeReport(
        added=len(added_entries),
        removed=removed,
        total_generated=sum(
            1
            for entry in payload["documents"]
            if str(entry.get("document_id", "")).startswith(GENERATED_PREFIX)
        ),
        manifest_path=resolved,
    )
