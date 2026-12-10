"""Phase 4.9.1 controlled benchmark; never overwrites Phase 4.9 artifacts."""

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from scripts.eval.evaluate_gemini import DATASET_PATH, run_focused  # noqa: E402
from app.core.config import Settings  # noqa: E402

OUTPUT = PROJECT_ROOT / "artifacts/eval_results/phase491_gemini_generation_benchmark.json"
FULL = PROJECT_ROOT / "artifacts/eval_results/phase491_gemini_answer_results.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    arguments = parser.parse_args()
    settings = Settings(llm_provider="gemini", gemini_model="gemini-3.1-flash-lite",
                        llm_temperature=0, llm_max_output_tokens=768)
    result = run_focused(settings, arguments.output, phase491=True)
    print(json.dumps({"status": result["status"], "summary": result["summary"],
                      "provider_summary": result.get("provider_summary"),
                      "selected": result["selected"]}, ensure_ascii=False, indent=2))
    if result["status"] != "complete":
        return 2
    if result["selected"]:
        from scripts.eval.evaluate_answers import DEFAULT_MANIFEST_PATH, run_answer_evaluation
        os.environ.update(LLM_PROVIDER="gemini", GEMINI_MODEL=settings.gemini_model,
                          LLM_TEMPERATURE="0", LLM_MAX_OUTPUT_TOKENS="768")
        try:
            full = run_answer_evaluation(DATASET_PATH, DEFAULT_MANIFEST_PATH, FULL)
        except RuntimeError as error:
            print(f"Full evaluation stopped safely: {error}", file=sys.stderr)
            return 2
        print(json.dumps(full["metrics"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
