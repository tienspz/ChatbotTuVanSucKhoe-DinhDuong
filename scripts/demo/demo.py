#!/usr/bin/env python3
"""List and run repository-backed demo questions (offline by default)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.demo.loader import DemoQuestionLoader  # noqa: E402
from app.demo.models import DemoQuestion  # noqa: E402
from app.demo.runner import (  # noqa: E402
    DemoRunner,
    build_offline_responder,
    build_online_responder,
    write_report,
)
from app.services.advice.policy import AdvicePolicyError, load_policy  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="demo",
        description="Liệt kê và chạy bộ câu hỏi demo đa định dạng.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="Liệt kê câu hỏi theo nhóm/tag.")
    _add_filters(list_parser)
    list_parser.add_argument("--json", action="store_true", help="In JSON thay vì bảng.")
    list_parser.add_argument(
        "--questions-dir",
        type=Path,
        default=None,
        help="Thư mục câu hỏi (mặc định theo DEMO_QUESTIONS_DIR).",
    )

    run_parser = subparsers.add_parser("run", help="Chạy câu hỏi và kiểm tra PASS/FAIL.")
    selection = run_parser.add_mutually_exclusive_group()
    selection.add_argument("--all", action="store_true", help="Chạy toàn bộ câu hỏi.")
    selection.add_argument("--id", nargs="+", default=None, help="Chạy theo một/nhiều id.")
    selection.add_argument("--file", nargs="+", type=Path, default=None, help="Chạy file cụ thể.")
    _add_filters(run_parser)
    run_parser.add_argument(
        "--offline",
        action="store_true",
        help="Chỉ kiểm tra policy/tool, không gọi LLM (mặc định).",
    )
    run_parser.add_argument(
        "--online",
        action="store_true",
        help="Gọi ChatApplicationService thật; cần provider/retrieval sẵn sàng.",
    )
    run_parser.add_argument(
        "--questions-dir",
        type=Path,
        default=None,
        help="Thư mục câu hỏi (mặc định theo DEMO_QUESTIONS_DIR).",
    )
    run_parser.add_argument(
        "--reports-dir",
        type=Path,
        default=Path("artifacts/reports"),
        help="Thư mục ghi báo cáo (mặc định artifacts/reports/).",
    )
    run_parser.add_argument(
        "--no-report",
        action="store_true",
        help="Không ghi file báo cáo.",
    )
    return parser


def _add_filters(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--nhom", default=None, help="Lọc theo nhóm policy.")
    parser.add_argument("--tag", default=None, help="Lọc theo tag.")
    parser.add_argument(
        "--muc-rui-ro",
        choices=("low", "medium", "high", "critical"),
        default=None,
        help="Lọc theo mức rủi ro.",
    )
    parser.add_argument("--ngon-ngu", default=None, help="Lọc theo ngôn ngữ (vi, en...).")


def _load_policy(settings: Settings):
    try:
        return load_policy(settings.advice_policy_path)
    except AdvicePolicyError as exc:
        print(f"CANH BAO: khong nap duoc policy ({exc}); tiep tuc khong phan loai.", file=sys.stderr)
        return None


def _load_questions(settings, args, *, classifier):
    questions_dir = args.questions_dir or settings.demo_questions_dir
    loader = DemoQuestionLoader(questions_dir, classify=classifier)
    policy = _load_policy(settings)
    risk_by_group = (
        {group.id: group.muc_rui_ro for group in policy.groups} if policy else None
    )
    loaded = loader.load(
        files=args.file,
        nhom=args.nhom,
        tag=args.tag,
        muc_rui_ro=args.muc_rui_ro,
        ngon_ngu=args.ngon_ngu,
        risk_by_group=risk_by_group,
    )
    return loaded, policy


def _select(questions: list[DemoQuestion], args) -> list[DemoQuestion]:
    if not args.id:
        return questions
    wanted = set(args.id)
    return [question for question in questions if question.id in wanted]


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings()

    if args.command == "list":
        policy = _load_policy(settings)
        classifier = None
        if policy is not None:
            from app.services.advice.router import IntentRouter

            router = IntentRouter(policy)
            classifier = lambda text: router.classify(text).primary  # noqa: E731
        questions_dir = args.questions_dir or settings.demo_questions_dir
        loaded = DemoQuestionLoader(questions_dir, classify=classifier).load(
            nhom=args.nhom,
            tag=args.tag,
            muc_rui_ro=args.muc_rui_ro,
            ngon_ngu=args.ngon_ngu,
            risk_by_group=(
                {group.id: group.muc_rui_ro for group in policy.groups}
                if policy
                else None
            ),
        )
        _print_warnings(loaded.warnings)
        if args.json:
            import json

            print(
                json.dumps(
                    [question.model_dump(mode="json") for question in loaded.questions],
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        print(f"Câu hỏi demo: {len(loaded.questions)} (từ {len(loaded.files_scanned)} file)")
        current = None
        for question in loaded.questions:
            if question.nhom != current:
                current = question.nhom
                print(f"\n[{current or 'chua_gan_nhan'}]")
            tags = f"  # {', '.join(question.tag)}" if question.tag else ""
            print(f"  {question.id}: {question.question_text}{tags}")
        return 0

    if args.file:
        missing = [str(path) for path in args.file if not path.exists()]
        if missing:
            print("LỖI: file không tồn tại: " + ", ".join(missing), file=sys.stderr)
            return 1

    if args.online:
        responder = build_online_responder(settings)
        policy = _load_policy(settings)
        if policy is not None:
            from app.services.advice.router import IntentRouter

            router = IntentRouter(policy)
            classifier = lambda text: router.classify(text).primary  # noqa: E731
        else:
            classifier = None
    else:
        responder = build_offline_responder(settings)
        classifier = responder.classify
    loaded, _ = _load_questions(settings, args, classifier=classifier)
    _print_warnings(loaded.warnings)
    questions = _select(list(loaded.questions), args)
    if args.id and len(questions) != len(set(args.id)):
        missing = sorted(set(args.id) - {question.id for question in questions})
        print("LỖI: không tìm thấy id: " + ", ".join(missing), file=sys.stderr)
        return 1
    if not questions:
        print("Không có câu hỏi nào khớp bộ lọc.", file=sys.stderr)
        return 1

    runner = DemoRunner(responder)
    report = runner.run_all(questions, mode="online" if args.online else "offline")
    _print_report(report)
    if not args.no_report:
        markdown_path, json_path = write_report(report, args.reports_dir)
        print(f"\nĐã ghi báo cáo: {markdown_path} và {json_path}")
    return 1 if report.failed else 0


def _print_warnings(warnings) -> None:
    for warning in warnings:
        location = warning.file + (f":{warning.line}" if warning.line else "")
        print(f"CANH BAO {location}: {warning.message}", file=sys.stderr)


def _print_report(report) -> None:
    print(f"\nChế độ: {report.mode} | tổng {report.total}")
    width = max(len(result.question_id) for result in report.results)
    for result in report.results:
        reasons = "; ".join(
            check.reason or check.name
            for check in result.checks
            if check.status != "PASS"
        )
        reason_text = f" — {reasons}" if reasons else ""
        print(
            f"  {result.status:<4} {result.question_id:<{width}} "
            f"{(result.group or '-'):<34}{reason_text}"
        )
    print(
        f"\nPASS {report.passed} | FAIL {report.failed} | SKIP {report.skipped}"
    )
    if report.skipped:
        print("SKIP = cần LLM/retrieval; offline chỉ kiểm tra policy, tool và nguồn.")
    if report.failed:
        print("Có câu FAIL cứng — xem chi tiết trong báo cáo.")


if __name__ == "__main__":
    raise SystemExit(main())
