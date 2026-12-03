# Threat model (STRIDE) for the graph knowledge builder

Scope: the API, the ingestion pipeline, the model adapter calls, PostgreSQL with pgvector, and the UI served by nginx.

| Threat | Example in this system | Control in this build | Residual risk |
|---|---|---|---|
| Spoofing | A caller presents another tenant's document body | Tenant and caller come from the API key; body mismatch returns 403 `IDENTITY_MISMATCH` | Key leakage; keys live in `.env`, never committed |
| Tampering | A model proposes a relation with invented evidence | Grounding check; closed predicates; referential checks (`validate.py`) | A grounded but false claim from injected text can pass |
| Repudiation | A steward retracts a document and denies it | Audit rows in `audit_events_v1` for ingest and retract, with actor and policy version | Audit is in the same database; no tamper-evident log yet |
| Information disclosure | A reader infers a restricted entity from an edge | Edges visible only if edge and both endpoints are within clearance; 404 for probes | Aggregate counts in the overview could leak; not yet suppressed |
| Information disclosure | Personal data reaches a model or the database | Redaction (e-mail, SSN, phone, Luhn-valid card) before extraction and storage; PII kinds recorded, values not | Redaction is pattern-based; names and addresses are not detected |
| Denial of service | Very large or many runs | Size limit, chunk budget, deadline, bounded concurrency with 429 | Single replica; no per-tenant rate limit yet |
| Elevation of privilege | A reader calls the retraction endpoint | Role check on every write route; clearance on every read | Role is static per key; no key rotation or expiry |
| Elevation of privilege | Fault injection used to bypass controls | `simulate` honoured only when `FAULT_INJECTION_ENABLED=true`; refused otherwise | Demo setting is on in Compose; turn it off outside learning use |

## Untrusted content
Documents, model output and tool metadata are untrusted. The chunk is wrapped in delimiters and the system prompt says
to ignore instructions inside it. Output is parsed item by item and validated against the chunk.

## Egress
The API calls only the configured Azure OpenAI endpoint, and only when `MODEL_PROVIDER=azure`. Fixture mode makes no
outbound calls.

## Secrets
`.env` is git-ignored. `.env.example` contains placeholders only. The API rejects keys shorter than 32 characters or
starting with `replace-`.

## Human intervention
Stewards can retract documents; the retraction removes orphaned nodes and edges. Runs that end `unknown_outcome`
are reconciled by re-submitting the same content, which is a deliberate human or client action.

## OWASP Top 10 for LLM Applications (2025) mapping
| Item | How this build addresses it |
|---|---|
| LLM01 Prompt injection | Chunks are delimited as data; the system prompt forbids following instructions in the chunk; output is re-validated. Residual risk: grounded but false claims (ADR 0002). |
| LLM02 Insecure output handling | Proposals are parsed item by item; closed vocabularies; no model output is executed or used as a query. |
| LLM04 Data and model poisoning | Golden regression files change only by reviewed commits; fixtures are versioned in `tests/fixtures`. |
| LLM06 Sensitive information disclosure | Redaction before model calls and storage; previews capped at 160 characters; logs carry codes and request ids only. |
| LLM07 Insecure plugin design | No tools, plugins or code execution are exposed to the model. |
| LLM08 Excessive agency | The model cannot write; only the validated writer changes state. |
| LLM10 Unbounded consumption | Size limit, chunk budget, per-run deadline, bounded retries, bounded concurrency (429). |

## NIST AI RMF functions
- **Govern:** ADRs record decisions; the policy version is stamped on audit rows (`POLICY_VERSION`).
- **Map:** this threat model and the known-limitations list in the README.
- **Measure:** metrics for runs, stage durations and rejection reasons; the golden regression set; the benchmark in `eval/`.
- **Manage:** retraction and reconciliation paths; fault injection disabled unless explicitly enabled.
