"""Deterministic conversation summarisation that preserves cited sources.

The summary is intentionally rule-based: it never turns an assistant statement
into a user medical fact, and it keeps document titles and page ranges so a
follow-up turn can still reference the same evidence.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

MAX_SUMMARY_CHARS = 1200
CITATION_MARKER = re.compile(r"\[Nguồn\s+\d+\]", re.IGNORECASE)
TOPIC_PATTERN = re.compile(
    r"(tiểu đường|đái tháo đường|huyết áp|suy thận|gout|mỡ máu|béo phì|"
    r"mang thai|cho con bú|trẻ em|người cao tuổi|dị ứng|chay|thiếu máu|"
    r"loãng xương|gan nhiễm mỡ)",
    re.IGNORECASE,
)
USER_PROFILE_PATTERN = re.compile(
    r"(?:\b\d{1,3}\s*tuổi\b|\bdị ứng\b|\băn chay\b|\btập gym\b|\bđi bộ\b|"
    r"\bchế độ ăn\b|\ballergic\b|\bvegetarian\b)",
    re.IGNORECASE,
)
MAX_PROFILE_EXCERPT_CHARS = 400
MAX_PROFILE_SUMMARY_CHARS = 760


def _sources_from_response(response_json: str | None) -> list[str]:
    if not response_json:
        return []
    try:
        payload = json.loads(response_json)
    except (TypeError, ValueError):
        return []
    citations: list[str] = []
    for source in payload.get("sources") or ():
        title = source.get("title") or source.get("document_id")
        if not title:
            continue
        page_start = source.get("page_number")
        page_end = source.get("page_end") or page_start
        if page_start and page_end and page_end != page_start:
            citations.append(f"{title}, tr. {page_start}-{page_end}")
        elif page_start:
            citations.append(f"{title}, tr. {page_start}")
        else:
            citations.append(str(title))
    return citations


def summarize_messages(messages: Iterable[Any]) -> str:
    """Build a compact, citation-preserving summary of older turns."""
    topics: list[str] = []
    citations: list[str] = []
    profile_excerpts: list[str] = []
    for message in messages:
        role = getattr(message, "role", None) or (
            message.get("role") if isinstance(message, dict) else None
        )
        content = getattr(message, "content", None) or (
            message.get("content") if isinstance(message, dict) else ""
        )
        response_json = getattr(message, "response_json", None) or (
            message.get("response_json") if isinstance(message, dict) else None
        )
        if role == "user" and content:
            user_text = " ".join(str(content).split())
            if (
                USER_PROFILE_PATTERN.search(user_text)
                and "?" not in user_text
                and len(user_text) <= MAX_PROFILE_EXCERPT_CHARS
                and user_text not in profile_excerpts
            ):
                profile_excerpts.append(user_text)
            for match in TOPIC_PATTERN.findall(str(content)):
                normalized = match.casefold()
                if normalized not in topics:
                    topics.append(normalized)
        for citation in _sources_from_response(response_json):
            if citation not in citations:
                citations.append(citation)
    parts: list[str] = []
    if profile_excerpts:
        selected_excerpts: list[str] = []
        for excerpt in reversed(profile_excerpts):
            candidate = (
                " | ".join((excerpt, *selected_excerpts))
                if selected_excerpts
                else excerpt
            )
            if len(candidate) <= MAX_PROFILE_SUMMARY_CHARS:
                selected_excerpts.append(excerpt)
        profile_text = " | ".join(reversed(selected_excerpts))
        parts.append(
            "Thông tin người dùng đã cung cấp (trích từ tin nhắn): "
            + profile_text
        )
    if topics:
        parts.append("Chủ đề đã hỏi: " + ", ".join(topics) + ".")
    if citations:
        parts.append("Nguồn đã trích dẫn: " + "; ".join(citations) + ".")
    summary = " ".join(parts)
    return summary[:MAX_SUMMARY_CHARS]


def clean_answer_for_summary(answer: str) -> str:
    """Keep the answer text but drop inline citation markers for readability."""
    return CITATION_MARKER.sub("", answer).strip()
