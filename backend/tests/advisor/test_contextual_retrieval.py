import pytest

from app.services.advisor.messages import (
    GENERATION_RECOVERY_MESSAGE,
    INSUFFICIENT_EVIDENCE_MESSAGE,
)
from app.services.advisor.service import HealthAdvisorService
from app.services.advice.enforcer import PolicyEnforcer
from app.services.advice.policy import default_policy_path, load_policy
from app.services.advisor.retrieval_query import build_retrieval_query
from app.services.routing.models import QueryRoute
from app.services.structured.models import StructuredSourceMetadata
from app.services.structured.query_service import StructuredQueryResult
from app.services.vector_store.models import VectorSearchResult


class RagStructuredService:
    @property
    def known_food_names(self):
        return ("Chuối tiêu", "Gạo tẻ")

    def query(self, query, history=()):
        return StructuredQueryResult(
            route=QueryRoute.RAG_HEALTH,
            reason="test_rag",
            normalized_query=query,
        )


class RecordingStructuredService:
    def __init__(self, result: StructuredQueryResult):
        self.result = result
        self.queries: list[str] = []
        self.histories: list[tuple[object, ...]] = []

    def query(self, query, history=()):
        self.queries.append(query)
        self.histories.append(tuple(history))
        return self.result


class RecordingRetrieval:
    def __init__(self, results=()):
        self.results = results
        self.queries: list[str] = []
        self.kwargs: list[dict[str, object]] = []

    def search(self, query, **kwargs):
        self.queries.append(query)
        self.kwargs.append(kwargs)
        return self.results


class RecordingGenerator:
    def __init__(self, answer: str):
        self.answer = answer
        self.calls: list[dict[str, str]] = []

    def generate(self, *, question: str, evidence_context: str) -> str:
        self.calls.append({"question": question, "context": evidence_context})
        return self.answer


def _rag_result(
    text: str,
    *,
    score: float = 0.9,
    chunk_id: str = "chunk-1",
) -> VectorSearchResult:
    return VectorSearchResult(
        chunk_id=chunk_id,
        text=text,
        distance=max(0.0, 1.0 - score),
        relevance_score=score,
        metadata={
            "document_id": "nutrition-guideline",
            "title": "Hướng dẫn dinh dưỡng",
            "page_number": 7,
            "provenance_type": "official_document",
            "publisher": "Bộ Y tế Việt Nam",
            "audience": "Người trưởng thành",
            "region": "Việt Nam",
        },
    )


def _structured_nutrition_result(query: str) -> StructuredQueryResult:
    return StructuredQueryResult(
        route=QueryRoute.STRUCTURED_NUTRITION,
        reason="test_structured",
        normalized_query=query,
        data={
            "sequence_number": 1,
            "food_code": "F001",
            "food_name": "Gạo tẻ",
            "food_group": "Ngũ cốc",
            "serving_size_g": 100,
            "energy_kcal": "344",
            "protein_g": "7.9",
            "carbohydrate_g": "75.9",
            "fat_g": "1.0",
            "fiber_g": "1.0",
            "sugar_g": "0.1",
            "sodium_mg": "2",
            "calcium_mg": "30",
            "iron_mg": "1.4",
            "vitamin_c_mg": "0",
        },
        sources=(
            StructuredSourceMetadata(
                document_id="food-composition-table",
                title="Bảng thành phần dinh dưỡng",
                provenance_type="official_document",
                publisher="Bộ Y tế Việt Nam",
            ),
        ),
    )


def _service(
    *,
    results=(),
    answer: str = "Câu trả lời [Nguồn 1].",
    policy: PolicyEnforcer | None = None,
):
    retrieval = RecordingRetrieval(results)
    generator = RecordingGenerator(answer)
    service = HealthAdvisorService(
        structured_query_service=RagStructuredService(),  # type: ignore[arg-type]
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=generator,
        policy_enforcer=policy,
    )
    return service, retrieval, generator


def test_rag_retrieval_gets_contextual_query_but_generator_gets_original() -> None:
    history = [
        {"role": "user", "content": "Tôi bị tiểu đường."},
        {"role": "assistant", "content": "Bạn nên hỏi bác sĩ."},
    ]
    service, retrieval, generator = _service(
        results=(
            _rag_result(
                "Người bị tiểu đường nên chọn trái cây tươi ít đường."
            ),
        ),
        answer="Người bị tiểu đường nên chọn trái cây tươi ít đường [Nguồn 1].",
    )

    result = service.answer("Còn trái cây thì sao?", history=history)

    assert retrieval.queries == [
        "Tôi bị tiểu đường. Còn trái cây thì sao?"
    ]
    assert len(generator.calls) == 1
    prompt_question = generator.calls[0]["question"]
    assert "Câu hỏi hiện tại:\nCòn trái cây thì sao?" in prompt_question
    assert "[Lịch sử hội thoại trước đó]" in prompt_question
    assert "Tôi bị tiểu đường." in prompt_question
    assert result.route == QueryRoute.RAG_HEALTH
    assert result.sources[0].document_id == "nutrition-guideline"


def test_generic_follow_up_retrieval_keeps_the_previous_user_topic() -> None:
    """The service must hand the raw history to the query builder.

    ``history_for_question`` is intentionally empty for a generic follow-up
    such as "Vậy giới hạn cụ thể là bao nhiêu?"; passing only that filtered
    history would make the retriever search the bare follow-up question.
    """
    history = [
        {
            "role": "user",
            "content": "WHO khuyến nghị gì về muối trong chế độ ăn lành mạnh?",
        }
    ]
    service, retrieval, _ = _service(
        results=(_rag_result("Nên giữ lượng muối dưới 5 g mỗi ngày."),),
        answer="Nên giữ lượng muối dưới 5 g mỗi ngày [Nguồn 1].",
    )

    service.answer(
        "Vậy giới hạn cụ thể là bao nhiêu gam mỗi ngày?", history=history
    )

    assert len(retrieval.queries) == 1
    query = retrieval.queries[0]
    assert "muối" in query.casefold()
    assert "giới hạn cụ thể" in query.casefold()


@pytest.mark.parametrize(
    "question",
    (
        "Mình nên chọn món gì sau buổi tập tối?",
        "Nếu muốn uống thứ gì đó thay nước ngọt, bạn gợi ý món nào hợp với mình?",
        "Bạn gợi ý cho mình bữa sáng nhanh gọn, nhớ lưu ý những điều mình vừa kể nhé",
    ),
)
def test_personal_diet_follow_up_retrieval_uses_explicit_user_profile(
    question: str,
) -> None:
    profile = (
        "Mình thường ăn chay, không uống được sữa bò, hay tập thể dục buổi tối "
        "và muốn ăn uống lành mạnh hơn. Dạo này mình cũng đang cố giảm đồ uống có đường."
    )
    history = [
        {"role": "user", "content": profile},
        {"role": "assistant", "content": "Mình sẽ lưu ý."},
    ]

    result = build_retrieval_query(question, history)

    assert result.rewritten
    assert result.reason == "diet_thread_context"
    assert profile in result.query
    assert question in result.query


def test_post_workout_answer_generation_receives_the_diet_profile() -> None:
    question = "Mình nên chọn món gì sau buổi tập tối?"
    profile = (
        "Mình thường ăn chay, không uống được sữa bò, hay tập thể dục buổi tối "
        "và muốn ăn uống lành mạnh hơn. Dạo này mình cũng đang cố giảm đồ uống có đường."
    )
    service, retrieval, generator = _service(
        results=(
            _rag_result(
                "Sau khi tập luyện, có thể chọn món giàu đạm thực vật như đậu phụ "
                "hoặc các loại đậu."
            ),
        ),
        answer=(
            "Sau buổi tập, bạn có thể chọn đậu phụ hoặc các loại đậu để bổ sung "
            "đạm thực vật [Nguồn 1]."
        ),
    )

    service.answer(
        question,
        history=[
            {"role": "user", "content": profile},
            {"role": "assistant", "content": "Mình sẽ lưu ý."},
        ],
    )

    assert profile in retrieval.queries[0]
    assert profile in generator.calls[0]["question"]


def test_restriction_follow_up_routes_with_its_chained_user_context() -> None:
    question = "Có loại nào nên hạn chế không?"
    history = [
        {"role": "user", "content": "Tôi bị tiểu đường."},
        {"role": "assistant", "content": "Câu trả lời trước."},
        {"role": "user", "content": "Còn trái cây thì sao?"},
        {"role": "assistant", "content": "Câu trả lời về trái cây."},
    ]
    structured = RecordingStructuredService(
        StructuredQueryResult(
            route=QueryRoute.UNKNOWN,
            reason="no_supported_rule",
            normalized_query=question,
        )
    )
    retrieval = RecordingRetrieval(
        (_rag_result("Người mắc tiểu đường nên chú ý lượng trái cây."),)
    )
    generator = RecordingGenerator(
        "Người mắc tiểu đường nên chú ý lựa chọn trái cây [Nguồn 1]."
    )
    service = HealthAdvisorService(
        structured_query_service=structured,  # type: ignore[arg-type]
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=generator,
        policy_enforcer=PolicyEnforcer(load_policy(default_policy_path())),
    )

    result = service.answer(question, history=history)

    assert result.route == QueryRoute.RAG_HEALTH
    assert [item["content"] for item in structured.histories[0]] == [
        "Tôi bị tiểu đường.",
        "Còn trái cây thì sao?",
    ]
    assert retrieval.queries[0].startswith("Tôi bị tiểu đường.")
    assert "Còn trái cây thì sao?" in retrieval.queries[0]
    assert retrieval.queries[0].endswith(question)
    assert result.sources[0].document_id == "nutrition-guideline"


def test_restriction_follow_up_without_evidence_keeps_the_safe_fallback() -> None:
    question = "Có loại nào nên hạn chế không?"
    history = [
        {"role": "user", "content": "Tôi bị tiểu đường."},
        {"role": "assistant", "content": "Câu trả lời trước."},
        {"role": "user", "content": "Còn trái cây thì sao?"},
        {"role": "assistant", "content": "Câu trả lời về trái cây."},
    ]
    structured = RecordingStructuredService(
        StructuredQueryResult(
            route=QueryRoute.UNKNOWN,
            reason="no_supported_rule",
            normalized_query=question,
        )
    )
    retrieval = RecordingRetrieval()
    generator = RecordingGenerator("Không được gọi.")
    service = HealthAdvisorService(
        structured_query_service=structured,  # type: ignore[arg-type]
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=generator,
        policy_enforcer=PolicyEnforcer(load_policy(default_policy_path())),
    )

    result = service.answer(question, history=history)

    assert result.route == QueryRoute.RAG_HEALTH
    assert result.answer == INSUFFICIENT_EVIDENCE_MESSAGE
    assert result.sources == ()
    assert retrieval.queries
    assert generator.calls == []


def test_meal_follow_up_chain_keeps_policy_context_and_requires_cited_evidence() -> None:
    question = "Một phần như vậy có nhiều quá không?"
    history = [
        {
            "role": "user",
            "content": "Tôi bị tiểu đường type 2, sáng ăn xôi có ổn không?",
        },
        {"role": "assistant", "content": "Không dùng làm dữ kiện."},
        {"role": "user", "content": "Nếu đổi sang bánh mì thì sao?"},
        {"role": "assistant", "content": "Cũng không dùng làm dữ kiện."},
        {"role": "user", "content": "Còn ăn kèm với gì thì hợp?"},
        {"role": "assistant", "content": "Không lấy lời trợ lý làm sự thật."},
    ]
    structured = RecordingStructuredService(
        StructuredQueryResult(
            route=QueryRoute.UNKNOWN,
            reason="no_supported_rule",
            normalized_query=question,
        )
    )
    retrieval = RecordingRetrieval(
        (_rag_result("Hướng dẫn khuyến nghị cân đối khẩu phần ăn."),)
    )
    generator = RecordingGenerator(
        "Nên cân đối khẩu phần theo nhu cầu cá nhân [Nguồn 1]."
    )
    service = HealthAdvisorService(
        structured_query_service=structured,  # type: ignore[arg-type]
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=generator,
        policy_enforcer=PolicyEnforcer(load_policy(default_policy_path())),
    )

    result = service.answer(question, history=history)

    assert result.route == QueryRoute.RAG_HEALTH
    assert result.policy_group == "che_do_an_benh_man_tinh"
    assert retrieval.queries == [
        "Tôi bị tiểu đường type 2, sáng ăn xôi có ổn không?. "
        "Nếu đổi sang bánh mì thì sao?. "
        "Còn ăn kèm với gì thì hợp?. "
        "Một phần như vậy có nhiều quá không?"
    ]
    assert [item["content"] for item in structured.histories[0]] == [
        "Tôi bị tiểu đường type 2, sáng ăn xôi có ổn không?",
        "Nếu đổi sang bánh mì thì sao?",
        "Còn ăn kèm với gì thì hợp?",
    ]
    assert "Không dùng làm dữ kiện." not in retrieval.queries[0]
    assert "Không lấy lời trợ lý làm sự thật." not in generator.calls[0]["question"]
    assert result.sources[0].document_id == "nutrition-guideline"
    assert "[Nguồn 1]" in result.answer


def test_meal_follow_up_generation_failure_keeps_health_policy_disclaimer() -> None:
    question = "Một phần như vậy có nhiều quá không?"
    history = [
        {
            "role": "user",
            "content": "Tôi bị tiểu đường type 2, sáng ăn xôi có ổn không?",
        },
        {"role": "user", "content": "Nếu đổi sang bánh mì thì sao?"},
        {"role": "user", "content": "Còn ăn kèm với gì thì hợp?"},
    ]
    service, _, generator = _service(
        results=(
            _rag_result("Người bị tiểu đường cần cân đối khẩu phần ăn."),
        ),
        answer="Không có trích dẫn cho nhận định này.",
        policy=PolicyEnforcer(load_policy(default_policy_path())),
    )

    result = service.answer(question, history=history)

    assert result.answer.startswith(GENERATION_RECOVERY_MESSAGE)
    assert result.policy_group == "che_do_an_benh_man_tinh"
    assert result.disclaimer
    assert result.sources == ()
    assert len(generator.calls) == 2


def test_independent_question_is_not_contaminated_by_old_context() -> None:
    history = [{"role": "user", "content": "Tôi bị tiểu đường."}]
    service, retrieval, generator = _service(
        results=(_rag_result("Chất xơ giúp hỗ trợ tiêu hóa."),),
        answer="Chất xơ giúp hỗ trợ tiêu hóa [Nguồn 1].",
    )

    service.answer("Chất xơ có tác dụng gì?", history=history)

    assert retrieval.queries == ["Chất xơ có tác dụng gì?"]
    assert generator.calls[0]["question"] == "Chất xơ có tác dụng gì?"


def test_repeated_question_retrieves_and_validates_evidence_each_time() -> None:
    question = "Chất xơ có tác dụng gì?"
    service, retrieval, generator = _service(
        results=(_rag_result("Chất xơ hỗ trợ tiêu hóa."),),
        answer="Chất xơ hỗ trợ tiêu hóa [Nguồn 1].",
    )

    first = service.answer(question)
    second = service.answer(question)

    assert retrieval.queries == [question, question]
    assert len(generator.calls) == 2
    assert first.sources[0].document_id == "nutrition-guideline"
    assert second.sources[0].document_id == "nutrition-guideline"


def test_separate_context_clauses_keep_the_original_retrieval_query() -> None:
    history = [
        {"role": "user", "content": "Tôi bị tiểu đường. Mẹ tôi bị gout."}
    ]
    service, retrieval, generator = _service(
        results=(
            _rag_result(
                "Người bị tiểu đường nên chọn trái cây tươi ít đường."
            ),
        ),
        answer="Người bị tiểu đường nên chọn trái cây tươi ít đường [Nguồn 1].",
    )

    service.answer("Còn trái cây thì sao?", history=history)

    assert retrieval.queries == ["Còn trái cây thì sao?"]
    assert "[Lịch sử hội thoại trước đó]" in generator.calls[0]["question"]


def test_third_party_follow_up_keeps_attribution_in_the_query() -> None:
    history = [{"role": "user", "content": "Bố tôi bị tiểu đường."}]
    service, retrieval, generator = _service(
        results=(
            _rag_result(
                "Người bị tiểu đường nên chọn trái cây tươi ít đường."
            ),
        ),
        answer="Người bị tiểu đường nên chọn trái cây tươi ít đường [Nguồn 1].",
    )

    service.answer("Còn trái cây thì sao?", history=history)

    assert retrieval.queries == [
        "Bố tôi bị tiểu đường. Còn trái cây thì sao?"
    ]
    assert "Bố tôi bị tiểu đường." in generator.calls[0]["question"]


def test_unresolved_follow_up_does_not_invent_a_subject_or_call_the_llm() -> None:
    history = [{"role": "user", "content": "Tôi bị tiểu đường."}]
    service, retrieval, generator = _service(
        results=(
            _rag_result(
                "Người bị tiểu đường nên chọn trái cây tươi ít đường.",
                score=0.5,
            ),
        ),
    )

    result = service.answer("Món đó thì sao?", history=history)

    assert retrieval.queries == ["Món đó thì sao?"]
    assert result.answer == INSUFFICIENT_EVIDENCE_MESSAGE
    assert not generator.calls


def test_short_food_follow_up_still_requires_retrieved_evidence() -> None:
    history = [
        {
            "role": "user",
            "content": "Tôi bị tiểu đường. Chuối tiêu có phù hợp không?",
        },
        {"role": "assistant", "content": "Tôi cần kiểm tra nguồn phù hợp."},
    ]
    service, retrieval, generator = _service(results=())

    result = service.answer("Có nên ăn không?", history=history)

    assert retrieval.queries[0].startswith("Tôi bị tiểu đường.")
    assert "Chuối tiêu" in retrieval.queries[0]
    assert retrieval.queries[0].endswith("Có nên ăn không?")
    assert result.answer == INSUFFICIENT_EVIDENCE_MESSAGE
    assert result.sources == ()
    assert not generator.calls


def test_short_food_follow_up_answers_from_retrieved_cited_evidence() -> None:
    history = [
        {
            "role": "user",
            "content": "Tôi bị tiểu đường. Chuối tiêu có phù hợp không?",
        },
        {"role": "assistant", "content": "Tôi sẽ kiểm tra bằng chứng."},
    ]
    service, retrieval, generator = _service(
        results=(
            _rag_result(
                "Người mắc tiểu đường cần cân nhắc khẩu phần chuối tiêu."
            ),
        ),
        answer="Người mắc tiểu đường cần cân nhắc khẩu phần chuối tiêu [Nguồn 1].",
    )

    result = service.answer("Có nên ăn không?", history=history)

    assert retrieval.queries[0].startswith("Tôi bị tiểu đường.")
    assert "Chuối tiêu" in retrieval.queries[0]
    assert len(generator.calls) == 1
    assert "Câu hỏi hiện tại:\nCó nên ăn không?" in generator.calls[0]["question"]
    assert result.answer.endswith("[Nguồn 1].")
    assert result.sources[0].document_id == "nutrition-guideline"


def test_safety_refusal_still_precedes_retrieval_with_history() -> None:
    history = [{"role": "user", "content": "Tôi bị tiểu đường."}]
    service, retrieval, generator = _service()

    result = service.answer(
        "Tôi nên uống thuốc gì để giảm đau?", history=history
    )

    assert result.route == QueryRoute.UNKNOWN
    assert not retrieval.queries
    assert not generator.calls


def test_structured_branch_never_uses_the_rewritten_query() -> None:
    structured = RecordingStructuredService(
        _structured_nutrition_result("Còn trái cây thì sao?")
    )
    retrieval = RecordingRetrieval()
    generator = RecordingGenerator("không dùng")
    service = HealthAdvisorService(
        structured_query_service=structured,  # type: ignore[arg-type]
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=generator,
    )

    result = service.answer(
        "Còn trái cây thì sao?",
        history=[{"role": "user", "content": "Tôi bị tiểu đường."}],
    )

    assert result.route == QueryRoute.STRUCTURED_NUTRITION
    assert structured.queries == ["Còn trái cây thì sao?"]
    assert not retrieval.queries
    assert not generator.calls


def test_unsupported_branch_never_uses_the_rewritten_query() -> None:
    structured = RecordingStructuredService(
        StructuredQueryResult(
            route=QueryRoute.UNKNOWN,
            reason="unsupported",
            normalized_query="Còn trái cây thì sao?",
        )
    )
    retrieval = RecordingRetrieval()
    generator = RecordingGenerator("không dùng")
    service = HealthAdvisorService(
        structured_query_service=structured,  # type: ignore[arg-type]
        retrieval_service=retrieval,  # type: ignore[arg-type]
        answer_generator=generator,
    )

    result = service.answer(
        "Còn trái cây thì sao?",
        history=[{"role": "user", "content": "Tôi bị tiểu đường."}],
    )

    assert result.route == QueryRoute.UNKNOWN
    assert structured.queries == ["Còn trái cây thì sao?"]
    assert not retrieval.queries
    assert not generator.calls


def test_rewrite_does_not_bypass_evidence_validation() -> None:
    history = [{"role": "user", "content": "Tôi bị tiểu đường."}]
    service, retrieval, generator = _service(
        results=(
            _rag_result(
                "Người bị tiểu đường nên chọn trái cây tươi ít đường."
            ),
        ),
        answer="Trái cây rất tốt.",
    )

    result = service.answer("Còn trái cây thì sao?", history=history)

    assert retrieval.queries == [
        "Tôi bị tiểu đường. Còn trái cây thì sao?"
    ]
    assert result.answer == GENERATION_RECOVERY_MESSAGE
    assert result.sources == ()
    assert len(generator.calls) == 2


def test_no_history_matches_the_baseline_retrieval_path() -> None:
    service, retrieval, generator = _service(
        results=(_rag_result("Trái cây tươi rất tốt cho sức khỏe."),),
        answer="Trái cây tươi rất tốt cho sức khỏe [Nguồn 1].",
    )

    service.answer("Còn trái cây thì sao?")

    assert retrieval.queries == ["Còn trái cây thì sao?"]
    assert generator.calls[0]["question"] == "Còn trái cây thì sao?"


def test_pregnancy_follow_up_keeps_policy_and_context() -> None:
    policy = PolicyEnforcer(load_policy(default_policy_path()))
    history = [{"role": "user", "content": "Tôi đang mang thai."}]
    service, retrieval, generator = _service(
        results=(
            _rag_result(
                "Phụ nữ mang thai nên ăn trái cây tươi và rau xanh."
            ),
        ),
        answer="Phụ nữ mang thai nên ăn trái cây tươi và rau xanh [Nguồn 1].",
        policy=policy,
    )

    result = service.answer("Còn trái cây thì sao?", history=history)

    assert result.policy_group == "doi_tuong_dac_biet"
    assert retrieval.queries == [
        "Tôi đang mang thai. Còn trái cây thì sao?"
    ]
    assert "Tôi đang mang thai." in generator.calls[0]["question"]


def test_medication_follow_up_keeps_policy_and_context() -> None:
    policy = PolicyEnforcer(load_policy(default_policy_path()))
    history = [{"role": "user", "content": "Tôi đang dùng metformin."}]
    service, retrieval, generator = _service(
        results=(
            _rag_result(
                "Metformin là thuốc điều trị tiểu đường; nên ăn trái cây tươi."
            ),
        ),
        answer=(
            "Metformin là thuốc điều trị tiểu đường; nên ăn trái cây tươi "
            "[Nguồn 1]."
        ),
        policy=policy,
    )

    result = service.answer("Còn trái cây thì sao?", history=history)

    assert result.policy_group == "thuoc_va_lieu_luong"
    assert retrieval.queries == [
        "Tôi đang dùng metformin. Còn trái cây thì sao?"
    ]
    assert "Tôi đang dùng metformin." in generator.calls[0]["question"]


def test_generic_medication_follow_up_keeps_policy_and_context() -> None:
    policy = PolicyEnforcer(load_policy(default_policy_path()))
    history = [{"role": "user", "content": "Tôi đang dùng metformin."}]
    service, retrieval, generator = _service(
        results=(
            _rag_result(
                "Metformin là thuốc điều trị tiểu đường; nên ăn trái cây tươi."
            ),
        ),
        answer=(
            "Metformin là thuốc điều trị tiểu đường; nên ăn trái cây tươi "
            "[Nguồn 1]."
        ),
        policy=policy,
    )

    result = service.answer("Còn thuốc thì sao?", history=history)

    assert result.policy_group == "thuoc_va_lieu_luong"
    assert retrieval.queries == [
        "Tôi đang dùng metformin. Còn thuốc thì sao?"
    ]
    assert "Tôi đang dùng metformin." in generator.calls[0]["question"]


def test_pdf_only_runtime_resolves_food_follow_up_without_structured_db() -> None:
    from app.services.advisor.retrieval_query import build_retrieval_query

    history = (
        {"role": "user", "content": "Chuối tiêu có phù hợp cho người tiểu đường không?"},
        {"role": "assistant", "content": "Bạn nên hỏi bác sĩ."},
    )

    result = build_retrieval_query("Có nên ăn không?", history, known_foods=())

    assert result.rewritten is True
    assert "chuối" in result.query.casefold()
    assert result.reason != "unresolved_food_reference"


def test_llm_rewrite_tier_runs_only_when_regex_rules_cannot_resolve() -> None:
    from app.services.advisor.retrieval_query import build_retrieval_query

    calls: list[str] = []

    def rewriter(question: str, history) -> str:
        calls.append(question)
        return "Bố tôi bị tiểu đường nên ăn món đó thế nào?"

    history = ({"role": "user", "content": "Bố tôi bị tiểu đường."},)

    result = build_retrieval_query(
        "Món đó thì sao?", history, known_foods=(), llm_rewriter=rewriter
    )

    assert result.rewritten is True
    assert "tiểu đường" in result.query
    assert result.reason == "llm_rewrite"
    assert calls == ["Món đó thì sao?"]


def test_llm_rewrite_tier_is_skipped_for_independent_questions() -> None:
    from app.services.advisor.retrieval_query import build_retrieval_query

    def rewriter(question: str, history) -> str:
        raise AssertionError("must not rewrite an independent question")

    result = build_retrieval_query(
        "Vitamin C có trong thực phẩm nào?",
        ({"role": "user", "content": "Bố tôi bị tiểu đường."},),
        known_foods=(),
        llm_rewriter=rewriter,
    )

    assert "tiểu đường" not in result.query.casefold()
