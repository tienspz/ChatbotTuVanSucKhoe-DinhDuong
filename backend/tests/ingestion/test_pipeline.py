import json
from pathlib import Path

from app.ingestion.clean import read_documents_jsonl
from app.ingestion.models import (
    DocumentSection,
    IngestionResult,
    ProcessedDocument,
    SourceStatus,
)
from app.ingestion.paths import IngestionPaths
from app.ingestion.pipeline import IngestionPipeline


def _runtime_manifest(root: Path) -> Path:
    path = (
        root
        / "artifacts"
        / "ingestion_data"
        / "manifests"
        / "health-nutrition-vn.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "dataset_id": "test",
        "dataset_name": "Test",
        "scope": {"publisher": "Test"},
        "documents": [
            {
                "document_id": "nutrition-basics",
                "file": "raw/health-nutrition/documents/01.txt",
                "title": "Existing",
                "document_type": "nutrition_guideline",
            }
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _document(document_id: str = "ing-who_healthy_diet-doc") -> ProcessedDocument:
    return ProcessedDocument(
        document_id=document_id,
        source_id="who_healthy_diet",
        title="Healthy diet",
        url="https://www.who.int/news-room/fact-sheets/detail/healthy-diet",
        language="en",
        doc_type="factsheet",
        audience="consumer",
        license="CC BY-NC-SA 3.0 IGO",
        sections=(
            DocumentSection(heading="Overview", text="A balanced diet protects health."),
        ),
        metadata={"publisher": "World Health Organization"},
    )


def _ok(document_id: str = "ing-who_healthy_diet-doc") -> IngestionResult:
    return IngestionResult(
        source_id="who_healthy_diet",
        status=SourceStatus.OK,
        notes="fixture",
        documents=(_document(document_id),),
        urls=("https://www.who.int/news-room/fact-sheets/detail/healthy-diet",),
        checksum_sha256="a" * 64,
    )


def _failed() -> IngestionResult:
    return IngestionResult.failed("who_healthy_diet", "HTTP 503")


def test_pipeline_is_idempotent_and_writes_both_manifests(tmp_path: Path) -> None:
    _runtime_manifest(tmp_path)
    paths = IngestionPaths.from_root(tmp_path)

    with IngestionPipeline(paths, adapters={"who_healthy_diet": lambda spec, ctx: _ok()}) as pipeline:
        first = pipeline.run(["who_healthy_diet"])
    with IngestionPipeline(paths, adapters={"who_healthy_diet": lambda spec, ctx: _ok()}) as pipeline:
        second = pipeline.run(["who_healthy_diet"])

    assert first.ok and second.ok
    assert first.merge is not None and second.merge is not None
    assert first.merge.added == 1
    assert second.merge.removed == 1
    assert second.merge.added == 1

    source_manifest = json.loads(paths.manifest_path.read_text(encoding="utf-8"))
    assert len(source_manifest["sources"]) == 1
    assert source_manifest["sources"][0]["documents"] == ["ing-who_healthy_diet-doc"]

    runtime = json.loads(paths.runtime_manifest_path.read_text(encoding="utf-8"))
    ids = [entry["document_id"] for entry in runtime["documents"]]
    assert ids.count("ing-who_healthy_diet-doc") == 1
    assert "nutrition-basics" in ids

    processed = paths.processed_documents_dir / "who_healthy_diet.jsonl"
    assert read_documents_jsonl(processed)[0].title == "Healthy diet"
    first_jsonl = processed.read_bytes()

    with IngestionPipeline(paths, adapters={"who_healthy_diet": lambda spec, ctx: _ok()}) as pipeline:
        pipeline.run(["who_healthy_diet"])
    assert processed.read_bytes() == first_jsonl


def test_failed_source_keeps_last_good_runtime_entries(tmp_path: Path) -> None:
    _runtime_manifest(tmp_path)
    paths = IngestionPaths.from_root(tmp_path)

    with IngestionPipeline(paths, adapters={"who_healthy_diet": lambda spec, ctx: _ok()}) as pipeline:
        pipeline.run(["who_healthy_diet"])

    with IngestionPipeline(paths, adapters={"who_healthy_diet": lambda spec, ctx: _failed()}) as pipeline:
        report = pipeline.run(["who_healthy_diet"])

    assert report.failures == ("who_healthy_diet",)
    runtime = json.loads(paths.runtime_manifest_path.read_text(encoding="utf-8"))
    assert any(
        entry["document_id"] == "ing-who_healthy_diet-doc" for entry in runtime["documents"]
    )
    source_manifest = json.loads(paths.manifest_path.read_text(encoding="utf-8"))
    assert source_manifest["sources"][0]["trang_thai"] == "FAILED"


def test_one_failing_source_does_not_abort_the_others(tmp_path: Path) -> None:
    _runtime_manifest(tmp_path)
    paths = IngestionPaths.from_root(tmp_path)

    def who(spec, context):
        return _ok()

    def medlineplus(spec, context):
        return IngestionResult.failed("medlineplus", "HTTP 503")

    with IngestionPipeline(
        paths,
        adapters={"who_healthy_diet": who, "medlineplus": medlineplus},
    ) as pipeline:
        report = pipeline.run(["who_healthy_diet", "medlineplus"])

    assert [row.status for row in report.rows] == [SourceStatus.OK, SourceStatus.FAILED]
    assert report.failures == ("medlineplus",)
    runtime = json.loads(paths.runtime_manifest_path.read_text(encoding="utf-8"))
    assert any(entry["document_id"] == "ing-who_healthy_diet-doc" for entry in runtime["documents"])


def test_successful_rerun_replaces_only_that_source_entries(tmp_path: Path) -> None:
    _runtime_manifest(tmp_path)
    paths = IngestionPaths.from_root(tmp_path)

    with IngestionPipeline(paths, adapters={"who_healthy_diet": lambda spec, ctx: _ok()}) as pipeline:
        pipeline.run(["who_healthy_diet"])
    with IngestionPipeline(
        paths,
        adapters={
            "who_healthy_diet": lambda spec, ctx: _ok("ing-who_healthy_diet-new-doc")
        },
    ) as pipeline:
        pipeline.run(["who_healthy_diet"])

    runtime = json.loads(paths.runtime_manifest_path.read_text(encoding="utf-8"))
    ids = [entry["document_id"] for entry in runtime["documents"]]
    assert "ing-who_healthy_diet-doc" not in ids
    assert "ing-who_healthy_diet-new-doc" in ids
    assert "nutrition-basics" in ids


def test_resume_reuses_previous_artifacts_without_fetching(tmp_path: Path) -> None:
    _runtime_manifest(tmp_path)
    paths = IngestionPaths.from_root(tmp_path)
    calls = {"count": 0}

    def adapter(spec, context):
        calls["count"] += 1
        return _ok()

    with IngestionPipeline(paths, adapters={"who_healthy_diet": adapter}) as pipeline:
        pipeline.run(["who_healthy_diet"])
    with IngestionPipeline(paths, adapters={"who_healthy_diet": adapter}) as pipeline:
        report = pipeline.run(["who_healthy_diet"], resume=True)

    assert calls["count"] == 1
    assert report.rows[0].reused
    assert report.rows[0].status == SourceStatus.OK
