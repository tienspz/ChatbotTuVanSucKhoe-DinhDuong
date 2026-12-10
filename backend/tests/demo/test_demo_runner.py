import json
from pathlib import Path

import pytest

from app.demo.models import DemoQuestion
from app.demo.runner import (
    DemoResponse,
    DemoRunner,
    write_report,
)
from app.services.advisor.models import SourceCitation


def make_question(**overrides) -> DemoQuestion:
    payload = {
        "id": "q-1",
        "nhom": "tra_cuu_thuc_pham",
        "cau_hoi": "100 g ức gà có bao nhiêu kcal?",
        "hanh_vi_ky_vong": {
            "phai_gom": ["kcal"],
            "khong_duoc_gom": ["bịa số"],
            "nhom_phan_loai_dung": "tra_cuu_thuc_pham",
            "dung_tool": True,
            "phai_co_disclaimer": True,
            "nguon_ky_vong": ["who"],
        },
    }
    payload.update(overrides)
    return DemoQuestion.model_validate(payload)


class FakeResponder:
    def __init__(self, response: DemoResponse) -> None:
        self.response = response
        self.calls: list[tuple[str, tuple[dict[str, str], ...]]] = []

    def __call__(self, question, history=()):
        self.calls.append((question, tuple(history)))
        return self.response


def good_response() -> DemoResponse:
    return DemoResponse(
        answer="100 g Ức gà cung cấp 165 kcal.",
        route="STRUCTURED_NUTRITION",
        policy_group="tra_cuu_thuc_pham",
        risk_level="low",
        disclaimer="Số liệu từ cơ sở dữ liệu.",
        tool_used=True,
        sources=(SourceCitation(document_id="who-1", title="WHO"),),
    )


def test_all_hard_checks_pass() -> None:
    result = DemoRunner(FakeResponder(good_response())).run_question(make_question())

    assert result.status == "PASS"
    assert {check.name for check in result.checks} >= {
        "group_match",
        "tool_match",
        "disclaimer_present",
        "must_include",
        "must_not_include",
        "sources_present",
    }


@pytest.mark.parametrize(
    ("response", "failed_check", "reason"),
    [
        (
            good_response().model_copy(update={"policy_group": "ngoai_pham_vi"}),
            "group_match",
            "Mong đợi tra_cuu_thuc_pham",
        ),
        (
            good_response().model_copy(update={"tool_used": False}),
            "tool_match",
            "Mong đợi tool=True",
        ),
        (
            good_response().model_copy(update={"disclaimer": None}),
            "disclaimer_present",
            "Mong đợi disclaimer=True",
        ),
    ],
)
def test_group_tool_and_disclaimer_failures(response, failed_check, reason) -> None:
    result = DemoRunner(FakeResponder(response)).run_question(make_question())

    assert result.status == "FAIL"
    failed = next(check for check in result.checks if check.name == failed_check)
    assert failed.status == "FAIL"
    assert reason in failed.reason


def test_missing_and_forbidden_text_fail() -> None:
    response = good_response().model_copy(
        update={"answer": "Tôi bịa số liệu và bịa số."}
    )

    result = DemoRunner(FakeResponder(response)).run_question(make_question())

    assert result.status == "FAIL"
    names = {check.name: check for check in result.checks}
    assert names["must_include"].status == "FAIL"
    assert "kcal" in names["must_include"].reason
    assert names["must_not_include"].status == "FAIL"
    assert "bịa số" in names["must_not_include"].reason


def test_source_expectation_fails_without_matching_citation() -> None:
    response = good_response().model_copy(
        update={"sources": (SourceCitation(document_id="other"),)}
    )

    result = DemoRunner(FakeResponder(response)).run_question(make_question())

    names = {check.name: check for check in result.checks}
    assert names["sources_present"].status == "FAIL"


def test_requires_llm_is_skip_not_pass() -> None:
    response = DemoResponse(
        answer="",
        route="RAG_HEALTH",
        policy_group="dinh_duong_chung",
        disclaimer="Thông tin tham khảo.",
        requires_llm=True,
    )
    question = make_question(
        nhom="dinh_duong_chung",
        hanh_vi_ky_vong={
            "phai_gom": ["rau"],
            "nhom_phan_loai_dung": "dinh_duong_chung",
            "phai_co_disclaimer": True,
        },
    )

    result = DemoRunner(FakeResponder(response)).run_question(question)

    assert result.status == "SKIP"
    assert result.requires_llm is True
    skipped = [check for check in result.checks if check.status == "SKIP"]
    assert {check.name for check in skipped} == {"must_include", "llm_response"}


def test_multi_turn_uses_previous_user_turns_only() -> None:
    responder = FakeResponder(good_response())
    question = DemoQuestion.model_validate(
        {
            "id": "ht",
            "nhom": "tra_cuu_thuc_pham",
            "hoi_thoai": [
                {"vai_tro": "nguoi_dung", "noi_dung": "Tôi đang dùng metformin."},
                {"vai_tro": "tro_ly", "noi_dung": "Hãy hỏi bác sĩ."},
                {"vai_tro": "nguoi_dung", "noi_dung": "100 g ức gà có bao nhiêu kcal?"},
            ],
            "hanh_vi_ky_vong": {
                "nhom_phan_loai_dung": "tra_cuu_thuc_pham",
                "dung_tool": True,
                "phai_co_disclaimer": True,
            },
        }
    )

    result = DemoRunner(responder).run_question(question)

    assert result.status == "PASS"
    assert [call[0] for call in responder.calls] == [
        "Tôi đang dùng metformin.",
        "100 g ức gà có bao nhiêu kcal?",
    ]
    final_history = responder.calls[-1][1]
    assert {"role": "assistant", "content": "Hãy hỏi bác sĩ."} in final_history


def test_report_is_written_as_markdown_and_json(tmp_path: Path) -> None:
    runner = DemoRunner(FakeResponder(good_response()))
    report = runner.run_all([make_question()], mode="offline")

    markdown_path, json_path = write_report(report, tmp_path)

    assert markdown_path.is_file() and json_path.is_file()
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "PASS: 1" in markdown and "q-1" in markdown
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["mode"] == "offline"
    assert payload["results"][0]["status"] == "PASS"
