# Verification

## Current isolated fixture Compose release

The 2026-12-06 working-tree campaign passed **99 backend, 24 frontend and 8
browser tests**, with zero skipped tests. Images, readiness, 14-path OpenAPI,
Swagger and owned-stack cleanup passed. The browser exercised document ingestion,
stored chunk previews, graph/node provenance, clearance-filtered search,
learning/source/API pages, seven-answer quiz grading and phone overflow.
Ten current README-linked captures are persisted.

The menu/icon crash is fixed with a component regression test. Missing browser
credentials fail explicitly, and captures use the CI-isolated output directory
or the documented default.
[Final report and redacted sibling logs](../../../quality/ci-checks/p14-browser-release/results.json).
Source SHA-256: `b9d37ddc62c3e973bb0ecaa3b2630e7468fa011bb27558ad5ba06d8d906aeb4c`.
Owned namespace: `ci-p14-9df4f18317b6`.
Repeat using the README's portable Compose CI command. Credentials are temporary
and example-based; the real `.env` and existing databases/volumes were not changed.
Live Azure, hosted CI, clean-checkout reproduction, collector query, broader
model-quality/load evaluation and independent acceptance remain unverified.

## Historical native verification

The remaining sections describe the original native run, not this campaign.

Status legend: **Verified** = run in this environment and passing. **Not verified** = not run here, with the reason.

## Environment used
- macOS (Darwin), Python 3.14 venv outside the workspace, Node 26, PostgreSQL 18.0 with pgvector 0.8.x on
  `127.0.0.1:55438` (native, not the Compose pgvector/pgvector:pg16 image).
- API on `127.0.0.1:8214`, UI on `127.0.0.1:5214` (preview build served through a colon-free copy of `frontend/`).
- Docker: `timeout 15 docker info` returned an error (exit 1) and did not show a healthy engine. Docker was not
  restarted. **`docker compose config`, `docker compose up --build -d` and the container health checks were not run.**

## Commands and results
| Check | Command | Result |
|---|---|---|
| Backend tests | `pytest -q` in `backend/` with `TEST_DATABASE_URL` set | 99 passed (unit 54, integration 37, adversarial 8) |
| Backend lint | `ruff check app tests` | passed |
| Frontend types | `tsc --noEmit` | passed |
| Frontend unit | `vitest run` from the colon-free copy | 23 passed in 4 files |
| Frontend build | `npm run build` | passed |
| End-to-end and screenshots | `playwright test` (Node CLI) against the running stack | 8 passed; 10 screenshots saved |
| Live readiness | `GET /health/ready` | `{"status":"ready"}` |
| Live smoke | paste ingestion, identical re-submission, graph read | 201, then 200 unchanged, nodes and edges returned |
| Load (declared workload) | `eval/bench.py`, 60 documents, concurrency 1 and 4, idempotent replay | see `eval/results.json` |
| OpenAPI export | `GET /openapi.json` saved to `api/openapi.json` | 14 paths |

## Acceptance criteria (PRD section 12)
| Criterion | Evidence | Status |
|---|---|---|
| Setup and execution from a clean checkout using documented commands | README run paths; native path followed here | **Partly verified**: native only. Compose not run. |
| API contracts and configuration are versioned | `/api/v1` prefix, `version` in OpenAPI, `api/openapi.json` export; `test_contracts.py` rejects extra fields | Verified |
| At least 10 positive, negative and boundary tests | e.g. `test_load_redact_chunk.py` (size boundary, unsupported names, NUL, encoding); `test_contracts.py` (purpose length 5 accepted, 4 rejected); `test_validate.py` (entity limit 50 accepted, 51st rejected); `test_chunk` boundaries | Verified (99 backend tests) |
| Authorisation and tenant isolation tests pass | `test_api.py::test_other_tenant_sees_nothing_and_cannot_delete_or_read_runs`, `test_identity_mismatch_and_reader_role_are_refused`, `test_reader_cannot_retract`, `test_same_idempotency_key_in_another_tenant_is_an_independent_run`; `test_adversarial.py::test_cross_tenant_node_probing_returns_not_found_not_data`, `test_reader_cannot_escalate...`; `test_pgvector.py::test_search_is_nearest_first_and_filtered...`, `test_retract_of_another_tenants_document_is_a_no_op` | Verified |
| Timeout, retry and unknown-outcome behaviour demonstrated | `test_pipeline.py` (transient retry, retry bound, deadline before write, lost COMMIT); `test_api.py` (transient 201 with retries, 504 with run_id and nothing stored, 202 unknown then 200 reconciled); live fault injection in the UI | Verified |
| Traces and operational metrics are queryable | `/metrics` (steward-only) live: `p14_ingestion_runs_total`, stage histograms, rejection counter; `test_metrics_are_steward_only...` | Metrics **verified**. Traces **not verified**: spans are emitted in code, but no Jaeger or OTLP collector was run. |
| README includes architecture, local run, test, security and troubleshooting | `README.md`, `docs/architecture.md`, `security/threat-model.md` | Verified (document review) |
| Known limitations and deferred controls documented | `README.md` section, `docs/architecture.md`, ADR 0003 | Verified (document review) |

## PRD functional requirements
| Requirement | Evidence |
|---|---|
| FR1 validated request with tenant, caller, purpose, correlation | `DocumentSubmission` and `Principal` (extra fields rejected); `request_id` and `X-Request-ID` |
| FR2 explicit, versioned contracts | OpenAPI export; `/api/v1` |
| FR3 validate all model or external proposals | `test_validate.py`; `test_adversarial.py` (forged relation, injected text, model-supplied tenant and classification) |
| FR4 deadlines, budgets, retries, cancellation | `test_pipeline.py` budget, retry, deadline tests. Cancellation is the deadline; no async cancel endpoint (deferred). |
| FR5 durable state for idempotency, recovery and audit | `ingestion_runs_v1`, `audit_events_v1`, `RunStore.reconcile` on startup |
| FR6 structured result with status, evidence and error codes | `RunView`, `ErrorResponse` with `run_id`, provenance endpoints |
| FR7 health, readiness and metrics | `/health/live`, `/health/ready`, `/metrics` |
| FR8 deterministic fixtures and replayable scenarios | `backend/tests/fixtures/` with golden files; `test_fixture_extractor.py::test_golden_regression...` |

## Security and adversarial tests
Covered in `test_adversarial.py` and `test_api.py`: prompt injection in document text, forged relations with fake
evidence, model output supplying tenant or classification, filename path tricks, NUL in entity names, cross-tenant node
probes, reader privilege escalation, and fault injection disabled by default.

## Not verified (specific list)
1. Docker Compose: `docker compose config`, `up --build -d`, container health checks, the `tests` and `ui-tests` profiles.
2. Live Azure OpenAI chat extraction and embeddings. Azure was not reachable; fixture mode was used throughout.
3. Azure Bicep (`az bicep build`) and any cloud deployment.
4. OpenTelemetry trace export to Jaeger or another collector.
5. Extraction quality with a live model (no recall or precision measured).
6. Load beyond concurrency 4 and any production capacity claim. Benchmarks are local and indicative.
7. Frontend tests in the colon-containing workspace path (Vitest was run from a colon-free copy instead).
