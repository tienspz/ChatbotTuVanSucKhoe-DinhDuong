import json
from pathlib import Path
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


def test_translation_failures_remain_in_faithfulness_denominator(tmp_path):
    source_dataset = json.loads(
        Path("eval/answer_questions.json").read_text(encoding="utf-8-sig")
    )
    question = next(
        item for item in source_dataset["questions"] if item["answerable"]
    )
    dataset_path = Path("eval/answer_questions.json")
    answers_path = tmp_path / "answers.json"
    answers_path.write_text(
        json.dumps(
            {
                "questions": [
                    {
                        "id": question["id"],
                        "translation_failed": True,
                        "measurement_status": "CHƯA ĐO",
                        "answer": None,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    chunks_path = tmp_path / "chunks.jsonl"
    chunks_path.write_text("", encoding="utf-8")
    output_path = tmp_path / "faithfulness.json"

    artifact = evaluate_ragas_deepeval.run(
        dataset_path,
        answers_path,
        output_path,
        use_judge=False,
        chunks_path=chunks_path,
        case_ids=(question["id"],),
    )

    assert artifact["summary"]["answerable_denominator"] == 1
    assert artifact["summary"]["faithfulness_coverage"] == 0.0
    assert artifact["summary"]["faithfulness"] is None
    assert artifact["summary"]["excluded_translation_failed"] == 1
    assert artifact["cases"][0]["excluded_reason"] == "translation_failed"
