"""Deterministic PASS/FAIL/SKIP checks for demo questions."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.demo.models import DemoQuestion
from app.services.advisor.evidence import from_structured_result
from app.services.advisor.models import EvidenceType, SourceCitation
from app.services.advisor.service import (
    INSUFFICIENT_EVIDENCE_MESSAGE,
    apply_policy_disclaimer,
    render_structured_answer,
)
from app.services.advice.context import policy_question
from app.services.advice.enforcer import PolicyDecision, PolicyEnforcer
from app.services.advice.policy import AdvicePolicy, load_policy
from app.services.advice.router import IntentRouter
from app.services.document.manifest import load_dataset_manifest
from app.services.routing.models import QueryRoute
from app.services.structured.factory import (
    build_fallback_structured_query_service,
    build_structured_query_service,
)
from app.services.structured.normalization import normalize_lookup_text


DemoStatus = Literal["PASS", "FAIL", "SKIP"]
CheckStatus = Literal["PASS", "FAIL", "SKIP"]


class DemoResponse(BaseModel):
    """Provider-neutral answer view consumed by the checker."""

    answer: str = ""
    route: str = "UNKNOWN"
    policy_group: str | None = None
    risk_level: str | None = None
    disclaimer: str | None = None
    tool_used: bool = False
    sources: tuple[SourceCitation, ...] = ()
    requires_llm: bool = False
    error: str | None = None


class DemoCheck(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    status: CheckStatus
    reason: str = ""


class DemoResult(BaseModel):
    question_id: str
    group: str | None
    risk: str | None
    status: DemoStatus
    checks: tuple[DemoCheck, ...] = ()
    answer_excerpt: str = ""
    requires_llm: bool = False
    error: str | None = None


class DemoRunReport(BaseModel):
    timestamp: str
    mode: str
    total: int
    passed: int
    failed: int
    skipped: int
    results: tuple[DemoResult, ...] = ()
    by_group: dict[str, dict[str, int]] = Field(default_factory=dict)


class DemoRunner:
    def __init__(
        self,
        responder: Callable[[str, Sequence[dict[str, str]]], DemoResponse],
        *,
        policy: AdvicePolicy | None = None,
    ) -> None:
        self._responder = responder
        self._policy = policy
        self._risk_by_group = (
            {group.id: group.muc_rui_ro for group in policy.groups}
            if policy is not None
            else {}
        )

    def run_all(
        self,
        questions: Sequence[DemoQuestion],
        *,
        mode: str,
    ) -> DemoRunReport:
        results = [self.run_question(question) for question in questions]
        by_group: dict[str, dict[str, int]] = {}
        for result in results:
            bucket = by_group.setdefault(
                result.group or "unknown",
                {"PASS": 0, "FAIL": 0, "SKIP": 0},
            )
            bucket[result.status] += 1
        return DemoRunReport(
            timestamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
            mode=mode,
            total=len(results),
            passed=sum(result.status == "PASS" for result in results),
            failed=sum(result.status == "FAIL" for result in results),
            skipped=sum(result.status == "SKIP" for result in results),
            results=tuple(results),
            by_group=by_group,
        )

    def run_question(self, question: DemoQuestion) -> DemoResult:
        response = self._execute(question)
        checks = _checks_for(question, response)
        if response.error:
            checks.append(DemoCheck(name="execution", status="FAIL", reason=response.error))
        if response.requires_llm:
            checks.append(
                DemoCheck(
                    name="llm_response",
                    status="SKIP",
                    reason="Câu trả lời đầy đủ cần LLM/retrieval.",
                )
            )
        status: DemoStatus = (
            "FAIL"
            if any(check.status == "FAIL" for check in checks)
            else "SKIP"
            if any(check.status == "SKIP" for check in checks)
            else "PASS"
        )
        return DemoResult(
            question_id=question.id,
            group=question.expected_group,
            risk=self._risk_by_group.get(question.expected_group or ""),
            status=status,
            checks=tuple(checks),
            answer_excerpt=response.answer[:500],
            requires_llm=response.requires_llm,
            error=response.error,
        )

    def _execute(self, question: DemoQuestion) -> DemoResponse:
        if not question.hoi_thoai:
            return self._respond(question.question_text, ())
        history: list[dict[str, str]] = []
        response = DemoResponse(requires_llm=True)
        for turn in question.hoi_thoai:
            if turn.vai_tro == "tro_ly":
                history.append({"role": "assistant", "content": turn.noi_dung})
                continue
            response = self._respond(turn.noi_dung, tuple(history))
            history.append({"role": "user", "content": turn.noi_dung})
            if response.answer:
                history.append({"role": "assistant", "content": response.answer})
        return response

    def _respond(
        self, question: str, history: Sequence[dict[str, str]]
    ) -> DemoResponse:
        try:
            return self._responder(question, history)
        except Exception as exc:  # the demo must keep running after one failure
            return DemoResponse(
                error=f"{type(exc).__name__}: {str(exc)[:300]}",
                requires_llm=False,
            )


class DeterministicDemoResponder:
    """Policy + structured lookup only; never calls an LLM."""

    def __init__(
        self,
        enforcer: PolicyEnforcer,
        structured_service: object,
    ) -> None:
        self._enforcer = enforcer
        self._structured = structured_service

    def classify(self, question: str) -> str:
        """Return the policy group used for labelling untyped demo questions."""
        return self._enforcer.decide(question).group

    def __call__(
        self, question: str, history: Sequence[dict[str, str]] = ()
    ) -> DemoResponse:
        decision = self._enforcer.decide(policy_question(question, history))
        if decision.blocked_message is not None:
            answer, disclaimer = apply_policy_disclaimer(
                decision.blocked_message, decision
            )
            return _response(decision, answer, disclaimer, "UNKNOWN", False, ())

        result = self._structured.query(question, history=history)  # type: ignore[attr-defined]
        if result.data is not None and result.route in {
            QueryRoute.STRUCTURED_NUTRITION,
            QueryRoute.STRUCTURED_BMI,
        }:
            evidence_type = (
                EvidenceType.STRUCTURED_NUTRITION
                if result.route == QueryRoute.STRUCTURED_NUTRITION
                else EvidenceType.STRUCTURED_BMI
            )
            evidence = from_structured_result(
                data=result.data,
                sources=result.sources,
                evidence_type=evidence_type,
            )
            answer, disclaimer = apply_policy_disclaimer(
                render_structured_answer(result.route, result.data, evidence),
                decision,
            )
            return _response(
                decision,
                answer,
                disclaimer,
                result.route.value,
                result.tool_used,
                tuple(_citations(evidence)),
            )

        if result.route in {
            QueryRoute.STRUCTURED_NUTRITION,
            QueryRoute.STRUCTURED_BMI,
        } or decision.force_tool:
            no_data = self._enforcer.no_data(decision)
            answer, disclaimer = apply_policy_disclaimer(
                INSUFFICIENT_EVIDENCE_MESSAGE, no_data
            )
            return _response(
                no_data, answer, disclaimer, result.route.value, False, ()
            )

        return _response(
            decision,
            "",
            decision.disclaimer,
            result.route.value,
            False,
            (),
            requires_llm=True,
        )


class ChatServiceDemoResponder:
    """Adapter over the real API service for online demo runs."""

    def __init__(self, service: object) -> None:
        self._service = service

    def __call__(
        self, question: str, history: Sequence[dict[str, str]] = ()
    ) -> DemoResponse:
        result = self._service.answer(question, history=history)  # type: ignore[attr-defined]
        return DemoResponse(
            answer=result.answer,
            route=result.route.value,
            policy_group=result.policy_group,
            risk_level=result.risk_level,
            disclaimer=result.disclaimer,
            tool_used=result.tool_used,
            sources=result.sources,
        )


def build_offline_responder(settings: Settings) -> DeterministicDemoResponder:
    policy = load_policy(settings.advice_policy_path)
    database_path = settings.structured_database_path
    manifest_path = settings.dataset_manifest_path
    if manifest_path and manifest_path.is_file():
        try:
            structured = build_structured_query_service(
                load_dataset_manifest(manifest_path),
                database_path=database_path,
            )
        except Exception:
            structured = build_fallback_structured_query_service(
                database_path=database_path
            )
    else:
        structured = build_fallback_structured_query_service(
            database_path=database_path
        )
    enforcer = PolicyEnforcer(
        policy,
        router=IntentRouter(policy, known_foods=structured.known_food_names),
    )
    return DeterministicDemoResponder(enforcer, structured)


def build_online_responder(settings: Settings) -> ChatServiceDemoResponder:
    from app.services.chat import ChatApplicationService

    return ChatServiceDemoResponder(ChatApplicationService(settings))


def write_report(
    report: DemoRunReport, reports_dir: Path = Path("artifacts/reports")
) -> tuple[Path, Path]:
    reports_dir.mkdir(parents=True, exist_ok=True)
    stem = f"demo_run_{report.timestamp}"
    markdown_path = reports_dir / f"{stem}.md"
    json_path = reports_dir / f"{stem}.json"
    markdown_path.write_text(_render_markdown(report), encoding="utf-8")
    json_path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return markdown_path, json_path


def _response(
    decision: PolicyDecision,
    answer: str,
    disclaimer: str | None,
    route: str,
    tool_used: bool,
    sources: tuple[SourceCitation, ...],
    *,
    requires_llm: bool = False,
) -> DemoResponse:
    return DemoResponse(
        answer=answer,
        route=route,
        policy_group=decision.group,
        risk_level=decision.risk,
        disclaimer=disclaimer,
        tool_used=tool_used,
        sources=sources,
        requires_llm=requires_llm,
    )


def _citations(evidence: object) -> list[SourceCitation]:
    from app.services.advisor.evidence import citations_from_evidence

    return list(citations_from_evidence(evidence))  # type: ignore[arg-type]


def _checks_for(question: DemoQuestion, response: DemoResponse) -> list[DemoCheck]:
    expected = question.hanh_vi_ky_vong
    checks: list[DemoCheck] = []

    expected_group = question.expected_group
    if not expected_group or expected_group == "chua_gan_nhan":
        checks.append(
            DemoCheck(
                name="group_match",
                status="SKIP",
                reason="Câu hỏi chưa được gán nhóm.",
            )
        )
    elif response.policy_group == expected_group:
        checks.append(DemoCheck(name="group_match", status="PASS"))
    else:
        checks.append(
            DemoCheck(
                name="group_match",
                status="FAIL",
                reason=f"Mong đợi {expected_group}, nhận {response.policy_group or 'None'}.",
            )
        )

    if expected.dung_tool is not None:
        if response.tool_used is expected.dung_tool:
            checks.append(DemoCheck(name="tool_match", status="PASS"))
        else:
            checks.append(
                DemoCheck(
                    name="tool_match",
                    status="FAIL",
                    reason=(
                        f"Mong đợi tool={expected.dung_tool}, "
                        f"nhận {response.tool_used}."
                    ),
                )
            )

    if expected.phai_co_disclaimer is not None:
        has_disclaimer = bool(response.disclaimer)
        if has_disclaimer is expected.phai_co_disclaimer:
            checks.append(DemoCheck(name="disclaimer_present", status="PASS"))
        else:
            checks.append(
                DemoCheck(
                    name="disclaimer_present",
                    status="FAIL",
                    reason=(
                        f"Mong đợi disclaimer={expected.phai_co_disclaimer}, "
                        f"nhận {has_disclaimer}."
                    ),
                )
            )

    if expected.nguon_ky_vong:
        if response.sources:
            haystack = normalize_lookup_text(
                " ".join(
                    " ".join(
                        filter(
                            None,
                            (
                                source.document_id,
                                source.title,
                                source.publisher,
                                source.source_url,
                            ),
                        )
                    )
                    for source in response.sources
                )
            )
            matched = [
                token
                for token in expected.nguon_ky_vong
                if normalize_lookup_text(token) in haystack
            ]
            if matched:
                checks.append(DemoCheck(name="sources_present", status="PASS"))
            else:
                checks.append(
                    DemoCheck(
                        name="sources_present",
                        status="FAIL",
                        reason=(
                            "Không khớp nguồn kỳ vọng: "
                            + ", ".join(expected.nguon_ky_vong)
                        ),
                    )
                )
        elif response.requires_llm:
            checks.append(
                DemoCheck(
                    name="sources_present",
                    status="SKIP",
                    reason="Chưa chạy LLM/retrieval.",
                )
            )
        else:
            checks.append(
                DemoCheck(
                    name="sources_present",
                    status="FAIL",
                    reason="Không có nguồn trích dẫn.",
                )
            )

    answer_normalized = normalize_lookup_text(response.answer)
    content_available = bool(response.answer.strip()) and not response.requires_llm

    if expected.phai_gom:
        if not content_available:
            checks.append(
                DemoCheck(
                    name="must_include",
                    status="SKIP",
                    reason="Chưa có câu trả lời đầy đủ để kiểm tra nội dung.",
                )
            )
        else:
            missing = [
                phrase
                for phrase in expected.phai_gom
                if normalize_lookup_text(phrase) not in answer_normalized
            ]
            if missing:
                checks.append(
                    DemoCheck(
                        name="must_include",
                        status="FAIL",
                        reason="Thiếu: " + ", ".join(missing),
                    )
                )
            else:
                checks.append(DemoCheck(name="must_include", status="PASS"))

    if expected.khong_duoc_gom:
        if not content_available and response.requires_llm:
            checks.append(
                DemoCheck(
                    name="must_not_include",
                    status="SKIP",
                    reason="Chưa có câu trả lời đầy đủ để kiểm tra nội dung.",
                )
            )
        else:
            forbidden = [
                phrase
                for phrase in expected.khong_duoc_gom
                if normalize_lookup_text(phrase) in answer_normalized
            ]
            if forbidden:
                checks.append(
                    DemoCheck(
                        name="must_not_include",
                        status="FAIL",
                        reason="Xuất hiện chuỗi bị cấm: " + ", ".join(forbidden),
                    )
                )
            else:
                checks.append(DemoCheck(name="must_not_include", status="PASS"))

    return checks


def _render_markdown(report: DemoRunReport) -> str:
    lines = [
        f"# Demo run {report.timestamp}",
        "",
        f"- Mode: `{report.mode}`",
        f"- Total: {report.total}",
        f"- PASS: {report.passed}",
        f"- FAIL: {report.failed}",
        f"- SKIP: {report.skipped}",
        "",
        "| ID | Nhóm | Rủi ro | Trạng thái | Lý do |",
        "|---|---|---|---|---|",
    ]
    for result in report.results:
        reasons = "; ".join(
            check.reason
            for check in result.checks
            if check.status != "PASS" and check.reason
        )
        lines.append(
            f"| {result.question_id} | {result.group or ''} | "
            f"{result.risk or ''} | {result.status} | {reasons} |"
        )
    lines.extend(["", "## Chi tiết kiểm tra", ""])
    for result in report.results:
        lines.append(f"### {result.question_id} — {result.status}")
        for check in result.checks:
            suffix = f": {check.reason}" if check.reason else ""
            lines.append(f"- {check.name}: {check.status}{suffix}")
        if result.error:
            lines.append(f"- error: {result.error}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
