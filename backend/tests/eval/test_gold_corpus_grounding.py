from __future__ import annotations

import importlib.util
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
VALIDATOR_PATH = PROJECT_ROOT / "scripts" / "data" / "validate_eval_dataset.py"
SPEC = importlib.util.spec_from_file_location("validate_eval_dataset", VALIDATOR_PATH)
assert SPEC and SPEC.loader
validator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validator)


def test_gold_pages_and_facts_are_present_in_the_cited_chunks() -> None:
    assert validator.validate() == []
