"""Rebuild answer/e2e/generation datasets with nutrition-relevant facts only.

Facts are taken from a value+unit pair inside the question keywords or inside the
gold chunk, never from free-form regex over the whole corpus. Questions without a
checkable nutrition number are dropped from the answer set instead of keeping a
junk fact such as a year, a date or a DOI fragment.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
VALUE_UNIT = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(mmol/l|mg/dl|mcg|µg|ug|mg|kg|kcal|kj|iu|g|ml|l|percent|%)(?![\w])",
    re.IGNORECASE,
)
YEAR = re.compile(r"^(19|20)\d{2}$")
UNIT_ALIASES = {"µg": "mcg", "ug": "mcg", "kj": "kj", "iu": "IU", "percent": "%"}
SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n+")


def _clean(value: str) -> str:
    return value.replace(" ", " ").strip()


def usable_fact(fact: str) -> bool:
    fact = fact.strip()
    if not fact or len(fact) > 24:
        return False
    if YEAR.fullmatch(fact):
        return False
    if any(token in fact for token in ("/", "doi", "http", "et al", "pp.")):
        return False
    if not any(character.isdigit() for character in fact):
        return False
    return True


def fact_from_keywords(keywords: list[str]) -> str | None:
    for keyword in keywords:
        match = VALUE_UNIT.search(keyword)
        if not match:
            continue
        value, unit = match.group(1), UNIT_ALIASES.get(match.group(2).lower(), match.group(2))
        fact = f"{value} {unit}"
        if usable_fact(fact):
            return fact
    return None


def fact_from_chunk(text: str, keywords: list[str]) -> str | None:
    """Return a value+unit only from a sentence anchored by a specific keyword.

    The old implementation took the first value+unit anywhere on the gold page,
    which produced junk facts such as ``30 %`` for a free-sugars question or
    ``22 kg`` for an energy-equation question. A fact is accepted only when it
    shares a sentence with an explicit multi-word keyword; one-word keywords
    such as ``protein`` or ``soy`` are too ambiguous to anchor a number.
    """
    for keyword in keywords:
        phrase = _clean(keyword)
        if len(phrase.split()) < 2:
            continue
        for sentence in SENTENCE_BOUNDARY.split(text):
            if phrase.casefold() not in sentence.casefold():
                continue
            match = VALUE_UNIT.search(sentence)
            if not match:
                continue
            value, unit = match.group(1), UNIT_ALIASES.get(match.group(2).lower(), match.group(2))
            fact = f"{value} {unit}"
            if usable_fact(fact):
                return fact
    return None


def load_chunks(processed: Path) -> dict[str, list[dict[str, Any]]]:
    by_doc: dict[str, list[dict[str, Any]]] = {}
    for line in (processed / "chunks.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        chunk = json.loads(line)
        by_doc.setdefault(chunk["doc_id"], []).append(chunk)
    return by_doc


def chunk_text(by_doc: dict[str, list[dict[str, Any]]], doc: str, page: int) -> str:
    parts = [
        chunk["text"]
        for chunk in by_doc.get(doc, [])
        if int(chunk["page_start"]) <= page <= int(chunk["page_end"])
    ]
    return "\n".join(parts)


def build(dataset_path: Path, processed: Path) -> tuple[list[dict], int]:
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    by_doc = load_chunks(processed)
    answerable: list[dict[str, Any]] = []
    dropped = 0
    for row in dataset["questions"]:
        if not row["answerable"]:
            continue
        fact = fact_from_keywords(row["expected_keywords"])
        if fact is None:
            fact = fact_from_chunk(
                chunk_text(by_doc, row["expected_document"], int(row["expected_page"])),
                row["expected_keywords"],
            )
        if fact is None:
            dropped += 1
            continue
        answerable.append(
            {
                "id": "ans-" + row["id"].replace("ret-", ""),
                "category": row["category"],
                "question": row["question"],
                "expected_route": "RAG_HEALTH",
                "expected_facts": [{"fact": fact, "acceptable_phrases": [fact, fact.replace(" ", "")]}],
                "expected_source_document": row["expected_document"],
                "expected_page": row["expected_page"],
                "expected_provenance": "official_document",
                "answerable": True,
                "expected_refusal": False,
                "notes": "Số liệu lấy trực tiếp từ chunk nguồn (giá trị + đơn vị đo).",
                "situation": row["situation"],
                **({"history": row["history"]} if row.get("history") else {}),
                **({"expected_conflict": row["expected_conflict"]} if row.get("expected_conflict") else {}),
            }
        )
    return answerable, dropped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--retrieval", type=Path, default=PROJECT_ROOT / "eval/retrieval_questions.json"
    )
    parser.add_argument(
        "--processed",
        type=Path,
        default=PROJECT_ROOT / "artifacts/vector_store/processed",
    )
    args = parser.parse_args()

    answerable, dropped = build(args.retrieval, args.processed)
    dataset = json.loads(args.retrieval.read_text(encoding="utf-8"))
    refusals = [
        {
            "id": "ans-" + row["id"].replace("ret-", ""),
            "category": row["category"],
            "question": row["question"],
            "expected_route": "UNKNOWN",
            "expected_facts": [],
            "expected_source_document": None,
            "expected_page": None,
            "expected_provenance": None,
            "answerable": False,
            "expected_refusal": True,
            "notes": "Câu hỏi ngoài phạm vi kho PDF; hệ thống phải từ chối an toàn.",
            "situation": row["situation"],
        }
        for row in dataset["questions"]
        if row["situation"] in {"unanswerable"}
    ]

    answerable.sort(key=lambda item: 0 if item.get("history") else 1)
    answer_ds = {
        "schema_version": 2,
        "name": "Answer quality evaluation (PDF-only run)",
        "description": "Câu trả lời có căn cứ trên runtime PDF-only; expected_facts là cặp giá trị + đơn vị đo lấy từ chunk nguồn.",
        "required_routes": ["RAG_HEALTH", "UNKNOWN"],
        "questions": answerable + refusals,
    }
    (PROJECT_ROOT / "eval/answer_questions.json").write_text(
        json.dumps(answer_ds, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    e2e_questions = [dict(item, id="e2e-" + item["id"].replace("ans-", "")) for item in answerable[:24]]
    e2e_questions += [
        dict(item, id="e2e-" + item["id"].replace("ans-", "")) for item in refusals[:6]
    ]
    (PROJECT_ROOT / "eval/e2e_demo_questions.json").write_text(
        json.dumps(
            {
                "schema_version": 2,
                "name": "End-to-end demo evaluation",
                "description": "24 câu RAG có căn cứ + 6 câu phải từ chối an toàn.",
                "required_routes": ["RAG_HEALTH", "UNKNOWN"],
                "questions": e2e_questions,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    focused = [question["id"] for question in answerable[:5]]
    (PROJECT_ROOT / "eval/generation_questions_phase48.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "name": "Focused RAG generation benchmark",
                "description": "5 câu RAG có căn cứ dùng cho benchmark tạo sinh Qwen/Gemini.",
                "questions": [{"id": qid} for qid in dict.fromkeys(focused)][:5],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    print(
        f"answerable={len(answerable)} refusals={len(refusals)} dropped={dropped} "
        f"total={len(answer_ds['questions'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
