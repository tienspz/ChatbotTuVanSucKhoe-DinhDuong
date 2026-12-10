import json
import re
import unicodedata
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[3]
RUNTIME_MANIFEST = (
    PROJECT_ROOT / "artifacts/structured_data/manifests/health-nutrition-vn.json"
)
VIETNAMESE_QA = PROJECT_ROOT / "eval/vietnamese_nutrition_qa.jsonl"
PUBLIC_MANIFEST = PROJECT_ROOT / "eval/public/manifest.json"


def _normalized(value: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value)).strip().lower()


def _document_texts() -> dict[str, str]:
    texts: dict[str, str] = {}
    for path in (PROJECT_ROOT / "artifacts/ingestion_data/processed/documents").glob(
        "*.jsonl"
    ):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            document = json.loads(line)
            texts[document["document_id"]] = " ".join(
                section["text"] for section in document["sections"]
            )
    return texts


@pytest.mark.skipif(
    not RUNTIME_MANIFEST.is_file()
    or not (PROJECT_ROOT / "artifacts/ingestion_data/processed/documents").is_dir(),
    reason="Generated runtime manifest and processed documents are local artifacts",
)
def test_vietnamese_qa_is_complete_unique_and_grounded() -> None:
    rows = [
        json.loads(line)
        for line in VIETNAMESE_QA.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert 30 <= len(rows) <= 50
    assert len({row["id"] for row in rows}) == len(rows)

    runtime_ids = {
        document["document_id"]
        for document in json.loads(
            RUNTIME_MANIFEST.read_text(encoding="utf-8")
        )["documents"]
    }
    texts = _document_texts()
    for row in rows:
        assert set(row) >= {
            "id",
            "question",
            "answer",
            "source_document_id",
            "source_url",
            "source_title",
            "evidence_quote",
        }
        assert all(str(row[field]).strip() for field in ("question", "answer", "evidence_quote"))
        assert row["source_document_id"] in runtime_ids
        assert row["source_url"].startswith("https://")
        assert _normalized(row["evidence_quote"]) in _normalized(
            texts[row["source_document_id"]]
        ), row["id"]


def test_public_eval_manifest_is_separate_from_the_knowledge_base() -> None:
    if not PUBLIC_MANIFEST.is_file():
        pytest.skip("Public eval subsets were not fetched in this checkout")

    manifest = json.loads(PUBLIC_MANIFEST.read_text(encoding="utf-8"))
    statuses = {source["dataset"]: source for source in manifest["sources"]}
    for dataset in ("pubmedqa", "medmcqa", "medqa_usmle"):
        assert statuses[dataset]["status"] == "OK"
        assert statuses[dataset]["rows"] > 0
        assert statuses[dataset]["file"]
        assert Path(PROJECT_ROOT / statuses[dataset]["file"]).is_file()
        assert 0 < statuses[dataset]["rows"] <= manifest["limit_per_dataset"]
        assert "NEVER" in statuses[dataset]["note"].upper() or "never" in statuses[dataset]["note"]
    assert statuses["bioasq"]["status"] == "SKIPPED"
    assert statuses["bioasq"]["rows"] == 0

    runtime = json.loads(RUNTIME_MANIFEST.read_text(encoding="utf-8"))
    runtime_files = {document["file"] for document in runtime["documents"]}
    assert not any("eval/public" in item for item in runtime_files)
