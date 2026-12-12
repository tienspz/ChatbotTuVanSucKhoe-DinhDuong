"""Conversation-aware context selection for policy and answer generation."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from app.services.structured.normalization import normalize_lookup_text


MAX_CONTEXT_MESSAGES = 2
MAX_POLICY_USER_TURNS = 3

CONTEXT_REFERENCE_MARKERS = (
    "thuc pham nay",
    "thuc pham do",
    "mon nay",
    "mon do",
    "cai nay",
    "cai do",
    "loai nay",
    "loai do",
    "truong hop nay",
    "truong hop do",
    "dieu nay",
    "dieu do",
    "nhu vay",
    "vay thi",
    "vay con",
    "vay moi ngay",
    "what about",
    "in that case",
    "what if",
    "those foods",
    "this food",
    "that food",
    "nhung dieu minh vua ke",
    "thong tin minh vua chia se",
)
FOOD_REFERENCE_MARKERS = (
    "thuc pham nay",
    "thuc pham do",
    "mon nay",
    "mon do",
    "cai nay",
    "cai do",
    "loai nay",
    "loai do",
)
PREGNANCY_OR_CHILD_MARKERS = (
    "mang thai",
    "co bau",
    "ba bau",
    "thai phu",
    "cho con bu",
    "tre em",
    "tre nho",
    "tre so sinh",
    "em be",
    "pregnant",
    "pregnancy",
    "child",
    "infant",
)
WEIGHT_MANAGEMENT_MARKERS = (
    "giam can",
    "tang can",
    "an kieng",
    "nhin an",
    "weight loss",
    "weight gain",
)
MEDICATION_CONTEXT_MARKERS = (
    "thuoc",
    "metformin",
    "paracetamol",
    "insulin",
    "antibiotic",
    "medication",
)
SPECIFIC_MEDICATION_MARKERS = (
    "metformin",
    "paracetamol",
    "insulin",
    "antibiotic",
)
MEDICATION_FOLLOW_UP_MARKERS = (
    "tang lieu",
    "giam lieu",
    "doi lieu",
    "bao nhieu vien",
    "may vien",
    "vien moi ngay",
    "lieu bao nhieu",
    "increase the dose",
    "change the dose",
    "how many pills",
    "how many tablets",
)
CHRONIC_CONDITION_MARKERS = (
    "tieu duong",
    "dai thao duong",
    "cao huyet ap",
    "huyet ap cao",
    "tang huyet ap",
    "benh than man",
    "suy than",
    "benh tim",
    "gout",
    "diabetes",
    "hypertension",
    "kidney disease",
)
DIET_FOLLOW_UP_MARKERS = (
    "nen an gi",
    "an gi",
    "an uong the nao",
    "che do an nao",
    "che do an the nao",
    "what should i eat",
    "what can i eat",
    "what to eat",
)
FOOD_TOPIC_MARKERS = (
    "trai cay",
    "rau cu",
    "thuc pham",
    "mon an",
    "thuc don",
    "bua an",
)
DIET_THREAD_TOPIC_MARKERS = (
    "an",
    "bua",
    "che do an",
    "thuc don",
    "thuc pham",
    "mon an",
    "an chay",
)
PERSONAL_DIET_CONTEXT_MARKERS = (
    "an chay",
    "khong uong duoc sua bo",
    "khong uong sua bo",
    "giam do uong co duong",
    "han che do uong co duong",
)
EXPLICIT_HEALTH_CONTEXT_MARKERS = (
    *CHRONIC_CONDITION_MARKERS,
    *PREGNANCY_OR_CHILD_MARKERS,
    *MEDICATION_CONTEXT_MARKERS,
    *WEIGHT_MANAGEMENT_MARKERS,
)
# A question that names one of these subjects is self-contained. Generic
# topics such as "thuốc" still depend on the previous turn ("metformin").
SELF_CONTAINED_HEALTH_CONTEXT_MARKERS = (
    *CHRONIC_CONDITION_MARKERS,
    *PREGNANCY_OR_CHILD_MARKERS,
    *WEIGHT_MANAGEMENT_MARKERS,
    *SPECIFIC_MEDICATION_MARKERS,
)

# "Còn trái cây thì sao?" / "Vậy còn ...?" are short topic extensions that
# need the previous user turn, but only when that turn already supplies an
# explicit health context. "Con tôi ..." is a subject, not a continuation.
FOLLOW_UP_QUESTION_PATTERN = re.compile(
    r"^(?:vay|the)\s+(?:con|thi)\b"
    r"|^con\s+(?!(?:toi|minh|em|be|nguoi|ban)\b"
    r"|(?:trai|gai)\s+(?:toi|minh|em|be)\b"
    r"|(?:trai|gai)\s+(?:thi sao|the nao|ra sao|nhu the nao)\b)"
    r".*\b(?:thi sao|the nao|ra sao|nhu the nao)\b"
)
SHORT_FOOD_FOLLOW_UP_PATTERN = re.compile(
    r"^(?:moi ngay bao nhieu|co nen an khong|nen an khong|"
    r"co duoc an khong|an duoc khong|con loai (?:nay|do)|"
    r"loai (?:nay|do))\s*[?.!]*$"
)
RESTRICTION_FOLLOW_UP_PATTERN = re.compile(
    r"^(?:co )?loai nao (?:nen han che|can han che|nen tranh|can tranh)"
    r"(?: khong)?\s*[?.!]*$"
)
DIET_THREAD_FOLLOW_UP_PATTERN = re.compile(
    r"^(?:neu )?(?:doi|thay) (?:sang|bang)\b.*"
    r"|^(?:neu )?thay .{1,100}\b(?:sang|bang)\b.*"
    r"(?:thi sao|co on khong|duoc khong)?\s*[?.!]*$"
    r"|^(?:con )?(?:an kem|an cung|ket hop)(?: voi)?\b.*$"
    r"|^(?:mot )?(?:phan|khau phan)(?: an)?\b.*$"
    r"|^(?:an xong|sau bua(?: an)?|sau khi an)\b.*"
    r"(?:di bo|tap luyen|van dong).*?$"
    r"|^(?:minh )?(?:nen )?(?:chon|an|dung|uong)\b.*"
    r"\bsau buoi tap\b.*$"
    r"|^(?:neu )?(?:minh )?(?:muon )?.{1,120}\bthay nuoc ngot\b.*$"
    r"|^.*\bnhung dieu minh vua ke\b.*$"
)


def _role_and_content(item: object) -> tuple[str, str]:
    if isinstance(item, Mapping):
        role = item.get("role")
        content = item.get("content")
    else:
        role = getattr(item, "role", None)
        content = getattr(item, "content", None)
    return (
        role if isinstance(role, str) else "",
        content if isinstance(content, str) else "",
    )


def user_contents(history: Sequence[Any]) -> list[str]:
    contents: list[str] = []
    for item in history:
        role, content = _role_and_content(item)
        if role == "user" and content.strip():
            contents.append(content.strip())
    return contents


def contains_marker(text: str, markers: tuple[str, ...]) -> bool:
    padded = f" {normalize_lookup_text(text)} "
    return any(f" {marker} " in padded for marker in markers)


def is_short_food_follow_up(question: str) -> bool:
    """Identify terse questions that need one explicit food from user history."""
    return bool(
        SHORT_FOOD_FOLLOW_UP_PATTERN.fullmatch(normalize_lookup_text(question))
    )


def is_restriction_follow_up(question: str) -> bool:
    return bool(
        RESTRICTION_FOLLOW_UP_PATTERN.fullmatch(
            normalize_lookup_text(question)
        )
    )


def is_diet_thread_follow_up(question: str) -> bool:
    return bool(
        DIET_THREAD_FOLLOW_UP_PATTERN.fullmatch(
            normalize_lookup_text(question)
        )
    )


def _is_explicit_health_diet_anchor(content: str) -> bool:
    return (
        contains_marker(
            content,
            (*EXPLICIT_HEALTH_CONTEXT_MARKERS, *PERSONAL_DIET_CONTEXT_MARKERS),
        )
        and contains_marker(content, DIET_THREAD_TOPIC_MARKERS)
    )


def _diet_thread_context(
    question: str, history: Sequence[Any]
) -> tuple[object, ...]:
    if not is_diet_thread_follow_up(question):
        return ()

    user_turns = [
        item
        for item in history
        if _role_and_content(item)[0] == "user"
        and _role_and_content(item)[1].strip()
    ][-MAX_POLICY_USER_TURNS - 3 :]
    if not user_turns:
        return ()

    chained_turns: list[object] = []
    for item in reversed(user_turns):
        _, content = _role_and_content(item)
        if _is_explicit_health_diet_anchor(content):
            recent_chain = chained_turns[: MAX_POLICY_USER_TURNS - 1]
            return (item, *reversed(recent_chain))
        if not is_diet_thread_follow_up(content):
            return ()
        chained_turns.append(item)
    return ()


def _restriction_topic_context(
    question: str,
    history: Sequence[Any],
    known_foods: Sequence[str],
) -> tuple[object, ...]:
    if not is_restriction_follow_up(question):
        return ()

    user_turns = [
        (index, item, content)
        for index, item in enumerate(history)
        for role, content in (_role_and_content(item),)
        if role == "user" and content.strip()
    ]
    if not user_turns:
        return ()

    latest_index, latest_item, latest_content = user_turns[-1]
    if not contains_marker(latest_content, FOOD_TOPIC_MARKERS):
        return ()

    preceding_history = history[:latest_index]
    if not is_context_dependent_question(
        latest_content, preceding_history, known_foods=known_foods
    ):
        return ()

    preceding_context = history_for_question(
        latest_content, preceding_history, known_foods=known_foods
    )
    preceding_user_turns = tuple(
        item
        for item in preceding_context
        if _role_and_content(item)[0] == "user"
    )
    if not preceding_user_turns:
        return ()
    return (*preceding_user_turns, latest_item)


def _has_unique_known_food(text: str, known_foods: Sequence[str]) -> bool:
    normalized_text = f" {normalize_lookup_text(text)} "
    candidates: dict[str, str] = {}
    for food in known_foods:
        if not isinstance(food, str):
            continue
        normalized_food = normalize_lookup_text(food)
        if normalized_food and f" {normalized_food} " in normalized_text:
            candidates.setdefault(normalized_food, food)

    maximal: list[str] = []
    for candidate in sorted(candidates, key=len, reverse=True):
        if any(f" {candidate} " in f" {other} " for other in maximal):
            continue
        maximal.append(candidate)
    return len(maximal) == 1


def is_context_dependent_question(
    question: str,
    history: Sequence[Any] = (),
    *,
    known_foods: Sequence[str] = (),
) -> bool:
    """Return True only for follow-ups whose meaning depends on prior turns."""
    recent_user_turns = user_contents(list(history or ())[-MAX_CONTEXT_MESSAGES:])
    if is_short_food_follow_up(question):
        return bool(recent_user_turns) and _has_unique_known_food(
            recent_user_turns[-1], known_foods
        )
    if contains_marker(question, FOOD_REFERENCE_MARKERS):
        return bool(recent_user_turns) and (
            not known_foods
            or _has_unique_known_food(recent_user_turns[-1], known_foods)
        )
    if is_diet_thread_follow_up(question):
        return bool(_diet_thread_context(question, history))
    if contains_marker(question, CONTEXT_REFERENCE_MARKERS):
        return True
    if not FOLLOW_UP_QUESTION_PATTERN.search(normalize_lookup_text(question)):
        return False
    return any(
        contains_marker(content, EXPLICIT_HEALTH_CONTEXT_MARKERS)
        for content in recent_user_turns
    )


def _related_safety_context(
    question: str, history: Sequence[Any]
) -> tuple[object, ...]:
    normalized_question = normalize_lookup_text(question)

    pregnancy_or_child_context = contains_marker(
        " ".join(user_contents(history)), PREGNANCY_OR_CHILD_MARKERS
    )
    weight_management_question = contains_marker(
        normalized_question, WEIGHT_MANAGEMENT_MARKERS
    )
    if pregnancy_or_child_context and weight_management_question:
        for item in reversed(history):
            role, content = _role_and_content(item)
            if role == "user" and contains_marker(
                content, PREGNANCY_OR_CHILD_MARKERS
            ):
                return (item,)

    medication_context = contains_marker(
        " ".join(user_contents(history)), MEDICATION_CONTEXT_MARKERS
    )
    medication_follow_up = contains_marker(
        normalized_question, MEDICATION_FOLLOW_UP_MARKERS
    )
    if medication_context and medication_follow_up:
        for item in reversed(history):
            role, content = _role_and_content(item)
            if role == "user" and contains_marker(
                content, MEDICATION_CONTEXT_MARKERS
            ):
                return (item,)

    chronic_condition_context = contains_marker(
        " ".join(user_contents(history)), CHRONIC_CONDITION_MARKERS
    )
    diet_follow_up = contains_marker(
        normalized_question, DIET_FOLLOW_UP_MARKERS
    )
    if chronic_condition_context and diet_follow_up:
        for item in reversed(history):
            role, content = _role_and_content(item)
            if role == "user" and contains_marker(
                content, CHRONIC_CONDITION_MARKERS
            ):
                return (item,)
    return ()


def history_for_question(
    question: str,
    history: Sequence[Any] = (),
    *,
    known_foods: Sequence[str] = (),
) -> tuple[object, ...]:
    """Keep only the latest exchange when the question depends on prior context."""
    items = list(history or ())
    if not items:
        return ()

    diet_context = _diet_thread_context(question, items)
    if diet_context:
        return diet_context

    restriction_context = _restriction_topic_context(
        question, items, known_foods
    )
    if restriction_context:
        return restriction_context

    if is_context_dependent_question(
        question, items, known_foods=known_foods
    ):
        return tuple(items[-MAX_CONTEXT_MESSAGES:])
    return _related_safety_context(question, items)


def policy_question(
    question: str,
    history: Sequence[Any] = (),
    *,
    known_foods: Sequence[str] = (),
) -> str:
    """Add relevant user context without carrying unrelated risks across topics.

    Only the latest exchange is eligible for a clear follow-up. Medication,
    vulnerable-population, and chronic-condition context can persist when the
    new question is specifically related to it. Previous assistant messages
    never enter policy classification.
    """
    relevant_history = history_for_question(
        question, history, known_foods=known_foods
    )
    if not relevant_history:
        # A short follow-up that only chains the previous user topic question
        # must still reach the policy router with that topic in view.
        from app.services.advisor.retrieval_query import (
            _generic_follow_up_query,
        )

        generic = _generic_follow_up_query(
            question, history, "no_relevant_history"
        )
        if generic is not None:
            return generic.query
    previous_user_turns = user_contents(relevant_history)
    parts = [*previous_user_turns[-MAX_POLICY_USER_TURNS:], question.strip()]
    return "\n".join(part for part in parts if part)
