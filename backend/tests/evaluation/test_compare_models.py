from scripts.eval.compare_qwen_vs_gemini import summarize


def test_summarize_includes_faithfulness_and_answer_relevance():
    answers = {
        "configuration": {"llm_provider": "ollama", "llm_model": "qwen3:4b-instruct"},
        "metrics": {"citation_accuracy": 0.91, "refusal_accuracy": 0.92},
        "questions": [],
    }
    quality = {
        "summary": {"faithfulness": 0.93, "answer_relevance": 0.94}
    }

    result = summarize(answers, quality)

    assert result["faithfulness"] == 0.93
    assert result["answer_relevance"] == 0.94
    assert result["citation_accuracy"] == 0.91
    assert result["refusal_accuracy"] == 0.92