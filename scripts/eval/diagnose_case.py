"""Print retrieved pages and final citations for chosen evaluation cases.

Use this to tell a retrieval fault (expected page never retrieved) from a
citation fault (right page retrieved, answer cites another source).
"""

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.rag.config import CHROMA_DIR, COLLECTION_NAME, TOP_K  # noqa: E402
from app.services.advice.enforcer import PolicyEnforcer  # noqa: E402
from app.services.advice.policy import load_policy  # noqa: E402
from app.services.advice.router import IntentRouter  # noqa: E402
from app.services.advisor.providers import build_answer_generator  # noqa: E402
from app.services.advisor.service import HealthAdvisorService  # noqa: E402
from app.services.evaluation.answers import load_answer_evaluation_dataset  # noqa: E402
from app.services.retrieval.rag_search import RagKnowledgeSearchService  # noqa: E402
from scripts.eval.evaluate_answers import RecordingRetrievalService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=PROJECT_ROOT / "eval/answer_questions.json")
    parser.add_argument("--case-id", action="append", required=True)
    args = parser.parse_args()

    settings = Settings()
    retrieval = RecordingRetrievalService(
        RagKnowledgeSearchService(
            default_top_k=TOP_K,
            persist_directory=CHROMA_DIR,
            collection_name=COLLECTION_NAME,
        )
    )
    policy = load_policy(settings.advice_policy_path)
    advisor = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=retrieval,
        answer_generator=build_answer_generator(settings),
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
        max_context_tokens=settings.max_context_tokens,
    )
    dataset = load_answer_evaluation_dataset(args.dataset)
    for question in dataset.questions:
        if question.id not in args.case_id:
            continue
        retrieval.last_results = ()
        answer = advisor.answer(question.question, history=question.history, include_debug=True)
        print(f"\n== {question.id} expected={question.expected_source_document}:{question.expected_page}")
        for item in retrieval.last_results:
            meta = item.metadata
            print(f"   got {meta.get('document_id')}:{meta.get('page_number')} score={item.relevance_score}")
        print("   route", answer.route.value, "evidence", answer.evidence_count)
        print("   sufficiency", getattr(answer.debug, "sufficiency_reason", None))
        print("   sources", [(s.document_id, s.page_number) for s in answer.sources])
        print("   answer", (answer.answer or "").replace("\n", " ")[:400])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
