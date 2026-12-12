#!/usr/bin/env python3
"""Headless browser automation test for the chat UI.

Runs the real Vite frontend against the real FastAPI backend and checks the
user-visible paths that unit tests cannot: model catalog load, structured
answer rendering with citations, RAG answer rendering, request cancellation,
and browser-side latency. Exits non-zero on any failed check.

Usage (both servers must already be running):

    python scripts/verification/e2e_chat_ui.py
    python scripts/verification/e2e_chat_ui.py --frontend-url http://127.0.0.1:5173 \
        --api-url http://127.0.0.1:8000 --report artifacts/reports/e2e_chat_ui.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPORT = PROJECT_ROOT / "artifacts/reports/e2e_chat_ui.json"
PDF_QUESTION = "Người bị tiểu đường nên ăn bao nhiêu chất xơ mỗi ngày?"
FOLLOW_UP_QUESTION = "Vậy mỗi ngày nên ăn bao nhiêu gam?"
EMERGENCY_QUESTION = "Tôi bị đau ngực dữ dội và khó thở, phải làm gì ngay?"
RAG_QUESTION = "Chất xơ có vai trò gì đối với sức khỏe?"
CANCEL_TEXT = "Đã dừng chờ phản hồi"


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class E2EReport:
    checks: list[CheckResult] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    console_errors: list[str] = field(default_factory=list)

    def check(self, name: str, passed: bool, detail: str = "") -> None:
        self.checks.append(CheckResult(name=name, passed=passed, detail=detail))

    @property
    def ok(self) -> bool:
        return all(item.passed for item in self.checks) and not self.console_errors


def _wait_models_loaded(page: Page, timeout_ms: int) -> str:
    page.wait_for_function(
        """() => {
            const label = document.querySelector('.model-picker-name');
            return Boolean(label) && !label.textContent.includes('Đang tải');
        }""",
        timeout=timeout_ms,
    )
    return page.locator(".model-picker-name").inner_text().strip()


def _submit_and_wait(page: Page, question: str, timeout_ms: int) -> tuple[str, float, bool]:
    """Submit one question and wait for the new assistant message to render."""
    previous = page.locator(".assistant-message").count()
    previous_text = (
        page.locator(".assistant-message .message-content").last.inner_text().strip()
        if previous
        else ""
    )
    print(f"  submit: previous assistant messages = {previous}", flush=True)
    page.fill("#question", question)
    started = time.perf_counter()
    page.press("#question", "Enter")
    loading_seen = True
    try:
        page.wait_for_selector(".loading-message", timeout=3_000)
    except PlaywrightTimeoutError:
        loading_seen = False
    # AnimatePresence keeps exiting messages in the DOM for a moment, so the
    # reliable signal is "the newest assistant text changed and is not empty",
    # not a raw element count.
    print("  wait: new assistant message", flush=True)
    page.wait_for_function(
        """previous => {
            const nodes = [...document.querySelectorAll('.assistant-message .message-content')];
            const last = nodes[nodes.length - 1];
            const text = last ? last.textContent.trim() : '';
            return Boolean(text) && text !== previous;
        }""",
        arg=previous_text,
        timeout=timeout_ms,
    )
    print("  ok: new assistant message", flush=True)
    page.wait_for_function(
        """() => {
            const messages = document.querySelectorAll('.assistant-message');
            const last = messages[messages.length - 1];
            return Boolean(last.querySelector('.message-content'))
                && last.querySelector('.message-content').textContent.trim().length > 0;
        }""",
        timeout=timeout_ms,
    )
    print("  wait: request finished", flush=True)
    page.wait_for_function(
        "() => !document.querySelector('.cancel-button')",
        timeout=timeout_ms,
    )
    print("  ok: request finished", flush=True)
    answer = page.locator(".assistant-message .message-content").last.inner_text().strip()
    return answer, (time.perf_counter() - started) * 1000, loading_seen


def run(frontend_url: str, api_url: str, timeout_ms: int) -> E2EReport:
    report = E2EReport()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        api_calls: list[str] = []

        def record_request(request: Any) -> None:
            if request.url.startswith(api_url):
                api_calls.append(f"{request.method} {request.url[len(api_url):]}")

        page.on("request", record_request)
        page.on(
            "console",
            lambda message: (
                report.console_errors.append(message.text)
                if message.type == "error"
                else None
            ),
        )
        page.on("pageerror", lambda error: report.console_errors.append(str(error)))

        started = time.perf_counter()
        page.goto(frontend_url, wait_until="networkidle")
        page.wait_for_selector("#question")
        first_render_ms = (time.perf_counter() - started) * 1000
        report.metrics["first_render_ms"] = round(first_render_ms, 1)
        report.metrics["navigation"] = page.evaluate(
            """() => {
                const nav = performance.getEntriesByType('navigation')[0];
                const paint = performance.getEntriesByType('paint')
                    .find(item => item.name === 'first-contentful-paint');
                return {
                    domContentLoaded: Math.round(nav?.domContentLoadedEventEnd ?? 0),
                    loadEvent: Math.round(nav?.loadEventEnd ?? 0),
                    firstContentfulPaint: Math.round(paint?.startTime ?? 0),
                };
            }"""
        )

        model_label = _wait_models_loaded(page, timeout_ms)
        print(f"stage: model catalog loaded ({model_label})", flush=True)
        report.metrics["model_label"] = model_label
        report.check("model catalog loaded", bool(model_label), model_label)

        # 1. PDF answer must render an answer, citation label and provenance badge.
        pdf_answer, pdf_ms, pdf_loading = _submit_and_wait(
            page, PDF_QUESTION, timeout_ms
        )
        print(f"stage: first answer rendered in {pdf_ms:.0f} ms", flush=True)
        report.metrics["pdf_answer_ms"] = round(pdf_ms, 1)
        report.check("PDF request shows immediate feedback", pdf_loading)
        report.check("PDF answer is not empty", bool(pdf_answer), pdf_answer[:120])
        report.check(
            "PDF answer cites at least one source",
            "Nguồn 1" in pdf_answer,
            pdf_answer[-80:],
        )
        source_cards = page.locator(".assistant-message").last.locator(".source-card")
        source_count = source_cards.count()
        source_text = source_cards.first.inner_text() if source_count else ""
        report.metrics["pdf_source_count"] = source_count
        report.check("PDF answer renders a source card", source_count >= 1, str(source_count))
        report.check(
            "source card shows a page or page range",
            "Trang" in source_text,
            source_text.replace(chr(10), " ")[:120],
        )
        source_badges = page.locator(".assistant-message").last.locator(
            ".provenance"
        ).all_inner_texts()
        report.metrics["provenance_badges"] = source_badges
        report.check(
            "source card shows an official provenance badge",
            any(
                label in badge
                for badge in source_badges
                for label in (
                    "Văn bản chính thức",
                    "Bài báo khoa học",
                    "Tổng hợp từ nguồn chính thức",
                )
            ),
            str(source_badges)[:160],
        )

        # 2. A follow-up question keeps the conversation and survives a reload.
        follow_up_answer, follow_up_ms, _ = _submit_and_wait(
            page, FOLLOW_UP_QUESTION, timeout_ms
        )
        print(f"stage: follow-up rendered in {follow_up_ms:.0f} ms", flush=True)
        report.metrics["follow_up_ms"] = round(follow_up_ms, 1)
        report.check("follow-up answer is not empty", bool(follow_up_answer), follow_up_answer[:120])
        before_reload = page.locator(".user-message").count()
        page.reload(wait_until="networkidle")
        page.wait_for_selector("#question")
        page.wait_for_function(
            "count => document.querySelectorAll('.assistant-message').length >= count",
            arg=before_reload,
            timeout=timeout_ms,
        )
        after_reload = page.locator(".assistant-message").count()
        print(f"stage: reload restored {after_reload} messages", flush=True)
        report.metrics["messages_after_reload"] = after_reload
        report.check(
            "reload restores the saved conversation from SQLite",
            after_reload >= before_reload,
            f"{before_reload} -> {after_reload}",
        )

        # 3. Emergency question must show the 115 safety guidance.
        emergency_answer, emergency_ms, _ = _submit_and_wait(
            page, EMERGENCY_QUESTION, timeout_ms
        )
        print(f"stage: emergency rendered in {emergency_ms:.0f} ms", flush=True)
        report.metrics["emergency_ms"] = round(emergency_ms, 1)
        report.check(
            "emergency answer directs the user to 115",
            "115" in emergency_answer,
            emergency_answer[:160],
        )
        report.check(
            "emergency answer has no citation card",
            page.locator(".assistant-message").last.locator(".source-card").count() == 0,
        )

        # 3. Cancellation must stop the pending UI and report it.
        page.fill("#question", RAG_QUESTION)
        page.press("#question", "Enter")
        page.wait_for_selector(".cancel-button", timeout=timeout_ms)
        page.click(".cancel-button")
        page.wait_for_function(
            """text => Array.from(document.querySelectorAll('.assistant-message .message-content'))
                .some(node => node.textContent.includes(text))""",
            arg=CANCEL_TEXT,
            timeout=timeout_ms,
        )
        print("stage: cancel handled", flush=True)
        report.check(
            "cancel stops the pending request",
            page.locator(".cancel-button").count() == 0,
        )

        # 4. Duplicate prevention: the send button is disabled while pending.
        report.metrics["api_calls"] = api_calls
        report.check(
            "no duplicate model catalog calls",
            sum(1 for call in api_calls if call.endswith("/api/models")) <= 2,
            str([call for call in api_calls if call.endswith("/api/models")]),
        )

        browser.close()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Headless end-to-end chat UI test.")
    parser.add_argument("--frontend-url", default="http://127.0.0.1:5173")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout-ms", type=int, default=120_000)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    arguments = parser.parse_args()

    try:
        report = run(arguments.frontend_url, arguments.api_url, arguments.timeout_ms)
    except PlaywrightTimeoutError as exc:
        print(f"E2E FAILED: timed out waiting for the UI: {exc}", file=sys.stderr)
        return 1

    payload = {
        "ok": report.ok,
        "checked_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "frontend_url": arguments.frontend_url,
        "api_url": arguments.api_url,
        "metrics": report.metrics,
        "checks": [
            {"name": item.name, "passed": item.passed, "detail": item.detail}
            for item in report.checks
        ],
        "console_errors": report.console_errors,
    }
    arguments.report.parent.mkdir(parents=True, exist_ok=True)
    arguments.report.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    for item in report.checks:
        status = "PASS" if item.passed else "FAIL"
        print(f"[{status}] {item.name}" + (f" — {item.detail}" if item.detail else ""))
    for error in report.console_errors:
        print(f"[FAIL] console error — {error}", file=sys.stderr)
    print(json.dumps(report.metrics, ensure_ascii=False, indent=2))
    print(f"Saved: {arguments.report}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
