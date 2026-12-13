"""P5 probe: show why a post-generation draft is rejected.

Rebuilds the live advisor exactly like ``evaluate_answers.py`` and records, for
the requested gold cases, the draft text and the exact validator/verifier error.
This is diagnostic only: it does not write or overwrite any measured artifact.

Usage (from the project root, with the local Ollama running):

    .\\.venv\\Scripts\\python.exe scripts/eval/p5_probe_verify.py ans-002 ans-003
"""

from __future__ import annotations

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
from app.services.evaluation.answers import load_answer_evaluation_dataset  # noqa: E402
from app.services.retrieval.rag_search import RagKnowledgeSearchService  # noqa: E402


def build(settings: Settings) -> HealthAdvisorService:
    translator = None
    try:
        from app.services.retrieval.query_translation import QueryTranslationService

        translator = QueryTranslationService.from_settings(settings).translate
    except Exception:
        translator = None
    retrieval = RagKnowledgeSearchService(
        default_top_k=TOP_K,
        persist_directory=CHROMA_DIR,
        collection_name=COLLECTION_NAME,
        translator=translator,
        diagnostics_enabled=True,
        fail_on_translation_error=True,
    )
    policy = load_policy(settings.advice_policy_path)
    return HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=build_answer_generator(settings),
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
        max_context_tokens=settings.max_context_tokens,
    )


def main() -> int:
    wanted = set(sys.argv[1:])
    if not wanted:
        print("usage: p5_probe_verify.py <case-id> [...]", file=sys.stderr)
        return 2
    settings = Settings()
    advisor = build(settings)
    dataset = load_answer_evaluation_dataset(ROOT / "eval" / "answer_questions.json")
    captured: dict[str, list] = {"attempts": []}
    original_verify = advisor._verify

    def probe(question: str, evidence, current_question: str):
        try:
            result = original_verify(question, evidence, current_question)
            captured["attempts"].append(
                {
                    "draft": question,
                    "evidence": [
                        [item.document_id, item.page_number] for item in evidence
                    ],
                    "verify": "supported" if result.supported else "unsupported",
                    "verify_detail": result.detail,
                    "fix_instruction": getattr(result, "fix_instruction", None),
                }
            )
            return result
        except Exception as exc:  # noqa: BLE001 - diagnostic capture
            captured["attempts"].append(
                {
                    "draft": question,
                    "evidence": [
                        [item.document_id, item.page_number] for item in evidence
                    ],
                    "verify": "raised",
                    "error_type": type(exc).__name__,
                    "error_message": str(exc)[:600],
                    "failure_code": getattr(exc, "failure_code", None),
                }
            )
            raise

    advisor._verify = probe  # type: ignore[method-assign]

    rows = []
    for case in dataset.questions:
        if case.id not in wanted:
            continue
        captured["attempts"].clear()
        answer = advisor.answer(case.question, history=case.history, include_debug=True)
        debug = answer.debug
        rows.append(
            {
                "id": case.id,
                "question": case.question,
                "expected_document": case.expected_source_document,
                "expected_page": case.expected_page,
                "route": getattr(answer.route, "value", answer.route),
                "sufficiency_reason": debug.sufficiency_reason if debug else None,
                "evidence_docs": [
                    [item.document_id, item.page_number] for item in answer.sources
                ],
                "final_answer": answer.answer[:300],
                # Copy: the list is cleared for the next case, so a direct
                # reference would make every row show the last case's attempts.
                "probe": list(captured["attempts"]),
            }
        )
        print(json.dumps(rows[-1], ensure_ascii=False, indent=1), flush=True)
    out = ROOT / "artifacts" / "eval_results" / "p5_verify_probe.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
