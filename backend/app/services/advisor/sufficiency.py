import os
from dataclasses import dataclass

from app.services.advisor.models import EvidenceItem
from app.services.retrieval.query_expansion import retrieval_query_terms
from app.services.structured.normalization import normalize_lookup_text


STOP_WORDS = {
    "ai", "an", "bao", "biet", "cac", "cho", "co", "cua", "duoc", "gi",
    "la", "mot", "nao", "nen", "nhu", "nhung", "the", "thi", "toi", "trong",
    "uong", "va", "ve",
}
TEMPORAL_OR_PERSONAL_MARKERS = (
    "hom nay", "hien tai", "gan nhat", "nam nay", "cua toi",
    "tai khoan", "chieu mai",
)
CONDITION_ANCHORS = (
    ("gout",),
    (
        "suy than",
        "benh than",
        "than man",
        "chronic kidney",
        "kidney disease",
        "kidney failure",
        "renal failure",
    ),
)
SPECIFICITY_MARKERS = (
    ("giai doan cuoi", "end stage", "end-stage"),
)
# The cross-encoder logit is the only relevance score on a comparable scale.
# RRF scores are rank-fusion sums (about 0.016 per branch, at most ~0.07), so
# the old 0.72 cut-off made the semantic branch unreachable whenever the
# reranker ran. It stays as the fallback for a store without rerank scores.
MIN_RERANK_SUPPORT_SCORE = 0.0
MIN_SEMANTIC_SUPPORT_SCORE = 0.72


def reranker_threshold() -> float | None:
    """Return the calibrated abstention threshold.

    ``None`` disables the gate. Any real value is honoured, including a
    negative raw cross-encoder logit, so calibration can pick the best cut.
    """
    from app.rag.config import RERANKER_SCORE_THRESHOLD

    return RERANKER_SCORE_THRESHOLD


@dataclass(frozen=True)
class SufficiencyDecision:
    sufficient: bool
    reason: str


class BaselineEvidenceSufficiencyPolicy:
    """Conservative lexical baseline; it intentionally avoids score calibration."""

    def evaluate(
        self,
        question: str,
        evidence: tuple[EvidenceItem, ...],
        *,
        translated_question: str | None = None,
    ) -> SufficiencyDecision:
        if not evidence:
            return SufficiencyDecision(False, "no_retrieved_evidence")
        threshold = reranker_threshold()
        if threshold is not None and not any(
            item.rerank_score is not None and item.rerank_score >= threshold
            for item in evidence
        ):
            return SufficiencyDecision(False, "below_reranker_threshold")
        support_query = " ".join(
            part for part in (question, translated_question) if part
        )
        normalized_question = normalize_lookup_text(support_query)
        normalized_context = normalize_lookup_text(
            " ".join(item.content for item in evidence)
        )
        for aliases in CONDITION_ANCHORS:
            requested = next(
                (alias for alias in aliases if alias in normalized_question), None
            )
            if requested and not any(alias in normalized_context for alias in aliases):
                return SufficiencyDecision(
                    False, f"unsupported_condition:{requested}"
                )
        for markers in SPECIFICITY_MARKERS:
            requested = next(
                (marker for marker in markers if marker in normalized_question), None
            )
            if requested and not any(marker in normalized_context for marker in markers):
                return SufficiencyDecision(
                    False, f"unsupported_specificity:{requested}"
                )
        for marker in TEMPORAL_OR_PERSONAL_MARKERS:
            if marker in normalized_question and marker not in normalized_context:
                return SufficiencyDecision(False, f"unsupported_marker:{marker}")
        query_terms = (
            retrieval_query_terms(question)
            | (
                retrieval_query_terms(translated_question)
                if translated_question
                else set()
            )
        ) - STOP_WORDS
        if not query_terms:
            return SufficiencyDecision(False, "no_informative_query_terms")
        overlap = query_terms.intersection(normalized_context.split())
        minimum_overlap = 1 if len(query_terms) <= 3 else 2
        if len(overlap) >= minimum_overlap:
            return SufficiencyDecision(True, "expanded_lexical_support")
        rerank_scores = [
            item.rerank_score for item in evidence if item.rerank_score is not None
        ]
        if rerank_scores:
            if max(rerank_scores) >= MIN_RERANK_SUPPORT_SCORE:
                return SufficiencyDecision(True, "high_semantic_support")
        elif any(
            item.relevance_score is not None
            and item.relevance_score >= MIN_SEMANTIC_SUPPORT_SCORE
            for item in evidence
        ):
            return SufficiencyDecision(True, "high_semantic_support")
        return SufficiencyDecision(False, "insufficient_evidence_support")
