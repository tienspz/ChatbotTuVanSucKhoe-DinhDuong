import json

from app.core.config import Settings
from app.services.advisor.errors import AdvisorRateLimitError
from scripts.eval.diagnose_case import (
    _exception_chain,
    _ranked_results,
    _resume_configuration_error,
    _run_with_checkpoint,
)
from app.services.evaluation.retrieval import EvaluationQuestion
from app.services.vector_store.models import VectorSearchResult


def test_diagnostic_error_chain_includes_wrapped_cause():
    try:
        raise ValueError("root cause")
    except ValueError as cause:
        wrapped = RuntimeError("outer failure")
        wrapped.__cause__ = cause

    assert _exception_chain(wrapped) == ["RuntimeError", "ValueError"]


def test_diagnostic_resume_rejects_model_changes():
    previous = {
        "configuration": {"provider": "ollama", "model": "qwen3:4b-instruct"},
        "run_mode": "retrieval_only",
    }
    settings = Settings(llm_provider="ollama", llm_model="qwen3:8b")

    assert (
        _resume_configuration_error(previous, settings, "retrieval_only")
        == "Cannot resume: model differs from checkpoint."
    )


def test_diagnostic_continues_after_rate_limit_and_checkpoints_each_case(tmp_path):
    cases = [{"id": "ret-001"}, {"id": "ret-002"}]
    existing = {}
    output = {}
    called = []

    def runner(case):
        called.append(case["id"])
        if case["id"] == "ret-001":
            raise AdvisorRateLimitError("Provider quota reached")
        return {"id": case["id"], "status": "measured"}

    output_path = tmp_path / "trace.json"
    _run_with_checkpoint(
        cases,
        runner=runner,
        existing_cases=existing,
        output=output,
        output_path=output_path,
        resume=False,
        pause_seconds=0,
    )

    saved = json.loads(output_path.read_text(encoding="utf-8"))
    assert called == ["ret-001", "ret-002"]
    assert [item["status"] for item in saved["cases"]] == ["CHUA DO", "measured"]
    assert saved["cases"][0]["error_chain"] == ["AdvisorRateLimitError"]


def test_diagnostic_resume_skips_measured_but_retries_unmeasured(tmp_path):
    cases = [{"id": "ret-001"}, {"id": "ret-002"}]
    existing = {
        "ret-001": {"id": "ret-001", "status": "measured"},
        "ret-002": {"id": "ret-002", "status": "CHUA DO"},
    }
    output = {}
    called = []
    output_path = tmp_path / "trace.json"

    _run_with_checkpoint(
        cases,
        runner=lambda case: called.append(case["id"]) or {
            "id": case["id"],
            "status": "measured",
        },
        existing_cases=existing,
        output=output,
        output_path=output_path,
        resume=True,
        pause_seconds=0,
    )

    assert called == ["ret-002"]
    saved = json.loads(output_path.read_text(encoding="utf-8"))
    assert [item["status"] for item in saved["cases"]] == ["measured", "measured"]


def test_ranked_trace_reads_rerank_score_from_result_metadata():
    question = EvaluationQuestion(
        id="ret-001",
        category="nutrition",
        question="What is the fact?",
        expected_document="doc-a",
        expected_page=3,
        expected_keywords=("source fact",),
        answerable=True,
    )
    result = VectorSearchResult(
        chunk_id="chunk-a",
        text="source fact",
        distance=0.1,
        relevance_score=0.02,
        metadata={
            "document_id": "doc-a",
            "page_number": 3,
            "rerank_score": 0.81,
        },
    )

    ranked = _ranked_results((result,), question)

    assert ranked[0]["rerank_score"] == 0.81
    assert ranked[0]["relevant"] is True
