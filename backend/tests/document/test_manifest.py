import json
from pathlib import Path

import pytest

from app.services.document.hashing import compute_file_sha256
from app.services.document.manifest import (
    ManifestValidationError,
    load_dataset_manifest,
    trusted_metadata_from_manifest,
)


def _entry(
    file: str = "raw/health-nutrition/documents/01-dinh-duong-co-ban.txt",
    document_id: str = "nutrition-basics",
) -> dict:
    return {
        "file": file,
        "document_id": document_id,
        "title": "Dinh dưỡng cơ bản",
        "document_type": "nutrition_guideline",
        "provenance": {
            "provenance_type": "derived_from_official_web",
            "source_url": "https://viendinhduong.vn",
            "source_domain": "viendinhduong.vn",
            "verified_source": True,
            "original_official_document_available": False,
        },
        "version": "2024",
        "published_date": None,
        "effective_date": None,
        "status": "active",
        "issuing_authority": "Bộ Y tế Việt Nam",
        "applicability": {
            "publisher": "Bộ Y tế Việt Nam",
            "audience": "Người trưởng thành",
            "region": "Việt Nam",
        },
        "sha256": None,
        "notes": None,
    }


def _manifest(documents: list[dict] | None = None) -> dict:
    return {
        "schema_version": 1,
        "dataset_id": "health-nutrition-vn",
        "dataset_name": "Dinh dưỡng và sức khỏe cộng đồng Việt Nam",
        "scope": {
            "publisher": "Bộ Y tế Việt Nam",
            "publisher_en": "Ministry of Health of Vietnam",
            "audience": "Người trưởng thành tại Việt Nam",
            "region": "Việt Nam",
            "language": "vi",
        },
        "documents": documents or [_entry()],
    }


def _write_manifest(tmp_path: Path, data: dict) -> Path:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(data, ensure_ascii=False),
        encoding="utf-8",
    )
    return manifest_path


def _write_referenced_file(
    tmp_path: Path,
    relative_path: str = "raw/health-nutrition/documents/01-dinh-duong-co-ban.txt",
) -> Path:
    file_path = tmp_path / relative_path
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text("Dinh dưỡng cơ bản", encoding="utf-8")
    return file_path


def test_valid_manifest_is_loaded(tmp_path: Path) -> None:
    _write_referenced_file(tmp_path)

    loaded = load_dataset_manifest(
        _write_manifest(tmp_path, _manifest()),
        data_root=tmp_path,
    )

    assert loaded.manifest.schema_version == 1
    assert loaded.manifest.documents[0].document_id == "nutrition-basics"


def test_manifest_missing_required_field_is_rejected(tmp_path: Path) -> None:
    data = _manifest()
    data.pop("dataset_id")

    with pytest.raises(ManifestValidationError, match="dataset_id"):
        load_dataset_manifest(_write_manifest(tmp_path, data), data_root=tmp_path)


def test_duplicate_document_id_is_rejected(tmp_path: Path) -> None:
    data = _manifest([_entry(), _entry("raw/health-nutrition/documents/other.txt")])

    with pytest.raises(ManifestValidationError, match="duplicate document_id"):
        load_dataset_manifest(_write_manifest(tmp_path, data), data_root=tmp_path)


def test_duplicate_file_reference_is_rejected(tmp_path: Path) -> None:
    data = _manifest([_entry(), _entry(document_id="nutrition-basics-2")])

    with pytest.raises(ManifestValidationError, match="duplicate file references"):
        load_dataset_manifest(_write_manifest(tmp_path, data), data_root=tmp_path)


def test_missing_referenced_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ManifestValidationError, match="does not exist"):
        load_dataset_manifest(
            _write_manifest(tmp_path, _manifest()),
            data_root=tmp_path,
        )


def test_invalid_schema_version_is_rejected(tmp_path: Path) -> None:
    data = _manifest()
    data["schema_version"] = 2

    with pytest.raises(ManifestValidationError, match="schema_version"):
        load_dataset_manifest(_write_manifest(tmp_path, data), data_root=tmp_path)


def test_sha256_match_is_accepted(tmp_path: Path) -> None:
    file_path = _write_referenced_file(tmp_path)
    data = _manifest()
    data["documents"][0]["sha256"] = compute_file_sha256(file_path)

    loaded = load_dataset_manifest(
        _write_manifest(tmp_path, data),
        data_root=tmp_path,
    )

    assert loaded.manifest.documents[0].sha256 == compute_file_sha256(file_path)


def test_sha256_mismatch_is_rejected(tmp_path: Path) -> None:
    _write_referenced_file(tmp_path)
    data = _manifest()
    data["documents"][0]["sha256"] = "0" * 64

    with pytest.raises(ManifestValidationError, match="SHA-256 mismatch"):
        load_dataset_manifest(_write_manifest(tmp_path, data), data_root=tmp_path)


def test_null_sha256_and_unknown_metadata_remain_null(tmp_path: Path) -> None:
    _write_referenced_file(tmp_path)
    loaded = load_dataset_manifest(
        _write_manifest(tmp_path, _manifest()),
        data_root=tmp_path,
    )

    entry = loaded.manifest.documents[0]
    trusted = trusted_metadata_from_manifest(entry)

    assert entry.sha256 is None
    assert trusted.source_url == "https://viendinhduong.vn"
    assert trusted.version == "2024"
    assert trusted.effective_date is None


def test_trusted_metadata_uses_health_vocabulary(tmp_path: Path) -> None:
    _write_referenced_file(tmp_path)
    loaded = load_dataset_manifest(
        _write_manifest(tmp_path, _manifest()),
        data_root=tmp_path,
    )

    trusted = trusted_metadata_from_manifest(loaded.manifest.documents[0])

    assert trusted.publisher == "Bộ Y tế Việt Nam"
    assert trusted.audience == "Người trưởng thành"
    assert trusted.region == "Việt Nam"
    assert not hasattr(trusted, "program")
    assert not hasattr(trusted, "cohort")
    assert not hasattr(trusted, "institution")
    assert not hasattr(trusted, "faculty")


def test_unknown_document_type_is_rejected(tmp_path: Path) -> None:
    data = _manifest()
    data["documents"][0]["document_type"] = "unsupported_regulation"

    with pytest.raises(ManifestValidationError, match="document_type"):
        load_dataset_manifest(_write_manifest(tmp_path, data), data_root=tmp_path)


def test_structured_document_type_is_accepted(tmp_path: Path) -> None:
    data = _manifest()
    data["documents"][0]["document_type"] = "food_composition_table"
    data["documents"][0]["structured_data"] = {
        "format": "csv",
        "primary_key": "food_code",
        "contains_energy": True,
        "contains_macronutrients": True,
        "contains_micronutrients": True,
        "contains_bmi_ranges": False,
    }
    _write_referenced_file(tmp_path)

    loaded = load_dataset_manifest(
        _write_manifest(tmp_path, data),
        data_root=tmp_path,
    )

    assert loaded.manifest.documents[0].document_type == "food_composition_table"


def test_old_cohort_status_is_rejected(tmp_path: Path) -> None:
    data = _manifest()
    data["documents"][0]["status"] = "active_for_cohort"

    with pytest.raises(ManifestValidationError, match="status"):
        load_dataset_manifest(_write_manifest(tmp_path, data), data_root=tmp_path)


def test_region_status_is_accepted(tmp_path: Path) -> None:
    data = _manifest()
    data["documents"][0]["status"] = "active_for_region"
    _write_referenced_file(tmp_path)

    loaded = load_dataset_manifest(
        _write_manifest(tmp_path, data),
        data_root=tmp_path,
    )

    assert loaded.manifest.documents[0].status == "active_for_region"


def test_invalid_enum_value_is_rejected(tmp_path: Path) -> None:
    data = _manifest()
    data["documents"][0]["status"] = "probably_active"

    with pytest.raises(ManifestValidationError, match="status"):
        load_dataset_manifest(_write_manifest(tmp_path, data), data_root=tmp_path)
