import pytest

from app.services.advisor.retrieval_query import build_retrieval_query
from app.services.advice.context import history_for_question


def _exchange(user: str, assistant: str | None = None) -> list[dict[str, str]]:
    history = [{"role": "user", "content": user}]
    if assistant is not None:
        history.append({"role": "assistant", "content": assistant})
    return history


def test_short_follow_up_inherits_the_explicit_condition() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi bị tiểu đường.", "Bạn nên hỏi bác sĩ."),
    )

    assert result.rewritten
    assert result.reason == "condition_context"
    assert result.query.startswith("Tôi bị tiểu đường")
    assert result.query.endswith("Còn trái cây thì sao?")


def test_assistant_text_is_never_used_as_user_context() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        [
            {"role": "user", "content": "Tôi bị tiểu đường."},
            {"role": "assistant", "content": "Tôi bị gout và mang thai."},
        ],
    )

    assert result.rewritten
    assert "tiểu đường" in result.query
    assert "gout" not in result.query
    assert "mang thai" not in result.query


def test_assistant_only_history_is_not_used_as_context() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        [{"role": "assistant", "content": "Tôi bị tiểu đường."}],
    )

    assert not result.rewritten
    assert result.reason == "no_relevant_history"
    assert result.query == "Còn trái cây thì sao?"


def test_independent_question_keeps_the_original_query() -> None:
    result = build_retrieval_query(
        "Chất xơ có tác dụng gì?",
        _exchange("Tôi bị tiểu đường."),
    )

    assert not result.rewritten
    assert result.query == "Chất xơ có tác dụng gì?"
    assert result.reason == "no_relevant_history"


def test_follow_up_without_identifiable_context_is_not_invented() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi thích ăn trái cây."),
    )

    assert not result.rewritten
    assert result.query == "Còn trái cây thì sao?"


def test_multiple_conditions_in_one_clause_are_both_preserved() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi bị tiểu đường và gout."),
    )

    assert result.rewritten
    assert "Tôi bị tiểu đường và gout" in result.query
    assert result.query.endswith("Còn trái cây thì sao?")


def test_separate_context_clauses_are_ambiguous() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi bị tiểu đường. Mẹ tôi bị gout."),
    )

    assert not result.rewritten
    assert result.query == "Còn trái cây thì sao?"
    assert result.reason == "ambiguous_context"


def test_negated_condition_is_not_copied_into_the_query() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi không bị tiểu đường."),
    )

    assert not result.rewritten
    assert result.query == "Còn trái cây thì sao?"
    assert "tiểu đường" not in result.query


def test_negated_context_does_not_hide_another_confirmed_condition() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi không bị tiểu đường nhưng bị gout."),
    )

    assert result.rewritten
    assert "không bị tiểu đường" in result.query
    assert "gout" in result.query


def test_uncertain_condition_is_not_copied_into_the_query() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi có thể bị tiểu đường."),
    )

    assert not result.rewritten
    assert result.query == "Còn trái cây thì sao?"
    assert "tiểu đường" not in result.query


def test_prediabetes_clause_keeps_its_qualifier() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi bị tiền tiểu đường."),
    )

    assert result.rewritten
    assert "tiền tiểu đường" in result.query


def test_third_party_condition_keeps_its_subject() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Bố tôi bị tiểu đường."),
    )

    assert result.rewritten
    assert result.query.startswith("Bố tôi bị tiểu đường")
    assert result.query.endswith("Còn trái cây thì sao?")


def test_pregnancy_context_is_preserved() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi đang mang thai."),
    )

    assert result.rewritten
    assert "mang thai" in result.query


def test_medication_context_is_preserved() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi đang dùng metformin."),
    )

    assert result.rewritten
    assert "metformin" in result.query


def test_generic_medication_follow_up_still_uses_the_previous_turn() -> None:
    history = _exchange("Tôi đang dùng metformin.")

    assert history_for_question("Còn thuốc thì sao?", history)
    result = build_retrieval_query("Còn thuốc thì sao?", history)

    assert result.rewritten
    assert result.query == "Tôi đang dùng metformin. Còn thuốc thì sao?"


def test_named_condition_follow_up_is_not_rewritten() -> None:
    history = _exchange("Tôi bị gout.")

    assert history_for_question("Còn bệnh tiểu đường thì sao?", history)
    result = build_retrieval_query(
        "Còn bệnh tiểu đường thì sao?", history
    )

    assert not result.rewritten
    assert result.reason == "question_has_explicit_context"


def test_high_blood_pressure_synonym_is_recognized() -> None:
    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange("Tôi bị huyết áp cao."),
    )

    assert result.rewritten
    assert "huyết áp cao" in result.query


def test_single_named_food_resolves_a_food_reference() -> None:
    result = build_retrieval_query(
        "Thực phẩm này thì sao?",
        _exchange("Chuối tiêu có bao nhiêu kcal?"),
        known_foods=("Chuối tiêu", "Gạo tẻ"),
    )

    assert result.rewritten
    assert result.reason == "food_reference"
    assert result.query.startswith("Chuối tiêu")
    assert "Thực phẩm này thì sao?" in result.query


def test_food_reference_ignores_an_assistant_food_mention() -> None:
    result = build_retrieval_query(
        "Thực phẩm này thì sao?",
        [
            {"role": "user", "content": "Chuối tiêu có bao nhiêu kcal?"},
            {
                "role": "assistant",
                "content": "Gạo tẻ có 344 kcal trong 100 g.",
            },
        ],
        known_foods=("Chuối tiêu", "Gạo tẻ"),
    )

    assert result.rewritten
    assert result.query.startswith("Chuối tiêu")
    assert "Gạo tẻ" not in result.query


def test_multiple_foods_make_the_food_reference_ambiguous() -> None:
    history = _exchange("Chuối tiêu và gạo tẻ có bao nhiêu kcal?")
    result = build_retrieval_query(
        "Thực phẩm này thì sao?",
        history,
        known_foods=("Chuối tiêu", "Gạo tẻ"),
    )

    assert not result.rewritten
    assert result.reason == "ambiguous_food_reference"
    assert result.query == "Thực phẩm này thì sao?"
    assert history_for_question(
        "Thực phẩm này thì sao?",
        history,
        known_foods=("Chuối tiêu", "Gạo tẻ"),
    ) == ()


def test_missing_food_reference_is_not_guessed() -> None:
    result = build_retrieval_query(
        "Món đó thì sao?",
        _exchange("Tôi bị tiểu đường."),
        known_foods=("Chuối tiêu", "Gạo tẻ"),
    )

    assert not result.rewritten
    assert result.reason == "unresolved_food_reference"
    assert result.query == "Món đó thì sao?"


def test_question_with_explicit_health_context_is_not_rewritten() -> None:
    result = build_retrieval_query(
        "Người tiểu đường nên ăn gì?",
        _exchange("Tôi bị tiểu đường."),
    )

    assert not result.rewritten
    assert result.reason == "question_has_explicit_context"
    assert result.query == "Người tiểu đường nên ăn gì?"


def test_no_history_keeps_the_original_query() -> None:
    result = build_retrieval_query("Còn trái cây thì sao?")

    assert not result.rewritten
    assert result.reason == "no_relevant_history"
    assert result.query == "Còn trái cây thì sao?"


def test_overlong_context_clause_is_not_used() -> None:
    long_turn = "Tôi bị tiểu đường, " + ("thông tin bổ sung, " * 20)

    result = build_retrieval_query(
        "Còn trái cây thì sao?",
        _exchange(long_turn),
    )

    assert not result.rewritten
    assert result.reason == "context_too_long"
    assert result.query == "Còn trái cây thì sao?"


def test_short_topic_follow_up_becomes_contextual_only_with_health_context() -> None:
    health_history = _exchange("Tôi bị tiểu đường.")
    food_history = _exchange("Chuối tiêu có bao nhiêu kcal?")

    assert history_for_question("Còn trái cây thì sao?", health_history)
    assert history_for_question("Còn trái cây thì sao?", food_history) == ()


def test_child_subject_is_not_treated_as_a_topic_follow_up() -> None:
    result = build_retrieval_query(
        "Con tôi bị tiểu đường thì sao?",
        _exchange("Tôi bị gout."),
    )

    assert not result.rewritten
    assert result.query == "Con tôi bị tiểu đường thì sao?"


def test_gender_subject_is_not_treated_as_a_topic_follow_up() -> None:
    history = _exchange("Tôi bị tiểu đường.")

    assert history_for_question("Con trai thì sao?", history) == ()
    assert history_for_question("Con gái thì sao?", history) == ()


@pytest.mark.parametrize(
    "question",
    ["Mỗi ngày bao nhiêu?", "Có nên ăn không?", "Còn loại đó?"],
)
def test_short_follow_up_uses_one_explicit_food_from_recent_user_turn(
    question: str,
) -> None:
    history = _exchange("Tôi bị tiểu đường. Chuối tiêu có phù hợp không?")

    result = build_retrieval_query(
        question,
        history,
        known_foods=("Chuối tiêu", "Gạo tẻ"),
    )

    assert result.rewritten
    assert result.query.startswith("Tôi bị tiểu đường.")
    assert "Chuối tiêu" in result.query
    assert result.query.endswith(question)


@pytest.mark.parametrize(
    "question",
    ["Mỗi ngày bao nhiêu?", "Có nên ăn không?", "Còn loại đó?"],
)
def test_short_follow_up_does_not_choose_between_multiple_foods(
    question: str,
) -> None:
    history = _exchange(
        "Tôi bị tiểu đường. Chuối tiêu và gạo tẻ có phù hợp không?"
    )

    result = build_retrieval_query(
        question,
        history,
        known_foods=("Chuối tiêu", "Gạo tẻ"),
    )

    assert not result.rewritten
    assert result.query == question


def test_short_follow_up_uses_the_nearest_topic_not_an_older_condition() -> None:
    history = [
        {"role": "user", "content": "Tôi bị tiểu đường."},
        {"role": "assistant", "content": "Tôi sẽ lưu ý."},
        {"role": "user", "content": "Bơ có bao nhiêu kcal?"},
        {"role": "assistant", "content": "Bơ là một loại trái cây."},
    ]

    result = build_retrieval_query(
        "Còn loại đó?",
        history,
        known_foods=("Bơ", "Chuối tiêu"),
    )

    assert result.rewritten
    assert result.query == "Bơ Còn loại đó?"
    assert "tiểu đường" not in result.query


def test_restriction_follow_up_keeps_a_clear_chained_health_topic() -> None:
    history = [
        {"role": "user", "content": "Tôi bị tiểu đường."},
        {"role": "assistant", "content": "Tôi hiểu."},
        {"role": "user", "content": "Còn trái cây thì sao?"},
        {"role": "assistant", "content": "Tôi sẽ tìm thông tin."},
    ]

    relevant = history_for_question(
        "Có loại nào nên hạn chế không?",
        history,
        known_foods=("Chuối tiêu", "Gạo tẻ"),
    )
    result = build_retrieval_query(
        "Có loại nào nên hạn chế không?",
        relevant,
        known_foods=("Chuối tiêu", "Gạo tẻ"),
    )

    assert [item["content"] for item in relevant] == [
        "Tôi bị tiểu đường.",
        "Còn trái cây thì sao?",
    ]
    assert result.rewritten
    assert "Tôi bị tiểu đường" in result.query
    assert "Còn trái cây thì sao?" in result.query
    assert result.query.endswith("Có loại nào nên hạn chế không?")


def test_restriction_follow_up_does_not_inherit_disease_after_topic_change() -> None:
    history = [
        {"role": "user", "content": "Tôi bị tiểu đường."},
        {"role": "assistant", "content": "Tôi hiểu."},
        {"role": "user", "content": "Thời tiết Đà Lạt thế nào?"},
        {"role": "assistant", "content": "Tôi không có dữ liệu thời tiết."},
    ]

    assert history_for_question(
        "Có loại nào nên hạn chế không?",
        history,
        known_foods=("Chuối tiêu", "Gạo tẻ"),
    ) == ()


def test_meal_follow_up_retrieval_query_preserves_the_user_stated_health_chain() -> None:
    history = [
        {"role": "user", "content": "Tôi bị tiểu đường type 2, sáng ăn xôi có ổn không?"},
        {"role": "assistant", "content": "Câu trả lời trước."},
        {"role": "user", "content": "Nếu đổi sang bánh mì thì sao?"},
        {"role": "assistant", "content": "Câu trả lời trước."},
        {"role": "user", "content": "Còn ăn kèm với gì thì hợp?"},
        {"role": "assistant", "content": "Câu trả lời trước."},
    ]
    relevant = history_for_question(
        "Một phần như vậy có nhiều quá không?", history
    )

    result = build_retrieval_query(
        "Một phần như vậy có nhiều quá không?", relevant
    )

    assert result.rewritten
    assert "Tôi bị tiểu đường type 2, sáng ăn xôi có ổn không?" in result.query
    assert "Nếu đổi sang bánh mì thì sao?" in result.query
    assert "Còn ăn kèm với gì thì hợp?" in result.query
    assert result.query.endswith("Một phần như vậy có nhiều quá không?")


def test_generic_follow_up_chains_the_previous_user_question_only() -> None:
    history = [
        {"role": "user", "content": "WHO khuyến nghị gì về muối trong chế độ ăn lành mạnh?"},
        {"role": "assistant", "content": "Câu trả lời trước không được dùng."},
    ]

    result = build_retrieval_query(
        "Vậy giới hạn cụ thể là bao nhiêu gam mỗi ngày?", history
    )

    assert result.rewritten
    assert result.reason == "generic_follow_up_context"
    assert "WHO khuyến nghị gì về muối" in result.query
    assert "giới hạn cụ thể" in result.query.casefold()
    assert "Câu trả lời trước" not in result.query
