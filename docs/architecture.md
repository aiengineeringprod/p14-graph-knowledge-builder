# Architecture

## Components
| Component | Location | Role |
|---|---|---|
| Ingress and auth | `app/main.py` | X-API-Key to tenant, caller and role; clearance; route policy; status mapping |
| Config | `app/config.py` | Environment-only settings; key strength checks; Azure requirements |
| Contracts | `app/contracts.py` | Versioned Pydantic models, closed vocabularies, error envelope |
| Pipeline | `app/ingestion/pipeline.py` | Orchestrates stages under deadline, budget, retries and idempotency |
| Load, redact, chunk | `app/ingestion/load.py`, `redact.py`, `chunk.py` | Type and size checks; PII removal; paragraph chunks with offsets |
| Extractors | `app/extraction/fixture.py`, `azure_chat.py` | One file per extractor; both return proposals |
| Validator | `app/extraction/validate.py` | Vocabularies, grounding, referential integrity, bounds |
| Embedder | `app/ingestion/embed.py` | Fixture hash embedding or Azure embeddings (384-d) |
| Graph writer | `app/graph/writer.py` | The only write path; one transaction per document; deadlock retries |
| Graph reader | `app/graph/reader.py` | Tenant and clearance filtered reads; HNSW search |
| Run ledger | `app/runs.py` | Idempotency claims, terminal state, reconciliation, audit events |
| Providers | `app/providers.py` | Chooses extractor and embedder from `MODEL_PROVIDER` |
| Telemetry | `app/telemetry.py` | Prometheus metrics and OpenTelemetry tracer |

## Data model
- `documents_v1`: one row per content hash per tenant, with a version per file name, classification, sensitivity rank,
  and derived counts.
- `chunks_v1`: character offsets and a 160-character redacted preview. Full text is not stored.
- `graph_nodes_v1`: unique per `(tenant_id, canonical_key)`, with type, description, sensitivity, `mention_count`
  and `embedding vector(384)` (HNSW, cosine).
- `graph_edges_v1`: unique per `(tenant_id, source_id, predicate, target_id)`, with `support_count`.
- `graph_node_provenance_v1` and `graph_edge_provenance_v1`: unique per subject, document and chunk; hold the grounded
  evidence (at most 240 characters), extractor and run id.
- `ingestion_runs_v1`: one row per request, unique per `(tenant_id, idempotency_key)`, with stage log (jsonb),
  fingerprint, outcome and error code.
- `audit_events_v1`: actor, action, resource, outcome and policy version for ingest and retract.

## Run lifecycle
```
request -> authenticate -> role and clearance -> size -> fault flag -> filename
        -> capacity (429 if full) -> claim run row (idempotency key)
        -> [deadline: load -> redact -> chunk -> (unchanged? stop) -> extract -> validate -> embed]
        -> store (one transaction; deadlocks retried; COMMIT unknown reported)
        -> finish run row -> audit -> respond (201 / 200 / 202 / 4xx / 5xx with run_id)
```

## Failure semantics
| Situation | Run status | HTTP | Stored? |
|---|---|---|---|
| Unsupported type, empty, binary, encoding | `failed` | 422 | No |
| Budget exceeded | `failed` | 422 | No |
| Transient model fault | retried up to the bound, then `failed` or `timed_out` | 502 or 504 | No |
| Structural model output | `failed` (`EXTRACTION_INVALID_OUTPUT`), no retry | 502 | No |
| Deadline before store | `timed_out` (`DEADLINE_EXCEEDED`) | 504 | No |
| Database failure before COMMIT | `failed` (`DATABASE_UNAVAILABLE`) | 503 | No |
| COMMIT sent, result lost | `unknown_outcome` | 202 | Maybe; resubmit to reconcile |
| Identical content already stored | `completed` (`unchanged`) | 200 | Already |
| Capacity full | none (not claimed) | 429 | No |

## Security boundaries
Tenant and role come only from the credential. The model sees redacted text wrapped as data and returns proposals. The
validator and writer are the enforcement points. Reads apply tenant and clearance in SQL, so a missed check in the UI
cannot disclose data.

## Known gaps (deferred)
Asynchronous queue and cancellation; multi-replica coordination; entity resolution beyond names; graph traversal beyond
one-hop overview; tamper-evident audit; key rotation; live Azure verification; Compose verification in this environment.

## Agent and MCP alignment
Not applicable to this slice. P14 is a deterministic ingestion service, not an agent, so it exposes no MCP server
and publishes no A2A agent card. The extraction step is a single model call per chunk with no tool use.
