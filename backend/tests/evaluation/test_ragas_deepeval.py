from unittest.mock import Mock

from langchain_core.messages import AIMessage

from scripts.eval import evaluate_ragas_deepeval


def test_policy_disclaimer_is_removed_from_scoring_text():
    disclaimer = "Thông tin chỉ mang tính tham khảo, không thay thế tư vấn y tế."

    answer = evaluate_ragas_deepeval.strip_policy_disclaimers(
        f"Vitamin D hỗ trợ sức khỏe xương [Nguồn 1].\n\n{disclaimer}",
        (disclaimer,),
    )

    assert answer == "Vitamin D hỗ trợ sức khỏe xương [Nguồn 1]."


def test_judge_receives_more_than_previous_evidence_limit(monkeypatch):
    model = Mock()
    model.invoke.return_value = AIMessage(
        content='{"supported": true, "reason": "supported"}'
    )
    constructor = Mock(return_value=model)
    monkeypatch.setattr("langchain_ollama.ChatOllama", constructor)

    judge = evaluate_ragas_deepeval._ollama_judge_factory()
    long_evidence = "Supported source evidence. " * 250
    result = judge(long_evidence, "Câu trả lời có căn cứ.")

    assert result is not None
    prompt = model.invoke.call_args.args[0]
    assert long_evidence in prompt
    assert len(long_evidence) > 4000
    assert constructor.call_args.kwargs["num_ctx"] > 8192


def test_faithfulness_records_whether_judge_evidence_was_truncated():
    evidence = [{"document_id": "doc", "content": "evidence " * 1800}]
    result = evaluate_ragas_deepeval.faithfulness(
        "Claim supported by the evidence.",
        evidence,
        lambda *_: {"supported": True, "reason": "supported"},
    )

    assert result["evidence_truncated"] is True
    assert result["evidence_char_count"] == len(evidence[0]["content"])
