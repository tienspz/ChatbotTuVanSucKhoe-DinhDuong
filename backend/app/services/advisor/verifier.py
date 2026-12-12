"""Self-verification of a grounded draft answer against its evidence.

Layer 1 is deterministic (missing values, unit conversions, sentence support,
source contradictions). Layer 2 is an optional structured LLM check that can
only tighten the verdict: any provider/parse failure falls back to Layer 1.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from app.services.advisor.concrete_values import (
    extract_concrete_values,
    extract_value_unit_pairs,
)
from app.services.advisor.models import EvidenceItem
from app.services.advisor.validation import (
    CITATION_PATTERN,
    unsupported_concrete_values,
    unsupported_value_units,
)
from app.services.structured.normalization import normalize_lookup_text

logger = logging.getLogger(__name__)

MAX_VERIFICATION_RETRIES = 1
SUPPORT_OVERLAP_RATIO = 0.5
VERIFIER_PROMPT = """Bạn là bộ kiểm chứng câu trả lời y khoa. Cho trước bằng chứng và câu trả lời nháp.
Chỉ trả về JSON đúng schema:
{{"supported": true/false, "unsupported_claims": ["..."], "unit_mismatches": ["..."],
"contradiction_missed": true/false, "safety_violation": true/false, "fix_instruction": "..."}}
Quy tắc: mọi khẳng định, số liệu, đơn vị và liều lượng phải đúng như bằng chứng; nếu không, supported=false.
Bằng chứng:\n{evidence}\nCâu trả lời nháp:\n{answer}"""


@dataclass(frozen=True)
class SelfVerificationResult:
    supported: bool
    unsupported_claims: tuple[str, ...] = ()
    unit_mismatches: tuple[str, ...] = ()
    contradiction_missed: bool = False
    safety_violation: bool = False
    fix_instruction: str | None = None
    latency_ms: float = 0.0
    used_llm: bool = False
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def needs_fix(self) -> bool:
        return not self.supported


class AnswerSelfVerifier:
    """Deterministic verifier with an optional LLM verification layer."""

    def __init__(
        self,
        llm: Callable[[str], str] | None = None,
        *,
        max_retries: int = MAX_VERIFICATION_RETRIES,
    ) -> None:
        self._llm = llm
        self._max_retries = max_retries

    @property
    def max_retries(self) -> int:
        return self._max_retries

    def verify(
        self,
        answer: str,
        evidence: tuple[EvidenceItem, ...],
        *,
        question: str = "",
    ) -> SelfVerificationResult:
        started = time.perf_counter()
        deterministic = self._verify_deterministic(answer, evidence)
        latency_ms = (time.perf_counter() - started) * 1000
        used_llm = False
        if deterministic.supported and self._llm is not None:
            llm_result = self._verify_with_llm(answer, evidence, question)
            used_llm = True
            if llm_result is not None:
                latency_ms = (time.perf_counter() - started) * 1000
                logger.info(
                    "Self-verification finished (llm=%s, supported=%s, latency_ms=%.1f).",
                    used_llm,
                    llm_result.supported,
                    latency_ms,
                )
                return SelfVerificationResult(
                    supported=llm_result.supported,
                    unsupported_claims=llm_result.unsupported_claims,
                    unit_mismatches=llm_result.unit_mismatches,
                    contradiction_missed=llm_result.contradiction_missed,
                    safety_violation=llm_result.safety_violation,
                    fix_instruction=llm_result.fix_instruction,
                    latency_ms=round(latency_ms, 3),
                    used_llm=True,
                    detail=llm_result.detail,
                )
        latency_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "Self-verification finished (llm=%s, supported=%s, latency_ms=%.1f).",
            used_llm,
            deterministic.supported,
            latency_ms,
        )
        return SelfVerificationResult(
            supported=deterministic.supported,
            unsupported_claims=deterministic.unsupported_claims,
            unit_mismatches=deterministic.unit_mismatches,
            contradiction_missed=deterministic.contradiction_missed,
            safety_violation=deterministic.safety_violation,
            fix_instruction=deterministic.fix_instruction,
            latency_ms=round(latency_ms, 3),
            used_llm=False,
            detail=deterministic.detail,
        )

    def _verify_deterministic(
        self, answer: str, evidence: tuple[EvidenceItem, ...]
    ) -> SelfVerificationResult:
        unsupported = list(unsupported_concrete_values(answer, evidence))
        mismatched_units = list(unsupported_value_units(answer, evidence))
        unsupported_claims = [
            sentence
            for sentence in _sentences(answer)
            if extract_concrete_values(sentence)
            and not _sentence_supported(sentence, evidence)
        ]
        contradiction = _has_unflagged_contradiction(answer, evidence)
        supported = not (unsupported or mismatched_units or unsupported_claims)
        fix_instruction = None
        if not supported:
            parts = []
            if unsupported:
                parts.append(
                    "chỉ dùng các số liệu có trong bằng chứng: "
                    + ", ".join(unsupported)
                )
            if mismatched_units:
                parts.append(
                    "giữ nguyên đơn vị đo của bằng chứng: "
                    + ", ".join(mismatched_units)
                )
            if unsupported_claims:
                parts.append("bỏ khẳng định không có trong bằng chứng")
            if contradiction:
                parts.append("nêu rõ sự khác biệt giữa các nguồn")
            fix_instruction = "; ".join(parts)
        return SelfVerificationResult(
            supported=supported,
            unsupported_claims=tuple(unsupported_claims),
            unit_mismatches=tuple(mismatched_units),
            contradiction_missed=contradiction,
            fix_instruction=fix_instruction,
            detail={
                "unsupported_values": tuple(unsupported),
                "pair_count": len(extract_value_unit_pairs(answer)),
            },
        )

    def _verify_with_llm(
        self, answer: str, evidence: tuple[EvidenceItem, ...], question: str
    ) -> SelfVerificationResult | None:
        prompt = VERIFIER_PROMPT.format(
            evidence="\n\n".join(item.content for item in evidence)[:6000],
            answer=answer[:4000],
        )
        try:
            raw = self._llm(prompt) if self._llm is not None else ""
            payload = json.loads(_extract_json(raw))
        except Exception:
            return None
        if not isinstance(payload, dict) or "supported" not in payload:
            return None
        return SelfVerificationResult(
            supported=bool(payload.get("supported")),
            unsupported_claims=tuple(
                str(item) for item in payload.get("unsupported_claims") or ()
            ),
            unit_mismatches=tuple(
                str(item) for item in payload.get("unit_mismatches") or ()
            ),
            contradiction_missed=bool(payload.get("contradiction_missed")),
            safety_violation=bool(payload.get("safety_violation")),
            fix_instruction=(
                str(payload["fix_instruction"])
                if payload.get("fix_instruction")
                else None
            ),
            detail={"llm_verdict": payload},
        )


def _extract_json(text: str) -> str:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("no JSON object in verifier response")
    return text[start : end + 1]


def _sentences(answer: str) -> list[str]:
    without_citations = CITATION_PATTERN.sub("", answer)
    sentences = [
        sentence.strip()
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", without_citations)
        if sentence.strip()
    ]
    return [
        sentence
        for sentence in sentences
        if extract_concrete_values(sentence) or len(sentence.split()) >= 4
    ]


VIETNAMESE_HINT = re.compile(
    "[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]",
    re.IGNORECASE,
)


def _is_vietnamese(text: str) -> bool:
    sample = text[:400]
    letters = [character for character in sample if character.isalpha()]
    if not letters:
        return False
    return len(VIETNAMESE_HINT.findall(sample)) / len(letters) >= 0.02


def _sentence_supported(sentence: str, evidence: Sequence[EvidenceItem]) -> bool:
    if extract_concrete_values(sentence) and unsupported_concrete_values(
        sentence, tuple(evidence)
    ):
        return False
    tokens = _content_tokens(sentence)
    if not tokens:
        return True
    context = " ".join(item.content for item in evidence)
    # Lexical overlap is only meaningful inside one language; for cross-lingual
    # answers the numeric/unit checks above already guard the facts.
    if _is_vietnamese(sentence) != _is_vietnamese(context):
        return True
    context_tokens = _content_tokens(context)
    overlap = len(tokens & context_tokens) / len(tokens)
    return overlap >= SUPPORT_OVERLAP_RATIO


STOPWORDS = frozenset(
    "va la cua co cho voi nhung cac mot khi thi de trong tren ve tu nay do "
    "the a an of to in for and or is are be with on by as at that this".split()
)


def _content_tokens(text: str) -> set[str]:
    return {
        token
        for token in normalize_lookup_text(text).split()
        if len(token) > 2 and token not in STOPWORDS
    }


def _has_unflagged_contradiction(
    answer: str, evidence: Sequence[EvidenceItem]
) -> bool:
    """Flag answers whose numbers disagree with every supporting source."""
    answer_values = extract_concrete_values(answer)
    if not answer_values:
        return False
    evidence_values = extract_concrete_values(
        " ".join(item.content for item in evidence)
    )
    return bool(answer_values - evidence_values)
