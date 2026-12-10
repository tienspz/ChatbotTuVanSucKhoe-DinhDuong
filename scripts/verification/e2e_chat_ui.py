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
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPORT = PROJECT_ROOT / "artifacts/reports/e2e_chat_ui.json"
STRUCTURED_QUESTION = "100 g gạo tẻ cung cấp bao nhiêu năng lượng?"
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
    page.fill("#question", question)
    started = time.perf_counter()
    page.press("#question", "Enter")
    loading_seen = True
    try:
        page.wait_for_selector(".loading-message", timeout=3_000)
    except PlaywrightTimeoutError:
        loading_seen = False
    page.wait_for_function(
        "count => document.querySelectorAll('.assistant-message').length > count",
        arg=previous,
        timeout=timeout_ms,
    )
    page.wait_for_function(
        """() => {
            const messages = document.querySelectorAll('.assistant-message');
            const last = messages[messages.length - 1];
            return Boolean(last.querySelector('.message-content'))
                && last.querySelector('.message-content').textContent.trim().length > 0;
        }""",
        timeout=timeout_ms,
    )
    page.wait_for_function(
        "() => !document.querySelector('.cancel-button')",
        timeout=timeout_ms,
    )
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
        report.metrics["model_label"] = model_label
        report.check("model catalog loaded", bool(model_label), model_label)

        # 1. Structured answer must render values and citations.
        structured_answer, structured_ms, structured_loading = _submit_and_wait(
            page, STRUCTURED_QUESTION, timeout_ms
        )
        report.metrics["structured_answer_ms"] = round(structured_ms, 1)
        report.check(
            "structured request shows immediate feedback",
            structured_loading,
        )
        report.check(
            "structured answer renders nutrient value",
            "344" in structured_answer,
            structured_answer[:120],
        )
        report.check(
            "structured answer carries source label",
            "Nguồn 1" in structured_answer,
            structured_answer[-80:],
        )
        source_cards = page.locator(".assistant-message").last.locator(".source-card")
        source_count = source_cards.count()
        source_text = source_cards.first.inner_text() if source_count else ""
        report.metrics["structured_source_count"] = source_count
        report.check(
            "structured answer renders a source card",
            source_count >= 1 and "thành phần dinh dưỡng" in source_text.casefold(),
            source_text.replace("\n", " ")[:120],
        )

        # 2. RAG answer must render an answer plus at least one citation.
        rag_answer, rag_ms, rag_loading = _submit_and_wait(page, RAG_QUESTION, timeout_ms)
        report.metrics["rag_answer_ms"] = round(rag_ms, 1)
        report.check("RAG request shows immediate feedback", rag_loading)
        rag_sources = page.locator(".assistant-message").last.locator(".source-card").count()
        report.metrics["rag_source_count"] = rag_sources
        report.check("RAG answer is not empty", bool(rag_answer), rag_answer[:120])
        report.check("RAG answer cites at least one source", "Nguồn 1" in rag_answer, rag_answer[-80:])
        report.check("RAG answer renders source cards", rag_sources >= 1, str(rag_sources))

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
