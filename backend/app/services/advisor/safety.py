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
MEDICAL_ADVICE_PATTERNS = (
    "chan doan",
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
    "benh gi",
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
        return SafetyDecision(True, "allowed")


def _contains_phrase(normalized: str, phrases: tuple[str, ...]) -> bool:
    padded = f" {normalized} "
    return any(f" {phrase} " in padded for phrase in phrases)
