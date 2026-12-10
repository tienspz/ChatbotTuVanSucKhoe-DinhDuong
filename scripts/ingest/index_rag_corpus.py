"""Index every available RAG source and the MedlinePlus PDF corpus."""

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.services.document.ingestion_service import DocumentIngestionService  # noqa: E402
from app.services.document.manifest import (  # noqa: E402
    LoadedDatasetManifest,
    load_dataset_manifest,
)
from app.services.document.models import DocumentChunk, TrustedDocumentMetadata  # noqa: E402
from app.services.embedding.ollama import OllamaEmbeddingService  # noqa: E402
from app.services.indexing.service import IndexingService  # noqa: E402
from app.services.indexing.structured_corpus import (  # noqa: E402
    build_structured_chunks,
)
from app.services.vector_store.chroma_store import ChromaVectorStore  # noqa: E402


DEFAULT_OUTPUT_PATH = (
    PROJECT_ROOT / "artifacts/eval_results/full_corpus_indexing_results.json"
)
SOURCE_PUBLISHERS = {
    "medlineplus": "U.S. National Library of Medicine",
    "vfa": "Cục An toàn thực phẩm - Bộ Y tế",
    "vien_dinh_duong": "Viện Dinh dưỡng Quốc gia",
    "who_healthy_diet": "World Health Organization",
}
FOOD_SAFETY_PDF_FILENAMES = {
    "foodallergy.pdf",
    "foodborneillness.pdf",
    "foodlabeling.pdf",
    "foodsafety.pdf",
}
STRUCTURED_DOCUMENT_TYPES = {
    "food_composition_table",
    "bmi_classification_table",
}


def _settings() -> Settings:
    return Settings(
        _env_file=PROJECT_ROOT / ".env",
        chroma_persist_directory=PROJECT_ROOT / "artifacts/vector_store_legacy",
        dataset_manifest_path=PROJECT_ROOT
        / "artifacts/legacy_data/manifests/health-nutrition-vn.json",
        evaluation_dataset_path=PROJECT_ROOT / "eval/retrieval_questions.json",
        chunk_size=800,
        chunk_overlap=100,
    )


def _ingest_manifest_documents(
    ingestion: DocumentIngestionService,
) -> tuple[list[DocumentChunk], list[dict[str, str]], LoadedDatasetManifest]:
    loaded_manifest = load_dataset_manifest(
        PROJECT_ROOT / "artifacts/legacy_data/manifests/health-nutrition-vn.json",
        data_root=PROJECT_ROOT / "artifacts/legacy_data",
    )
    chunks: list[DocumentChunk] = []
    sources: list[dict[str, str]] = []
    for entry in loaded_manifest.manifest.documents:
        if entry.document_type in STRUCTURED_DOCUMENT_TYPES:
            # Structured tables are indexed from validated rows below, not as raw CSV.
            continue
        result = ingestion.ingest_manifest_document(
            loaded_manifest, entry.document_id
        )
        chunks.extend(result.chunks)
        sources.append(
            {
                "document_id": entry.document_id,
                "file": entry.file,
                "file_type": result.document.file_type,
                "source_group": "health-nutrition-vn-manifest",
            }
        )
    return chunks, sources, loaded_manifest


def _ingest_medlineplus_pdfs(
    ingestion: DocumentIngestionService,
) -> tuple[list[DocumentChunk], list[dict[str, str]]]:
    pdf_root = PROJECT_ROOT / "data/raw/medlineplus/pdf"
    manifest_path = (
        PROJECT_ROOT / "artifacts/legacy_data/raw/medlineplus/manifest.csv"
    )
    with manifest_path.open(encoding="utf-8-sig", newline="") as manifest_file:
        rows = list(csv.DictReader(manifest_file))

    manifest_filenames = {row["filename"] for row in rows}
    actual_filenames = {
        path.relative_to(pdf_root).as_posix()
        for path in pdf_root.rglob("*.pdf")
    }
    if manifest_filenames != actual_filenames:
        missing = sorted(actual_filenames - manifest_filenames)
        unavailable = sorted(manifest_filenames - actual_filenames)
        raise ValueError(
            f"PDF manifest coverage mismatch; unlisted={missing}, missing={unavailable}"
        )

    chunks: list[DocumentChunk] = []
    sources: list[dict[str, str]] = []
    for row in rows:
        relative_path = PurePosixPath(row["filename"].replace("\\", "/"))
        source_path = pdf_root.joinpath(*relative_path.parts).resolve()
        try:
            source_path.relative_to(pdf_root.resolve())
        except ValueError as exc:
            raise ValueError(f"PDF path escapes corpus root: {row['filename']}") from exc

        document_id = (
            "medlineplus-pdf-" + relative_path.with_suffix("").as_posix().replace("/", "-")
        )
        publisher = SOURCE_PUBLISHERS["medlineplus"]
        source_url = row.get("url") or None
        document_type = (
            "food_safety_guideline"
            if relative_path.name.casefold() in FOOD_SAFETY_PDF_FILENAMES
            else "health_guideline"
        )
        trusted_metadata = TrustedDocumentMetadata(
            document_id=document_id,
            document_type=document_type,
            title=f'{row["title"]} (PDF)',
            source_url=source_url,
            provenance_type="official_web",
            issuing_authority=publisher,
            publisher=publisher,
            audience="General public",
        )
        result = ingestion.ingest(
            source_path,
            source=source_url,
            trusted_metadata=trusted_metadata,
        )
        chunks.extend(result.chunks)
        sources.append(
            {
                "document_id": document_id,
                "file": str(source_path.relative_to(PROJECT_ROOT)),
                "file_type": result.document.file_type,
                "source_group": "medlineplus-pdf",
            }
        )
    return chunks, sources


def index_corpus(*, output_path: Path, dry_run: bool = False) -> dict[str, Any]:
    settings = _settings()
    ingestion = DocumentIngestionService(settings)
    all_chunks: list[DocumentChunk] = []
    all_sources: list[dict[str, str]] = []
    chunks, sources, loaded_manifest = _ingest_manifest_documents(ingestion)
    all_chunks.extend(chunks)
    all_sources.extend(sources)
    chunks, sources = _ingest_medlineplus_pdfs(ingestion)
    all_chunks.extend(chunks)
    all_sources.extend(sources)
    structured_corpus = build_structured_chunks(
        loaded_manifest,
        database_path=settings.structured_database_path,
    )
    all_chunks.extend(structured_corpus.chunks)
    all_sources.extend(structured_corpus.sources)

    document_ids = [source["document_id"] for source in all_sources]
    if len(document_ids) != len(set(document_ids)):
        raise ValueError("RAG corpus contains duplicate document_id values")

    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "dry_run": dry_run,
        "collection_name": settings.chroma_collection_name,
        "source_document_count": len(all_sources),
        "source_chunk_count": len(all_chunks),
        "source_documents_by_group": dict(
            sorted(Counter(source["source_group"] for source in all_sources).items())
        ),
        "source_documents_by_file_type": dict(
            sorted(Counter(source["file_type"] for source in all_sources).items())
        ),
        "structured_document_ids": list(structured_corpus.document_ids),
        "structured_chunk_count": len(structured_corpus.chunks),
        "structured_database_included": structured_corpus.database_included,
        "sources": all_sources,
    }
    if dry_run:
        return report

    embedding_service = OllamaEmbeddingService.from_settings(settings)
    embedding_service.validate_local_model()
    vector_store = ChromaVectorStore.from_settings(settings)
    count_before = vector_store.count()
    indexing = IndexingService(
        embedding_service=embedding_service,
        vector_store=vector_store,
        embedding_batch_size=settings.embedding_batch_size,
    )
    statistics = indexing.index(all_chunks)

    missing_documents = [
        document_id
        for document_id in document_ids
        if not vector_store.ids_for_document(document_id)
    ]
    report.update(
        {
            "embedding_model": settings.embedding_model,
            "vector_count_before": count_before,
            "vector_count_after": vector_store.count(),
            "indexed_chunk_count": statistics.indexed_chunks,
            "skipped_chunk_count": statistics.skipped_chunks,
            "failed_chunk_count": statistics.failed_chunks,
            "errors": list(statistics.errors),
            "missing_document_ids": missing_documents,
            "verified_document_count": len(document_ids) - len(missing_documents),
            "success": (
                statistics.failed_chunks == 0
                and not missing_documents
                and statistics.indexed_chunks == len(all_chunks)
            ),
        }
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Index manifest-backed RAG documents and the complete MedlinePlus PDF set."
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    arguments = parser.parse_args()

    report = index_corpus(output_path=arguments.output, dry_run=arguments.dry_run)
    print(
        json.dumps(
            {
                key: value
                for key, value in report.items()
                if key not in {"sources"}
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if arguments.dry_run:
        print("Dry run: vectors were not written.")
        return 0
    print(f"Saved: {arguments.output}")
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
