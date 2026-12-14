"""P7 pre-run check: is local Ollama answering, and at what generation speed?

The P7 plan requires a speed check before every measured answer run. Ollama
reports its own timings in the response, so tokens per second is a measured
value, not an estimate. Nothing is written except the ``--out`` artifact.

Usage (from the project root, with local Ollama running):

    .\\.venv\\Scripts\\python.exe scripts/eval/p7_ollama_speed.py \\
        --model qwen3:4b-instruct \\
        --out artifacts/eval_results/p7_ollama_speed_run1.json
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

MIN_TOKENS_PER_SECOND = 3.0
PROMPT = "Trả lời đúng một câu: hạn chế muối dưới bao nhiêu gam mỗi ngày?"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3:4b-instruct")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    record: dict = {
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "base_url": base,
        "model": args.model,
        "minimum_tokens_per_second": MIN_TOKENS_PER_SECOND,
    }
    try:
        with httpx.Client(timeout=180.0) as client:
            tags = client.get(f"{base}/api/tags")
            tags.raise_for_status()
            record["installed_models"] = sorted(
                name
                for item in tags.json().get("models", [])
                for name in (item.get("name"), item.get("model"))
                if name
            )
            response = client.post(
                f"{base}/api/generate",
                json={
                    "model": args.model,
                    "prompt": PROMPT,
                    "stream": False,
                    "options": {"temperature": 0, "num_predict": 64},
                },
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        record["ok"] = False
        record["error"] = f"{type(exc).__name__}: {exc}"
        print(json.dumps(record, ensure_ascii=False, indent=1))
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(
                json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return 2

    eval_count = int(payload.get("eval_count") or 0)
    eval_duration_ns = int(payload.get("eval_duration") or 0)
    tokens_per_second = (
        eval_count / (eval_duration_ns / 1_000_000_000)
        if eval_count and eval_duration_ns
        else None
    )
    record.update(
        {
            "ok": bool(tokens_per_second and tokens_per_second >= MIN_TOKENS_PER_SECOND),
            "answer_head": (payload.get("response") or "")[:200],
            "eval_count": eval_count,
            "eval_duration_ns": eval_duration_ns,
            "tokens_per_second": (
                round(tokens_per_second, 3) if tokens_per_second else None
            ),
            "total_duration_ns": int(payload.get("total_duration") or 0),
            "load_duration_ns": int(payload.get("load_duration") or 0),
        }
    )
    print(json.dumps(record, ensure_ascii=False, indent=1))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"wrote {args.out}")
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
