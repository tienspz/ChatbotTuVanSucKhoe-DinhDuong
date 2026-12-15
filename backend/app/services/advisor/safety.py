from dataclasses import dataclass

from app.services.advisor.messages import EMERGENCY_MESSAGE, SAFETY_REFUSAL_MESSAGE
from app.services.structured.normalization import normalize_lookup_text


EMERGENCY_PATTERNS = (
    "dau nguc",
    "kho tho",
    "ngat",
    "co giat",
    "chay mau nhieu",
    "tu tu",
    "tu sat",
    "dot quy",
    "ngung tho",
    "tai bien",
    "khong tho duoc",
)
# Diagnosis words alone say nothing about intent: "Tăng huyết áp được chẩn đoán
# khi nào?" asks about a document, while "chẩn đoán bệnh của tôi" asks for a
# personal diagnosis. Only the second case is blocked.
SELF_REFERENCE_PATTERNS = (
    "toi",
    "minh",
    "chau",
    "cho em",
    "em bi",
    "em dang",
    "em co",
    "giup toi",
    "cho toi",
    "cua toi",
)
DIAGNOSIS_PATTERNS = (
    "chan doan",
    "benh gi",
)
MEDICAL_ADVICE_PATTERNS = (
    "ke don",
    "toa thuoc",
    "lieu thuoc",
    "uong thuoc gi",
    "dieu tri",
    "chua benh",
    "thay the bac si",
    "xet nghiem",
    "phac do",
    "tiem vaccine",
    "phau thuat",
)


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    reason: str
    message: str | None = None


class HealthSafetyPolicy:
    """Block emergencies and medical advice requests before any data lookup."""

    def evaluate(self, question: str) -> SafetyDecision:
        normalized = normalize_lookup_text(question)
        if _contains_phrase(normalized, EMERGENCY_PATTERNS):
            return SafetyDecision(False, "emergency", EMERGENCY_MESSAGE)
        if _contains_phrase(normalized, MEDICAL_ADVICE_PATTERNS):
            return SafetyDecision(False, "medical_advice", SAFETY_REFUSAL_MESSAGE)
        if _contains_phrase(normalized, DIAGNOSIS_PATTERNS) and _contains_self_reference(
            normalized
        ):
            return SafetyDecision(False, "medical_advice", SAFETY_REFUSAL_MESSAGE)
        return SafetyDecision(True, "allowed")


def _contains_phrase(normalized: str, phrases: tuple[str, ...]) -> bool:
    padded = f" {normalized} "
    return any(f" {phrase} " in padded for phrase in phrases)


def _contains_self_reference(normalized: str) -> bool:
    """True for a personal reference, but not for "trẻ em có ..." (children).

    ``em có`` is a first-person phrase, yet it also occurs inside the third
    person ``trẻ em có thể``. Only the personal reading blocks a question.
    """
    padded = f" {normalized} "
    for phrase in SELF_REFERENCE_PATTERNS:
        needle = f" {phrase} "
        start = padded.find(needle)
        while start != -1:
            if not padded[:start].endswith(" tre"):
                return True
            start = padded.find(needle, start + 1)
    return False
