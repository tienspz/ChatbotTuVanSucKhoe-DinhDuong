"""LangGraph agent workflow for the health advisor.

Nodes mirror the advisory contract one-to-one:

``safety_and_policy_guard`` → ``contextual_rewrite`` → ``intent_router`` →
``retrieve_or_tool`` → ``sanitize_and_sufficiency_gate`` → ``generate_draft``
→ ``verify_draft`` → ``finalize_answer``.

Every branch that cannot be grounded ends in ``finalize_fallback``; the
verification loop is bounded by ``AnswerSelfVerifier.max_retries`` so the graph
can never spin. Tool calls are restricted to an explicit allowlist.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, TypedDict

from langgraph.graph import END, StateGraph

from app.services.advisor.errors import MalformedAdvisorResponseError
from app.services.advisor.models import AdvisorAnswer, EvidenceItem
from app.services.advisor.safety import HealthSafetyPolicy
from app.services.advisor.sufficiency import SufficiencyDecision
from app.services.advisor.retrieval_query import build_retrieval_query
from app.services.retrieval.rag_search import mentioned_sources, texts_match_sources
from app.services.routing.models import QueryRoute

logger = logging.getLogger(__name__)

class ToolNotAllowedError(PermissionError):
    """Raised when a model asks for a tool outside the allowlist."""


# Below this cross-encoder logit the filtered evidence is treated as weak enough
# to justify one wider search without the policy source preference.
WEAK_RERANK_SCORE = 0.5

ALLOWED_TOOLS = frozenset(
    {"search_pdf_knowledge", "lookup_food", "compare_foods", "find_foods_rich_in", "calculate_bmi"}
)


class AdvisorGraphState(TypedDict, total=False):
    question: str
    history: tuple[Any, ...]
    source_document_id: str | None
    user_preferences: dict[str, str]
    include_debug: bool
    blocked_answer: AdvisorAnswer | None
    policy_decision: Any
    relevant_history: tuple[Any, ...]
    route: QueryRoute
    route_reason: str
    retrieval_query: str
    rewritten: bool
    evidence: tuple[EvidenceItem, ...]
    sufficiency: SufficiencyDecision | None
    draft_answer: str
    verification_attempts: int
    verification_feedback: str | None
    verification_error: str | None
    final_answer: AdvisorAnswer | None
    tool_calls: list[dict[str, Any]]


def execute_authorized_tool(
    name: str,
    arguments: dict[str, Any],
    available: dict[str, Callable[..., Any]] | None = None,
) -> Any:
    """Run one allowlisted tool; anything else is rejected without crashing."""
    if name not in ALLOWED_TOOLS:
        raise ToolNotAllowedError(f"tool not allowed: {name}")
    registry = available or {}
    handler = registry.get(name)
    if handler is None:
        raise ToolNotAllowedError(f"tool unavailable at runtime: {name}")
    if not isinstance(arguments, dict):
        raise ValueError("tool arguments must be a mapping")
    return handler(**arguments)


def build_advisor_graph(service: Any) -> Any:
    """Compile the workflow bound to one ``HealthAdvisorService`` instance."""

    def guard(state: AdvisorGraphState) -> AdvisorGraphState:
        blocked, decision = service._guard(
            state["question"], state["history"], state.get("include_debug", False)
        )
        return {"blocked_answer": blocked, "policy_decision": decision}

    def rewrite(state: AdvisorGraphState) -> AdvisorGraphState:
        result, relevant_history = service._rewrite(
            state["question"], state["history"]
        )
        return {
            "retrieval_query": result.query,
            "rewritten": result.rewritten,
            "relevant_history": tuple(relevant_history or ()),
        }

    def route(state: AdvisorGraphState) -> AdvisorGraphState:
        decision = service._route(
            state["question"], state["history"], state.get("policy_decision")
        )
        return {"route": decision[0], "route_reason": decision[1]}

    def retrieve_or_tool(state: AdvisorGraphState) -> AdvisorGraphState:
        evidence = service._retrieve(
            question=state["question"],
            retrieval_query=state["retrieval_query"],
            source_document_id=state.get("source_document_id"),
            decision=state.get("policy_decision"),
        )
        return {
            "evidence": evidence,
            "tool_calls": [{"tool": "search_pdf_knowledge", "allowed": True}],
        }

    def gate(state: AdvisorGraphState) -> AdvisorGraphState:
        evidence, decision = service._gate(state["question"], state["evidence"])
        policy = state.get("policy_decision")
        if (
            policy is not None
            and getattr(policy, "retrieval_where", None)
            and not state.get("source_document_id")
        ):
            named_sources = mentioned_sources(state["question"])
            missing_named = bool(named_sources) and not _evidence_matches_sources(
                evidence, named_sources
            )
            if (
                not decision.sufficient
                or _top_rerank(evidence) < WEAK_RERANK_SCORE
                or missing_named
            ):
                # The policy source list is a preference, not an exclusion. When
                # it starves the answer, or the question explicitly names a
                # publisher that the filter removed, search the whole collection
                # and keep the better-supported evidence instead of refusing.
                wider = service._retrieve(
                    question=state["question"],
                    retrieval_query=state["retrieval_query"],
                    source_document_id=None,
                    decision=None,
                )
                wider_evidence, wider_decision = service._gate(
                    state["question"], wider
                )
                wider_named = bool(named_sources) and _evidence_matches_sources(
                    wider_evidence, named_sources
                )
                if wider_decision.sufficient and (
                    (missing_named and wider_named)
                    or not decision.sufficient
                    or _top_rerank(wider_evidence) > _top_rerank(evidence)
                ):
                    evidence, decision = wider_evidence, wider_decision
        return {"evidence": evidence, "sufficiency": decision}

    def generate(state: AdvisorGraphState) -> AdvisorGraphState:
        answer = service._generate(
            question=state["question"],
            evidence=state["evidence"],
            history=state["history"],
            feedback=state.get("verification_feedback"),
            relevant_history=state.get("relevant_history", ()),
            decision=state.get("policy_decision"),
            canonical_query=state.get("retrieval_query"),
        )
        return {"draft_answer": answer}

    def verify(state: AdvisorGraphState) -> AdvisorGraphState:
        attempts = int(state.get("verification_attempts", 0))
        try:
            verdict = service._verify(
                state["draft_answer"], state["evidence"], state["question"]
            )
        except MalformedAdvisorResponseError as exc:
            logger.warning(
                "Generated answer rejected by safety/evidence validation (failure_code=%s).",
                exc.failure_code,
            )
            return {
                "verification_attempts": attempts + 1,
                "verification_feedback": (
                    f"{str(exc)}; chỉ sửa các phần vi phạm; giữ nguyên phần khác; "
                    "không thêm số liệu, đơn vị hoặc năm ngoài bằng chứng; "
                    "gắn nhãn [Nguồn N] cho mọi khẳng định"
                ),
                "verification_error": exc.failure_code,
            }
        if verdict.supported:
            return {"verification_attempts": attempts, "verification_feedback": None}
        return {
            "verification_attempts": attempts + 1,
            "verification_feedback": verdict.fix_instruction,
        }

    def finalize(state: AdvisorGraphState) -> AdvisorGraphState:
        return {
            "final_answer": service._finalize(
                question=state["question"],
                history=state["history"],
                route=state["route"],
                route_reason=state["route_reason"],
                evidence=state["evidence"],
                answer=state.get("draft_answer") or "",
                sufficiency=state.get("sufficiency"),
                include_debug=state.get("include_debug", False),
                decision=state.get("policy_decision"),
            )
        }

    def finalize_fallback(state: AdvisorGraphState) -> AdvisorGraphState:
        return {
            "final_answer": service._fallback_for_state(
                state["route"] if state.get("route") else QueryRoute.UNKNOWN,
                state.get("route_reason", "guard"),
                state.get("sufficiency"),
                state.get("evidence", ()),
                state.get("include_debug", False),
                state.get("policy_decision"),
            )
        }

    def after_guard(state: AdvisorGraphState) -> str:
        return "fallback" if state.get("blocked_answer") is not None else "rewrite"

    def after_route(state: AdvisorGraphState) -> str:
        return "retrieve" if state.get("route") == QueryRoute.RAG_HEALTH else "fallback"

    def after_gate(state: AdvisorGraphState) -> str:
        decision = state.get("sufficiency")
        return "generate" if decision is not None and decision.sufficient else "fallback"

    def after_verify(state: AdvisorGraphState) -> str:
        if state.get("verification_feedback") is None:
            return "finalize"
        if int(state.get("verification_attempts", 0)) <= service._verifier.max_retries:
            return "regenerate"
        return "fallback"

    graph = StateGraph(AdvisorGraphState)
    graph.add_node("safety_and_policy_guard", guard)
    graph.add_node("contextual_rewrite", rewrite)
    graph.add_node("intent_router", route)
    graph.add_node("retrieve_or_tool", retrieve_or_tool)
    graph.add_node("sanitize_and_sufficiency_gate", gate)
    graph.add_node("generate_draft", generate)
    graph.add_node("verify_draft", verify)
    graph.add_node("finalize_answer", finalize)
    graph.add_node("finalize_fallback", finalize_fallback)

    graph.set_entry_point("safety_and_policy_guard")
    graph.add_conditional_edges(
        "safety_and_policy_guard",
        after_guard,
        {"rewrite": "contextual_rewrite", "fallback": "finalize_fallback"},
    )
    graph.add_edge("contextual_rewrite", "intent_router")
    graph.add_conditional_edges(
        "intent_router",
        after_route,
        {"retrieve": "retrieve_or_tool", "fallback": "finalize_fallback"},
    )
    graph.add_edge("retrieve_or_tool", "sanitize_and_sufficiency_gate")
    graph.add_conditional_edges(
        "sanitize_and_sufficiency_gate",
        after_gate,
        {"generate": "generate_draft", "fallback": "finalize_fallback"},
    )
    graph.add_edge("generate_draft", "verify_draft")
    graph.add_conditional_edges(
        "verify_draft",
        after_verify,
        {
            "finalize": "finalize_answer",
            "regenerate": "generate_draft",
            "fallback": "finalize_fallback",
        },
    )
    graph.add_edge("finalize_answer", END)
    graph.add_edge("finalize_fallback", END)
    return graph.compile()


def _top_rerank(evidence: tuple[Any, ...]) -> float:
    scores = [
        item.rerank_score
        for item in evidence
        if getattr(item, "rerank_score", None) is not None
    ]
    return max(scores) if scores else float("-inf")


def _evidence_matches_sources(
    evidence: tuple[Any, ...], sources: tuple[tuple[str, ...], ...]
) -> bool:
    texts = [
        str(value)
        for item in evidence
        for value in (
            getattr(item, "title", None),
            getattr(item, "publisher", None),
            getattr(item, "issuer", None),
        )
        if value
    ]
    return texts_match_sources(texts, sources)


def state_with_guard_result(state: AdvisorGraphState) -> AdvisorGraphState:
    """Helper used by tests: the guard node stores the blocked answer here."""
    return state
