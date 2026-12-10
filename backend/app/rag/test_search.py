"""HARDCODED smoke test for the new vector store; edit QUESTION to try more."""

from __future__ import annotations

import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.rag.config import LOG_DIR  # noqa: E402
from app.rag.search import search  # noqa: E402

QUESTION = "Người bị tiểu đường nên ăn những loại thực phẩm nào và cần hạn chế gì?"
K = 5


def main() -> int:
    started = time.perf_counter()
    results = search(QUESTION, k=K)
    elapsed_ms = (time.perf_counter() - started) * 1000

    lines: list[str] = []
    lines.append("=" * 80)
    lines.append(f"QUESTION: {QUESTION}")
    lines.append(f"TOP_K: {K}")
    lines.append(f"QUERY_TIME_MS: {elapsed_ms:.1f}")
    lines.append(f"RESULTS: {len(results)}")
    for result in results:
        metadata = result["metadata"]
        lines.append("-" * 80)
        lines.append(
            f"rank={result['rank']} score={result['score']:.4f} "
            f"citation={result['citation']}"
        )
        lines.append(f"source_url={metadata.get('source_url', '')}")
        lines.append(f"topic={metadata.get('topic', '')} language={metadata.get('language', '')}")
        lines.append(f"text[:300]={result['text'][:300].replace(chr(10), ' ')}")

    topics = [str(item["metadata"].get("topic", "")) for item in results]
    languages = {str(item["metadata"].get("language", "")) for item in results}
    lines.append("-" * 80)
    diabetes = [topic for topic in topics if "diabetes" in topic.casefold()]
    if diabetes:
        lines.append(f"CHECK topic=diabetes in top-{K}: YES ({diabetes})")
    else:
        lines.append(f"CHECK topic=diabetes in top-{K}: WARNING - not found; topics={topics}")
    lines.append(f"CHECK languages in top-{K}: {sorted(languages)} (informational)")

    output = "\n".join(lines)
    print(output)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with (LOG_DIR / "search_test.log").open("a", encoding="utf-8") as handle:
        handle.write(f"\n[{datetime.now(timezone.utc).isoformat()}]\n{output}\n")
    return 0 if results else 1


if __name__ == "__main__":
    raise SystemExit(main())
