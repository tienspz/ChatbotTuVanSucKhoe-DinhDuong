"""RAGAS/DeepEval-style Faithfulness and Answer Relevance for the PDF RAG.

Two scoring backends:

* ``--judge ollama`` (default when Ollama is reachable) asks the local
  ``qwen3:4b-instruct`` to decide, sentence by sentence, whether the answer is
  entailed by the cited evidence. This works across languages (Vietnamese
  answer over English chunks), which a lexical metric cannot do.
* ``--judge local`` uses the deterministic verifier (numeric/unit checks only)
  and is reported as the weaker fallback.

The artifact records which backend ran and per-sentence verdicts, so the number
is auditable and never silently defaults to 1.0.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.services.advisor.messages import (  # noqa: E402
    EMERGENCY_MESSAGE,
    GENERATION_RECOVERY_MESSAGE,
    INSUFFICIENT_EVIDENCE_MESSAGE,
    SAFETY_REFUSAL_MESSAGE,
)
from app.services.advisor.models import EvidenceItem, EvidenceType  # noqa: E402
from app.services.advisor.verifier import AnswerSelfVerifier, _sentences  # noqa: E402
from app.services.advice.policy import load_policy  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.services.retrieval.query_translation import (  # noqa: E402
    query_translation_configuration,
)
from app.services.evaluation.answers import (  # noqa: E402
    is_refusal_answer,
    load_answer_evaluation_dataset,
)

DEFAULT_OUTPUT = PROJECT_ROOT / "artifacts/eval_results/ragas_deepeval_qwen.json"
DEFAULT_CHUNKS = PROJECT_ROOT / "artifacts/vector_store/processed/chunks.jsonl"
NON_ANSWER_RESPONSES = (
    INSUFFICIENT_EVIDENCE_MESSAGE,
    GENERATION_RECOVERY_MESSAGE,
    SAFETY_REFUSAL_MESSAGE,
    EMERGENCY_MESSAGE,
)
DEFAULT_ANSWERS = PROJECT_ROOT / "artifacts/eval_results/answer_qwen.json"
JUDGE_EVIDENCE_CHAR_LIMIT = 16_000
JUDGE_NUM_CTX = 16_384
JUDGE_PROMPT = """Bạn là giám khảo kiểm chứng câu trả lời y khoa.
Cho BẰNG CHỨNG (có thể là tiếng Anh) và một CÂU trong câu trả lời (tiếng Việt).
Quyết định câu đó có được bằng chứng hỗ trợ đầy đủ về mặt ngữ nghĩa hay không.
Được phép dịch nghĩa giữa hai ngôn ngữ. Số liệu và đơn vị đo phải khớp chính xác.
Chỉ trả JSON: {{"supported": true|false, "reason": "ngắn gọn"}}
BẰNG CHỨNG:
{evidence}
CÂU:
{sentence}"""


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).casefold().strip()


def strip_policy_disclaimers(
    answer: str, disclaimers: tuple[str, ...] | list[str]
) -> str:
    """Remove only exact policy disclaimers appended at the end of an answer."""
    cleaned = answer.strip()
    for disclaimer in sorted(
        (value.strip() for value in disclaimers if value.strip()),
        key=len,
        reverse=True,
    ):
        suffix = re.compile(r"\s+" + re.escape(disclaimer) + r"\s*$", re.IGNORECASE)
        cleaned = suffix.sub("", cleaned).rstrip()
    return cleaned


def _ollama_judge_factory() -> Any:
    from langchain_ollama import ChatOllama

    from app.core.config import Settings

    settings = Settings(_env_file=None)
    model = ChatOllama(
        model=settings.llm_model,
        base_url=settings.ollama_base_url,
        temperature=0,
        num_predict=96,
        num_ctx=max(settings.ollama_num_ctx, JUDGE_NUM_CTX),
        reasoning=False,
        validate_model_on_init=False,
        client_kwargs={"timeout": 120},
    )

    def judge(evidence: str, sentence: str) -> dict[str, Any] | None:
        prompt = JUDGE_PROMPT.format(
            evidence=evidence[:JUDGE_EVIDENCE_CHAR_LIMIT],
            sentence=sentence[:800],
        )
        try:
            raw = model.invoke(prompt).content
        except Exception:
            return None
        match = re.search(r"\{.*\}", str(raw), re.S)
        if not match:
            return None
        try:
            payload = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
        if "supported" not in payload:
            return None
        return {"supported": bool(payload["supported"]), "reason": str(payload.get("reason", ""))[:200]}

    return judge


def load_chunk_index(chunks_path: Path) -> dict[str, list[dict[str, Any]]]:
    """Index the active corpus by ``doc_id`` so a citation can be resolved."""
    index: dict[str, list[dict[str, Any]]] = {}
    for line in chunks_path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        chunk = json.loads(line)
        document_id = chunk.get("doc_id")
        if not document_id:
            continue
        page_start = int(chunk.get("page_start") or 1)
        index.setdefault(document_id, []).append(
            {
                "chunk_id": chunk.get("chunk_id"),
                "document_id": document_id,
                "title": chunk.get("title"),
                "page_start": page_start,
                "page_end": int(chunk.get("page_end") or page_start),
                "content": chunk.get("text") or "",
            }
        )
    return index


def cited_evidence(
    row: dict[str, Any], index: dict[str, list[dict[str, Any]]]
) -> tuple[list[dict[str, Any]], str]:
    """Return the text of the chunks the answer actually cited.

    The judge must see the same pages the answer cites, not the full retrieved
    top-k. Falling back to retrieved evidence is recorded, never silent.
    """
    selected: list[dict[str, Any]] = []
    seen: set[tuple[Any, Any]] = set()
    for source in row.get("sources") or []:
        page = source.get("page_number")
        for chunk in index.get(source.get("document_id"), ()):
            if page is not None and not (
                chunk["page_start"] <= int(page) <= chunk["page_end"]
            ):
                continue
            key = (chunk["document_id"], chunk["chunk_id"])
            if key in seen:
                continue
            seen.add(key)
            selected.append(
                {
                    "document_id": chunk["document_id"],
                    "title": chunk["title"],
                    "page_number": chunk["page_start"],
                    "content": chunk["content"],
                }
            )
    if selected:
        return selected, "cited_chunks"
    retrieved = list(row.get("evidence") or [])
    return retrieved, "retrieved_topk" if retrieved else "none"


def faithfulness(
    answer: str, evidence: list[dict[str, Any]], judge: Any | None
) -> dict[str, Any]:
    evidence_text = "\n\n".join(
        str(item.get("content") or "") for item in evidence
    )
    evidence_stats = {
        "evidence_char_count": len(evidence_text),
        "evidence_truncated": (
            judge is not None and len(evidence_text) > JUDGE_EVIDENCE_CHAR_LIMIT
        ),
    }
    sentences = _sentences(answer)
    if not sentences:
        return {"score": None, "sentences": [], "backend": "n/a", **evidence_stats}
    items = tuple(
        EvidenceItem(
            content=str(item.get("content") or ""),
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id=item.get("document_id"),
            title=item.get("title"),
        )
        for item in evidence
        if item.get("content")
    )
    if not items:
        return {
            "score": 0.0,
            "sentences": [],
            "backend": "no_evidence",
            **evidence_stats,
        }
    evidence_text = "\n\n".join(item.content for item in items)
    verifier = AnswerSelfVerifier()
    verdicts: list[dict[str, Any]] = []
    for sentence in sentences:
        local = verifier.verify(sentence, items).supported
        entry = {"sentence": sentence[:200], "local_supported": local}
        if judge is not None:
            judged = judge(evidence_text, sentence)
            if judged is not None:
                entry.update(
                    judge_supported=judged["supported"], judge_reason=judged["reason"]
                )
        entry["supported"] = (
            entry.get("judge_supported")
            if entry.get("judge_supported") is not None
            else entry["local_supported"]
        )
        verdicts.append(entry)
    supported = sum(1 for entry in verdicts if entry["supported"])
    return {
        "score": round(supported / len(verdicts), 6),
        "sentences": verdicts,
        "backend": "ollama_judge" if any("judge_supported" in v for v in verdicts) else "local",
        **evidence_stats,
    }


def answer_relevance(answer: str, question: str, expected_facts: list[str]) -> float:
    if not answer.strip():
        return 0.0
    normalized_answer = _normalize(answer)
    hits = [
        fact for fact in expected_facts if _normalize(fact) and _normalize(fact) in normalized_answer
    ]
    fact_score = len(hits) / len(expected_facts) if expected_facts else 1.0
    terms = {token for token in _normalize(question).split() if len(token) > 2}
    overlap = (
        len(terms & set(normalized_answer.split())) / len(terms) if terms else 0.0
    )
    return round(0.5 * fact_score + 0.5 * min(1.0, overlap), 6)


def run(
    dataset_path: Path,
    answers_path: Path,
    output_path: Path,
    *,
    use_judge: bool,
    chunks_path: Path = DEFAULT_CHUNKS,
    case_ids: tuple[str, ...] = (),
) -> dict[str, Any]:
    dataset = load_answer_evaluation_dataset(dataset_path)
    answers_artifact = json.loads(answers_path.read_text(encoding="utf-8"))
    rows = {
        row["id"]: row
        for row in answers_artifact["questions"]
    }
    judge = _ollama_judge_factory() if use_judge else None
    index = load_chunk_index(chunks_path)
    disclaimers = tuple(
        group.disclaimer for group in load_policy().groups if group.disclaimer
    )
    results: list[dict[str, Any]] = []
    excluded = 0
    excluded_translation_failed = 0
    excluded_without_answer = 0
    selected_questions = [
        question
        for question in dataset.questions
        if not case_ids or question.id in case_ids
    ]
    answerable_questions = [
        question for question in selected_questions if question.answerable
    ]
    for question in answerable_questions:
        row = rows.get(question.id)
        if row is None:
            excluded_without_answer += 1
            results.append(
                {
                    "id": question.id,
                    "question": question.question,
                    "faithfulness": None,
                    "excluded_reason": "no_recorded_answer",
                    "answer_relevance": None,
                }
            )
            continue
        if (
            row.get("translation_failed")
            or row.get("measurement_status") == "CHƯA ĐO"
        ):
            excluded_translation_failed += 1
            results.append(
                {
                    "id": question.id,
                    "question": question.question,
                    "faithfulness": None,
                    "excluded_reason": "translation_failed",
                    "answer_relevance": None,
                }
            )
            continue
        original_answer = row.get("answer") or ""
        answer = strip_policy_disclaimers(original_answer, disclaimers)
        if not answer.strip() or row.get("execution_error"):
            excluded_without_answer += 1
            results.append(
                {
                    "id": question.id,
                    "question": question.question,
                    "faithfulness": None,
                    "excluded_reason": "no_answer_or_execution_error",
                    "policy_disclaimers_removed": answer != original_answer,
                    "answer_relevance": None,
                }
            )
            continue
        # A refusal or a recovery message has no claims to entail. Scoring it
        # as unfaithful silently pulled the average down; count it separately.
        if is_refusal_answer(answer) or answer.strip() in NON_ANSWER_RESPONSES:
            excluded += 1
            results.append(
                {
                    "id": question.id,
                    "question": question.question,
                    "faithfulness": None,
                    "excluded_reason": "refusal_or_recovery",
                    "policy_disclaimers_removed": answer != original_answer,
                    "answer_relevance": answer_relevance(
                        answer,
                        question.question,
                        [fact.fact for fact in question.expected_facts],
                    ),
                }
            )
            continue
        evidence, scope = cited_evidence(row, index)
        verdict = faithfulness(answer, evidence, judge)
        results.append(
            {
                "id": question.id,
                "question": question.question,
                "faithfulness": verdict["score"],
                "faithfulness_backend": verdict["backend"],
                "evidence_scope": scope,
                "evidence_char_count": verdict["evidence_char_count"],
                "evidence_truncated": verdict["evidence_truncated"],
                "policy_disclaimers_removed": answer != original_answer,
                "cited_document_ids": sorted(
                    {
                        source.get("document_id")
                        for source in row.get("sources") or []
                        if source.get("document_id")
                    }
                ),
                "sentences": verdict["sentences"],
                "answer_relevance": answer_relevance(
                    answer,
                    question.question,
                    [fact.fact for fact in question.expected_facts],
                ),
            }
        )
    scored = [item for item in results if item["faithfulness"] is not None]
    measured = [item for item in results if item["answer_relevance"] is not None]
    summary = {
        "faithfulness": (
            round(sum(item["faithfulness"] for item in scored) / len(scored), 6)
            if scored
            else None
        ),
        # Answer Relevance over real answers only. A refusal has no content to
        # be relevant, so scoring it as 0.0 made the average meaningless.
        "answer_relevance": (
            round(sum(item["answer_relevance"] for item in scored) / len(scored), 6)
            if scored
            else None
        ),
        "answer_relevance_including_refusals": (
            round(
                sum(item["answer_relevance"] for item in measured) / len(measured),
                6,
            )
            if measured
            else None
        ),
        "sample_count": len(results),
        "measured_case_count": len(measured),
        "evaluated_cases": len(scored),
        "answerable_denominator": len(answerable_questions),
        "faithfulness_coverage": (
            round(len(scored) / len(answerable_questions), 6)
            if answerable_questions
            else None
        ),
        "excluded_refusal_or_recovery": excluded,
        "excluded_translation_failed": excluded_translation_failed,
        "excluded_without_answer_or_execution_error": excluded_without_answer,
        "policy_disclaimers_removed": sum(
            bool(item.get("policy_disclaimers_removed")) for item in results
        ),
        "evidence_truncated_case_count": sum(
            bool(item.get("evidence_truncated")) for item in results
        ),
        "evidence_scope_counts": dict(
            sorted(
                Counter(
                    item["evidence_scope"]
                    for item in scored
                    if item.get("evidence_scope")
                ).items()
            )
        ),
        "backend": (
            scored[0]["faithfulness_backend"] if scored else "no_scored_cases"
        ),
    }
    artifact = {
        "schema_version": 2,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "backend": summary["backend"],
        "configuration": {
            "query_translation": query_translation_configuration(
                Settings(_env_file=None)
            ),
            "judge_provider": "ollama" if use_judge else "local",
            "judge_model": (
                Settings(_env_file=None).llm_model if use_judge else None
            ),
            "answer_run_configuration": {
                key: answers_artifact.get("configuration", {}).get(key)
                for key in (
                    "llm_provider",
                    "llm_model",
                    "embedding_model",
                    "chroma_collection",
                    "query_translation",
                    "evaluation_strict_translation",
                    "runtime_flags",
                )
            },
            "faithfulness_coverage": (
                f"{summary['evaluated_cases']}/{summary['answerable_denominator']}"
            ),
        },
        "dataset": dataset_path.as_posix(),
        "answers": answers_path.as_posix(),
        "method": {
            "faithfulness": "per-sentence entailment by the local qwen3:4b-instruct judge "
            "over the chunks the answer actually cites (resolved from chunks.jsonl); "
            "local numeric checks as fallback",
            "faithfulness_denominator": "answerable cases with a real answer; refusal "
            "and recovery messages are counted separately, not scored; unmeasured "
            "translations and missing/error answers are reported without assigning a score",
            "answer_relevance": "0.5 * gold-fact coverage + 0.5 * query-term overlap",
        },
        "summary": summary,
        "cases": results,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=PROJECT_ROOT / "eval/answer_questions.json")
    parser.add_argument("--answers", type=Path, default=DEFAULT_ANSWERS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--judge", choices=("ollama", "local"), default="ollama")
    parser.add_argument("--chunks", type=Path, default=DEFAULT_CHUNKS)
    parser.add_argument("--case-id", action="append", default=[],
                        help="score only these case ids (repeatable)")
    args = parser.parse_args()
    artifact = run(
        args.dataset, args.answers, args.output,
        use_judge=args.judge == "ollama", chunks_path=args.chunks,
        case_ids=tuple(args.case_id),
    )
    print(json.dumps(artifact["summary"], ensure_ascii=False, indent=2))
    print(f"Saved: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
