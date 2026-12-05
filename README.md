# P14 | Graph Knowledge Builder

## Run it with Docker Compose
```bash
cp .env.example .env
# Edit .env: set P14_API_KEY and POSTGRES_PASSWORD (openssl rand -hex 32 for each). Keep it local.
docker compose up --build -d
open http://127.0.0.1:5214          # UI (nginx), proxies /api to the API
docker compose ps                   # db, api, ui and tracing should be healthy or running
```
Paste a sample document in **Ingest Lab**, then open **Graph View** and click a node to see its provenance.
Tests: `docker compose --profile test run --rm tests` and `docker compose --profile test run --rm ui-tests`.

> **Verification status:** Docker Compose was **not run** for this build because the Docker engine did not
> respond. The services were verified natively instead (see `docs/verification.md`). Treat the Compose path as
> untested until someone runs it.

## Screenshots
| | |
|---|---|
| ![Ingest Lab, connected](docs/screenshots/01-ingest-lab-connected.png) | ![Ingestion stages](docs/screenshots/02-ingest-run-stages.png) |
| Ingest Lab: connected workspace and metrics | Seven pipeline stages, each with its own status and timing |
| ![Documents](docs/screenshots/03-documents.png) | ![Graph with provenance](docs/screenshots/04-graph-provenance.png) |
| Documents with redacted chunk previews | Force-layout graph; clicking a node shows grounded provenance |
| ![Node search](docs/screenshots/05-node-search.png) | ![About with infographics](docs/screenshots/06-about-infographics.png) |
| Semantic node search over pgvector | Knowledge Base infographics for the pipeline, graph model and layout |
| ![Code explained](docs/screenshots/07-code-explained.png) | ![API explorer](docs/screenshots/08-api-explorer.png) |
| Code Explained: allowlisted live source | API Explorer: operations from the running OpenAPI spec |
| ![Check my understanding](docs/screenshots/09-check-my-understanding.png) | ![Mobile](docs/screenshots/10-mobile.png) |
| Check My Understanding, 4 tracks of 7 questions | Phone width: no horizontal scroll |

## What it does
1. **Ingest:** `POST /api/v1/documents` (or multipart upload) runs load, redact, chunk, extract, validate, embed and
   store. Identical content is a no-op (`200`, outcome `unchanged`).
2. **Extract:** a fixture lexicon extractor (offline, default) or an Azure OpenAI chat extractor (`MODEL_PROVIDER=azure`)
   proposes entities and relations. The validator keeps only items whose evidence is quoted from the chunk.
3. **Store:** one transaction writes the document, chunks, nodes, edges and provenance. Node embeddings live in
   pgvector with an HNSW index. Counts are recomputed from provenance.
4. **Read:** overview subgraph, node and edge provenance, document retraction, and semantic node search. Every read
   is filtered by tenant and clearance.

## Architecture
See `docs/architecture.md` for the components, data model, run lifecycle and failure semantics, and
`docs/ADR/` for the decisions. In short: FastAPI + Pydantic v2 + SQLAlchemy 2 (asyncpg) + PostgreSQL 16 with pgvector;
React 19 + Vite UI with an inline SVG force layout, served by nginx.

```
UI (nginx :8080 -> host 127.0.0.1:5214) --/api--> API (FastAPI :8000) --> PostgreSQL + pgvector
                                                    |--> extractor/embedder adapter (fixture | Azure OpenAI)
                                                    |--> OpenTelemetry spans (Jaeger on 127.0.0.1:16714)
```

## Run locally without Docker (what was verified here)
Requires Python 3.11+, Node 22+, PostgreSQL 16 or 18 with the `vector` extension.
```bash
# 1. Database
psql -c "CREATE DATABASE p14; CREATE DATABASE p14_test;"     # then CREATE EXTENSION vector in each
# 2. API (port 8214 in this project's plan)
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -e ".[test]"
export DATABASE_URL=postgresql+asyncpg://USER@127.0.0.1:5432/p14
export AUTH_KEYS='{"<P14_API_KEY>":{"tenant_id":"learning-lab","caller_id":"local-engineer","role":"steward"}}'
export MODEL_PROVIDER=fixture FAULT_INJECTION_ENABLED=true
uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8214
# 3. UI (port 5214), proxied to the API
cd ../frontend && npm ci && P14_API_TARGET=http://127.0.0.1:8214 node node_modules/vite/bin/vite.js --port 5214
```

## Tests
| Suite | Command | Result (this build) |
|---|---|---|
| Backend unit, integration (pgvector), API, adversarial | `TEST_DATABASE_URL=postgresql+asyncpg://USER@127.0.0.1:5432/p14_test pytest -q` in `backend/` | 99 passed |
| Frontend type check | `node node_modules/typescript/bin/tsc --noEmit` | passed |
| Frontend unit (quiz, layout, graph canvas, logic) | `npm test` (Vitest) | 23 passed |
| Frontend production build | `npm run build` | passed |
| End-to-end and screenshots | `P14_API_KEY=... node node_modules/@playwright/test/cli.js test` | 8 passed |

The workspace path contains a colon, which breaks Vitest's jsdom suites and the Vite dev server here. Vitest was run from
a colon-free copy of `frontend/`. Each requirement maps to a test in `docs/verification.md`.

## Security
- Authentication: `X-API-Key` maps to tenant, caller and role through `AUTH_KEYS`. Tenant never comes from the body
  or from model output.
- Roles: `reader` (search and browse, clearance internal), `contributor` (ingest up to confidential), `steward`
  (ingest and retract up to restricted, metrics).
- Untrusted content: documents and model output are validated; prompts wrap the chunk as data.
- Personal data: e-mail, SSN, phone and Luhn-valid card numbers are redacted before any model call or storage.
- Secrets: `.env` is git-ignored. Only placeholders live in `.env.example`.
- Threat model: `security/threat-model.md`. Observability and audit: `observability/README.md`.

## Troubleshooting
| Symptom | Likely cause and fix |
|---|---|
| `401 AUTHENTICATION_REQUIRED` | The key is wrong or `AUTH_KEYS` was not set. Use `P14_API_KEY` from `.env`. |
| `403 ROLE_REQUIRED` | A reader key attempted to ingest or retract. Use a contributor or steward key. |
| `403 IDENTITY_MISMATCH` | `tenant_id` or `caller_id` in the body does not match the key. |
| `422 BUDGET_EXCEEDED` | The document has more than `MAX_CHUNKS` (40) chunks. Split it. |
| `422 FAULT_INJECTION_DISABLED` | A `simulate` value was sent while `FAULT_INJECTION_ENABLED` is false. |
| `429 CAPACITY_EXHAUSTED` | More than `MAX_CONCURRENT_RUNS` (4) runs are active. Retry with backoff. |
| `503 DATABASE_UNAVAILABLE` | The write failed before COMMIT, so nothing was stored. Check the database and retry. |
| `504 DEPENDENCY_TIMEOUT` / `DEADLINE_EXCEEDED` | The model or deadline expired. Nothing was stored. Retry after recovery. |
| `202` with `unknown_outcome` | COMMIT was sent but not confirmed. Re-submit the same content; the run reconciles. |
| Graph view empty | The graph shows only nodes at or below your clearance. Check the key's role. |
| Vitest jsdom errors in a path with `:` | Run the frontend tests from a copy under a path without a colon. |

## Known limitations and deferred controls
- Docker Compose was not run in this verification; see the status note at the top.
- Live Azure OpenAI was not called. The fixture extractor is a lexicon, not a language model, so extraction quality
  with a model is unmeasured.
- Runs are synchronous with a deadline. There is no asynchronous queue or cancellation endpoint (ADR 0003).
- Single replica. No per-tenant rate limit, key rotation, SSO, or tamper-evident audit log.
- No entity resolution beyond canonical names, no coreference, no document version diffing, no graph export.
- Retraction removes orphans but does not downgrade sensitivity of nodes that remain (conservative by design).
- Azure Bicep is a skeleton, not compiled or deployed.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
Browser scenarios are not part of this project's baseline CI gate.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p14
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
