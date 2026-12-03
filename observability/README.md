# Observability

## Metrics (steward key only, `GET /metrics`)
| Metric | Labels | Meaning |
|---|---|---|
| `p14_ingestion_runs_total` | `status`, `outcome` | Terminal run states |
| `p14_ingestion_stage_seconds` | `stage` | Duration histogram per pipeline stage |
| `p14_extraction_rejections_total` | `reason` | Proposals rejected by the validator, by reason code |

Example PromQL: `sum by (reason) (rate(p14_extraction_rejections_total[5m]))`.

## Traces (OpenTelemetry)
Spans: `p14.load`, `p14.redact`, `p14.chunk`, `p14.extract`, `p14.validate`, `p14.embed`, `p14.store`, and
`p14.run.failure` on a failed run. Export is enabled when `OTEL_EXPORTER_OTLP_ENDPOINT` is set. Compose starts
Jaeger on `http://127.0.0.1:16714`. Trace export was not verified in this environment because Docker was unavailable.

## Queryable run ledger (SQL)
```sql
-- Runs by status over the last day, per tenant
SELECT tenant_id, status, outcome, count(*) FROM ingestion_runs_v1
WHERE created_at > now() - interval '1 day' GROUP BY 1, 2, 3 ORDER BY 4 DESC;

-- Slowest stages recorded per run (stages is jsonb)
SELECT id, jsonb_array_elements(stages)->>'name' AS stage,
       (jsonb_array_elements(stages)->>'duration_ms')::int AS ms
FROM ingestion_runs_v1 ORDER BY ms DESC NULLS LAST LIMIT 20;

-- Audit trail for ingest and retract
SELECT created_at, actor, action, resource, outcome, policy_version FROM audit_events_v1 ORDER BY id DESC LIMIT 50;
```

## Logs
Logs carry request IDs and error codes only. Request bodies, document text and model output are not logged.
