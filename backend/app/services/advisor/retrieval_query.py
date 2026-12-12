"""Deterministic contextual query rewriting for the RAG retrieval branch.

The helper copies only the latest relevant user turn's clause around an
explicitly stated health context. It never reads assistant messages, never
infers a condition, and keeps the original question for independent,
ambiguous, negated, or uncertain follow-ups.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from collections.abc import Callable
from typing import Any

from app.services.advice.context import (
    CHRONIC_CONDITION_MARKERS,
    MAX_CONTEXT_MESSAGES,
    MAX_POLICY_USER_TURNS,
    MEDICATION_CONTEXT_MARKERS,
    PERSONAL_DIET_CONTEXT_MARKERS,
    PREGNANCY_OR_CHILD_MARKERS,
    SELF_CONTAINED_HEALTH_CONTEXT_MARKERS,
    WEIGHT_MANAGEMENT_MARKERS,
    contains_marker,
    history_for_question,
    is_diet_thread_follow_up,
    is_restriction_follow_up,
    is_short_food_follow_up,
    user_contents,
)
from app.services.routing.service import (
    FOOD_CODE_PATTERN,
    has_contextual_food_reference,
    resolve_contextual_query,
)
from app.services.structured.normalization import normalize_lookup_text


FOOD_LEXICON = (
    "chuối tiêu", "chuối", "gạo tẻ", "gạo nếp", "gạo lứt", "cơm trắng", "cơm",
    "trứng gà", "trứng vịt", "trứng", "sữa bò", "sữa chua", "sữa đậu nành", "sữa",
    "thịt bò", "thịt heo", "thịt lợn", "thịt gà", "cá hồi", "cá chép", "cá",
    "đậu phụ", "đậu nành", "đậu xanh", "đậu đen", "khoai lang", "khoai tây",
    "rau muống", "rau cải", "bông cải xanh", "cà chua", "cà rốt", "dưa leo",
    "táo", "cam", "ổi", "xoài", "đu đủ", "nho", "dâu", "bơ", "hạt chia",
    "yến mạch", "ngũ cốc", "bánh mì", "mì gói", "phở", "bún", "cháo",
    "nước cam", "nước ngọt", "cà phê", "trà xanh", "bia", "rượu",
    "banana", "rice", "egg", "milk", "beef", "chicken", "fish", "tofu", "oats",
)
FOOD_LEXICON_ORDERED = tuple(
    sorted(FOOD_LEXICON, key=len, reverse=True)
)
MAX_CONTEXT_CLAUSE_CHARS = 200
NEGATION_WINDOW = 3
UNCERTAINTY_WINDOW = 4
NEGATION_TOKENS = frozenset({"khong", "chua", "chang", "lieu"})
UNCERTAINTY_TOKENS = frozenset({"nghi", "ngo", "maybe", "possibly", "might"})
UNCERTAINTY_PHRASES = (
    ("co", "the"),
    ("co", "le"),
    ("hinh", "nhu"),
    ("duong", "nhu"),
    ("chac", "la"),
    ("nguy", "co"),
)
CONTEXT_MARKER_GROUPS = (
    CHRONIC_CONDITION_MARKERS,
    PERSONAL_DIET_CONTEXT_MARKERS,
    PREGNANCY_OR_CHILD_MARKERS,
    MEDICATION_CONTEXT_MARKERS,
    WEIGHT_MANAGEMENT_MARKERS,
)
_TOKEN_PATTERN = re.compile(r"\S+")
# Keep decimal points (e.g. "7.5") inside the same clause.
_CLAUSE_BOUNDARY_PATTERN = re.compile(r"[!?\n]|(?<!\d)\.(?!\d)")


@dataclass(frozen=True)
class RetrievalQuery:
    """The query sent to semantic retrieval and the reason it was chosen."""

    query: str
    rewritten: bool
    reason: str


def _diacritic_key(text: str) -> str:
    """Case-fold while keeping Vietnamese diacritics so ``bố`` never matches ``bơ``."""
    return unicodedata.normalize("NFC", text or "").casefold()


def lexicon_food_candidates(text: str) -> tuple[str, ...]:
    """Detect food names in a user turn without a structured food database."""
    haystack = f" {_diacritic_key(text)} "
    found: list[str] = []
    for term in FOOD_LEXICON_ORDERED:
        needle = f" {_diacritic_key(term)} "
        if needle in haystack:
            found.append(term)
    return _maximal_candidates({_diacritic_key(term): term for term in found})


LLM_REWRITE_FALLBACK_REASONS = frozenset(
    {
        "unresolved_food_reference",
        "no_explicit_context",
        "context_already_present",
    }
)
MAX_LLM_REWRITE_CHARS = 400


def build_retrieval_query(
    question: str,
    history: Sequence[Any] = (),
    *,
    known_foods: Sequence[str] = (),
    llm_rewriter: Callable[[str, Sequence[Any]], str | None] | None = None,
) -> RetrievalQuery:
    """Deterministic rewrite first; a controlled LLM tier only as a fallback.

    The LLM tier runs after the safety-preserving deterministic rules, never
    invents a condition, keeps the original question when the rewrite is
    unusable, and is skipped entirely for independent questions.
    """
    result = _deterministic_retrieval_query(
        question, history, known_foods=known_foods
    )
    if not result.rewritten:
        generic = _generic_follow_up_query(question, history, result.reason)
        if generic is not None:
            result = generic
    if (
        llm_rewriter is None
        or result.rewritten
        or result.reason not in LLM_REWRITE_FALLBACK_REASONS
        or not (history or ())
    ):
        return result
    # The LLM tier only sees the filtered user context; the raw history is for
    # the deterministic generic-follow-up fallback above.
    llm_history = history_for_question(
        question, history, known_foods=known_foods
    )
    try:
        rewritten = llm_rewriter(question, llm_history)
    except Exception:
        return result
    rewritten = (rewritten or "").strip()
    if not rewritten or len(rewritten) > MAX_LLM_REWRITE_CHARS:
        return result
    if normalize_lookup_text(rewritten) == normalize_lookup_text(question):
        return result
    return RetrievalQuery(rewritten, True, "llm_rewrite")


def _deterministic_retrieval_query(
    question: str,
    history: Sequence[Any] = (),
    *,
    known_foods: Sequence[str] = (),
) -> RetrievalQuery:
    """Build a standalone semantic-search query for a follow-up question.

    Only the latest relevant user turn is considered. The clause around
    explicitly stated health or dietary context is copied verbatim, so
    subject attribution ("Bố tôi...") stays intact. Negated or uncertain
    statements, independent questions, and ambiguous references keep the
    original question unchanged.
    """
    original = question.strip()
    if not original:
        return RetrievalQuery(question, False, "blank_question")
    if contains_marker(original, SELF_CONTAINED_HEALTH_CONTEXT_MARKERS):
        return RetrievalQuery(question, False, "question_has_explicit_context")

    food_reference = has_contextual_food_reference(original)
    referenced_foods: tuple[str, ...] | None = None
    if food_reference:
        recent_history = list(history or ())[-MAX_CONTEXT_MESSAGES:]
        latest_user_turn = _latest_user_turn(recent_history)
        if latest_user_turn is None:
            return RetrievalQuery(question, False, "no_relevant_history")
        referenced_foods = _food_candidates(
            latest_user_turn, tuple(known_foods or ())
        ) or lexicon_food_candidates(latest_user_turn)
        if not referenced_foods:
            return RetrievalQuery(
                question, False, "unresolved_food_reference"
            )
        if len(referenced_foods) > 1:
            return RetrievalQuery(
                question, False, "ambiguous_food_reference"
            )

    effective_foods = tuple(known_foods or ()) or _history_food_terms(history)
    relevant_history = history_for_question(
        original, history, known_foods=effective_foods
    )
    if not relevant_history:
        return RetrievalQuery(question, False, "no_relevant_history")

    latest_user_turn = _latest_user_turn(relevant_history)
    if latest_user_turn is None:
        return RetrievalQuery(question, False, "no_user_context")

    if is_diet_thread_follow_up(original):
        context_turns = user_contents(relevant_history)
        if not context_turns or not _context_clauses(context_turns[0]):
            return RetrievalQuery(question, False, "no_explicit_context")
        if any(len(turn) > MAX_CONTEXT_CLAUSE_CHARS for turn in context_turns):
            return RetrievalQuery(question, False, "context_too_long")
        if len(context_turns) > MAX_POLICY_USER_TURNS:
            context_turns = context_turns[-MAX_POLICY_USER_TURNS:]
        contextual_query = ". ".join((*context_turns, original))
        return RetrievalQuery(contextual_query, True, "diet_thread_context")

    if is_restriction_follow_up(original):
        context_clauses = _context_clauses(
            " ".join(user_contents(relevant_history))
        )
        if len(context_clauses) > 1:
            return RetrievalQuery(question, False, "ambiguous_context")
        context_clause = context_clauses[0] if context_clauses else None
        parts = [
            part
            for part in (context_clause, latest_user_turn, original)
            if part
        ]
        contextual_query = ". ".join(parts)
        if context_clause and len(context_clause) > MAX_CONTEXT_CLAUSE_CHARS:
            return RetrievalQuery(question, False, "context_too_long")
        return RetrievalQuery(
            contextual_query, True, "chained_topic_context"
        )

    base_query = original
    food_resolved = False
    short_food_follow_up = is_short_food_follow_up(original)
    if food_reference or short_food_follow_up:
        food_names = tuple(known_foods or ())
        candidates = (
            referenced_foods
            or _food_candidates(latest_user_turn, food_names)
            or lexicon_food_candidates(latest_user_turn)
        )
        if not candidates:
            return RetrievalQuery(question, False, "unresolved_food_reference")
        if len(candidates) > 1:
            return RetrievalQuery(question, False, "ambiguous_food_reference")
        # Resolve only inside the user's turn. Assistant messages must never
        # supply the food subject.
        resolved = (
            f"{candidates[0]} {original}"
            if short_food_follow_up
            else resolve_contextual_query(
                original,
                ({"role": "user", "content": latest_user_turn},),
                known_foods=candidates,
            )
        )
        if resolved == original:
            return RetrievalQuery(question, False, "unresolved_food_reference")
        base_query = resolved
        food_resolved = True

    context_clauses = _context_clauses(latest_user_turn)
    if len(context_clauses) > 1:
        # Do not pick one of several separately stated subjects.
        return RetrievalQuery(question, False, "ambiguous_context")
    context_clause = context_clauses[0] if context_clauses else None
    if context_clause is None and not food_resolved:
        return RetrievalQuery(question, False, "no_explicit_context")

    normalized_base = normalize_lookup_text(base_query)
    parts: list[str] = []
    if (
        context_clause is not None
        and normalize_lookup_text(context_clause) not in normalized_base
    ):
        parts.append(context_clause)
    if not parts:
        if not food_resolved:
            return RetrievalQuery(question, False, "context_already_present")
        return RetrievalQuery(base_query, True, "food_reference")

    prefix = ". ".join(parts)
    if len(prefix) > MAX_CONTEXT_CLAUSE_CHARS:
        return RetrievalQuery(question, False, "context_too_long")
    reason = (
        "condition_and_food_context"
        if food_resolved
        else "condition_context"
    )
    return RetrievalQuery(f"{prefix}. {base_query}".strip(), True, reason)


GENERIC_FOLLOW_UP_PREFIXES = (
    "vay ",
    "the con ",
    "con ",
    "nhu vay ",
    "loai nao ",
    "loai do ",
    "mon do ",
    "cai do ",
    "thuc pham do ",
)
# ``con`` also means "child", so a personal subject must not become a follow-up.
KIN_SUBJECT_TOKENS = frozenset(
    {"toi", "em", "chau", "minh", "ban", "ong", "ba", "bo", "me", "anh", "chi"}
)
# Only a previous topic *question* may be chained. Personal statements, negated or
# uncertain conditions, and non-question turns never supply generic context.
GENERIC_FOLLOW_UP_BLOCK_TOKENS = frozenset(
    {"bi", "mac", "khong", "chang", "chua"}
)
# Personal pronouns are matched on the accented text: stripping diacritics would
# turn "tới" (to) into "tôi" (I).
PERSONAL_PRONOUNS = (
    "tôi", "mình", "em", "cháu", "bạn", "ông", "bà", "bố", "mẹ", "anh",
    "chị", "chồng", "vợ",
)
GENERIC_FOLLOW_UP_REASONS = frozenset(
    {
        "no_relevant_history",
        "no_explicit_context",
        "no_user_context",
        "context_already_present",
        "unresolved_food_reference",
    }
)
MAX_GENERIC_FOLLOW_UP_CHARS = 400


def _generic_follow_up_query(
    question: str, history: Sequence[Any], reason: str
) -> RetrievalQuery | None:
    """Attach the previous user turn to an otherwise unresolvable follow-up.

    Only the user's own previous wording is copied. Assistant messages are
    never read, no condition is inferred, and unrelated questions (no follow-up
    cue) keep their original text.
    """
    if reason not in GENERIC_FOLLOW_UP_REASONS:
        return None
    original = question.strip()
    normalized = f" {normalize_lookup_text(original)} "
    if not any(normalized.startswith(f" {prefix}") for prefix in GENERIC_FOLLOW_UP_PREFIXES):
        return None
    if normalized.startswith(" con "):
        following = normalized.split()[1:2]
        if following and following[0] in KIN_SUBJECT_TOKENS:
            return None
    previous_turns = user_contents(list(history or ()))
    if not previous_turns:
        return None
    previous = previous_turns[-1].strip()
    if not previous or not previous.endswith("?"):
        return None
    if normalize_lookup_text(previous) == normalize_lookup_text(original):
        return None
    if GENERIC_FOLLOW_UP_BLOCK_TOKENS & set(normalize_lookup_text(previous).split()):
        return None
    padded_previous = f" {previous.casefold()} "
    if any(f" {pronoun} " in padded_previous for pronoun in PERSONAL_PRONOUNS):
        return None
    combined = f"{previous}. {original}"
    if len(combined) > MAX_GENERIC_FOLLOW_UP_CHARS:
        return None
    return RetrievalQuery(combined, True, "generic_follow_up_context")


def _latest_user_turn(history: Sequence[Any]) -> str | None:
    contents = user_contents(history)
    return contents[-1] if contents else None


def _food_candidates(
    text: str, known_foods: Sequence[str]
) -> tuple[str, ...]:
    normalized_text = f" {normalize_lookup_text(text)} "
    candidates: dict[str, str] = {}
    for food in known_foods or ():
        if not isinstance(food, str):
            continue
        normalized_food = normalize_lookup_text(food)
        if normalized_food and f" {normalized_food} " in normalized_text:
            candidates.setdefault(normalized_food, food.strip())
    for code in FOOD_CODE_PATTERN.findall(text):
        candidates.setdefault(code.casefold(), code)
    return _maximal_candidates(candidates)


def _history_food_terms(history: Sequence[Any]) -> tuple[str, ...]:
    """Collect lexicon food names mentioned in user turns (PDF-only runtime)."""
    terms: list[str] = []
    for content in user_contents(history):
        for term in lexicon_food_candidates(content):
            if term not in terms:
                terms.append(term)
    return tuple(terms)


def _maximal_candidates(candidates: dict[str, str]) -> tuple[str, ...]:
    """Drop shorter names contained in a longer matched name."""
    ordered = sorted(
        candidates.items(), key=lambda item: len(item[0]), reverse=True
    )
    maximal: list[tuple[str, str]] = []
    for normalized, display in ordered:
        padded = f" {normalized} "
        if any(padded in f" {other} " for other, _ in maximal):
            continue
        maximal.append((normalized, display))
    return tuple(display for _, display in maximal)


def _context_clauses(text: str) -> tuple[str, ...]:
    """Return unique clauses with explicit health or dietary context."""
    tokens = _normalized_tokens(text)
    if not tokens:
        return ()
    values = [token[0] for token in tokens]
    clauses: dict[str, str] = {}
    for markers in CONTEXT_MARKER_GROUPS:
        for marker in markers:
            marker_tokens = marker.split()
            if not marker_tokens:
                continue
            width = len(marker_tokens)
            for index in range(len(values) - width + 1):
                if values[index : index + width] != marker_tokens:
                    continue
                if _is_negated_or_uncertain(values, index, width):
                    continue
                start = _clause_start(text, tokens[index][1])
                end = _clause_end(text, tokens[index + width - 1][2])
                clause_text = _clean_clause(text[start:end])
                normalized_clause = normalize_lookup_text(clause_text)
                if normalized_clause and normalized_clause not in clauses:
                    clauses[normalized_clause] = clause_text
    return tuple(clauses.values())


def _normalized_tokens(text: str) -> list[tuple[str, int, int]]:
    """Map each normalized token back to its source character span."""
    tokens: list[tuple[str, int, int]] = []
    for match in _TOKEN_PATTERN.finditer(text):
        for part in normalize_lookup_text(match.group(0)).split():
            tokens.append((part, match.start(), match.end()))
    return tokens


def _clause_start(text: str, position: int) -> int:
    start = 0
    for match in _CLAUSE_BOUNDARY_PATTERN.finditer(text, 0, position):
        start = match.end()
    return start


def _clause_end(text: str, position: int) -> int:
    match = _CLAUSE_BOUNDARY_PATTERN.search(text, position)
    return match.start() if match else len(text)


def _clean_clause(value: str) -> str:
    return value.strip().strip(" \t\r\n.,;:!?…()[]{}\"'")


def _is_negated_or_uncertain(
    tokens: list[str], index: int, width: int
) -> bool:
    preceding = tokens[max(0, index - NEGATION_WINDOW) : index]
    if any(token in NEGATION_TOKENS for token in preceding):
        return True
    if _contains_phrase(preceding, ("co", "phai")):
        return True

    uncertainty_window = tokens[max(0, index - UNCERTAINTY_WINDOW) : index]
    if any(token in UNCERTAINTY_TOKENS for token in uncertainty_window):
        return True
    return any(
        _contains_phrase(uncertainty_window, phrase)
        for phrase in UNCERTAINTY_PHRASES
    )


def _contains_phrase(tokens: Sequence[str], phrase: tuple[str, ...]) -> bool:
    width = len(phrase)
    if width == 0 or width > len(tokens):
        return False
    return any(
        tuple(tokens[index : index + width]) == phrase
        for index in range(len(tokens) - width + 1)
    )
