"""Cross-check evaluation datasets against the indexed PDF corpus.

Verifies, without loading any model or contacting a provider, that every
answerable question points at a real ``doc_id`` from ``documents.jsonl`` and a
page that actually contains the expected keyword inside ``chunks.jsonl``.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.services.evaluation.answers import load_answer_evaluation_dataset  # noqa: E402
from app.services.evaluation.retrieval import (  # noqa: E402
    load_retrieval_evaluation_dataset,
)

PROCESSED = PROJECT_ROOT / "artifacts/vector_store/processed"
RETRIEVAL_SPLITS = (
    PROJECT_ROOT / "eval/retrieval_questions_dev.json",
    PROJECT_ROOT / "eval/retrieval_questions.json",
)
ANSWER_SETS = (
    PROJECT_ROOT / "eval/answer_questions.json",
    PROJECT_ROOT / "eval/e2e_demo_questions.json",
)


def _normalize(text: str) -> str:
    return re.sub(
        r"\s+", " ", unicodedata.normalize("NFKC", text)
    ).casefold().strip()


def _load_corpus() -> tuple[dict[str, list[dict]], set[str]]:
    chunks: dict[str, list[dict]] = {}
    for line in (PROCESSED / "chunks.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        chunks.setdefault(row["doc_id"], []).append(row)
    documents = {
        json.loads(line)["doc_id"]
        for line in (PROCESSED / "documents.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    return chunks, documents


def _page_text(chunks: list[dict], page: int) -> str:
    return _normalize(
        " ".join(
            chunk["text"]
            for chunk in chunks
            if int(chunk["page_start"]) <= page <= int(chunk["page_end"])
        )
    )


def validate() -> list[str]:
    chunks, documents = _load_corpus()
    problems: list[str] = []
    seen_ids: set[str] = set()
    seen_questions: set[str] = set()

    for path in RETRIEVAL_SPLITS:
        dataset = load_retrieval_evaluation_dataset(path)
        for question in dataset.questions:
            if question.id in seen_ids:
                problems.append(f"duplicate question id {question.id}")
            seen_ids.add(question.id)
            key = _normalize(question.question)
            if key in seen_questions:
                problems.append(f"duplicate question text {question.id}")
            seen_questions.add(key)
            if not question.answerable:
                if question.expected_document is not None:
                    problems.append(f"{question.id}: unanswerable question names a document")
                continue
            if question.expected_document not in documents:
                problems.append(f"{question.id}: unknown doc_id {question.expected_document}")
                continue
            doc_chunks = chunks.get(question.expected_document, [])
            page_ok = any(
                int(chunk["page_start"]) <= question.expected_page <= int(chunk["page_end"])
                for chunk in doc_chunks
            )
            if not page_ok:
                problems.append(f"{question.id}: page {question.expected_page} not in document")
            accepted_pairs = question.accepted_pairs or [
                (question.expected_document, question.expected_page)
            ]
            accepted_text = _normalize(
                " ".join(
                    _page_text(chunks.get(doc_id, []), page)
                    for doc_id, page in accepted_pairs
                )
            )
            for keyword in question.expected_keywords:
                if _normalize(keyword) not in accepted_text:
                    problems.append(f"{question.id}: keyword not found: {keyword!r}")

    for path in ANSWER_SETS:
        dataset = load_answer_evaluation_dataset(path)
        for question in dataset.questions:
            if not question.answerable:
                continue
            if question.expected_source_document not in documents:
                problems.append(
                    f"{question.id}: answer expected_source_document unknown"
                )
                continue
            if question.expected_page is None:
                problems.append(f"{question.id}: answer page is required")
                continue
            doc_chunks = chunks.get(question.expected_source_document, [])
            page_chunks = [
                chunk
                for chunk in doc_chunks
                if int(chunk["page_start"]) <= question.expected_page <= int(chunk["page_end"])
            ]
            if not page_chunks:
                problems.append(f"{question.id}: answer page not in document")
                continue
            page_text = _page_text(doc_chunks, question.expected_page)
            for expected_fact in question.expected_facts:
                candidates = expected_fact.acceptable_phrases or [expected_fact.fact]
                if not any(_normalize(candidate) in page_text for candidate in candidates):
                    problems.append(
                        f"{question.id}: expected fact not found on page "
                        f"{question.expected_page}: {expected_fact.fact!r}"
                    )
    return problems


def main() -> int:
    problems = validate()
    for problem in problems:
        print(f"FAIL: {problem}")
    if problems:
        print(f"{len(problems)} problem(s) found")
        return 1
    print("OK: evaluation datasets are grounded in documents.jsonl and chunks.jsonl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
