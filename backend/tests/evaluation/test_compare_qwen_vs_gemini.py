import json

from scripts.eval.compare_qwen_vs_gemini import compare


def _write(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_comparison_keeps_provider_specific_retrieval_results(tmp_path):
    qwen_answers = _write(
        tmp_path / "qwen-answers.json",
        {"configuration": {"llm_model": "qwen3:4b-instruct", "llm_provider": "ollama"}},
    )
    gemini_answers = _write(
        tmp_path / "gemini-answers.json",
        {"configuration": {"llm_model": "gemini-3.5-flash-lite", "llm_provider": "gemini"}},
    )
    qwen_quality = _write(tmp_path / "qwen-quality.json", {"summary": {}})
    gemini_quality = _write(tmp_path / "gemini-quality.json", {"summary": {}})
    qwen_retrieval = _write(
        tmp_path / "qwen-retrieval.json",
        {"metrics": {"recall_at_5": 0.851852, "mrr": 0.656481}},
    )
    gemini_retrieval = _write(
        tmp_path / "gemini-retrieval.json",
        {"metrics": {"recall_at_5": 0.537037, "mrr": 0.373765}},
    )

    artifact = compare(
        qwen_answers,
        gemini_answers,
        qwen_quality,
        gemini_quality,
        qwen_retrieval,
        tmp_path / "comparison.json",
        gemini_retrieval=gemini_retrieval,
    )

    assert artifact["retrieval_by_provider"] == {
        "qwen": {"recall_at_1": None, "recall_at_3": None, "recall_at_5": 0.851852, "mrr": 0.656481, "ndcg_at_5": None},
        "gemini": {"recall_at_1": None, "recall_at_3": None, "recall_at_5": 0.537037, "mrr": 0.373765, "ndcg_at_5": None},
    }


def test_comparison_accepts_retrieval_artifacts_with_top_level_metrics(tmp_path):
    qwen_answers = _write(
        tmp_path / "qwen-answers.json",
        {"configuration": {"llm_model": "qwen3:4b-instruct", "llm_provider": "ollama"}},
    )
    gemini_answers = _write(
        tmp_path / "gemini-answers.json",
        {"configuration": {"llm_model": "gemini-3.5-flash-lite", "llm_provider": "gemini"}},
    )
    qwen_quality = _write(tmp_path / "qwen-quality.json", {"summary": {}})
    gemini_quality = _write(tmp_path / "gemini-quality.json", {"summary": {}})
    qwen_retrieval = _write(
        tmp_path / "qwen-retrieval.json",
        {"recall_at_5": 0.823529, "mrr": 0.659150, "ndcg_at_5": 0.708106},
    )

    artifact = compare(
        qwen_answers,
        gemini_answers,
        qwen_quality,
        gemini_quality,
        qwen_retrieval,
        tmp_path / "comparison.json",
    )

    assert artifact["retrieval_by_provider"]["qwen"] == {
        "recall_at_1": None,
        "recall_at_3": None,
        "recall_at_5": 0.823529,
        "mrr": 0.659150,
        "ndcg_at_5": 0.708106,
    }
