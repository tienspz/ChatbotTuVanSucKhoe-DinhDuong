"""Regression tests for the answer-dataset fact extractor.

The previous extractor took the first value+unit anywhere on the gold page.
That turned unrelated numbers into "expected facts" (for example ``30 %`` for a
free-sugars question) and made answer-level evaluation impossible to satisfy.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = PROJECT_ROOT / "scripts/data/rebuild_answer_datasets.py"
_SPEC = importlib.util.spec_from_file_location("rebuild_answer_datasets", SCRIPT_PATH)
assert _SPEC and _SPEC.loader
rebuild = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(rebuild)


def test_fact_from_keywords_accepts_percent_words() -> None:
    fact = rebuild.fact_from_keywords(
        ["Limit intake of free sugars to less than 10 percent of total energy intake"]
    )

    assert fact == "10 %"


def test_fact_from_keywords_keeps_metric_units() -> None:
    assert rebuild.fact_from_keywords(["400g of fruits and vegetables"]) == "400 g"
    assert rebuild.fact_from_keywords(["salt intake to less than 5 g/day"]) == "5 g"


def test_fact_from_chunk_uses_the_sentence_with_the_keyword() -> None:
    text = (
        "Total fat should be less than 30 % of energy intake. "
        "Limit intake of free sugars to less than 10 percent of total energy intake."
    )

    fact = rebuild.fact_from_chunk(text, ["Limit intake of free sugars"])

    assert fact == "10 %"


def test_fact_from_chunk_does_not_cross_a_sentence_boundary() -> None:
    text = "BMI of 22 kg/m2 is the reference. The predictive equations of Henry (2005) were used."

    fact = rebuild.fact_from_chunk(text, ["Henry (2005)"])

    assert fact is None


def test_fact_from_chunk_rejects_one_word_keywords() -> None:
    text = "Dietary protein quality is scored with DIAAS; values can be above 100%."

    assert rebuild.fact_from_chunk(text, ["protein"]) is None


def test_fact_from_chunk_does_not_invent_a_fact_for_absent_keyword() -> None:
    text = "Values above 100% should not be truncated when calculating DIAAS."

    assert rebuild.fact_from_chunk(text, ["folate"]) is None
