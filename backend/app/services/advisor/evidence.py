from collections.abc import Iterable
import re
from typing import Any

from app.services.advisor.models import EvidenceItem, EvidenceType, SourceCitation
from app.services.structured.models import StructuredSourceMetadata
from app.services.vector_store.models import VectorSearchResult


_SOURCE_MARKER = re.compile(r"\[Nguồn\s+(\d+)\]", re.IGNORECASE)


def _page_range(page_start: int | None, page_end: int | None) -> str:
    """Render ``trang=X-Y`` while staying compatible with single-page evidence."""
    if page_start is None:
        return "không có"
    if page_end is None or page_end == page_start:
        return str(page_start)
    return f"{page_start}-{page_end}"


def from_structured_result(
    *,
    data: dict[str, Any],
    sources: tuple[StructuredSourceMetadata, ...],
    evidence_type: EvidenceType,
) -> tuple[EvidenceItem, ...]:
    content = _format_structured_fields(data)
    if not sources:
        return (
            EvidenceItem(
                content=content,
                evidence_type=evidence_type,
                structured_fields=data,
            ),
        )
    return tuple(
        EvidenceItem(
            content=content,
            evidence_type=evidence_type,
            document_id=source.document_id,
            title=source.title,
            source_url=source.source_url,
            provenance_type=source.provenance_type,
            publisher=source.publisher,
            audience=source.audience,
            region=source.region,
            version=source.version,
            effective_date=source.effective_date,
            structured_fields=data,
        )
        for source in sources
    )


def from_vector_results(
    results: Iterable[VectorSearchResult],
) -> tuple[EvidenceItem, ...]:
    evidence: list[EvidenceItem] = []
    for result in results:
        metadata = result.metadata
        evidence.append(
            EvidenceItem(
                content=result.text,
                evidence_type=EvidenceType.RAG_CHUNK,
                document_id=_optional_text(metadata.get("document_id")),
                title=_optional_text(
                    metadata.get("title") or metadata.get("document_name")
                ),
                page_number=_optional_int(metadata.get("page_number")),
                page_end=_optional_int(metadata.get("page_end")),
                source_url=_optional_text(metadata.get("source_url")),
                provenance_type=_optional_text(metadata.get("provenance_type")),
                publisher=_optional_text(metadata.get("publisher")),
                issuer=_optional_text(metadata.get("issuer")),
                year=_optional_text(metadata.get("year")),
                audience=_optional_text(metadata.get("audience")),
                region=_optional_text(metadata.get("region")),
                version=_optional_text(metadata.get("version")),
                effective_date=_optional_text(metadata.get("effective_date")),
                relevance_score=result.relevance_score,
                rerank_score=_optional_float(metadata.get("rerank_score")),
            )
        )
    return tuple(evidence)


def citations_from_evidence(
    evidence: Iterable[EvidenceItem],
) -> tuple[SourceCitation, ...]:
    citations: list[SourceCitation] = []
    for group in evidence_groups_by_source(evidence):
        item = group[0]
        citation = SourceCitation(
            document_id=item.document_id,
            title=item.title,
            page_number=item.page_number,
            page_end=item.page_end,
            source_url=item.source_url,
            provenance_type=item.provenance_type,
            publisher=item.publisher,
            issuer=item.issuer,
            year=item.year,
            audience=item.audience,
            region=item.region,
            version=item.version,
            effective_date=item.effective_date,
        )
        citations.append(citation)
    return tuple(citations)


def evidence_groups_by_source(
    evidence: Iterable[EvidenceItem],
) -> tuple[tuple[EvidenceItem, ...], ...]:
    groups: list[list[EvidenceItem]] = []
    group_indexes: dict[tuple[object, ...], int] = {}
    for item in evidence:
        identity = _source_identity(item)
        index = group_indexes.get(identity)
        if index is None:
            group_indexes[identity] = len(groups)
            groups.append([item])
        else:
            groups[index].append(item)
    return tuple(tuple(group) for group in groups)


def align_answer_citations(
    answer: str, evidence: Iterable[EvidenceItem]
) -> tuple[str, tuple[SourceCitation, ...]]:
    """Keep only sources cited by the answer and renumber them in display order."""
    all_citations = citations_from_evidence(evidence)
    source_numbers: list[int] = []
    for match in _SOURCE_MARKER.finditer(answer):
        number = int(match.group(1))
        if number not in source_numbers:
            source_numbers.append(number)
    if not source_numbers:
        return answer, ()
    renumber = {old: new for new, old in enumerate(source_numbers, start=1)}

    def replace_marker(match: re.Match[str]) -> str:
        old_number = int(match.group(1))
        new_number = renumber.get(old_number)
        return match.group(0) if new_number is None else f"[Nguồn {new_number}]"

    aligned_answer = _SOURCE_MARKER.sub(replace_marker, answer)
    return aligned_answer, tuple(
        all_citations[number - 1]
        for number in source_numbers
        if 1 <= number <= len(all_citations)
    )


def format_evidence_context(evidence: Iterable[EvidenceItem]) -> str:
    blocks: list[str] = []
    items = tuple(evidence)
    source_numbers = {
        _source_identity(group[0]): index
        for index, group in enumerate(evidence_groups_by_source(items), start=1)
    }
    for item in items:
        identity = _source_identity(item)
        source_number = source_numbers[identity]
        metadata = [
            f"loại={item.evidence_type.value}",
            f"document_id={item.document_id or 'không có'}",
            f"tiêu đề={item.title or 'không có'}",
            f"trang={_page_range(item.page_number, item.page_end)}",
            f"nhà xuất bản={item.publisher or 'không có'}",
            f"tổ chức phát hành={item.issuer or item.publisher or 'không có'}",
            f"năm={item.year or 'không có'}",
            f"đối tượng={item.audience or 'không có'}",
            f"khu vực={item.region or 'không có'}",
            f"provenance={item.provenance_type or 'không xác định'}",
            f"phiên bản={item.version or 'không có'}",
            f"ngày hiệu lực={item.effective_date or 'không có'}",
        ]
        blocks.append(
            f"[Nguồn {source_number}]\nMetadata: {'; '.join(metadata)}\nNội dung:\n{item.content}"
        )
    return "\n\n".join(blocks)


def _format_structured_fields(data: dict[str, Any]) -> str:
    return "\n".join(f"{key}: {value}" for key, value in data.items())


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_float(value: object) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _optional_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _source_identity(item: EvidenceItem) -> tuple[object, ...]:
    return (
        item.document_id,
        item.title,
        item.page_number,
        item.source_url,
        item.version,
    )
