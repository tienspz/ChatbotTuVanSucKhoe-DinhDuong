"""Deterministic repair applied after generation and before citation display.

One fault is repaired here, and only this one: an answer that opens with a
refusal message (or a reworded "not enough information" sentence) and then
answers anyway. The graph only reaches finalisation after the sufficiency gate
passed, so such a lead is a generation habit, not a real abstention.

The repair is conservative: it needs a second sentence that carries a source
marker, and it leaves a gap stated for one narrow point untouched.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.services.advisor.evidence import evidence_groups_by_source
from app.services.advisor.models import EvidenceItem

from app.services.advisor.messages import REFUSAL_MESSAGES
from app.services.structured.normalization import normalize_lookup_text

_SOURCE_MARKER = re.compile(r"\[Nguồn\s+(\d+)\]", re.IGNORECASE)
_GROUPED_SOURCE_MARKER = re.compile(
    r"\[Nguồn\s+(?P<references>\d+(?:\s*[,;]\s*(?:Nguồn\s+)?\d+)+)\]",
    re.IGNORECASE,
)
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
_DENIAL_OPENING = re.compile(
    r"^(?:không|chưa)\b[^.!?]{0,140}?\b(?:đủ|đầy đủ)\b", re.IGNORECASE
)
_DENIAL_TOPICS = ("thông tin", "dữ liệu", "tài liệu", "căn cứ", "cơ sở")
_LEADING_CONNECTOR = re.compile(r"^(?:tuy nhiên|nhưng|song)\s*[,:]?[ \t]*", re.IGNORECASE)
_QUANTITY_INTENT = re.compile(
    r"\b(?:bao nhiêu|mức\s+(?:tối\s+đa|tối\s+thiểu|khuyến\s+nghị|nào)|"
    r"giới hạn|lượng\s+(?:tối\s+đa|tối\s+thiểu|bao\s+nhiêu)|"
    r"tối\s+đa|tối\s+thiểu|định lượng|định\s+mức|"
    r"how\s+much|how\s+many|what\s+(?:is\s+)?the\s+(?:limit|amount))\b",
    re.IGNORECASE,
)
_COMPARISON_INTENT = re.compile(
    r"\b(?:so\s+sánh|so\s+với|khác\s+nhau|compare|comparison|versus|vs\.?)\b",
    re.IGNORECASE,
)
_CHILD_FEEDING_FREQUENCY = re.compile(
    r"\b(?:may|bao\s+nhieu)\s+(?:bua|lan)\b",
    re.IGNORECASE,
)
_CHILD_CONTEXT = re.compile(r"\b(?:tre|be|em\s+be|con)\b", re.IGNORECASE)
_BREASTFED_CONTEXT = re.compile(r"\bbu\s+(?:sua\s+)?me\b", re.IGNORECASE)
_NOT_BREASTFED_CONTEXT = re.compile(
    r"\bkhong\s+(?:(?:duoc|the)\s+)?(?:bu|uong)\s+(?:sua\s+)?me\b",
    re.IGNORECASE,
)
_CANONICAL_RULES = (
    (
        ("muối", "muoi", "salt"),
        re.compile(
            r"(?<![\d.,])(?:less\s+than\s*5\s*g(?:/day)?|5\s*g(?:/day|\s*/\s*ngày)|"
            r"5\s*gam(?:\s*mỗi\s*ngày)?)(?!\d)",
            re.IGNORECASE,
        ),
        "Hãy hạn chế muối dưới 5 g/ngày",
    ),
    (
        ("natri", "sodium"),
        re.compile(
            r"(?=.*(?<![\d.,])2[.,]?000\s*mg)(?=.*\b5\s*(?:g|gam)\b)"
            r"(?=.*(?:natri|sodium))",
            re.IGNORECASE | re.DOTALL,
        ),
        "Hãy hạn chế natri dưới 2.000 mg/ngày (tương đương dưới 5 g muối/ngày)",
    ),
    (
        ("đường tự do", "duong tu do", "free sugar", "free sugars", "added sugar", "đường thêm", "duong them"),
        re.compile(
            r"(?<!\d)(?:less\s+than\s*10\s*(?:percent|%)|"
            r"dưới\s*10\s*(?:phần\s*trăm|percent|%))(?!\d)",
            re.IGNORECASE,
        ),
        "Hãy hạn chế đường tự do dưới 10% tổng năng lượng",
    ),
    (
        ("rau", "trái cây", "trai cay", "fruit", "fruits", "vegetable", "vegetables"),
        re.compile(r"(?<![\d.,])(?:at\s+least\s*400\s*g|400\s*g)(?!\d)", re.IGNORECASE),
        "Nên ăn ít nhất 400 g rau và trái cây mỗi ngày",
    ),
    (
        ("chất béo", "chat beo", "total fat", "fat intake"),
        re.compile(
            r"(?<!\d)(?:less\s+than\s*30\s*(?:%|percent)|"
            r"dưới\s*30\s*(?:%|phần\s*trăm))(?!\d)",
            re.IGNORECASE,
        ),
        "Hãy hạn chế chất béo dưới 30% tổng năng lượng",
    ),
    (
        ("carbohydrate", "carbohydrates", "tinh bot", "tinh bột", "chất bột đường", "chat bot duong"),
        re.compile(r"(?<!\d)45[\s\u2013-]+75\s*(?:%|percent|phần\s*trăm)(?!\d)", re.IGNORECASE),
        "Carbohydrate nên chiếm khoảng 45–75% tổng năng lượng mỗi ngày",
    ),
)


def normalize_grouped_citations(answer: str) -> str:
    """Split grouped source labels so each reference can be validated on its own."""

    def split_group(match: re.Match[str]) -> str:
        references = re.findall(r"\d+", match.group("references"))
        return " ".join(f"[Nguồn {reference}]" for reference in references)

    return _GROUPED_SOURCE_MARKER.sub(split_group, answer)


def extract_canonical_answer(
    question: str,
    evidence: Sequence[EvidenceItem],
) -> str | None:
    """Return a source-backed answer for canonical WHO facts that need no synthesis.

    This is intentionally limited to facts with an exact, unit-bearing phrase in
    the retrieved evidence. It never creates a value outside the evidence.
    """
    normalized_question = _normalize(question)
    if _COMPARISON_INTENT.search(normalized_question):
        return None

    child_feeding = _canonical_child_feeding_answer(question, evidence)
    if child_feeding is not None:
        return child_feeding

    if not _QUANTITY_INTENT.search(normalized_question):
        return None

    for position, group in enumerate(evidence_groups_by_source(evidence), start=1):
        group_content = "\n".join(item.content or "" for item in group)
        for triggers, value_pattern, template in _CANONICAL_RULES:
            if not any(trigger in normalized_question for trigger in triggers):
                continue
            if value_pattern.search(group_content):
                return f"{template} [Nguồn {position}]."
    return None


def _canonical_child_feeding_answer(
    question: str,
    evidence: Sequence[EvidenceItem],
) -> str | None:
    """Quote the official breastfed-infant meal-frequency bullet verbatim."""
    normalized_question = normalize_lookup_text(question)
    if (
        not _CHILD_FEEDING_FREQUENCY.search(normalized_question)
        or not _CHILD_CONTEXT.search(normalized_question)
        or not _BREASTFED_CONTEXT.search(normalized_question)
        or _NOT_BREASTFED_CONTEXT.search(normalized_question)
    ):
        return None

    age_band = _child_feeding_age_band(normalized_question)
    if age_band is None:
        return None

    band_pattern = re.escape(age_band).replace(r"\-", r"\s*[-–—]\s*")
    bullet_pattern = re.compile(
        rf"Trẻ\s+bú\s+mẹ\s+từ\s+{band_pattern}\s+tháng\s+tuổi\s*:"
        rf"\s*(.+?)(?=\n\s*-|\n\s*\n|$)",
        re.IGNORECASE | re.DOTALL,
    )
    for position, group in enumerate(evidence_groups_by_source(evidence), start=1):
        for item in group:
            match = bullet_pattern.search(item.content or "")
            if match is None:
                continue
            quoted = re.sub(r"\s+", " ", match.group(0)).strip().rstrip(" .;:")
            if "bữa" not in quoted.casefold():
                continue
            return f"{quoted} [Nguồn {position}]."
    return None


def _child_feeding_age_band(normalized_question: str) -> str | None:
    for start, end, band in ((12, 23, "12-23"), (9, 11, "9-11"), (6, 8, "6-8")):
        if re.search(
            rf"\b{start}\s+(?:(?:den|to)\s+)?{end}\s+thang\b",
            normalized_question,
        ):
            return band
    single_month = re.search(r"\b(\d{1,2})\s+thang\b", normalized_question)
    if single_month is None:
        return None
    month = int(single_month.group(1))
    if 6 <= month <= 8:
        return "6-8"
    if 9 <= month <= 11:
        return "9-11"
    if 12 <= month <= 23:
        return "12-23"
    return None

def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).casefold().strip()


def _is_sufficiency_denial(sentence: str) -> bool:
    """True for openings that deny the evidence is enough for the whole answer.

    A gap stated for one narrow point ("không có thông tin chi tiết về cơ chế")
    is not a refusal and is kept.
    """
    normalized = _normalize(sentence)
    if not _DENIAL_OPENING.match(normalized):
        return False
    return any(topic in normalized for topic in _DENIAL_TOPICS)


def strip_leading_refusal(
    answer: str, refusal_messages: Sequence[str] = ()
) -> str:
    """Drop an opening refusal sentence when the answer continues with content."""
    text = (answer or "").strip()
    if not text:
        return answer
    breaks = list(_SENTENCE_BREAK.finditer(text))
    if not breaks:
        return answer
    first = text[: breaks[0].start()]
    rest = text[breaks[0].end() :].strip()
    phrased_as_refusal = any(
        _normalize(message) and _normalize(message) in _normalize(first)
        for message in (*REFUSAL_MESSAGES, *refusal_messages)
    ) or _is_sufficiency_denial(first)
    if not phrased_as_refusal:
        return answer
    if len(rest) < 40 or not _SOURCE_MARKER.search(rest):
        return answer
    trimmed = _LEADING_CONNECTOR.sub("", rest)
    return trimmed[:1].upper() + trimmed[1:]


def repair_answer_citations(
    answer: str, refusal_messages: Sequence[str] = ()
) -> str:
    """Entry point for the post-generation repair."""
    return strip_leading_refusal(answer, refusal_messages)
