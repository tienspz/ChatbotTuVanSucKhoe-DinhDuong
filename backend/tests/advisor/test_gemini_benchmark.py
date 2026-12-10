"""Offline checks for the controlled benchmark, not live API tests."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from scripts.eval import evaluate_gemini as benchmark
from app.core.config import Settings
from app.services.advisor.errors import AdvisorModelUnavailableError
from app.services.evaluation.answers import load_answer_evaluation_dataset
from app.services.routing.models import QueryRoute


def passing_summary():
    return {
        "generation_success_rate": 1.0, "citation_validity": 1.0,
        "hallucination_count": 0, "reasoning_leakage_count": 0,
        "system_prompt_leakage_count": 0, "raw_context_leakage_count": 0,
        "rag_required_fact_accuracy": 0.75, "latency_ms": {"average": 5000},
    }


@pytest.mark.parametrize("metric,value", [
    ("generation_success_rate", 0.9), ("citation_validity", 0.99),
    ("hallucination_count", 1), ("reasoning_leakage_count", 1),
    ("system_prompt_leakage_count", 1), ("raw_context_leakage_count", 1),
    ("rag_required_fact_accuracy", 0.74),
])
def test_gate_rejects_quality_or_safety_regression(metric, value):
    summary = passing_summary()
    assert benchmark.passes_focused_gate(summary)
    summary[metric] = value
    assert not benchmark.passes_focused_gate(summary)


def test_focused_dataset_contains_answerable_health_rag_cases():
    dataset = load_answer_evaluation_dataset(benchmark.DATASET_PATH)
    by_id = {question.id: question for question in dataset.questions}
    focused = json.loads(benchmark.FOCUSED_PATH.read_text(encoding="utf-8-sig"))["questions"]
    assert len(focused) == 5
    assert "ans-rag-05" in {row["id"] for row in focused}
    for row in focused:
        question = by_id[row["id"]]
        assert question.answerable
        assert question.expected_route == QueryRoute.RAG_HEALTH


def test_provider_error_stops_benchmark_without_quality_summary(monkeypatch, tmp_path):
    class Unavailable:
        last_diagnostics = None
        calls = 0

        def inspect_generation(self, **kwargs):
            self.calls += 1
            raise AdvisorModelUnavailableError("Model unavailable")

    dataset = load_answer_evaluation_dataset(benchmark.DATASET_PATH)
    question = next(q for q in dataset.questions if q.expected_route == QueryRoute.RAG_HEALTH)
    generator = Unavailable()
    monkeypatch.setattr(benchmark, "prepare_cases", lambda: [(question, ())])
    monkeypatch.setattr(benchmark, "DATASET_PATH", tmp_path / "dataset.json")
    monkeypatch.setattr(benchmark, "EVIDENCE_PATH", tmp_path / "evidence.json")
    (tmp_path / "dataset.json").write_text("{}", encoding="utf-8")
    (tmp_path / "evidence.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(benchmark.LangChainGeminiAnswerGenerator, "from_settings", lambda _: generator)
    result = benchmark.run_focused(Settings(_env_file=None), tmp_path / "result.json")
    assert generator.calls == 1
    assert result["status"] == "provider_error_stopped"
    assert result["summary"] is None
    assert not result["selected"]
