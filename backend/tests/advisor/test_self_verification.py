import json

from app.services.advisor.evidence import from_vector_results
from app.services.advisor.messages import GENERATION_RECOVERY_MESSAGE
from app.services.advisor.models import EvidenceItem, EvidenceType
from app.services.advisor.service import HealthAdvisorService
from app.services.advisor.verifier import AnswerSelfVerifier
from app.services.retrieval.service import SimilaritySearchService
from app.services.vector_store.models import VectorSearchResult


def _evidence() -> tuple[EvidenceItem, ...]:
    return (
        EvidenceItem(
            content="Người trưởng thành cần 400 mcg folate mỗi ngày.",
            evidence_type=EvidenceType.RAG_CHUNK,
            document_id="doc-1",
            title="Hướng dẫn dinh dưỡng",
            page_number=2,
        ),
    )


def test_verifier_rejects_claims_outside_the_evidence():
    verifier = AnswerSelfVerifier()

    result = verifier.verify(
        "Người trưởng thành cần 400 mcg folate mỗi ngày [Nguồn 1]. "
        "Folate giúp giảm 45% nguy cơ bệnh gan nhiễm mỡ [Nguồn 1].",
        _evidence(),
    )

    assert result.supported is False
    assert result.unsupported_claims or result.unit_mismatches


def test_verifier_accepts_grounded_answer_and_logs_latency():
    verifier = AnswerSelfVerifier()

    result = verifier.verify(
        "Người trưởng thành cần 400 mcg folate mỗi ngày [Nguồn 1].", _evidence()
    )

    assert result.supported is True
    assert result.latency_ms >= 0


def test_llm_layer_can_only_tighten_the_verdict():
    def llm(prompt: str) -> str:
        return json.dumps(
            {
                "supported": False,
                "unsupported_claims": ["claim"],
                "unit_mismatches": [],
                "contradiction_missed": False,
                "safety_violation": False,
                "fix_instruction": "chỉ dùng bằng chứng",
            }
        )

    result = AnswerSelfVerifier(llm).verify(
        "Người trưởng thành cần 400 mcg folate mỗi ngày [Nguồn 1].", _evidence()
    )

    assert result.supported is False
    assert result.used_llm is True
    assert result.fix_instruction == "chỉ dùng bằng chứng"


def test_llm_failure_falls_back_to_deterministic_verdict():
    def broken(prompt: str) -> str:
        raise RuntimeError("provider down")

    result = AnswerSelfVerifier(broken).verify(
        "Người trưởng thành cần 400 mcg folate mỗi ngày [Nguồn 1].", _evidence()
    )

    assert result.supported is True
    assert result.used_llm is False


class _Retrieval:
    def search(self, query: str, **kwargs: object):
        return (
            VectorSearchResult(
                chunk_id="chunk-1",
                text="Người trưởng thành cần 400 mcg folate mỗi ngày.",
                distance=0.1,
                relevance_score=0.9,
                metadata={"document_id": "doc-1", "title": "Hướng dẫn dinh dưỡng"},
            ),
        )

    def translate_query(self, query: str) -> str | None:
        return None


class _BadThenGoodGenerator:
    def __init__(self) -> None:
        self.calls = 0

    def generate(self, *, question: str, evidence_context: str) -> str:
        self.calls += 1
        if "Yêu cầu sửa" in evidence_context:
            return "Người trưởng thành cần 400 mcg folate mỗi ngày [Nguồn 1]."
        return "Người trưởng thành cần 400 mcg folate mỗi ngày [Nguồn 1]. Uống 3 lít rượu mỗi tuần [Nguồn 1]."


class _AlwaysBadGenerator:
    def __init__(self) -> None:
        self.calls = 0

    def generate(self, *, question: str, evidence_context: str) -> str:
        self.calls += 1
        return "Uống 3 lít rượu mỗi tuần rất tốt [Nguồn 1]."


def _advisor(generator) -> HealthAdvisorService:
    from app.core.config import Settings
    from app.services.advice.enforcer import PolicyEnforcer
    from app.services.advice.policy import load_policy

    settings = Settings(_env_file=None)
    return HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=_Retrieval(),  # type: ignore[arg-type]
        answer_generator=generator,
        policy_enforcer=PolicyEnforcer(load_policy(settings.advice_policy_path)),
        self_verifier=AnswerSelfVerifier(),
    )


def test_service_repairs_once_then_answers():
    generator = _BadThenGoodGenerator()

    answer = _advisor(generator).answer("Chế độ ăn cần bao nhiêu folate?")

    assert generator.calls == 2
    assert "400 mcg" in answer.answer
    assert answer.sources


def test_service_falls_back_after_bounded_retries():
    generator = _AlwaysBadGenerator()

    answer = _advisor(generator).answer("Chế độ ăn cần bao nhiêu folate?")

    assert generator.calls == 2
    assert answer.answer.startswith(GENERATION_RECOVERY_MESSAGE)
    assert answer.sources == ()
