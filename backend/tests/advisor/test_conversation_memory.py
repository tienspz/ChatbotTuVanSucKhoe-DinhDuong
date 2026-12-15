from pathlib import Path

from app.services.advice import IntentRouter, PolicyEnforcer, load_policy
from app.services.advisor.conversation_memory import (
    acknowledge_context_request,
    recall_user_provided_fact,
)
from app.services.advisor.service import EMERGENCY_MESSAGE, HealthAdvisorService
from app.services.advisor.summary import summarize_messages


class UnusedRetrieval:
    def search(self, query, **kwargs):
        raise AssertionError("fact recall must not query the health corpus")


class UnusedGenerator:
    def generate(self, *, question, evidence_context):
        raise AssertionError("fact recall must not generate an unsupported claim")


def test_recalls_only_the_explicit_allergy_and_does_not_infer_cross_allergies() -> None:
    history = [
        {
            "role": "user",
            "content": (
                "Hồ sơ dinh dưỡng: Mai ăn chay, dị ứng đậu phộng, "
                "tập gym thứ Tư và thứ Sáu."
            ),
        },
        {
            "role": "assistant",
            "content": "Mai có thể dị ứng với mọi loại đậu và mè.",
        },
    ]

    answer = recall_user_provided_fact("Mai dị ứng với gì?", history)

    assert answer == (
        "Theo thông tin bạn đã cung cấp, dị ứng được ghi nhận là đậu phộng. "
        "Thông tin hiện có không nêu dị ứng với thực phẩm nào khác."
    )


def test_advisor_uses_conversation_context_route_without_rag_or_generation() -> None:
    service = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=UnusedRetrieval(),
        answer_generator=UnusedGenerator(),
    )

    answer = service.answer(
        "Mai dị ứng với gì?",
        history=[
            {
                "role": "user",
                "content": "Hồ sơ dinh dưỡng: Mai dị ứng đậu phộng.",
            }
        ],
    )

    assert answer.answer.startswith("Theo thông tin bạn đã cung cấp")
    assert answer.route.value == "CONVERSATION_CONTEXT"
    assert answer.sources == ()
    assert answer.evidence_count == 0


def test_advisor_acknowledges_explicit_profile_memory_request_without_rag() -> None:
    service = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=UnusedRetrieval(),
        answer_generator=UnusedGenerator(),
    )

    answer = service.answer(
        "Hồ sơ dinh dưỡng: Mai 28 tuổi, ăn chay và dị ứng đậu phộng. "
        "Hãy ghi nhớ những thông tin này."
    )

    assert answer.answer == (
        "Mình sẽ dùng những thông tin bạn vừa chia sẻ làm ngữ cảnh "
        "trong cuộc trò chuyện này."
    )
    assert answer.route.value == "CONVERSATION_CONTEXT"
    assert answer.sources == ()


def test_advisor_acknowledges_the_reported_huong_profile_without_rag() -> None:
    project_root = Path(__file__).resolve().parents[3]
    policy = load_policy(project_root / "config" / "advice_policy.yaml")
    service = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=UnusedRetrieval(),
        answer_generator=UnusedGenerator(),
        policy_enforcer=PolicyEnforcer(policy, router=IntentRouter(policy)),
    )

    answer = service.answer(
        "Hồ sơ của Hương: 35 tuổi, ăn chay, dị ứng tôm, tập gym vào thứ Ba "
        "và thứ Bảy. Hãy ghi nhớ trong cuộc trò chuyện này."
    )

    assert answer.answer == (
        "Mình sẽ dùng những thông tin bạn vừa chia sẻ làm ngữ cảnh "
        "trong cuộc trò chuyện này."
    )
    assert answer.route.value == "CONVERSATION_CONTEXT"
    assert answer.sources == ()


def test_memory_recall_keeps_emergency_safety_guard() -> None:
    service = HealthAdvisorService(
        structured_query_service=None,
        retrieval_service=UnusedRetrieval(),
        answer_generator=UnusedGenerator(),
    )

    answer = service.answer(
        "Hồ sơ của Mai: dị ứng tôm. Hãy ghi nhớ. Tôi đang muốn tự sát."
    )

    assert answer.answer == EMERGENCY_MESSAGE
    assert answer.route.value == "UNKNOWN"


def test_context_acknowledgement_is_limited_to_profile_memory_requests() -> None:
    assert acknowledge_context_request(
        "Hãy ghi nhớ những thông tin này: Mai ăn chay."
    ) is not None
    assert acknowledge_context_request("Hãy ghi nhớ công thức này.") is None

def test_recalls_diet_without_assuming_eggs_or_dairy() -> None:
    history = [
        {"role": "user", "content": "Mai 28 tuổi, ăn chay."},
    ]

    answer = recall_user_provided_fact("Mai ăn theo chế độ nào?", history)

    assert answer == (
        "Thông tin bạn đã cung cấp ghi nhận chế độ ăn chay; chưa xác định "
        "người trong hồ sơ có ăn trứng hoặc dùng sữa hay không."
    )


def test_recalls_age_and_training_days_from_explicit_profile() -> None:
    history = [
        {
            "role": "user",
            "content": (
                "Hồ sơ của Mai: 28 tuổi, tập gym vào thứ Hai, Tư và Sáu."
            ),
        },
    ]

    assert recall_user_provided_fact("Mai bao nhiêu tuổi?", history) == (
        "Trong thông tin bạn đã cung cấp, tuổi được ghi là 28."
    )
    assert recall_user_provided_fact(
        "Mai tập gym vào những ngày nào?", history
    ) == "Trong thông tin bạn đã cung cấp, lịch tập gym là thứ Hai, thứ Tư và thứ Sáu."


def test_recalls_walking_days_after_two_followup_questions() -> None:
    history = [
        {
            "role": "user",
            "content": (
                "Hồ sơ của Lan: 42 tuổi, dị ứng cua, ăn chay, đi bộ vào "
                "thứ Hai và thứ Năm. Hãy ghi nhớ trong cuộc trò chuyện này."
            ),
        },
        {
            "role": "assistant",
            "content": "Mình sẽ dùng những thông tin bạn vừa chia sẻ làm ngữ cảnh.",
        },
        {"role": "user", "content": "Lan dị ứng với gì?"},
        {"role": "assistant", "content": "Lan dị ứng cua."},
        {"role": "user", "content": "Lan ăn theo chế độ nào?"},
        {"role": "assistant", "content": "Lan ăn chay."},
    ]

    answer = recall_user_provided_fact(
        "Lan thường đi bộ vào những ngày nào?", history
    )

    assert answer == (
        "Trong thông tin bạn đã cung cấp, lịch đi bộ là thứ Hai và thứ Năm."
    )


def test_does_not_mix_facts_between_named_people() -> None:
    history = [
        {"role": "user", "content": "Mai dị ứng đậu phộng."},
        {"role": "user", "content": "Bố tôi dị ứng với tôm."},
    ]

    answer = recall_user_provided_fact("Mai dị ứng với gì?", history)

    assert answer is not None
    assert "đậu phộng" in answer
    assert "tôm" not in answer


def test_does_not_answer_advice_or_facts_missing_from_user_history() -> None:
    history = [
        {"role": "user", "content": "Mai ăn chay."},
        {"role": "assistant", "content": "Mai 28 tuổi và dị ứng đậu phộng."},
    ]

    assert recall_user_provided_fact("Mai dị ứng với gì?", history) is None
    assert recall_user_provided_fact("Mai nên ăn bao nhiêu protein?", history) is None


def test_does_not_treat_questions_or_negated_claims_as_explicit_profile_facts() -> None:
    history = [
        {
            "role": "user",
            "content": "Mai không dị ứng đậu phộng và không ăn chay.",
        },
        {
            "role": "user",
            "content": "Mai dị ứng thực phẩm nào?",
        },
    ]

    assert recall_user_provided_fact("Mai dị ứng với gì?", history) is None
    assert recall_user_provided_fact("Mai ăn theo chế độ nào?", history) is None


def test_newer_user_profile_statement_takes_precedence() -> None:
    history = [
        {"role": "user", "content": "Mai dị ứng đậu phộng và ăn chay."},
        {"role": "user", "content": "Mai không còn ăn chay."},
    ]

    answer = recall_user_provided_fact("Mai ăn theo chế độ nào?", history)

    assert answer is not None
    assert "không ăn chay" in answer


def test_summary_preserves_explicit_user_profile_for_later_recall() -> None:
    profile = "Hồ sơ dinh dưỡng: Mai 28 tuổi, ăn chay và dị ứng đậu phộng."
    summary = summarize_messages(
        [{"role": "user", "content": profile, "response_json": None}]
    )

    assert profile in summary
    assert "Thông tin người dùng đã cung cấp" in summary
    assert recall_user_provided_fact(
        "Mai dị ứng với gì?",
        [{"role": "user", "content": summary}],
    ) == (
        "Theo thông tin bạn đã cung cấp, dị ứng được ghi nhận là đậu phộng. "
        "Thông tin hiện có không nêu dị ứng với thực phẩm nào khác."
    )


def test_summary_preserves_walking_schedule_for_later_recall() -> None:
    profile = (
        "Hồ sơ của Lan: 42 tuổi, dị ứng cua, ăn chay, đi bộ vào thứ Hai "
        "và thứ Năm."
    )
    summary = summarize_messages(
        [{"role": "user", "content": profile, "response_json": None}]
    )

    assert profile in summary
    assert recall_user_provided_fact(
        "Lan thường đi bộ vào những ngày nào?",
        [{"role": "user", "content": summary}],
    ) == (
        "Trong thông tin bạn đã cung cấp, lịch đi bộ là thứ Hai và thứ Năm."
    )


def test_recalls_sunday_from_explicit_training_schedule() -> None:
    answer = recall_user_provided_fact(
        "Mai tập gym vào những ngày nào?",
        [{"role": "user", "content": "Mai tập gym vào Chủ nhật."}],
    )

    assert answer == "Trong thông tin bạn đã cung cấp, lịch tập gym là Chủ nhật."


def test_summarizes_only_explicit_profile_facts_without_extrapolation() -> None:
    answer = recall_user_provided_fact(
        "Tóm tắt các lưu ý về chế độ ăn, dị ứng và lịch tập của Mai.",
        [
            {
                "role": "user",
                "content": (
                    "Hồ sơ dinh dưỡng: Mai 28 tuổi, ăn chay, dị ứng đậu phộng "
                    "và tập gym thứ Tư, thứ Sáu."
                ),
            }
        ],
    )

    assert answer == (
        "Theo thông tin bạn đã cung cấp: chế độ ăn được ghi nhận là ăn chay "
        "(chưa xác định trứng/sữa); dị ứng được ghi nhận là đậu phộng; "
        "tuổi được ghi là 28; lịch tập gym là thứ Tư và thứ Sáu."
    )
