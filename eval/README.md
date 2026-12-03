# Evaluation

## Regression on a versioned scenario set
`backend/tests/fixtures/documents/` holds three sample documents and `backend/tests/fixtures/expected/` holds the
golden node and edge keys produced by the fixture extractor and validator. `tests/unit/test_fixture_extractor.py`
fails when extraction output drifts from the golden files. Update a golden file only with a reviewed change.

## Latency and throughput
`eval/bench.py` measures the ingestion path against a running API.

Declared workload: 60 distinct documents of about 700 characters each, fixture mode, one API process, one local
PostgreSQL 18 with pgvector on the same machine. Concurrency 1 and 4, then an identical re-submission (idempotent path).

Results are in `eval/results.json`. They were measured on a laptop with the database on the same host, so they show
relative behaviour only, not production capacity.

Before the deadlock fix, concurrency 4 produced 40 `DATABASE_UNAVAILABLE` failures from PostgreSQL deadlocks between
overlapping entity upserts. Upserts are now ordered and deadlocks are retried a bounded number of times; the
recorded run has no failures at concurrency 4.

Reproduce: `P14_API_KEY=... python eval/bench.py http://127.0.0.1:8214 > eval/results.json`.
The script sends new content on every run (a per-run nonce), so the numbers are not affected by earlier runs.

## Not evaluated
Extraction quality with a live model (no Azure calls were made), recall and precision of the fixture extractor beyond
its golden set, and load beyond concurrency 4.
