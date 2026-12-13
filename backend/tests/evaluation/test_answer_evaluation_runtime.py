import json

import scripts.eval.evaluate_answers as answer_evaluation
import pytest
from app.services.advisor.errors import (
    AdvisorRateLimitError,
    MalformedAdvisorResponseError,
)


def test_recording_retrieval_service_preserves_policy_search_filters():
    expected = (object(),)

    class Delegate:
        def __init__(self):
            self.call = None

        def search(self, query, *, top_k=None, where=None):
            self.call = (query, top_k, where)
            return expected

    delegate = Delegate()
    recorder = answer_evaluation.RecordingRetrievalService(delegate)
    filters = {"topic": "nutrition"}

    assert recorder.search("balanced diet", top_k=8, where=filters) == expected
    assert delegate.call == ("balanced diet", 8, filters)


def test_recorded_vector_counts_accept_baseline_and_current_corpus_sizes(
    tmp_path, monkeypatch
):
    baseline = tmp_path / "baseline.json"
    current = tmp_path / "current.json"
    baseline.write_text(
        json.dumps(
            {"configuration": {"collection_name": "vlu_health_nutrition", "indexed_chunk_count": 51}}
        ),
        encoding="utf-8",
    )
    current.write_text(
        json.dumps(
            {"configuration": {"collection_name": "vlu_health_nutrition", "indexed_chunk_count": 1208}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        answer_evaluation,
        "RETRIEVAL_REFERENCE_PATHS",
        (baseline, current),
    )

    assert answer_evaluation._recorded_vector_counts() == {51, 1208}


def test_provider_rate_limits_are_unmeasured_and_retryable():
    assert answer_evaluation._is_unmeasured_provider_error(
        AdvisorRateLimitError("quota")
    )
    assert not answer_evaluation._is_unmeasured_provider_error(
        MalformedAdvisorResponseError("invalid answer")
    )
    assert (
        answer_evaluation._measurement_status(
            translation_failed=False,
            provider_unavailable=True,
        )
        == "CHƯA ĐO"
    )
    assert answer_evaluation._should_retry_case(
        {"id": "ans-001", "measurement_status": "CHƯA ĐO"}
    )
    assert not answer_evaluation._should_retry_case(
        {"id": "ans-002", "measurement_status": "MEASURED"}
    )


def test_answer_resume_rejects_dataset_or_provider_changes():
    checkpoint = {
        "dataset_sha256": "dataset-v1",
        "configuration": {
            "llm_provider": "gemini",
            "llm_model": "gemini-3.5-flash-lite",
            "query_translation": {"model": "qwen3:4b-instruct"},
            "embedding_model": "intfloat/multilingual-e5-base",
            "chroma_collection": "health_nutrition_kb",
            "runtime_flags": {"reranker": True},
        },
    }

    with pytest.raises(RuntimeError, match="dataset hash differs"):
        answer_evaluation._validate_answer_resume(
            checkpoint,
            dataset_sha256="dataset-v2",
            configuration=checkpoint["configuration"],
        )

    changed_configuration = {
        **checkpoint["configuration"],
        "llm_provider": "ollama",
    }
    with pytest.raises(RuntimeError, match="llm_provider differs"):
        answer_evaluation._validate_answer_resume(
            checkpoint,
            dataset_sha256="dataset-v1",
            configuration=changed_configuration,
        )


def test_legacy_answer_checkpoint_must_match_saved_gold_fields():
    class Question:
        id = "ans-001"

        @staticmethod
        def model_dump(*, mode):
            assert mode == "json"
            return {"id": "ans-001", "expected_fact": "5 g"}

    answer_evaluation._validate_answer_checkpoint_question(
        Question(),
        {"id": "ans-001", "expected_fact": "5 g", "measurement_status": "CHƯA ĐO"},
    )
    with pytest.raises(RuntimeError, match="saved question data differs"):
        answer_evaluation._validate_answer_checkpoint_question(
            Question(),
            {"id": "ans-001", "expected_fact": "4 g"},
        )


def test_legacy_answer_checkpoint_defaults_missing_provider_status():
    legacy_row = {
        "id": "ans-001",
        "translation_failed": True,
        "measurement_status": "CHƯA ĐO",
    }

    normalized = answer_evaluation._normalize_answer_checkpoint_row(legacy_row)

    assert normalized == {**legacy_row, "provider_unavailable": False}
    assert legacy_row == {
        "id": "ans-001",
        "translation_failed": True,
        "measurement_status": "CHƯA ĐO",
    }


def test_answer_checkpoint_is_written_atomically(tmp_path):
    output = tmp_path / "checkpoint.json"
    payload = {"questions": [{"id": "ans-001"}]}

    answer_evaluation._write_answer_checkpoint(output, payload)

    assert json.loads(output.read_text(encoding="utf-8")) == payload
    assert not output.with_suffix(".json.tmp").exists()
