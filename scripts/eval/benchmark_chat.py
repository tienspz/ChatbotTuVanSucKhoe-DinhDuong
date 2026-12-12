#!/usr/bin/env python3
"""HTTP benchmark for the chat API: per-route latency, caches and concurrency.

Run it against a running backend (127.0.0.1:8000 by default). Every metric is
wall-clock measured over real HTTP calls, so it captures the same path the
browser uses.

    python scripts/eval/benchmark_chat.py
    python scripts/eval/benchmark_chat.py --samples 5 --concurrency 3
    python scripts/eval/benchmark_chat.py --first-request   # run right after startup
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPORT = PROJECT_ROOT / "artifacts/reports/benchmark_chat.json"

STRUCTURED_QUESTION = "Người bị tiểu đường nên ăn bao nhiêu chất xơ mỗi ngày?"
BMI_QUESTION = "Người bị tăng huyết áp nên hạn chế muối như thế nào?"
RAG_QUESTION = "Chất xơ có vai trò gì đối với sức khỏe?"
REFUSAL_QUESTION = "Tôi bị đau ngực dữ dội và khó thở"


@dataclass
class Measurement:
    name: str
    latencies_ms: list[float] = field(default_factory=list)

    def add(self, value_ms: float) -> None:
        self.latencies_ms.append(value_ms)

    @property
    def p50(self) -> float:
        return statistics.median(self.latencies_ms) if self.latencies_ms else 0.0

    @property
    def p95(self) -> float:
        if not self.latencies_ms:
            return 0.0
        ordered = sorted(self.latencies_ms)
        index = min(len(ordered) - 1, max(0, round(0.95 * (len(ordered) - 1))))
        return ordered[index]

    @property
    def maximum(self) -> float:
        return max(self.latencies_ms) if self.latencies_ms else 0.0

    def as_dict(self) -> dict[str, object]:
        return {
            "samples": len(self.latencies_ms),
            "p50_ms": round(self.p50, 1),
            "p95_ms": round(self.p95, 1),
            "max_ms": round(self.maximum, 1),
            "all_ms": [round(value, 1) for value in self.latencies_ms],
        }


def _timed_get(client: httpx.Client, url: str) -> tuple[float, httpx.Response]:
    started = time.perf_counter()
    response = client.get(url)
    return (time.perf_counter() - started) * 1000, response


def _timed_chat(client: httpx.Client, question: str) -> tuple[float, dict]:
    started = time.perf_counter()
    response = client.post("/api/chat", json={"message": question})
    elapsed = (time.perf_counter() - started) * 1000
    response.raise_for_status()
    return elapsed, response.json()


def _measure(name: str, samples: int, action) -> Measurement:
    measurement = Measurement(name)
    for _ in range(samples):
        elapsed, _ = action()
        measurement.add(elapsed)
    return measurement


def run(
    base_url: str,
    samples: int,
    concurrency: int,
    first_request: bool,
    cache_ttl: float | None,
) -> dict:
    client = httpx.Client(base_url=base_url, timeout=300)
    measurements: list[Measurement] = []

    def warmup() -> None:
        _timed_get(client, "/health")
        for question in (STRUCTURED_QUESTION, RAG_QUESTION):
            client.post("/api/chat", json={"message": question})

    cold: dict[str, object] = {}
    if first_request:
        # Measure the very first chat call before any warm-up traffic.
        elapsed, payload = _timed_chat(client, RAG_QUESTION)
        cold["first_rag_ms"] = round(elapsed, 1)
        cold["route"] = payload.get("route")
    warmup()

    measurements.append(_measure("GET /api/models", samples, lambda: _timed_get(client, "/api/models")))
    measurements.append(
        _measure("GET /api/chat/suggestions", samples, lambda: _timed_get(client, "/api/chat/suggestions"))
    )

    cache: dict[str, object] = {}
    if cache_ttl is not None:
        # Let the TTL expire so the next call really pays for discovery.
        time.sleep(max(cache_ttl, 0) + 1)
        catalog_miss, _ = _timed_get(client, "/api/models")
        catalog_hit, _ = _timed_get(client, "/api/models")
        demo_hit, _ = _timed_get(client, "/api/chat/suggestions")
        cache = {
            "ttl_seconds": cache_ttl,
            "models_miss_ms": round(catalog_miss, 1),
            "models_hit_ms": round(catalog_hit, 1),
            # Demo questions use a file-signature cache, so only a file change or a
            # fresh process pays for the rebuild; only the hit is measured here.
            "demo_hit_ms": round(demo_hit, 1),
        }

    measurements.append(
        _measure(
            "POST /api/chat rag-numeric",
            samples,
            lambda: _timed_chat(client, STRUCTURED_QUESTION),
        )
    )
    measurements.append(
        _measure("POST /api/chat rag-guideline", samples, lambda: _timed_chat(client, BMI_QUESTION))
    )
    measurements.append(
        _measure("POST /api/chat refusal", samples, lambda: _timed_chat(client, REFUSAL_QUESTION))
    )
    measurements.append(
        _measure("POST /api/chat rag", samples, lambda: _timed_chat(client, RAG_QUESTION))
    )

    # Concurrency: the local generator serialises work, so measure the tail.
    def concurrent_wall(question: str, workers: int) -> float:
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(lambda _: _timed_chat(client, question), range(workers)))
        return (time.perf_counter() - started) * 1000

    concurrency_samples = []
    for _ in range(max(1, samples // 2)):
        concurrency_samples.append(
            round(concurrent_wall(STRUCTURED_QUESTION, concurrency), 1)
        )
    rag_concurrency = round(concurrent_wall(RAG_QUESTION, max(2, concurrency // 2)), 1)

    client.close()
    return {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "base_url": base_url,
        "samples": samples,
        "concurrency": concurrency,
        "cold_start": cold,
        "cache": cache,
        "measurements": [item.as_dict() for item in measurements],
        "measurement_names": [item.name for item in measurements],
        "concurrency_wall_ms": {
            f"{concurrency} parallel structured": concurrency_samples,
            f"{max(2, concurrency // 2)} parallel rag": rag_concurrency,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark the chat HTTP API.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument(
        "--first-request",
        action="store_true",
        help="Measure the first RAG request before any warm-up traffic (run after a fresh start).",
    )
    parser.add_argument(
        "--cache-check",
        action="store_true",
        help="Wait for the cache TTL to expire, then compare miss vs hit latency.",
    )
    parser.add_argument(
        "--cache-ttl",
        type=float,
        default=30.0,
        help="Cache TTL in seconds used by --cache-check (MODEL_CATALOG_CACHE_SECONDS).",
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    arguments = parser.parse_args()

    report = run(
        arguments.base_url,
        arguments.samples,
        arguments.concurrency,
        arguments.first_request,
        arguments.cache_ttl if arguments.cache_check else None,
    )
    arguments.report.parent.mkdir(parents=True, exist_ok=True)
    arguments.report.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    if report["cold_start"]:
        print(f"first RAG request (cold): {report['cold_start']['first_rag_ms']} ms")
    if report["cache"]:
        print(
            "cache miss -> hit: models {models_miss_ms} -> {models_hit_ms} ms; "
            "demo cached {demo_hit_ms} ms".format(**report["cache"])
        )
    print(f"{'endpoint':<28} {'samples':>7} {'p50 ms':>9} {'p95 ms':>9} {'max ms':>9}")
    for name, values in zip(report["measurement_names"], report["measurements"]):
        print(
            f"{name:<28} {values['samples']:>7} {values['p50_ms']:>9} "
            f"{values['p95_ms']:>9} {values['max_ms']:>9}"
        )
    print(f"concurrency: {report['concurrency_wall_ms']}")
    print(f"Saved: {arguments.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
