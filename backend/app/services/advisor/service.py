import logging
from decimal import Decimal
from typing import Any, Sequence

from app.services.advisor.evidence import (
    align_answer_citations,
    citations_from_evidence,
    format_evidence_context,
    from_structured_result,
    from_vector_results,
)
from app.services.advisor.context_budget import budget_evidence
from app.services.advisor.errors import (
    AdvisorRetrievalUnavailableError,
    MalformedAdvisorResponseError,
)
from app.services.advisor.generation import AnswerGenerator
from app.services.advisor.messages import (
    EMERGENCY_MESSAGE,
    GENERATION_RECOVERY_MESSAGE,
    INSUFFICIENT_EVIDENCE_MESSAGE,
    REFUSAL_MESSAGES,
    SAFETY_REFUSAL_MESSAGE,
)
from app.services.advisor.models import (
    AdvisorAnswer,
    AdvisorDebugMetadata,
    EvidenceItem,
    EvidenceType,
)
from app.services.advisor.prompts import format_chat_history
from app.services.advisor.retrieval_query import build_retrieval_query
from app.services.advisor.safety import HealthSafetyPolicy
from app.services.advisor.sufficiency import BaselineEvidenceSufficiencyPolicy
from app.services.advisor.validation import validate_rag_answer
from app.services.advice.context import history_for_question, policy_question
from app.services.advice.enforcer import PolicyDecision, PolicyEnforcer
from app.services.embedding.errors import EmbeddingError
from app.services.retrieval.service import SimilaritySearchService
from app.services.routing.models import QueryRoute
from app.services.structured.query_service import StructuredHealthQueryService
from app.services.vector_store.errors import VectorStoreError


__all__ = [
    "EMERGENCY_MESSAGE",
    "HealthAdvisorService",
    "INSUFFICIENT_EVIDENCE_MESSAGE",
    "REFUSAL_MESSAGES",
    "SAFETY_REFUSAL_MESSAGE",
]


logger = logging.getLogger(__name__)


POLICY_RAG_GROUPS = frozenset(
    {
        "tra_cuu_thuc_pham",
        "dinh_duong_chung",
        "thong_tin_benh",
        "che_do_an_benh_man_tinh",
        "thuoc_va_lieu_luong",
        "thuc_pham_chuc_nang_bo_sung",
        "doi_tuong_dac_biet",
        "giam_can_tang_can_the_hinh",
        "an_toan_thuc_pham",
    }
)


class HealthAdvisorService:
    """Orchestrates policy checks, optional legacy lookups, PDF retrieval, and generation."""

    def __init__(
        self,
        *,
        structured_query_service: StructuredHealthQueryService | None,
        retrieval_service: SimilaritySearchService,
        answer_generator: AnswerGenerator,
        safety_policy: HealthSafetyPolicy | None = None,
        sufficiency_policy: BaselineEvidenceSufficiencyPolicy | None = None,
        policy_enforcer: PolicyEnforcer | None = None,
        max_context_tokens: int = 4000,
    ) -> None:
        if max_context_tokens <= 0:
            raise ValueError("max_context_tokens must be greater than zero")
        self._structured = structured_query_service
        self._retrieval = retrieval_service
        self._generator = answer_generator
        self._safety = safety_policy or HealthSafetyPolicy()
        self._sufficiency = sufficiency_policy or BaselineEvidenceSufficiencyPolicy()
        self._policy = policy_enforcer
        self._max_context_tokens = max_context_tokens

    def answer(
        self,
        question: str,
        *,
        history: Sequence[object] = (),
        include_debug: bool = False,
        source_document_id: str | None = None,
    ) -> AdvisorAnswer:
        known_foods = getattr(self._structured, "known_food_names", ())
        if callable(known_foods):
            known_foods = known_foods()
        known_foods = tuple(known_foods or ())
        relevant_history = history_for_question(
            question, history, known_foods=known_foods
        )
        decision = (
            self._policy.decide(
                policy_question(
                    question, history, known_foods=known_foods
                )
            )
            if self._policy is not None
            else None
        )
        if decision is not None and decision.blocked_message is not None:
            return self._fallback(
                route=QueryRoute.UNKNOWN,
                route_reason=f"policy:{decision.group}",
                sufficiency_reason=f"policy:{decision.group}",
                include_debug=include_debug,
                message=decision.blocked_message,
                policy=decision,
            )

        safety = self._safety.evaluate(question)
        if not safety.allowed:
            return self._fallback(
                route=QueryRoute.UNKNOWN,
                route_reason=f"safety:{safety.reason}",
                sufficiency_reason=safety.reason,
                include_debug=include_debug,
                message=safety.message or SAFETY_REFUSAL_MESSAGE,
                policy=decision,
            )

        structured_result = (
            self._structured.query(question, history=relevant_history)
            if self._structured is not None
            else None
        )
        route_reason = (
            structured_result.reason
            if structured_result is not None
            else "pdf_only_chroma"
        )
        route = (
            structured_result.route
            if structured_result is not None
            else QueryRoute.UNKNOWN
        )
        if (
            route == QueryRoute.UNKNOWN
            and decision is not None
            and decision.group in POLICY_RAG_GROUPS
        ):
            route = QueryRoute.RAG_HEALTH
        if route == QueryRoute.UNKNOWN:
            return self._fallback(
                route=route,
                route_reason=route_reason,
                sufficiency_reason="unsupported_route",
                include_debug=include_debug,
                policy=(
                    self._policy.no_data(decision)
                    if self._policy is not None and decision is not None
                    else None
                ),
            )
        if structured_result is not None and route in (
            QueryRoute.STRUCTURED_NUTRITION,
            QueryRoute.STRUCTURED_BMI,
        ):
            if not structured_result.data:
                return self._fallback(
                    route=route,
                    route_reason=route_reason,
                    sufficiency_reason="structured_record_not_found",
                    include_debug=include_debug,
                    policy=(
                        self._policy.no_data(decision)
                        if self._policy is not None and decision is not None
                        else None
                    ),
                )
            evidence_type = (
                EvidenceType.STRUCTURED_NUTRITION
                if route == QueryRoute.STRUCTURED_NUTRITION
                else EvidenceType.STRUCTURED_BMI
            )
            evidence = from_structured_result(
                data=structured_result.data,
                sources=structured_result.sources,
                evidence_type=evidence_type,
            )
            answer, disclaimer = _append_disclaimer(
                _render_structured_answer(route, structured_result.data, evidence),
                decision,
            )
            return AdvisorAnswer(
                answer=answer,
                route=route,
                sources=citations_from_evidence(evidence),
                evidence_count=len(evidence),
                policy_group=decision.group if decision else None,
                risk_level=decision.risk if decision else None,
                disclaimer=disclaimer,
                tool_used=structured_result.tool_used,
                debug=(
                    AdvisorDebugMetadata(route_reason=route_reason)
                    if include_debug
                    else None
                ),
            )

        # Rewrite only for semantic retrieval. Routing, safety, sufficiency,
        # and generation continue to use the original question.
        retrieval_query = build_retrieval_query(
            question,
            relevant_history,
            known_foods=known_foods,
        )
        if retrieval_query.rewritten:
            logger.info(
                "RAG retrieval query contextualized reason=%s",
                retrieval_query.reason,
            )
        search_kwargs: dict[str, object] = {}
        if decision is not None and decision.retrieval_where:
            search_kwargs["where"] = decision.retrieval_where
        if source_document_id is not None:
            search_kwargs["where"] = {"doc_id": source_document_id}
        try:
            try:
                search_results = self._retrieval.search(
                    retrieval_query.query, **search_kwargs
                )
            except TypeError as exc:
                if source_document_id is not None:
                    raise AdvisorRetrievalUnavailableError(
                        "Không thể truy xuất PDF đã chọn."
                    ) from exc
                search_results = self._retrieval.search(retrieval_query.query)
            if (
                not search_results
                and search_kwargs
                and source_document_id is None
            ):
                search_results = self._retrieval.search(retrieval_query.query)
        except (EmbeddingError, VectorStoreError) as exc:
            raise AdvisorRetrievalUnavailableError(
                "Không thể truy xuất dữ liệu dinh dưỡng và sức khỏe cục bộ."
            ) from exc
        evidence = from_vector_results(search_results)
        translate_query = getattr(self._retrieval, "translate_query", None)
        translated_question = (
            translate_query(question) if callable(translate_query) else None
        )
        sufficiency = self._sufficiency.evaluate(
            question,
            evidence,
            translated_question=translated_question,
        )
        if sufficiency.sufficient:
            # Keep sufficiency on the full ranked set; only the prompt is budgeted.
            evidence = budget_evidence(
                evidence, max_tokens=self._max_context_tokens
            )
        if not sufficiency.sufficient:
            return self._fallback(
                route=route,
                route_reason=route_reason,
                sufficiency_reason=sufficiency.reason,
                include_debug=include_debug,
                evidence=evidence,
                policy=(
                    self._policy.no_data(decision)
                    if self._policy is not None and decision is not None
                    else None
                ),
            )
        try:
            prompt_question = (
                f"{format_chat_history(relevant_history)}Câu hỏi hiện tại:\n{question}"
                if relevant_history
                else question
            )
            evidence_context = format_evidence_context(evidence)
            if decision is not None:
                evidence_context = (
                    decision.policy_context + "\n\n" + evidence_context
                )
            answer = ""
            for attempt in range(2):
                attempt_context = evidence_context
                if attempt:
                    attempt_context += (
                        "\n\nYêu cầu sửa câu trả lời trước: chỉ dùng bằng chứng "
                        "đã cung cấp; trả lời trực tiếp câu hỏi; không thêm dữ kiện "
                        "ngoài bằng chứng; đặt nhãn [Nguồn N] ngay sau khẳng định "
                        "được nguồn đó hỗ trợ và bảo đảm nguồn chứa mọi số liệu "
                        "trong câu. Chỉ xuất câu trả lời cuối cùng."
                    )
                try:
                    answer = self._generator.generate(
                        question=prompt_question,
                        evidence_context=attempt_context,
                    )
                    validate_rag_answer(answer, evidence)
                    break
                except MalformedAdvisorResponseError:
                    if attempt:
                        raise
        except MalformedAdvisorResponseError as exc:
            return self._fallback(
                route=route,
                route_reason=route_reason,
                sufficiency_reason=exc.failure_code,
                include_debug=include_debug,
                evidence=evidence,
                message=GENERATION_RECOVERY_MESSAGE,
                policy=decision,
            )
        answer, cited_sources = align_answer_citations(answer, evidence)
        answer, disclaimer = _append_disclaimer(answer, decision)
        return AdvisorAnswer(
            answer=answer,
            route=route,
            sources=cited_sources,
            evidence_count=len(evidence),
            policy_group=decision.group if decision else None,
            risk_level=decision.risk if decision else None,
            disclaimer=disclaimer,
            debug=(
                AdvisorDebugMetadata(
                    route_reason=route_reason,
                    retrieval_scores=tuple(
                        item.relevance_score
                        for item in evidence
                        if item.relevance_score is not None
                    ),
                    sufficiency_reason=sufficiency.reason,
                )
                if include_debug
                else None
            ),
        )

    @staticmethod
    def _fallback(
        *,
        route: QueryRoute,
        route_reason: str,
        sufficiency_reason: str,
        include_debug: bool,
        evidence: tuple[EvidenceItem, ...] = (),
        message: str = INSUFFICIENT_EVIDENCE_MESSAGE,
        policy: PolicyDecision | None = None,
    ) -> AdvisorAnswer:
        # Keep the no-data response exact and stable for clients; policy disclaimers
        # remain available for other advice groups.
        if policy is not None and policy.group == "khong_co_du_lieu":
            answer, disclaimer = message, None
        else:
            answer, disclaimer = _append_disclaimer(message, policy)
        return AdvisorAnswer(
            answer=answer,
            route=route,
            sources=(),
            evidence_count=len(evidence),
            policy_group=policy.group if policy else None,
            risk_level=policy.risk if policy else None,
            disclaimer=disclaimer,
            debug=(
                AdvisorDebugMetadata(
                    route_reason=route_reason,
                    retrieval_scores=tuple(
                        item.relevance_score
                        for item in evidence
                        if item.relevance_score is not None
                    ),
                    sufficiency_reason=sufficiency_reason,
                )
                if include_debug
                else None
            ),
        )


def _append_disclaimer(
    answer: str, decision: PolicyDecision | None
) -> tuple[str, str | None]:
    answer = _strip_generated_disclaimer(answer)
    if decision is None or not decision.disclaimer:
        return answer, None
    disclaimer = decision.disclaimer
    if disclaimer in answer:
        return answer, disclaimer
    return f"{answer.rstrip()}\n\n{disclaimer}", disclaimer


def _strip_generated_disclaimer(answer: str) -> str:
    paragraphs = answer.rstrip().split("\n\n")
    generic_prefixes = (
        "Thông tin mang tính tham khảo",
        "Thông tin này mang tính tham khảo",
    )
    while paragraphs and paragraphs[-1].lstrip().startswith(generic_prefixes):
        paragraphs.pop()
    return "\n\n".join(paragraphs).rstrip()


def render_structured_answer(
    route: QueryRoute, data: dict[str, Any], evidence: tuple[EvidenceItem, ...]
) -> str:
    """Public renderer shared by the API advisor and the deterministic demo."""
    return _render_structured_answer(route, data, evidence)


def apply_policy_disclaimer(
    answer: str, decision: PolicyDecision | None
) -> tuple[str, str | None]:
    """Public disclaimer helper shared by the API advisor and the demo."""
    return _append_disclaimer(answer, decision)


def _render_structured_answer(
    route: QueryRoute, data: dict[str, Any], evidence: tuple[EvidenceItem, ...]
) -> str:
    source_label = (
        " " + " ".join(f"[Nguồn {index}]" for index in range(1, len(evidence) + 1))
        if evidence and evidence[0].document_id
        else ""
    )
    if route == QueryRoute.STRUCTURED_NUTRITION:
        answer = _render_nutrition_answer(data)
    elif route == QueryRoute.STRUCTURED_BMI:
        answer = _render_bmi_answer(data)
    else:
        raise ValueError(f"Unsupported structured route: {route}")
    if evidence and evidence[0].provenance_type == "unverified":
        answer += " Lưu ý: nguồn dữ liệu này chưa được xác minh độc lập."
    return answer + source_label


def _render_nutrition_answer(data: dict[str, Any]) -> str:
    kind = data.get("kind")
    if kind == "comparison":
        return _render_comparison_answer(data)
    if kind == "ranked_foods":
        return _render_ranked_foods_answer(data)
    if kind == "food_lookup":
        return _render_database_food_answer(data)
    serving_size = _decimal_text(data.get("serving_size_g", 100))
    answer = (
        f"{serving_size} g {data['food_name']} ({data['food_code']})"
    )
    details: list[str] = []
    if data.get("energy_kcal") is not None:
        details.append(f"{_decimal_text(data['energy_kcal'])} kcal")
    for key, label in (
        ("protein_g", "đạm"),
        ("carbohydrate_g", "carbohydrate"),
        ("fat_g", "chất béo"),
        ("fiber_g", "chất xơ"),
        ("sugar_g", "đường"),
    ):
        if data.get(key) is not None:
            details.append(f"{_decimal_text(data[key])} g {label}")
    for key, label in (
        ("sodium_mg", "natri"),
        ("calcium_mg", "canxi"),
        ("iron_mg", "sắt"),
        ("vitamin_c_mg", "vitamin C"),
    ):
        if data.get(key) is not None:
            details.append(f"{_decimal_text(data[key])} mg {label}")
    if details:
        answer += " cung cấp " + ", ".join(details)
    return answer + "."


def _render_database_food_answer(data: dict[str, Any]) -> str:
    serving_size = _decimal_text(data.get("serving_size_g", 100))
    answer = f"{serving_size} g {data['food_name']} ({data['food_code']})"
    nutrients = data.get("nutrients") or {}
    details: list[str] = []
    for key, label, unit in (
        ("energy_kcal", "năng lượng", "kcal"),
        ("protein_g", "đạm", "g"),
        ("carbohydrate_g", "carbohydrate", "g"),
        ("fat_g", "chất béo", "g"),
        ("fiber_g", "chất xơ", "g"),
        ("sugar_g", "đường", "g"),
        ("sodium_mg", "natri", "mg"),
        ("calcium_mg", "canxi", "mg"),
        ("iron_mg", "sắt", "mg"),
        ("vitamin_c_mg", "vitamin C", "mg"),
    ):
        value = nutrients.get(key)
        if value is not None:
            details.append(f"{_decimal_text(value)} {unit} {label}")
    if details:
        answer += " cung cấp " + ", ".join(details)
    return answer + "."


def _render_comparison_answer(data: dict[str, Any]) -> str:
    unit = data.get("unit") or ""
    label = data.get("label") or data.get("nutrient") or "chất dinh dưỡng"
    first = (data.get("food_a") or {}).get("food_name") or "thực phẩm A"
    second = (data.get("food_b") or {}).get("food_name") or "thực phẩm B"
    value_a = data.get("value_a")
    value_b = data.get("value_b")
    if value_a is None or value_b is None:
        missing = ", ".join(data.get("missing") or [])
        return (
            f"Thiếu số liệu {label} cho {missing or 'một thực phẩm'}; "
            "không thể so sánh đầy đủ."
        )
    answer = (
        f"So sánh {label} trên 100 g: {first} có "
        f"{_decimal_text(value_a)} {unit}, {second} có "
        f"{_decimal_text(value_b)} {unit}."
    )
    difference = data.get("difference")
    higher = data.get("higher")
    lower = data.get("lower")
    if difference is not None and higher:
        answer += (
            f" Chênh lệch {_decimal_text(difference)} {unit}; "
            f"{higher} cao hơn {lower}."
        )
    else:
        answer += " Hai thực phẩm có cùng giá trị."
    return answer


def _render_ranked_foods_answer(data: dict[str, Any]) -> str:
    unit = data.get("unit") or ""
    label = data.get("label") or data.get("nutrient") or "chất dinh dưỡng"
    order = "giàu nhất" if data.get("direction") != "low" else "ít nhất"
    foods = data.get("foods") or []
    if not foods:
        return f"Không có dữ liệu để xếp hạng thực phẩm theo {label}."
    listing = "; ".join(
        f"{row.get('rank')}. {row.get('food_name')} "
        f"({_decimal_text(row.get('value'))} {unit})"
        for row in foods
        if row.get("value") is not None
    )
    return f"Thực phẩm {order} về {label} (trên 100 g): {listing}."


def _render_bmi_answer(data: dict[str, Any]) -> str:
    if "bmi_ranges" in data:
        rows = "; ".join(
            f"{item['category']} ({_range_text(item)})"
            for item in data["bmi_ranges"]
        )
        return f"Phân loại BMI cho người trưởng thành: {rows}."
    return (
        f"BMI {_decimal_text(data['bmi'])} thuộc nhóm {data['category']} "
        f"(nguy cơ {data['risk_level']}). {data['advice']}"
    )


def _range_text(item: dict[str, Any]) -> str:
    minimum = _decimal_text(item["bmi_min"])
    if item.get("bmi_max") is None:
        return f"từ {minimum} trở lên"
    return f"{minimum} đến dưới {_decimal_text(item['bmi_max'])}"


def _decimal_text(value: object) -> str:
    decimal_value = Decimal(str(value))
    return format(decimal_value.normalize(), "f")
