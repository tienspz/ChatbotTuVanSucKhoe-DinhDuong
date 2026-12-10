import pytest

from app.services.advisor.context_budget import budget_evidence, estimate_tokens
from app.services.advisor.models import EvidenceItem, EvidenceType


def _item(content: str) -> EvidenceItem:
    return EvidenceItem(
        content=content,
        evidence_type=EvidenceType.RAG_CHUNK,
        document_id="doc",
        title="Doc",
    )


def test_estimate_tokens_rounds_up() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("abc") == 1
    assert estimate_tokens("abcd") == 2


def test_evidence_within_budget_is_returned_unchanged() -> None:
    evidence = (_item("a" * 30), _item("b" * 30))

    assert budget_evidence(evidence, max_tokens=100) == evidence


def test_budget_drops_items_after_the_limit() -> None:
    evidence = (_item("a" * 300), _item("b" * 300), _item("c" * 300))

    kept = budget_evidence(evidence, max_tokens=150)

    assert kept == (evidence[0],)
    assert all(item is original for item, original in zip(kept, evidence))


def test_top_ranked_item_is_kept_even_when_it_exceeds_the_budget() -> None:
    oversized = _item("x" * 3000)

    assert budget_evidence((oversized,), max_tokens=10) == (oversized,)


def test_budget_rejects_non_positive_limits() -> None:
    with pytest.raises(ValueError):
        budget_evidence((), max_tokens=0)
