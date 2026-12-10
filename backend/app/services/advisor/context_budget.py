"""Deterministic evidence budgeting for the RAG prompt.

Prefill cost and (for hosted models) prompt tokens grow with every retrieved
chunk. This keeps the ranked evidence inside ``MAX_CONTEXT_TOKENS`` so the
configured budget is actually enforced instead of being a dead setting.
Evidence order and the citation numbering built from it are preserved.
"""

from __future__ import annotations

from collections.abc import Iterable
from math import ceil

from app.services.advisor.models import EvidenceItem


# Conservative for mixed Vietnamese/English evidence: real tokenizers emit
# roughly one token per 2-4 characters for this corpus.
CHARS_PER_TOKEN = 3


def estimate_tokens(text: str) -> int:
    """Estimate prompt tokens without shipping a model-specific tokenizer."""
    return ceil(len(text) / CHARS_PER_TOKEN)


def budget_evidence(
    evidence: Iterable[EvidenceItem],
    *,
    max_tokens: int,
) -> tuple[EvidenceItem, ...]:
    """Keep ranked evidence within the context budget.

    The highest-ranked item is always kept, even when it alone exceeds the
    budget, so a citation is never lost to truncation.
    """
    if max_tokens <= 0:
        raise ValueError("max_tokens must be greater than zero")

    selected: list[EvidenceItem] = []
    used_tokens = 0
    for item in evidence:
        cost = estimate_tokens(item.content)
        if selected and used_tokens + cost > max_tokens:
            continue
        selected.append(item)
        used_tokens += cost
        if used_tokens >= max_tokens:
            break
    return tuple(selected)
