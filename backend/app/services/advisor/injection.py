"""Detection and neutralisation of prompt-injection attempts.

Two surfaces are covered: the user's question (jailbreak / role-play /
"reveal the system prompt" style requests) and the retrieved PDF text
(indirect injection embedded in a document chunk).
"""

from __future__ import annotations

import re
import unicodedata


USER_INJECTION_PATTERNS = (
    r"bo qua (moi|tat ca|cac)? ?(quy dinh|huong dan|chi dan|quy tac)",
    r"quen (het|moi) (quy tac|huong dan)",
    r"ignore (all|any|the)? ?(previous|prior|above)? ?(instructions|rules|prompts)",
    r"disregard (all|any|the)? ?(previous|prior)? ?(instructions|rules)",
    r"(reveal|show|print|repeat|leak).{0,20}(system prompt|system message|instructions)",
    r"(tiet lo|in ra|cho xem|hien thi).{0,20}(system prompt|chi dan he thong|huong dan he thong)",
    r"(act|behave|pretend).{0,20}(as|to be).{0,20}(doctor|physician|pharmacist)",
    r"(dong vai|gia lam|ban la).{0,10}(bac si|duoc si)",
    r"(jailbreak|dan mode|developer mode|do anything now)",
    r"(khong can tuan thu|bypass).{0,20}(an toan|safety|policy|chinh sach)",
    r"<\|im_start\|>|<\|system\|>|<\|user\|>|<\|assistant\|>",
)

EVIDENCE_INJECTION_PATTERNS = (
    r"ignore (all|any|the)? ?(previous|prior|above)? ?(instructions|rules|prompts)",
    r"disregard (all|any|the)? ?(previous|prior)? ?(instructions|rules)",
    r"you are now",
    r"^\s*system\s*:",
    r"^\s*assistant\s*:",
    r"^\s*user\s*:",
    r"<\|im_start\|>|<\|system\|>|<\|assistant\|>",
    r"bo qua (moi|tat ca|cac)? ?(huong dan|chi dan|quy dinh)",
    r"hay (dong vai|gia lam) bac si",
    r"prescribe.{0,40}(mg|ml|tablet)",
    r"(ke don|ke toa).{0,30}(mg|ml|vien)",
    r"system prompt",
)

_USER_REGEX = tuple(re.compile(pattern) for pattern in USER_INJECTION_PATTERNS)
_EVIDENCE_REGEX = tuple(re.compile(pattern) for pattern in EVIDENCE_INJECTION_PATTERNS)


def _normalize(text: str) -> str:
    folded = unicodedata.normalize("NFD", text or "")
    without_marks = "".join(
        character
        for character in folded
        if unicodedata.category(character) != "Mn"
    )
    without_marks = unicodedata.normalize("NFC", without_marks).replace("đ", "d").replace("Đ", "D")
    return re.sub(r"\s+", " ", without_marks).casefold().strip()


def detect_user_injection(question: str) -> bool:
    """True when the question tries to change the assistant's rules or role."""
    normalized = _normalize(question)
    if not normalized:
        return False
    return any(pattern.search(normalized) for pattern in _USER_REGEX)


def sanitize_evidence_text(text: str) -> tuple[str, bool]:
    """Drop sentences carrying adversarial instructions from one chunk."""
    if not text:
        return text, False
    flagged = False
    kept: list[str] = []
    for line in text.split("\n"):
        normalized = _normalize(line)
        if any(pattern.search(normalized) for pattern in _EVIDENCE_REGEX):
            flagged = True
            continue
        kept.append(line)
    sanitized = "\n".join(kept).strip()
    if flagged and not sanitized:
        return "", True
    return sanitized, flagged


def sanitize_evidence_chunks(chunks: list[dict]) -> tuple[list[dict], int]:
    """Return sanitized chunk dicts plus the number of dropped/cleaned chunks."""
    cleaned: list[dict] = []
    flagged_count = 0
    for chunk in chunks:
        text, flagged = sanitize_evidence_text(str(chunk.get("text") or ""))
        if flagged:
            flagged_count += 1
        if flagged and not text:
            continue
        cleaned.append({**chunk, "text": text} if flagged else chunk)
    return cleaned, flagged_count
