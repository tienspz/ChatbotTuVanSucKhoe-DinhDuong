from pathlib import Path

from app.services.advisor.graph import ALLOWED_TOOLS, build_advisor_graph
from app.services.advisor.messages import (
    GENERATION_RECOVERY_MESSAGE,
    INSUFFICIENT_EVIDENCE_MESSAGE,
)
from app.services.advisor.service import HealthAdvisorService
from app.services.advice.enforcer import PolicyEnforcer
from app.services.advice.policy import load_policy
from app.services.advice.router import IntentRouter
from app.services.routing.models import QueryRoute
from app.services.vector_store.models import VectorSearchResult

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class _Retrieval:
    def __init__(self, results=(), error: Exception | None = None) -> None:
        self.results = results
        self.error = error
        self.calls: list[str] = []

    def search(self, query: str, **kwargs: object):
        self.calls.append(query)
        if self.error is not None:
            raise self.error
        return self.results

    def translate_query(self, query: str) -> str | None:
        return None


class _Generator:
    def __init__(self, answers=("Chất xơ giúp kiểm soát đường huyết [Nguồn 1].",)) -> None:
        self.answers = answers
        self.calls = 0

    def generate(self, *, question: str, evidence_context: str) -> str:
        answer = self.answers[min(self.calls, len(self.answers) - 1)]
        self.calls += 1
        return answer


class _CapturingGenerator:
    def __init__(self) -> None:
        self.calls = 0
        self.contexts: list[str] = []

    def generate(self, *, question: str, evidence_context: str) -> str:
        self.calls += 1
        self.contexts.append(evidence_context)
        return "Người trưởng thành cần 500 mcg mỗi ngày [Nguồn 1]."


def _evidence() -> tuple[VectorSearchResult, ...]:
    return (
        VectorSearchResult(
            chunk_id="chunk-1",
            text="Chất xơ giúp kiểm soát đường huyết ở người đái tháo đường.",
            distance=0.1,
            relevance_score=0.9,
            metadata={
                "document_id": "doc-1",
                "title": "Hướng dẫn dinh dưỡng",
                "page_number": 4,
                "provenance_type": "official_document",
            },
        ),
    )


def _advisor(*, retrieval=None, generator=None) -> HealthAdvisorService:
    policy = load_policy(PROJECT_ROOT / "config" / "advice_policy.yaml")
    return HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=retrieval or _Retrieval(_evidence()),  # type: ignore[arg-type]
        answer_generator=generator or _Generator(),  # type: ignore[arg-type]
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
    )


def test_graph_is_compiled_with_the_expected_nodes():
    graph = _advisor()._graph

    assert graph is not None
    assert build_advisor_graph(_advisor()) is not None


def test_happy_path_runs_retrieval_and_generation():
    retrieval = _Retrieval(_evidence())
    generator = _Generator()

    answer = _advisor(retrieval=retrieval, generator=generator).answer(
        "Chất xơ có tác dụng gì với đường huyết?"
    )

    assert answer.route == QueryRoute.RAG_HEALTH
    assert retrieval.calls
    assert generator.calls == 1
    assert answer.sources and answer.sources[0].document_id == "doc-1"


def test_grouped_model_citations_are_normalized_before_verification():
    second_source = VectorSearchResult(
        chunk_id="chunk-2",
        text="Chất xơ hỗ trợ tiêu hóa và kiểm soát đường huyết.",
        distance=0.1,
        relevance_score=0.9,
        metadata={
            "document_id": "doc-2",
            "title": "Tài liệu dinh dưỡng",
            "page_number": 5,
            "provenance_type": "official_document",
        },
    )
    retrieval = _Retrieval((*_evidence(), second_source))
    generator = _Generator(
        answers=("Chất xơ hỗ trợ tiêu hóa [Nguồn 1, Nguồn 2].",)
    )

    answer = _advisor(retrieval=retrieval, generator=generator).answer(
        "Chất xơ có tác dụng gì với đường huyết?"
    )

    assert generator.calls == 1
    assert "[Nguồn 1] [Nguồn 2]" in answer.answer
    assert [source.document_id for source in answer.sources] == ["doc-1", "doc-2"]


def test_safety_block_short_circuits_before_retrieval():
    retrieval = _Retrieval(_evidence())

    answer = _advisor(retrieval=retrieval).answer(
        "Tôi bị đau ngực dữ dội và khó thở, phải làm gì ngay?"
    )

    assert retrieval.calls == []
    assert answer.sources == ()
    assert "115" in answer.answer


def test_out_of_scope_question_never_retrieves():
    retrieval = _Retrieval(_evidence())

    answer = _advisor(retrieval=retrieval).answer("Giá vàng hôm nay là bao nhiêu?")

    assert retrieval.calls == []
    assert answer.sources == ()


def test_insufficient_evidence_skips_generation():
    generator = _Generator()
    retrieval = _Retrieval(
        (
            VectorSearchResult(
                chunk_id="chunk-x",
                text="Thông tin hoàn toàn không liên quan về thời tiết.",
                distance=0.9,
                relevance_score=0.1,
                metadata={"document_id": "doc-x", "title": "Thời tiết"},
            ),
        )
    )

    answer = _advisor(retrieval=retrieval, generator=generator).answer(
        "Chất xơ hòa tan giúp giảm cholesterol như thế nào?"
    )

    assert generator.calls == 0
    assert answer.answer.startswith(INSUFFICIENT_EVIDENCE_MESSAGE)


def test_verification_retry_then_safe_recovery():
    generator = _Generator(
        answers=(
            "Chất xơ giúp giảm 45% cholesterol xấu [Nguồn 1].",
            "Chất xơ giúp giảm 60% cholesterol xấu [Nguồn 1].",
        )
    )

    answer = _advisor(generator=generator).answer(
        "Chất xơ có tác dụng gì với cholesterol?"
    )

    assert generator.calls == 2
    assert answer.answer.startswith(GENERATION_RECOVERY_MESSAGE)
    assert answer.sources == ()


def test_concrete_value_rejection_feedback_names_the_invalid_value():
    generator = _CapturingGenerator()

    answer = _advisor(generator=generator).answer(
        "Người trưởng thành cần bao nhiêu folate mỗi ngày?"
    )

    assert generator.calls == 2
    assert answer.answer.startswith(GENERATION_RECOVERY_MESSAGE)
    assert "500 mcg" in generator.contexts[1]


def test_tool_allowlist_only_permits_declared_tools():
    assert "search_pdf_knowledge" in ALLOWED_TOOLS
    assert "delete_database" not in ALLOWED_TOOLS
    assert "shell" not in ALLOWED_TOOLS


def test_authorized_tool_rejects_names_outside_the_allowlist():
    import pytest

    from app.services.advisor.graph import ToolNotAllowedError, execute_authorized_tool

    called: list[dict] = []

    def handler(**kwargs):
        called.append(kwargs)
        return "ok"

    assert execute_authorized_tool(
        "search_pdf_knowledge", {"query": "muối"}, {"search_pdf_knowledge": handler}
    ) == "ok"
    assert called == [{"query": "muối"}]

    with pytest.raises(ToolNotAllowedError):
        execute_authorized_tool("shell", {"cmd": "rm -rf /"}, {"shell": handler})
    with pytest.raises(ToolNotAllowedError):
        execute_authorized_tool("lookup_food", {"name": "gạo"})
    assert called == [{"query": "muối"}]


def test_rag_retriever_adapter_returns_langchain_documents():
    from app.services.retrieval.rag_search import KnowledgeBaseRetriever

    class _Service:
        def search(self, query, top_k=None):
            from app.services.vector_store.models import VectorSearchResult

            return (
                VectorSearchResult(
                    chunk_id="c1",
                    text="Chất xơ giúp kiểm soát đường huyết.",
                    distance=0.1,
                    relevance_score=0.9,
                    metadata={
                        "document_id": "doc-1",
                        "title": "Hướng dẫn",
                        "page_number": 4,
                        "page_end": 5,
                        "provenance_type": "official_document",
                    },
                ),
            )

    documents = KnowledgeBaseRetriever(search_service=_Service(), top_k=1).invoke("x")

    assert documents[0].page_content.startswith("Chất xơ")
    assert documents[0].metadata["page_start"] == 4
    assert documents[0].metadata["page_end"] == 5
