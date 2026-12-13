"""P6 probe: prove where a post-generation draft is rejected.

The P5 probe recorded the same draft/evidence for several different cases. That
made its conclusions suspect. This probe fixes that by:

* running exactly one case per process (``case`` mode), so no in-process state
  can carry over between cases;
* asserting that the question and the evidence the graph passes to ``_verify``
  belong to the case that was asked (``question_matches_case``,
  ``evidence_matches_retrieval``);
* writing the retrieval query and the evidence actually used, so the record can
  be cross-checked against the question. ``evidence_matches_retrieval`` compares
  against an unfiltered retrieval; the graph may apply the policy's
  ``retrieval_where`` filter, so a False value there is expected for some
  cases and never means the draft belongs to another question;
* offering an ``api`` mode that asks the live server on port 8001.

It changes no measured artifact and no source file. Output goes only to the
``--out`` path.

Usage (from the project root, with local Ollama running):

    .\\.venv\\Scripts\\python.exe scripts/eval/p6_probe_cases.py case ans-002 --out artifacts/eval_results/p6_probe_ans-002.json
    .\\.venv\\Scripts\\python.exe scripts/eval/p6_probe_cases.py retrieval ans-002 ans-003
    .\\.venv\\Scripts\\python.exe scripts/eval/p6_probe_cases.py api ans-002
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.rag.config import CHROMA_DIR, COLLECTION_NAME, TOP_K  # noqa: E402
from app.services.advisor.providers import build_answer_generator  # noqa: E402
from app.services.advisor.service import HealthAdvisorService  # noqa: E402
from app.services.advice.enforcer import PolicyEnforcer  # noqa: E402
from app.services.advice.policy import load_policy  # noqa: E402
from app.services.advice.router import IntentRouter  # noqa: E402
from app.services.evaluation.answers import (  # noqa: E402
    load_answer_evaluation_dataset,
)

DATASET = ROOT / "eval" / "answer_questions.json"


def build(settings: Settings) -> tuple[HealthAdvisorService, object]:
    translator = None
    try:
        from app.services.retrieval.query_translation import QueryTranslationService

        translator = QueryTranslationService.from_settings(settings).translate
    except Exception:  # noqa: BLE001 - diagnostic script
        translator = None
    from app.services.retrieval.rag_search import RagKnowledgeSearchService

    retrieval = RagKnowledgeSearchService(
        default_top_k=TOP_K,
        persist_directory=CHROMA_DIR,
        collection_name=COLLECTION_NAME,
        translator=translator,
        diagnostics_enabled=True,
        fail_on_translation_error=True,
    )
    policy = load_policy(settings.advice_policy_path)
    advisor = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=build_answer_generator(settings),
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
        max_context_tokens=settings.max_context_tokens,
    )
    return advisor, retrieval


def case(case_id: str) -> object:
    dataset = load_answer_evaluation_dataset(DATASET)
    for item in dataset.questions:
        if item.id == case_id:
            return item
    raise SystemExit(f"unknown case id: {case_id}")


def evidence_rows(evidence) -> list[dict]:
    return [
        {
            "document_id": item.document_id,
            "page": item.page_number,
            "head": (item.content or "")[:160].replace("\n", " "),
        }
        for item in evidence
    ]


def run_case(case_id: str, provider: str) -> dict:
    settings = Settings(llm_provider=provider)
    advisor, retrieval = build(settings)
    item = case(case_id)

    # What retrieval returns for this case alone, before generation.
    rewrite, relevant_history = advisor._rewrite(item.question, item.history or ())
    retrieved = advisor._retrieve(
        question=item.question,
        retrieval_query=rewrite.query,
        source_document_id=None,
    )
    retrieved_pairs = [[e.document_id, e.page_number] for e in retrieved]

    captured: list[dict] = []
    original_verify = advisor._verify

    from app.services.advisor.concrete_values import extract_value_unit_pairs
    from app.services.advisor.validation import (
        unsupported_cited_values,
        unsupported_concrete_values,
        unsupported_value_units,
    )

    def probe(draft: str, evidence, question: str):
        answer_pairs = sorted(extract_value_unit_pairs(draft))
        answer_values = {value for value, _ in answer_pairs}
        evidence_text = " ".join(item.content or "" for item in evidence)
        evidence_pairs = sorted(
            pair
            for pair in extract_value_unit_pairs(evidence_text)
            if pair[0] in answer_values
        )
        entry: dict = {
            "checks": {
                "unsupported_concrete_values": list(
                    unsupported_concrete_values(draft, evidence)
                ),
                "unsupported_cited_values": list(
                    unsupported_cited_values(draft, evidence)
                ),
                "unsupported_value_units": list(
                    unsupported_value_units(draft, evidence)
                ),
                "answer_value_pairs": [list(p) for p in answer_pairs],
                "matching_evidence_pairs": [list(p) for p in evidence_pairs],
            },
            "draft": draft,
            "question_passed_to_verify": question,
            "question_matches_case": question == item.question,
            "evidence": [[e.document_id, e.page_number] for e in evidence],
            "evidence_matches_retrieval": [
                [e.document_id, e.page_number] for e in evidence
            ]
            == retrieved_pairs,
            "evidence_rows": evidence_rows(evidence),
        }
        captured.append(entry)
        try:
            result = original_verify(draft, evidence, question)
            entry["verify"] = "supported" if result.supported else "unsupported"
            entry["verify_detail"] = result.detail
            entry["fix_instruction"] = result.fix_instruction
            return result
        except Exception as exc:  # noqa: BLE001 - diagnostic capture
            entry["verify"] = "raised"
            entry["error_type"] = type(exc).__name__
            entry["error_message"] = str(exc)[:800]
            entry["failure_code"] = getattr(exc, "failure_code", None)
            raise
        finally:
            if not entry["question_matches_case"]:
                raise AssertionError(
                    f"{case_id}: graph verified a draft for a different question"
                )

    advisor._verify = probe  # type: ignore[method-assign]

    answer = advisor.answer(
        item.question, history=item.history or (), include_debug=True
    )
    debug = answer.debug
    record = {
        "id": case_id,
        "question": item.question,
        "history": item.history,
        "expected_document": item.expected_source_document,
        "expected_page": item.expected_page,
        "retrieval_query": rewrite.query,
        "retrieved_evidence": evidence_rows(retrieved),
        "route": getattr(answer.route, "value", answer.route),
        "sufficiency_reason": getattr(debug, "sufficiency_reason", None),
        "final_answer": answer.answer[:400],
        "attempts": captured,
    }
    return record


def run_retrieval(case_ids: list[str]) -> list[dict]:
    settings = Settings(llm_provider="ollama")
    advisor, _ = build(settings)
    rows = []
    for case_id in case_ids:
        item = case(case_id)
        rewrite, _ = advisor._rewrite(item.question, item.history or ())
        evidence = advisor._retrieve(
            question=item.question,
            retrieval_query=rewrite.query,
            source_document_id=None,
        )
        rows.append(
            {
                "id": case_id,
                "question": item.question,
                "retrieval_query": rewrite.query,
                "evidence": evidence_rows(evidence),
            }
        )
        print(json.dumps(rows[-1], ensure_ascii=False))
    return rows


def run_api(case_id: str, base_url: str) -> dict:
    import httpx

    item = case(case_id)
    with httpx.Client(timeout=180.0) as client:
        conversation_id = None
        for turn in item.history or ():
            body = {"message": turn.get("content", "")}
            if conversation_id:
                body["conversation_id"] = conversation_id
            response = client.post(f"{base_url}/api/chat", json=body)
            if response.status_code == 200:
                conversation_id = response.json().get("conversation_id")
        body = {"message": item.question}
        if conversation_id:
            body["conversation_id"] = conversation_id
        response = client.post(f"{base_url}/api/chat", json=body)
        try:
            payload = response.json()
        except ValueError:
            payload = {"raw": response.text[:400]}
    return {
        "id": case_id,
        "question": item.question,
        "http_status": response.status_code,
        "payload": payload,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("case", "retrieval", "api"))
    parser.add_argument("ids", nargs="+")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--provider", choices=("ollama", "gemini"), default="ollama")
    args = parser.parse_args()

    if args.mode == "retrieval":
        run_retrieval(args.ids)
        return 0
    if args.mode == "api":
        for case_id in args.ids:
            record = run_api(case_id, args.base_url)
            print(json.dumps(record, ensure_ascii=False, indent=1))
        return 0

    if len(args.ids) != 1:
        print("case mode runs exactly one case per process", file=sys.stderr)
        return 2
    record = run_case(args.ids[0], args.provider)
    text = json.dumps(record, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    print(json.dumps(record["attempts"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
