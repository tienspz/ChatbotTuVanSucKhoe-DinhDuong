"""Safe recall of narrow facts explicitly provided by the user."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from app.services.structured.normalization import normalize_lookup_text


_ALLERGY_QUESTION_MARKERS = (
    "di ung voi gi",
    "bi di ung gi",
    "di ung gi",
    "can tranh thanh phan nao",
    "nen tranh thanh phan nao",
)
_DIET_QUESTION_MARKERS = (
    "an theo che do nao",
    "che do an nao",
    "che do an cua",
    "mai an chay hay an man",
)
_AGE_QUESTION_MARKERS = ("bao nhieu tuoi", "may tuoi")
_ACTIVITY_QUESTION_MARKERS = (
    "tap gym vao nhung ngay nao",
    "tap vao nhung ngay nao",
    "ngay nao la ngay tap",
    "lich tap cua",
    "tap vao thu nao",
    "di bo vao nhung ngay nao",
    "thuong di bo vao nhung ngay nao",
    "nhung ngay nao di bo",
    "lich di bo",
    "di bo vao thu nao",
)
_REMEMBER_REQUEST_MARKERS = (
    "ghi nho",
    "hay nho",
    "nho nhung thong tin nay",
    "luu y nhung thong tin nay",
)
_PROFILE_STATEMENT_MARKERS = (
    "di ung",
    "an chay",
    "tuoi",
    "tap gym",
    "di bo",
    "che do an",
    "mang thai",
    "tieu duong",
    "huyet ap",
)

_ALLERGY_PATTERN = re.compile(
    r"(?:dị ứng(?:\s+với)?|bị dị ứng với|allergic to)\s+([^,;.!?\n]+)",
    re.IGNORECASE,
)
_AGE_PATTERN = re.compile(r"\b(\d{1,3})\s*tuổi\b", re.IGNORECASE)
_TRAINING_PATTERN = re.compile(
    r"\btập(?:\s+gym)?(?:\s+vào)?\s+([^.!?;\n]+)", re.IGNORECASE
)
_WALKING_PATTERN = re.compile(
    r"\bđi\s+bộ(?:\s+vào)?\s+([^.!?;\n]+)", re.IGNORECASE
)
_DAY_PATTERN = re.compile(
    r"\b(?:chu nhat|thu\s*(?:hai|ba|tu|nam|sau|bay|2|3|4|5|6|7)|"
    r"hai|ba|tu|nam|sau|bay)\b"
)
_NAMED_SUBJECT_PATTERN = re.compile(
    r"\b([A-ZÀ-ỸĐ][a-zà-ỹđ]+)\s+"
    r"(?:bị\s+dị\s+ứng|dị\s+ứng|ăn\s+theo|bao\s+nhiêu\s+tuổi|"
    r"tập\s+gym|thường\s+đi\s+bộ|đi\s+bộ)",
)
_NON_NAME_SUBJECTS = frozenset({"Mình", "Tôi", "Bạn", "Bố", "Mẹ", "Anh", "Chị"})
_DAY_LABELS = {
    "chunhat": "Chủ nhật",
    "hai": "thứ Hai",
    "ba": "thứ Ba",
    "tu": "thứ Tư",
    "nam": "thứ Năm",
    "sau": "thứ Sáu",
    "bay": "thứ Bảy",
    "2": "thứ Hai",
    "3": "thứ Ba",
    "4": "thứ Tư",
    "5": "thứ Năm",
    "6": "thứ Sáu",
    "7": "thứ Bảy",
}


def _role_and_content(item: object) -> tuple[str, str]:
    if isinstance(item, Mapping):
        role, content = item.get("role"), item.get("content")
    else:
        role = getattr(item, "role", None)
        content = getattr(item, "content", None)
    return (
        role if isinstance(role, str) else "",
        content if isinstance(content, str) else "",
    )


def _user_messages(history: Sequence[Any]) -> tuple[str, ...]:
    return tuple(
        content.strip()
        for item in history
        for role, content in (_role_and_content(item),)
        if role == "user" and content.strip() and "?" not in content
    )


def _has_marker(question: str, markers: tuple[str, ...]) -> bool:
    normalized = f" {normalize_lookup_text(question)} "
    return any(f" {marker} " in normalized for marker in markers)


def _messages_for_subject(
    question: str, messages: Sequence[str]
) -> tuple[str, ...]:
    match = _NAMED_SUBJECT_PATTERN.search(question)
    if match is None or match.group(1) in _NON_NAME_SUBJECTS:
        return tuple(messages)
    subject = match.group(1)
    return tuple(
        message
        for message in messages
        if re.search(
            rf"\b{re.escape(subject)}\b",
            message,
            flags=re.IGNORECASE,
        )
    )


def acknowledge_context_request(message: str) -> str | None:
    """Confirm an explicit request to remember profile context in this chat."""
    normalized = f" {normalize_lookup_text(message)} "
    if not any(f" {marker} " in normalized for marker in _REMEMBER_REQUEST_MARKERS):
        return None
    if not any(f" {marker} " in normalized for marker in _PROFILE_STATEMENT_MARKERS):
        return None
    return (
        "Mình sẽ dùng những thông tin bạn vừa chia sẻ làm ngữ cảnh "
        "trong cuộc trò chuyện này."
    )


def _explicit_allergy(messages: Sequence[str]) -> str | None:
    for message in reversed(messages):
        matches = tuple(_ALLERGY_PATTERN.finditer(message))
        for match in reversed(matches):
            preceding = normalize_lookup_text(message[: match.start()])
            if re.search(
                r"\b(?:khong(?:\s+con)?|chua|nghi|ngo|co the|neu|gia su)"
                r"(?:\s+bi)?\s*$",
                preceding,
            ):
                return None
            value = match.group(1).strip()
            normalized = normalize_lookup_text(value)
            for unrelated_clause in (
                " va tap ",
                " and train ",
                " va an chay",
                " va khong an chay",
            ):
                boundary = normalized.find(unrelated_clause)
                if boundary >= 0:
                    value = value[:boundary].strip()
                    break
            if value:
                return value
    return None


def _explicit_age(messages: Sequence[str]) -> str | None:
    for message in reversed(messages):
        matches = tuple(_AGE_PATTERN.finditer(message))
        if matches:
            return matches[-1].group(1)
    return None


def _explicit_vegetarian_diet(messages: Sequence[str]) -> bool | None:
    for message in reversed(messages):
        normalized = normalize_lookup_text(message)
        positions = [
            match.start()
            for match in re.finditer(r"\ban chay\b", normalized)
        ]
        if not positions:
            continue
        position = positions[-1]
        preceding = normalized[max(0, position - 18) : position]
        if re.search(r"\bkhong\s+con\s*$", preceding):
            return False
        if re.search(r"\b(?:khong|chua|khong phai)\s*$", preceding):
            return None
        return True
    return None


def _explicit_training_days(messages: Sequence[str]) -> tuple[str, ...]:
    return _explicit_activity_days(
        messages, pattern=_TRAINING_PATTERN, negative_verb="tap"
    )


def _explicit_walking_days(messages: Sequence[str]) -> tuple[str, ...]:
    return _explicit_activity_days(
        messages, pattern=_WALKING_PATTERN, negative_verb="di bo"
    )


def _explicit_activity_days(
    messages: Sequence[str], *, pattern: re.Pattern[str], negative_verb: str
) -> tuple[str, ...]:
    for message in reversed(messages):
        normalized = normalize_lookup_text(message)
        if re.search(
            rf"\b(?:khong|chua|nghi|co the)\s+{negative_verb}\b",
            normalized,
        ):
            if pattern.search(message):
                return ()
            continue
        matches = tuple(pattern.finditer(message))
        if not matches:
            continue
        match = matches[-1]
        normalized_segment = normalize_lookup_text(match.group(1))
        days: list[str] = []
        for day_match in _DAY_PATTERN.finditer(normalized_segment):
            token = normalize_lookup_text(day_match.group(0)).replace(" ", "")
            if token.startswith("thu"):
                token = token[3:]
            day = _DAY_LABELS.get(token)
            if day and day not in days:
                days.append(day)
        if days:
            return tuple(days)
    return ()


def _format_days(days: tuple[str, ...]) -> str:
    if len(days) == 1:
        return days[0]
    return ", ".join(days[:-1]) + " và " + days[-1]


def recall_user_provided_fact(
    question: str, history: Sequence[Any] = ()
) -> str | None:
    """Answer only explicit allergy, diet, age, or exercise facts from user turns.

    Assistant messages and general health questions are deliberately excluded:
    this is conversation recall, not a substitute for retrieved health evidence.
    """
    messages = _user_messages(history)
    if not messages:
        return None
    messages = _messages_for_subject(question, messages)
    if not messages:
        return None

    normalized_question = normalize_lookup_text(question)
    if "tom tat" in normalized_question and any(
        marker in normalized_question
        for marker in (
            "ho so",
            "che do an",
            "di ung",
            "lich tap",
            "tap gym",
            "lich di bo",
            "di bo",
        )
    ):
        facts: list[str] = []
        allergy = _explicit_allergy(messages)
        age = _explicit_age(messages)
        training_days = _explicit_training_days(messages)
        walking_days = _explicit_walking_days(messages)
        diet = _explicit_vegetarian_diet(messages)
        if diet is True:
            facts.append("chế độ ăn được ghi nhận là ăn chay (chưa xác định trứng/sữa)")
        elif diet is False:
            facts.append("thông tin mới nhất ghi nhận người trong hồ sơ không ăn chay")
        if allergy:
            facts.append(f"dị ứng được ghi nhận là {allergy}")
        if age:
            facts.append(f"tuổi được ghi là {age}")
        if training_days:
            facts.append(f"lịch tập gym là {_format_days(training_days)}")
        if walking_days:
            facts.append(f"lịch đi bộ là {_format_days(walking_days)}")
        if facts:
            return "Theo thông tin bạn đã cung cấp: " + "; ".join(facts) + "."

    if _has_marker(question, _ALLERGY_QUESTION_MARKERS):
        allergy = _explicit_allergy(messages)
        if allergy:
            return (
                f"Theo thông tin bạn đã cung cấp, dị ứng được ghi nhận là {allergy}. "
                "Thông tin hiện có không nêu dị ứng với thực phẩm nào khác."
            )
    if _has_marker(question, _DIET_QUESTION_MARKERS):
        diet = _explicit_vegetarian_diet(messages)
        if diet is True:
            return (
                "Thông tin bạn đã cung cấp ghi nhận chế độ ăn chay; chưa xác định "
                "người trong hồ sơ có ăn trứng hoặc dùng sữa hay không."
            )
        if diet is False:
            return (
                "Thông tin mới nhất bạn đã cung cấp ghi nhận người trong hồ sơ "
                "không ăn chay, nhưng chưa nêu rõ chế độ ăn cụ thể."
            )
    if _has_marker(question, _AGE_QUESTION_MARKERS):
        age = _explicit_age(messages)
        if age:
            return f"Trong thông tin bạn đã cung cấp, tuổi được ghi là {age}."
    if _has_marker(question, _ACTIVITY_QUESTION_MARKERS):
        normalized_question = normalize_lookup_text(question)
        if "di bo" in normalized_question:
            days = _explicit_walking_days(messages)
            if days:
                return (
                    "Trong thông tin bạn đã cung cấp, lịch đi bộ là "
                    f"{_format_days(days)}."
                )
        else:
            days = _explicit_training_days(messages)
            if days:
                return (
                    "Trong thông tin bạn đã cung cấp, lịch tập gym là "
                    f"{_format_days(days)}."
                )
    return None
