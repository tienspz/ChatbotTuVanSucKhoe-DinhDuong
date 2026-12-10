import json
from pathlib import Path

from app.ingestion.manifest import SourceManifestEntry, SourceManifestStore


def _entry(source_id: str = "who", checksum: str = "a" * 64, status: str = "OK") -> SourceManifestEntry:
    return SourceManifestEntry(
        source_id=source_id,
        name="WHO",
        url_goc="https://www.who.int",
        url_tai="https://www.who.int/healthy-diet",
        ngay_tai="2026-10-28",
        checksum_sha256=checksum,
        license="CC BY-NC-SA 3.0 IGO",
        ngon_ngu="en",
        trang_thai=status,
        documents=("doc-1",),
    )


def test_upsert_deduplicates_by_source_id() -> None:
    store = SourceManifestStore()
    store.upsert(_entry("who"))
    store.upsert(_entry("who", checksum="b" * 64))

    assert len(store.entries) == 1
    assert store.get("who").checksum_sha256 == "b" * 64


def test_upsert_preserves_download_date_when_bytes_unchanged() -> None:
    store = SourceManifestStore()
    first = store.upsert(_entry("who"))
    changed = _entry("who").model_copy(update={"ngay_tai": "2026-10-29"})
    second = store.upsert(changed)

    assert first.ngay_tai == second.ngay_tai


def test_save_and_load_are_utf8_and_atomic(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    store = SourceManifestStore()
    store.upsert(_entry("who"))
    store.save(path)

    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["sources"][0]["source_id"] == "who"
    assert not path.with_suffix(".json.tmp").exists()
    loaded = SourceManifestStore.load(path)
    assert loaded.get("who").name == "WHO"


def test_failed_entry_is_preserved_with_reason() -> None:
    store = SourceManifestStore()
    store.upsert(
        _entry("ods").model_copy(
            update={"trang_thai": "FAILED", "ghi_chu": "HTTP 403", "documents": ()}
        )
    )

    assert store.get("ods").trang_thai == "FAILED"
    assert "403" in store.get("ods").ghi_chu


def test_missing_manifest_returns_empty_store(tmp_path: Path) -> None:
    assert SourceManifestStore.load(tmp_path / "absent.json").entries == ()
