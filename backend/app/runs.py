"""Ingestion run ledger: idempotency claims, terminal state, audit events and crash reconciliation.

A run row is claimed before any work starts. The Idempotency-Key is unique per tenant, so a retried request
returns the recorded outcome instead of doing the work again. A run that is still "running" after a restart
was interrupted; reconcile() marks it failed so it cannot look like it is still in progress.
"""

import json
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

POLICY_VERSION = "2026.1"
ACTIVE = frozenset({"running"})


class RunStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def claim(
        self,
        *,
        tenant_id: str,
        caller_id: str,
        purpose: str,
        filename: str,
        classification: str,
        fingerprint: str,
        idempotency_key: str | None,
        simulate: str,
        request_id: str,
        stages: list[dict],
    ) -> tuple[dict, bool]:
        """Insert a running row. Returns (row, created). A repeated key returns the stored row."""
        run_id = str(uuid4())
        now = datetime.now(UTC)
        async with self.engine.connect() as connection:
            inserted = (
                (
                    await connection.execute(
                        text(
                            "INSERT INTO ingestion_runs_v1 (id, tenant_id, caller_id, purpose, filename, "
                            "classification, status, idempotency_key, fingerprint, simulate, stages, trace_id, "
                            "request_id, created_at, updated_at) VALUES (:id, :tenant, :caller, :purpose, :filename, "
                            ":classification, 'running', :key, :fingerprint, :simulate, CAST(:stages AS jsonb), "
                            ":trace, :request, :now, :now) "
                            "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING *"
                        ),
                        {
                            "id": run_id,
                            "tenant": tenant_id,
                            "caller": caller_id,
                            "purpose": purpose,
                            "filename": filename,
                            "classification": classification,
                            "key": idempotency_key,
                            "fingerprint": fingerprint,
                            "simulate": simulate,
                            "stages": json.dumps(stages),
                            "trace": uuid4().hex,
                            "request": request_id,
                            "now": now,
                        },
                    )
                )
                .mappings()
                .first()
            )
            await connection.commit()
            if inserted is not None:
                return _row(inserted), True
            existing = await self._by_key(tenant_id, idempotency_key or "")
        if existing is None:
            raise RuntimeError("Idempotency claim conflicted with a row that vanished")
        return existing, False

    async def _by_key(self, tenant_id: str, key: str) -> dict | None:
        async with self.engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text("SELECT * FROM ingestion_runs_v1 WHERE tenant_id = :tenant AND idempotency_key = :key"),
                        {"tenant": tenant_id, "key": key},
                    )
                )
                .mappings()
                .first()
            )
        return None if row is None else _row(row)

    async def finish(self, run_id: str, result: dict) -> dict:
        async with self.engine.begin() as connection:
            row = (
                (
                    await connection.execute(
                        text(
                            "UPDATE ingestion_runs_v1 SET status = :status, outcome = :outcome, "
                            "document_id = CAST(:document AS uuid), content_hash = :hash, node_count = :nodes, "
                            "edge_count = :edges, rejected_count = :rejected, extractor = :extractor, "
                            "embedding_model = :model, error_code = :error, stages = CAST(:stages AS jsonb), "
                            "updated_at = :now WHERE id = CAST(:id AS uuid) RETURNING *"
                        ),
                        {
                            "id": run_id,
                            "status": result["status"],
                            "outcome": result.get("outcome"),
                            "document": result.get("document_id"),
                            "hash": result.get("content_hash"),
                            "nodes": result.get("node_count", 0),
                            "edges": result.get("edge_count", 0),
                            "rejected": result.get("rejected_count", 0),
                            "extractor": result.get("extractor", ""),
                            "model": result.get("embedding_model", ""),
                            "error": result.get("error_code"),
                            "stages": json.dumps(result.get("stages", [])),
                            "now": datetime.now(UTC),
                        },
                    )
                )
                .mappings()
                .one()
            )
        return _row(row)

    async def get(self, tenant_id: str, run_id: str) -> dict | None:
        async with self.engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text("SELECT * FROM ingestion_runs_v1 WHERE tenant_id = :tenant AND id = CAST(:id AS uuid)"),
                        {"tenant": tenant_id, "id": run_id},
                    )
                )
                .mappings()
                .first()
            )
        return None if row is None else _row(row)

    async def list_recent(self, tenant_id: str, limit: int = 50) -> list[dict]:
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            "SELECT * FROM ingestion_runs_v1 WHERE tenant_id = :tenant "
                            "ORDER BY created_at DESC LIMIT :limit"
                        ),
                        {"tenant": tenant_id, "limit": limit},
                    )
                )
                .mappings()
                .all()
            )
        return [_row(row) for row in rows]

    async def reconcile(self) -> int:
        """Runs left 'running' by a crashed process are failed explicitly, never silently resumed."""
        async with self.engine.begin() as connection:
            result = await connection.execute(
                text(
                    "UPDATE ingestion_runs_v1 SET status = 'failed', error_code = 'RUN_INTERRUPTED', "
                    "updated_at = :now WHERE status = 'running'"
                ),
                {"now": datetime.now(UTC)},
            )
        return result.rowcount or 0

    async def audit(self, *, tenant_id: str, actor: str, action: str, resource: str, outcome: str, request_id: str):
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO audit_events_v1 (tenant_id, actor, action, resource, outcome, policy_version, "
                    "request_id, created_at) VALUES (:tenant, :actor, :action, :resource, :outcome, :policy, "
                    ":request, :now)"
                ),
                {
                    "tenant": tenant_id,
                    "actor": actor,
                    "action": action,
                    "resource": resource[:120],
                    "outcome": outcome,
                    "policy": POLICY_VERSION,
                    "request": request_id,
                    "now": datetime.now(UTC),
                },
            )


def _row(row) -> dict:
    data = dict(row)
    data["id"] = str(data["id"])
    if data.get("document_id") is not None:
        data["document_id"] = str(data["document_id"])
    if isinstance(data.get("stages"), str):
        data["stages"] = json.loads(data["stages"])
    return data
