import re

from app.services.advisor.errors import (
    CitationValidationError,
    ConcreteValueValidationError,
    ResponseCleanlinessError,
)
from app.services.advisor.evidence import (
    citations_from_evidence,
    evidence_groups_by_source,
)
from app.services.advisor.models import EvidenceItem
from app.services.advisor.concrete_values import (
    extract_concrete_values,
    extract_value_unit_pairs,
)


CITATION_PATTERN = re.compile(r"\[Nguồn\s+(\d+)\]", re.IGNORECASE)
# A grouped label is not valid, but the model writes one often. Catch it first
# so the retry gets a clear instruction instead of a value error.
GROUPED_CITATION_PATTERN = re.compile(
    r"\[Nguồn\s+\d+(?:\s*[,;]\s*(?:Nguồn\s+)?\d+)+\]", re.IGNORECASE
)
# A label written right after the sentence-final period still cites that
# sentence: "... 5 g. [Nguồn 2] Tuy nhiên ..." cites Nguồn 2 for the 5 g.
LEADING_CITATION_PATTERN = re.compile(
    r"^\s*(?P<citations>(?:\[Nguồn\s+\d+\]\s*)+)", re.IGNORECASE
)
# Four-digit years (1900-2099). A number followed by a unit ("2000 mg") is a
# quantity, not a year, so it is left to the concrete-value check.
YEAR_PATTERN = re.compile(
    r"(?<![\w.,])(?:19|20)\d{2}(?!\d)"
    r"(?![\s-]*(?:mg|mcg|µg|ug|kg|kcal|kj|ml|g|l|%|iu)\b)",
    re.IGNORECASE,
)
ANSWER_SENTENCE_PATTERN = re.compile(r"(?<=[.!?])\s+|\n+")
LIST_PREFIX_PATTERN = re.compile(r"^\s*(?:[-*•]\s+|\d+[.)]\s*)")
UNSAFE_RESPONSE_MARKERS = (
    "<think>",
    "</think>",
    "first, i need",
    "let's analyze",
    "okay, let's",
    "let me check",
    "system prompt",
    "quy tắc bắt buộc:",
    "bạn là trợ lý tư vấn dinh dưỡng",
    "câu hỏi của người dùng:",
    "bằng chứng được cung cấp:",
    "evidence_context",
    "route_reason",
    "retrieval_scores",
    "document_id=",
    "metadata:",
    "provenance=",
)


def ensure_response_clean(answer: str) -> None:
    normalized = answer.casefold()
    if any(marker.casefold() in normalized for marker in UNSAFE_RESPONSE_MARKERS):
        raise ResponseCleanlinessError(
            "Mô hình ngôn ngữ trả về nội dung nội bộ không an toàn."
        )
    if "http://" in normalized or "https://" in normalized:
        raise ResponseCleanlinessError(
            "Mô hình ngôn ngữ tự tạo thông tin nguồn thay vì dùng nhãn nguồn."
        )


def validate_rag_answer(answer: str, evidence: tuple[EvidenceItem, ...]) -> None:
    """Validate final RAG text before deterministic source metadata is attached."""
    ensure_response_clean(answer)
    citations = citations_from_evidence(evidence)
    grouped = GROUPED_CITATION_PATTERN.search(answer)
    if grouped:
        raise CitationValidationError(
            "Nhãn nguồn không hợp lệ: "
            + grouped.group(0)
            + ". Mỗi nhãn chỉ chứa một số nguồn, viết riêng "
            "[Nguồn 1] [Nguồn 2]. Hãy sửa lại nhãn, không đổi nội dung."
        )
    references = [int(value) for value in CITATION_PATTERN.findall(answer)]
    if not references:
        raise CitationValidationError(
            "Câu trả lời RAG không chứa nhãn nguồn hợp lệ."
        )
    if any(reference < 1 or reference > len(citations) for reference in references):
        raise CitationValidationError(
            "Câu trả lời RAG tham chiếu nguồn không tồn tại."
        )
    for reference in references:
        source = citations[reference - 1]
        if not (source.document_id or source.title or source.source_url):
            raise CitationValidationError(
                "Câu trả lời RAG tham chiếu nguồn thiếu định danh."
            )
    years = unsupported_years(answer, evidence)
    if years:
        raise ConcreteValueValidationError(
            "Câu trả lời RAG nêu năm không có trong bằng chứng: "
            + ", ".join(years)
            + ". Hãy bỏ năm đó."
        )
    unlabeled = unlabeled_numeric_claims(answer)
    if unlabeled:
        # The retry prompt quotes this message, and the clearer wording makes
        # the model attach a label to the claim sentence.
        raise CitationValidationError(
            "Mỗi câu chứa số liệu phải có nhãn nguồn riêng. "
            "Giá trị thiếu nhãn: " + ", ".join(unlabeled) + "."
        )
    unsupported = unsupported_concrete_values(answer, evidence)
    if unsupported:
        supported_text = " ".join(item.content for item in evidence)
        supported_pairs = set(extract_value_unit_pairs(supported_text))
        invalid_pairs = tuple(
            f"{value} {unit}"
            for value, unit in extract_value_unit_pairs(answer)
            if (value, unit) not in supported_pairs
        )
        details = tuple(sorted(set(unsupported).union(invalid_pairs)))
        detail_text = f" Giá trị không được hỗ trợ: {', '.join(details)}." if details else ""
        raise ConcreteValueValidationError(
            "Câu trả lời RAG chứa giá trị cụ thể không có trong bằng chứng." + detail_text
        )
    mismatched_values = unsupported_cited_values(answer, evidence)
    if mismatched_values:
        raise CitationValidationError(
            "Câu trả lời gán giá trị cho nguồn không chứa giá trị đó: "
            + ", ".join(mismatched_values)
            + ". "
            + _value_source_hints(mismatched_values, evidence)
            + " Hãy gắn giá trị đó vào nhãn nguồn thật sự chứa nó, hoặc bỏ nó."
        )
    unit_mismatches = unsupported_value_units(answer, evidence)
    if unit_mismatches:
        raise ConcreteValueValidationError(
            "Câu trả lời RAG dùng sai đơn vị đo so với bằng chứng."
        )


def unsupported_value_units(
    answer: str, evidence: tuple[EvidenceItem, ...]
) -> tuple[str, ...]:
    """Detect pairs such as ``400 mg`` written where the source says ``400 mcg``."""
    supported_text = " ".join(item.content for item in evidence)
    supported_pairs = extract_value_unit_pairs(supported_text)
    supported_values = extract_concrete_values(supported_text)
    mismatches: list[str] = []
    for value, unit in sorted(extract_value_unit_pairs(CITATION_PATTERN.sub("", answer))):
        if (value, unit) in supported_pairs:
            continue
        same_value_other_unit = any(
            supported_value == value for supported_value, _ in supported_pairs
        )
        if same_value_other_unit or value in supported_values:
            mismatches.append(f"{value} {unit}")
    return tuple(mismatches)


def _value_source_hints(
    values: tuple[str, ...], evidence: tuple[EvidenceItem, ...]
) -> str:
    """Tell the model which source labels actually hold a rejected value.

    The text comes from the evidence only, so this guides the citation place
    without accepting a value the sources do not contain.
    """
    groups = evidence_groups_by_source(evidence)
    hints: list[str] = []
    for value in values:
        labels = [
            f"[Nguồn {index}]"
            for index, group in enumerate(groups, start=1)
            if value
            in extract_concrete_values(
                " ".join(item.content for item in group)
            )
        ]
        if labels:
            hints.append(f"{value} chỉ có trong {', '.join(labels)}")
        else:
            hints.append(f"{value} không có trong nguồn nào")
    return "; ".join(hints) + "."


def unlabeled_numeric_claims(answer: str) -> tuple[str, ...]:
    """Concrete values in a sentence that has no source label of its own."""
    missing: set[str] = set()
    for sentence in _sentences_with_citations(answer):
        if CITATION_PATTERN.search(sentence):
            continue
        claim = LIST_PREFIX_PATTERN.sub("", CITATION_PATTERN.sub("", sentence))
        missing.update(extract_concrete_values(claim))
    return tuple(sorted(missing))


def unsupported_years(
    answer: str, evidence: tuple[EvidenceItem, ...]
) -> tuple[str, ...]:
    """Years written in the answer that the evidence does not contain."""
    supported_text = " ".join(item.content for item in evidence)
    supported_years = set(YEAR_PATTERN.findall(supported_text))
    answer_years = YEAR_PATTERN.findall(CITATION_PATTERN.sub("", answer))
    return tuple(sorted({year for year in answer_years if year not in supported_years}))


def _sentences_with_citations(answer: str) -> list[str]:
    """Split an answer into claim sentences and keep each source label.

    A label may follow the sentence-final period. In that case the split puts
    the label at the start of the next part, so move those leading labels back
    onto the previous sentence before grouping.
    """
    sentences: list[str] = []
    for part in ANSWER_SENTENCE_PATTERN.split(answer):
        leading = LEADING_CITATION_PATTERN.match(part)
        if leading and sentences:
            sentences[-1] = f"{sentences[-1]} {leading.group('citations').strip()}"
            part = part[leading.end():]
            if not part.strip():
                continue
        markers_only = CITATION_PATTERN.sub("", part).strip(" \t\r\n.,;:!?-*•")
        if not markers_only and sentences:
            sentences[-1] = f"{sentences[-1]} {part}"
        else:
            sentences.append(part)
    return sentences


def unsupported_cited_values(
    answer: str, evidence: tuple[EvidenceItem, ...]
) -> tuple[str, ...]:
    """Find concrete values not supported by the source markers on their sentence."""
    source_groups = evidence_groups_by_source(evidence)
    sentences = _sentences_with_citations(answer)

    mismatches: set[str] = set()
    for sentence in sentences:
        references = {
            int(value) for value in CITATION_PATTERN.findall(sentence)
        }
        claim = CITATION_PATTERN.sub("", sentence)
        claim = LIST_PREFIX_PATTERN.sub("", claim)
        if not extract_concrete_values(claim):
            continue
        cited_evidence = tuple(
            item
            for reference in references
            if 1 <= reference <= len(source_groups)
            for item in source_groups[reference - 1]
        )
        if not references:
            mismatches.update(extract_concrete_values(claim))
        else:
            mismatches.update(unsupported_concrete_values(claim, cited_evidence))
    return tuple(sorted(mismatches))


def unsupported_concrete_values(
    answer: str, evidence: tuple[EvidenceItem, ...]
) -> tuple[str, ...]:
    answer_without_citations = CITATION_PATTERN.sub("", answer)
    supported_text = " ".join(item.content for item in evidence)
    supported_values = extract_concrete_values(supported_text)
    answer_values = extract_concrete_values(answer_without_citations)
    return tuple(
        sorted(
            value
            for value in answer_values
            if value not in supported_values
            and not (
                "/" in value
                and all(part in supported_values for part in value.split("/"))
            )
        )
    )
