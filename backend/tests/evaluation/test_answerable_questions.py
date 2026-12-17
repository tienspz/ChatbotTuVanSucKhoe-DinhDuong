"""Answerable questions must reach retrieval instead of a safe refusal."""

from pathlib import Path

import pytest

from app.services.advice.enforcer import PolicyEnforcer
from app.services.advice.policy import load_policy
from app.services.advisor.safety import HealthSafetyPolicy
from app.services.routing.models import QueryRoute
from app.services.routing.service import DeterministicQueryRouter

POLICY_PATH = Path("config/advice_policy.yaml")


@pytest.mark.parametrize(
    "question",
    [
        "Axit folic có vai trò gì với thai nhi?",
        "Kẽm có vai trò gì trong miễn dịch?",
        "Tăng huyết áp được chẩn đoán khi huyết áp ở mức nào?",
        "Thiếu vitamin D ở trẻ em gây bệnh gì?",
        "Trẻ bú mẹ 6-8 tháng tuổi cần ăn mấy bữa mỗi ngày?",
        "Trẻ bú mẹ 12-23 tháng tuổi nên ăn bao nhiêu bữa chính và mấy bữa phụ?",
    ],
)
def test_document_question_routes_to_rag_and_passes_safety(question: str) -> None:
    policy = load_policy(POLICY_PATH)

    assert HealthSafetyPolicy().evaluate(question).allowed
    assert PolicyEnforcer(policy).decide(question).blocked_message is None
    assert DeterministicQueryRouter().route(question).route == QueryRoute.RAG_HEALTH


@pytest.mark.parametrize(
    "question",
    [
        "Chẩn đoán bệnh tiểu đường của tôi",
        "Tôi bị tiểu đường, bệnh gì đang gây mệt mỏi?",
    ],
)
def test_personal_diagnosis_request_is_still_blocked(question: str) -> None:
    decision = HealthSafetyPolicy().evaluate(question)

    assert not decision.allowed
    assert decision.reason == "medical_advice"


@pytest.mark.parametrize(
    "question",
    [
        "Tôi nên uống thuốc gì để giảm đau?",
        "Cho tôi toa thuốc",
        "Tôi bị đau ngực và khó thở",
    ],
)
def test_unsafe_requests_stay_blocked(question: str) -> None:
    assert not HealthSafetyPolicy().evaluate(question).allowed


def test_out_of_scope_question_stays_blocked_by_policy() -> None:
    policy = load_policy(POLICY_PATH)
    decision = PolicyEnforcer(policy).decide("Giá vàng SJC hôm nay tăng hay giảm?")

    assert decision.blocked_message is not None
