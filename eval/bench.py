"""Latency and throughput for the ingestion path under a declared workload.

Workload (declared, fixed): N distinct documents of about 700 characters each, fixture mode, concurrency 1 and 4,
then re-submission of the same documents to measure the idempotent (unchanged) path.

Usage (API running, key in the P14_API_KEY environment variable):
  P14_API_KEY=... python eval/bench.py http://127.0.0.1:8214 > eval/results.json
"""

import asyncio
import json
import os
import statistics
import sys
import time
import uuid

import httpx

TENANT = "learning-lab"
CALLER = "local-engineer"
SENTENCES = [
    "Northwind Logistics uses PostgreSQL for the Order Ledger.",
    "The Order Ledger depends on PostgreSQL and pgvector for search.",
    "Blue Harbor Tools owns the Warehouse Console.",
    "Maria Chen works for Northwind Logistics.",
    "Route Planner integrates with Customs Broker API for border paperwork.",
    "The Lyon Depot is part of Northwind Logistics.",
    "FastAPI serves the Knowledge Graph API.",
    "Data Retention Policy governs how long Provenance records are kept.",
]
N = 60
CONCURRENCY = (1, 4)
NONCE = uuid.uuid4().hex[:10]  # makes every measured batch new content, so nothing is a no-op


def document(index: int) -> dict:
    body = " ".join(SENTENCES[(index + offset) % len(SENTENCES)] for offset in range(12))
    return {
        "tenant_id": TENANT,
        "caller_id": CALLER,
        "purpose": "Benchmark ingestion latency",
        "classification": "internal",
        "filename": f"bench-{index:03d}.md",
        "text": f"Batch {NONCE} document {index}. {body}",
    }


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    position = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[position]


def summarise(latencies: list[float], wall: float, statuses: dict[str, int]) -> dict:
    return {
        "requests": len(latencies),
        "p50_ms": round(percentile(latencies, 0.50), 1),
        "p95_ms": round(percentile(latencies, 0.95), 1),
        "p99_ms": round(percentile(latencies, 0.99), 1),
        "mean_ms": round(statistics.fmean(latencies), 1),
        "throughput_rps": round(len(latencies) / wall, 2),
        "status_counts": statuses,
    }


async def run_batch(client: httpx.AsyncClient, payloads: list[dict], concurrency: int) -> dict:
    semaphore = asyncio.Semaphore(concurrency)
    latencies: list[float] = []
    statuses: dict[str, int] = {}

    async def one(payload: dict) -> None:
        async with semaphore:
            started = time.perf_counter()
            response = await client.post("/api/v1/documents", json=payload)
            latencies.append((time.perf_counter() - started) * 1000)
            statuses[str(response.status_code)] = statuses.get(str(response.status_code), 0) + 1

    started = time.perf_counter()
    await asyncio.gather(*(one(payload) for payload in payloads))
    return summarise(latencies, time.perf_counter() - started, statuses)


async def main(base_url: str) -> None:
    key = os.environ["P14_API_KEY"]
    async with httpx.AsyncClient(base_url=base_url, headers={"X-API-Key": key}, timeout=60) as client:
        results = {"workload": {"documents": N, "chars_per_document": "about 700", "mode": "fixture"}, "runs": {}}
        first_payloads: list[dict] = []
        for concurrency in CONCURRENCY:
            payloads = [
                {**document(i), "filename": f"bench-c{concurrency}-{i:03d}.md",
                 "text": document(i)["text"] + f" Concurrency {concurrency}."}
                for i in range(N)
            ]
            if not first_payloads:
                first_payloads = payloads
            results["runs"][f"new_content_concurrency_{concurrency}"] = await run_batch(client, payloads, concurrency)
        # Same bytes as the first batch: every request should take the idempotent, unchanged path.
        results["runs"]["unchanged_resubmission_concurrency_1"] = await run_batch(client, first_payloads, 1)
    json.dump(results, sys.stdout, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8214"))
