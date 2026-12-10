"""Optional live HTTP-contract smoke through ASGI TestClient, not a quality eval."""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def main() -> int:
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            reconfigure = getattr(stream, "reconfigure", None)
            if reconfigure is not None:
                reconfigure(encoding="utf-8", errors="replace")
    settings = Settings()
    dataset = json.loads((PROJECT_ROOT / "eval/answer_questions.json").read_text(encoding="utf-8-sig"))
    selected = {"ans-nut-01", "ans-bmi-01", "ans-rag-01", "ans-rag-05", "ans-unknown-01"}
    results = []
    with TestClient(create_app(settings)) as client:
        for question in dataset["questions"]:
            if question["id"] not in selected:
                continue
            response = client.post("/api/chat", json={"message": question["question"]})
            data = response.json()
            result = {
                "id": question["id"], "question": question["question"],
                "status": response.status_code, "route": data.get("route"),
                "expected_route": question["expected_route"], "provider": data.get("provider"),
                "latency_ms": data.get("response_time_ms"), "source_count": len(data.get("sources", [])),
                "answer": data.get("answer"), "error": data.get("detail"),
            }
            results.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)
    output = PROJECT_ROOT / "artifacts/eval_results/phase5_api_smoke_results.json"
    output.write_text(json.dumps({"transport": "in_process_ASGI_TestClient_not_live_TCP",
                                  "formal_quality_evaluation": False, "cases": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if len(results) == 5 and all(r["status"] == 200 for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
