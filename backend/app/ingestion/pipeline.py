"""Ingestion pipeline: run adapters, persist artifacts, update both manifests."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Sequence

from app.ingestion.clean import write_documents_jsonl
from app.ingestion.http import PoliteFetcher
from app.ingestion.manifest import SourceManifestEntry, SourceManifestStore
from app.ingestion.models import (
    IngestionResult,
    ProcessedDocument,
    SourceSpec,
    SourceStatus,
    utc_today,
)
from app.ingestion.paths import IngestionPaths
from app.ingestion.registry import SOURCES, get_source
from app.ingestion.runtime_manifest import (
    MergeReport,
    merge_runtime_manifest,
    write_generated_documents,
)
from app.ingestion.sources.base import SourceContext
from app.ingestion.sources.medlineplus_xml import ingest as ingest_medlineplus
from app.ingestion.sources.moh import ingest as ingest_moh
from app.ingestion.sources.nih_ods import ingest as ingest_nih_ods
from app.ingestion.sources.usda_fdc import ingest as ingest_usda
from app.ingestion.sources.vfa import ingest as ingest_vfa
from app.ingestion.sources.vien_dinh_duong import ingest as ingest_vdd
from app.ingestion.sources.who_healthy_diet import ingest as ingest_who

Adapter = Callable[[SourceSpec, SourceContext], IngestionResult]

ADAPTERS: dict[str, Adapter] = {
    "who_healthy_diet": ingest_who,
    "medlineplus": ingest_medlineplus,
    "usda_fdc": ingest_usda,
    "vien_dinh_duong": ingest_vdd,
    "nih_ods": ingest_nih_ods,
    "moh": ingest_moh,
    "vfa": ingest_vfa,
}


@dataclass(frozen=True)
class PipelineRow:
    source_id: str
    status: SourceStatus
    documents: int
    records: int
    bytes_written: int
    note: str
    reused: bool = False


@dataclass(frozen=True)
class PipelineReport:
    rows: tuple[PipelineRow, ...]
    manifest_path: Path
    merge: MergeReport | None = None
    failures: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.failures


class IngestionPipeline:
    """Idempotent runner around the per-source adapters."""

    def __init__(
        self,
        paths: IngestionPaths | None = None,
        *,
        fetcher: PoliteFetcher | None = None,
        manifest: SourceManifestStore | None = None,
        adapters: Mapping[str, Adapter] | None = None,
    ) -> None:
        self.paths = paths or IngestionPaths()
        self.paths.ensure_directories()
        self._owns_fetcher = fetcher is None
        self.fetcher = fetcher or PoliteFetcher()
        self.manifest = manifest or SourceManifestStore.load(self.paths.manifest_path)
        self.adapters = dict(ADAPTERS if adapters is None else adapters)

    def close(self) -> None:
        if self._owns_fetcher:
            self.fetcher.close()

    def __enter__(self) -> "IngestionPipeline":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _selected_specs(self, source_ids: Sequence[str] | None) -> tuple[SourceSpec, ...]:
        if source_ids is None:
            return tuple(source for source in SOURCES if source.enabled)
        selected = {source_id for source_id in source_ids}
        missing = selected - {source.source_id for source in SOURCES}
        if missing:
            raise KeyError(f"Unknown source_id(s): {', '.join(sorted(missing))}")
        return tuple(source for source in SOURCES if source.source_id in selected)

    def _reusable(self, spec: SourceSpec, previous: SourceManifestEntry | None) -> bool:
        if previous is None or previous.trang_thai != SourceStatus.OK:
            return False
        processed = self.paths.processed_documents_dir / f"{spec.source_id}.jsonl"
        records = self.paths.processed_structured_dir / f"{spec.source_id}_foods.jsonl"
        return processed.is_file() or records.is_file()

    def run(
        self,
        source_ids: Sequence[str] | None = None,
        *,
        resume: bool = False,
        merge: bool = True,
    ) -> PipelineReport:
        specs = self._selected_specs(source_ids)
        rows: list[PipelineRow] = []
        documents_by_source: dict[str, tuple[ProcessedDocument, ...]] = {}
        specs_by_source: dict[str, SourceSpec] = {}

        for spec in specs:
            previous = self.manifest.get(spec.source_id)
            if resume and self._reusable(spec, previous):
                rows.append(
                    PipelineRow(
                        source_id=spec.source_id,
                        status=SourceStatus.OK,
                        documents=len(previous.documents) if previous else 0,
                        records=previous.records if previous else 0,
                        bytes_written=previous.bytes if previous else 0,
                        note="resume: reused previous OK artifacts",
                        reused=True,
                    )
                )
                continue

            if not spec.enabled:
                result = IngestionResult.skipped(
                    spec.source_id,
                    spec.notes or "Source is disabled in the registry",
                )
            else:
                adapter = self.adapters.get(spec.source_id)
                if adapter is None:
                    result = IngestionResult.failed(
                        spec.source_id,
                        "No adapter registered for enabled source",
                    )
                else:
                    try:
                        result = adapter(
                            spec,
                            SourceContext(
                                paths=self.paths,
                                fetcher=self.fetcher,
                                previous=previous,
                            ),
                        )
                    except Exception as exc:  # adapter boundary must not crash the run
                        result = IngestionResult.failed(
                            spec.source_id,
                            f"{type(exc).__name__}: {exc}",
                        )

            if result.source_id != spec.source_id:
                result = IngestionResult.failed(
                    spec.source_id,
                    f"Adapter returned mismatched source_id '{result.source_id}'",
                )

            if result.status == SourceStatus.OK and not result.documents and not result.records:
                result = IngestionResult.failed(
                    spec.source_id,
                    "Adapter reported OK without documents or database records",
                )

            if result.status == SourceStatus.OK and result.documents:
                try:
                    write_documents_jsonl(
                        self.paths.processed_documents_dir / f"{spec.source_id}.jsonl",
                        result.documents,
                    )
                except Exception as exc:
                    result = IngestionResult.failed(
                        spec.source_id,
                        f"Failed to write processed JSONL: {type(exc).__name__}: {exc}",
                    )
                else:
                    documents_by_source[spec.source_id] = result.documents
                    specs_by_source[spec.source_id] = spec
            elif result.status == SourceStatus.OK:
                specs_by_source[spec.source_id] = spec

            self.manifest.upsert(self._manifest_entry(spec, result))
            rows.append(
                PipelineRow(
                    source_id=spec.source_id,
                    status=result.status,
                    documents=len(result.documents),
                    records=result.records,
                    bytes_written=result.bytes_written,
                    note=result.error or result.notes,
                )
            )

        self.manifest.save(self.paths.manifest_path)

        merge_report: MergeReport | None = None
        if merge and documents_by_source:
            generated = write_generated_documents(self.paths, documents_by_source)
            merge_report = merge_runtime_manifest(
                self.paths.runtime_manifest_path,
                documents_by_source=documents_by_source,
                specs_by_source=specs_by_source,
                generated_files=generated,
            )

        failures = tuple(row.source_id for row in rows if row.status == SourceStatus.FAILED)
        return PipelineReport(
            rows=tuple(rows),
            manifest_path=self.paths.manifest_path,
            merge=merge_report,
            failures=failures,
        )

    def _manifest_entry(self, spec: SourceSpec, result: IngestionResult) -> SourceManifestEntry:
        local_path: str | None = None
        if result.local_paths:
            candidate = Path(result.local_paths[0]).resolve()
            try:
                local_path = candidate.relative_to(self.paths.root.resolve()).as_posix()
            except ValueError:
                local_path = str(candidate)
        return SourceManifestEntry(
            source_id=spec.source_id,
            name=spec.name,
            url_goc=spec.url_goc,
            url_tai=result.urls[0] if result.urls else spec.url_goc,
            ngay_tai=utc_today(),
            checksum_sha256=result.checksum_sha256,
            license=spec.license,
            ngon_ngu=spec.language,
            trang_thai=result.status,
            ghi_chu=(result.notes + (f" | {result.error}" if result.error else ""))[:1000],
            http_status=result.http_status,
            content_type=result.content_type,
            bytes=result.bytes_written,
            local_path=local_path,
            documents=tuple(document.document_id for document in result.documents),
            records=result.records,
            priority=str(spec.priority),
            branches=tuple(str(branch) for branch in spec.branches),
        )


def source_by_id(source_id: str) -> SourceSpec:
    return get_source(source_id)
