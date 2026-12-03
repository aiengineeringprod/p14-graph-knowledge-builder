# ADR 0003: Synchronous runs with a deadline, instead of a job queue

Status: accepted for this slice; revisit before production.

## Context
The PRD asks for deadlines, budgets, retries, cancellation and recovery. P11 uses an asynchronous job runner.
A queue adds a worker, a lease model and cancellation plumbing that this graph slice does not need to demonstrate
its rules.

## Decision
Run the pipeline inside the request, under one `asyncio` deadline covering load through embed. The store stage runs
outside that deadline and only if time remains, so a timeout cannot interrupt a COMMIT. Concurrency is bounded
(`MAX_CONCURRENT_RUNS`); excess submissions get 429 instead of queueing. Runs left `running` by a crash are marked
`failed` with `RUN_INTERRUPTED` at startup.

## Consequences
- Clients wait for the result. Long documents are limited by `MAX_CHUNKS` and the deadline.
- There is no asynchronous cancellation endpoint. Cancellation is the deadline. This is a documented gap.
- Idempotency keys make client retries safe across a lost response.
