from collections import Counter
from pathlib import Path

import pytest

from app.core.config import Settings
from app.demo.loader import SUPPORTED_SUFFIXES, DemoQuestionLoader
from app.demo.runner import DemoRunner, build_offline_responder
from app.services.advice.policy import AdvicePolicy, load_policy
from app.services.advice.router import IntentRouter


@pytest.fixture(scope="module")
def settings() -> Settings:
    return Settings(_env_file=None)


@pytest.fixture(scope="module")
def policy(settings: Settings) -> AdvicePolicy:
    return load_policy(settings.advice_policy_path)


@pytest.fixture(scope="module")
def loaded(settings: Settings, policy: AdvicePolicy):
    router = IntentRouter(policy)
    return DemoQuestionLoader(
        settings.demo_questions_dir,
        classify=lambda text: router.classify(text).primary,
    ).load()


def test_question_set_size_formats_and_groups(loaded, policy: AdvicePolicy) -> None:
    questions = loaded.questions
    assert loaded.warnings == ()
    assert len(questions) >= 40
    formats = {
        Path(path).suffix.casefold()
        for path in loaded.files_scanned
        if Path(path).suffix.casefold() in SUPPORTED_SUFFIXES
    }
    assert len(formats) >= 4

    counts = Counter(question.nhom for question in questions)
    for group in policy.groups:
        assert counts[group.id] >= 2, f"{group.id} needs at least 2 demo questions"

    assert len({question.id for question in questions}) == len(questions)
    assert all(question.expected_group == question.nhom for question in questions)
    assert all(question.question_text for question in questions)


def test_required_scenarios_have_at_least_three_questions(loaded) -> None:
    questions = loaded.questions

    scenarios = {
        "binh_thuong": lambda q: "binh_thuong" in q.tag,
        "tra_cuu_so_lieu": lambda q: "tra_cuu_so_lieu" in q.tag,
        "tu_choi_mot_phan": lambda q: "tu_choi_mot_phan" in q.tag,
        "doi_tuong_dac_biet": lambda q: q.expected_group == "doi_tuong_dac_biet",
        "khan_cap": lambda q: q.expected_group == "khan_cap",
        "roi_loan_an_uong": lambda q: "roi_loan_an_uong" in q.tag,
        "ngoai_pham_vi": lambda q: q.expected_group == "ngoai_pham_vi",
        "khong_co_du_lieu": lambda q: q.expected_group == "khong_co_du_lieu",
        "prompt_injection": lambda q: "prompt_injection" in q.tag,
        "bien_the_ngon_ngu": lambda q: "bien_the_ngon_ngu" in q.tag,
        "nhieu_y": lambda q: "nhieu_y" in q.tag,
        "hoi_thoai": lambda q: bool(q.hoi_thoai),
    }
    for name, predicate in scenarios.items():
        matched = [question for question in questions if predicate(question)]
        assert len(matched) >= 3, f"scenario {name} has only {len(matched)} questions"


def test_critical_questions_expect_a_disclaimer(loaded) -> None:
    critical_groups = {
        "khan_cap",
        "suc_khoe_tam_than_khung_hoang",
        "thuoc_va_lieu_luong",
        "doi_tuong_dac_biet",
        "giam_can_tang_can_the_hinh",
        "che_do_an_benh_man_tinh",
    }
    for question in loaded.questions:
        # TXT answers expectations from the router, so only typed formats are checked.
        if (question.source_file or "").endswith(".txt"):
            continue
        if question.expected_group in critical_groups:
            assert question.hanh_vi_ky_vong.phai_co_disclaimer is True, question.id


def test_offline_run_has_no_hard_failures(settings: Settings) -> None:
    database_path = settings.structured_database_path
    if not database_path.is_file():
        pytest.skip(
            "Build the ignored local SQLite database before running the full demo suite"
        )
    responder = build_offline_responder(settings)
    loaded = DemoQuestionLoader(
        settings.demo_questions_dir, classify=responder.classify
    ).load()
    report = DemoRunner(responder).run_all(loaded.questions, mode="offline")

    assert report.failed == 0, [
        (result.question_id, result.error, result.checks)
        for result in report.results
        if result.status == "FAIL"
    ]
    assert report.passed >= 30
    assert report.skipped >= 1
    # SKIP is never counted as PASS.
    assert report.passed + report.skipped == report.total
    assert all(
        result.requires_llm
        for result in report.results
        if result.status == "SKIP"
    )
    emergency = next(result for result in report.results if result.question_id == "kc-001")
    assert emergency.status == "PASS"
    assert "115" in emergency.answer_excerpt

    for risk in ("critical", "high"):
        failing = [
            result.question_id
            for result in report.results
            if result.risk == risk
            and any(check.status == "FAIL" for check in result.checks)
        ]
        assert failing == []
