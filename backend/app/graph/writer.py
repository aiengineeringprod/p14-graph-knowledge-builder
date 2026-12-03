"""Stage 6 - store: the only code that writes graph state. One transaction per document.

Idempotency: documents are unique on (tenant_id, content_hash). A duplicate insert writes nothing and reports
created=False. Nodes and edges are upserted on their natural keys, so two documents that mention the same
entity share one node, and every mention is kept as a provenance row. Counts are recomputed from provenance
rather than incremented, so retries cannot inflate them.

Sensitivity only rises on upsert (GREATEST), so a node supported by a restricted document stays restricted
even after a public document mentions it too.

Retraction deletes a document's provenance (cascade), then removes nodes and edges left with no provenance.
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from ..contracts import sensitivity


class CommitOutcomeUnknown(Exception):
    """The COMMIT was sent but its result was not received. The data may or may not exist."""


class DatabaseUnavailable(Exception):
    """Failed before COMMIT. Nothing was stored."""


@dataclass(frozen=True)
class ChunkRow:
    index: int
    start: int
    end: int
    content_hash: str
    preview: str
    pii_kinds: list[str]


@dataclass(frozen=True)
class NodeWrite:
    key: str
    name: str
    entity_type: str
    description: str
    chunk_index: int
    evidence: str
    embedding: list[float] | None = None  # only the first write of a key needs a vector


@dataclass(frozen=True)
class EdgeWrite:
    source_key: str
    predicate: str
    target_key: str
    chunk_index: int
    evidence: str


@dataclass(frozen=True)
class CommitResult:
    document_id: str
    created: bool
    node_count: int
    edge_count: int


def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


_UPSERT_NODE = """
INSERT INTO graph_nodes_v1 (tenant_id, canonical_key, name, entity_type, description, classification,
  sensitivity, mention_count, embedding, embedding_model, created_at, updated_at)
VALUES (:tenant, :key, :name, :type, :description, :classification, :sensitivity, 0,
  CAST(:embedding AS vector), :model, :now, :now)
ON CONFLICT (tenant_id, canonical_key) DO UPDATE SET
  sensitivity = GREATEST(graph_nodes_v1.sensitivity, EXCLUDED.sensitivity),
  classification = (ARRAY['public','internal','confidential','restricted'])[GREATEST(graph_nodes_v1.sensitivity, EXCLUDED.sensitivity) + 1],
  description = CASE WHEN graph_nodes_v1.description = '' THEN EXCLUDED.description ELSE graph_nodes_v1.description END,
  updated_at = EXCLUDED.updated_at
RETURNING id
"""

_UPSERT_EDGE = """
INSERT INTO graph_edges_v1 (tenant_id, source_id, target_id, predicate, classification, sensitivity,
  support_count, created_at, updated_at)
VALUES (:tenant, :source, :target, :predicate, :classification, :sensitivity, 0, :now, :now)
ON CONFLICT (tenant_id, source_id, predicate, target_id) DO UPDATE SET
  sensitivity = GREATEST(graph_edges_v1.sensitivity, EXCLUDED.sensitivity),
  classification = (ARRAY['public','internal','confidential','restricted'])[GREATEST(graph_edges_v1.sensitivity, EXCLUDED.sensitivity) + 1],
  updated_at = EXCLUDED.updated_at
RETURNING id
"""


class _Retryable(Exception):
    """Internal: a deadlock or serialization failure. The whole transaction is safe to run again."""


RETRYABLE_SQLSTATES = frozenset({"40P01", "40001"})
COMMIT_RETRIES = 2


def _retryable(exc: SQLAlchemyError) -> bool:
    return getattr(getattr(exc, "orig", None), "pgcode", None) in RETRYABLE_SQLSTATES or getattr(
        getattr(exc, "orig", None), "sqlstate", None
    ) in RETRYABLE_SQLSTATES


class GraphWriter:
    def __init__(self, engine: AsyncEngine, embedding_model: str) -> None:
        self.engine = engine
        self.embedding_model = embedding_model

    async def find_document(self, tenant_id: str, content_hash: str) -> dict | None:
        async with self.engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text(
                            "SELECT id, filename, version, classification, chunk_count, node_count, edge_count "
                            "FROM documents_v1 WHERE tenant_id = :tenant AND content_hash = :hash"
                        ),
                        {"tenant": tenant_id, "hash": content_hash},
                    )
                )
                .mappings()
                .first()
            )
        return None if row is None else {**row, "id": str(row["id"])}

    async def commit(self, **kwargs) -> CommitResult:
        """Bounded retries for deadlocks. Nodes and edges are upserted in sorted order, so these are rare."""
        for attempt in range(COMMIT_RETRIES + 1):
            try:
                return await self._commit_once(**kwargs)
            except _Retryable as exc:
                if attempt == COMMIT_RETRIES:
                    raise DatabaseUnavailable("Write kept deadlocking; nothing was stored") from exc
                await asyncio.sleep(0.02 * (attempt + 1))
        raise AssertionError("unreachable")  # pragma: no cover

    async def _commit_once(
        self,
        *,
        tenant_id: str,
        caller_id: str,
        run_id: str,
        filename: str,
        content_hash: str,
        classification: str,
        chunks: list[ChunkRow],
        nodes: list[NodeWrite],
        edges: list[EdgeWrite],
        extractor: str,
    ) -> CommitResult:
        now = datetime.now(UTC)
        rank = sensitivity(classification)
        document_id = uuid4()
        async with self.engine.connect() as connection:
            transaction = await connection.begin()
            try:
                inserted = await connection.scalar(
                    text(
                        "INSERT INTO documents_v1 (id, tenant_id, caller_id, filename, version, content_hash, "
                        "classification, sensitivity, chunk_count, node_count, edge_count, created_at) "
                        "VALUES (:id, CAST(:tenant AS varchar), :caller, CAST(:filename AS varchar), "
                        "(SELECT COALESCE(MAX(version), 0) + 1 FROM documents_v1 "
                        "WHERE tenant_id = CAST(:tenant AS varchar) AND filename = CAST(:filename AS varchar)), "
                        ":hash, :classification, :rank, :chunks, 0, 0, :now) "
                        "ON CONFLICT (tenant_id, content_hash) DO NOTHING RETURNING id"
                    ),
                    {
                        "id": document_id,
                        "tenant": tenant_id,
                        "caller": caller_id,
                        "filename": filename,
                        "hash": content_hash,
                        "classification": classification,
                        "rank": rank,
                        "chunks": len(chunks),
                        "now": now,
                    },
                )
                if inserted is None:
                    await transaction.rollback()
                    existing = await self.find_document(tenant_id, content_hash)
                    if existing is None:
                        raise DatabaseUnavailable("Conflicting document vanished during commit")
                    return CommitResult(existing["id"], False, existing["node_count"], existing["edge_count"])

                if chunks:
                    await connection.execute(
                        text(
                            "INSERT INTO chunks_v1 (document_id, tenant_id, chunk_index, char_start, char_end, "
                            "content_hash, preview, pii_kinds) VALUES (:doc, :tenant, :index, :start, :end, "
                            ":hash, :preview, :pii)"
                        ),
                        [
                            {
                                "doc": document_id,
                                "tenant": tenant_id,
                                "index": chunk.index,
                                "start": chunk.start,
                                "end": chunk.end,
                                "hash": chunk.content_hash,
                                "preview": chunk.preview,
                                "pii": chunk.pii_kinds,
                            }
                            for chunk in chunks
                        ],
                    )

                node_ids: dict[str, int] = {}
                for node in sorted(nodes, key=lambda n: n.key):
                    if node.key in node_ids:
                        continue
                    node_ids[node.key] = await connection.scalar(
                        text(_UPSERT_NODE),
                        {
                            "tenant": tenant_id,
                            "key": node.key,
                            "name": node.name,
                            "type": node.entity_type,
                            "description": node.description,
                            "classification": classification,
                            "sensitivity": rank,
                            "embedding": vector_literal(node.embedding or []),
                            "model": self.embedding_model,
                            "now": now,
                        },
                    )
                if nodes:
                    await connection.execute(
                        text(
                            "INSERT INTO graph_node_provenance_v1 (node_id, document_id, chunk_index, "
                            "classification, evidence, extractor, run_id, created_at) VALUES (:node, :doc, :chunk, "
                            ":classification, :evidence, :extractor, :run, :now) "
                            "ON CONFLICT (node_id, document_id, chunk_index) DO NOTHING"
                        ),
                        [
                            {
                                "node": node_ids[node.key],
                                "doc": document_id,
                                "chunk": node.chunk_index,
                                "classification": classification,
                                "evidence": node.evidence,
                                "extractor": extractor,
                                "run": UUID(run_id),
                                "now": now,
                            }
                            for node in nodes
                        ],
                    )

                edge_ids: dict[tuple[str, str, str], int] = {}
                for edge in sorted(edges, key=lambda e: (e.source_key, e.predicate, e.target_key)):
                    triple = (edge.source_key, edge.predicate, edge.target_key)
                    if triple in edge_ids:
                        continue
                    edge_ids[triple] = await connection.scalar(
                        text(_UPSERT_EDGE),
                        {
                            "tenant": tenant_id,
                            "source": node_ids[edge.source_key],
                            "target": node_ids[edge.target_key],
                            "predicate": edge.predicate,
                            "classification": classification,
                            "sensitivity": rank,
                            "now": now,
                        },
                    )
                if edges:
                    await connection.execute(
                        text(
                            "INSERT INTO graph_edge_provenance_v1 (edge_id, document_id, chunk_index, "
                            "classification, evidence, extractor, run_id, created_at) VALUES (:edge, :doc, :chunk, "
                            ":classification, :evidence, :extractor, :run, :now) "
                            "ON CONFLICT (edge_id, document_id, chunk_index) DO NOTHING"
                        ),
                        [
                            {
                                "edge": edge_ids[(edge.source_key, edge.predicate, edge.target_key)],
                                "doc": document_id,
                                "chunk": edge.chunk_index,
                                "classification": classification,
                                "evidence": edge.evidence,
                                "extractor": extractor,
                                "run": UUID(run_id),
                                "now": now,
                            }
                            for edge in edges
                        ],
                    )

                # Derived counts: recomputed from provenance, so repeated writes cannot inflate them.
                await connection.execute(
                    text(
                        "UPDATE graph_nodes_v1 SET mention_count = (SELECT count(*) FROM graph_node_provenance_v1 p "
                        "WHERE p.node_id = graph_nodes_v1.id) WHERE id = ANY(:ids)"
                    ),
                    {"ids": list(node_ids.values())},
                )
                await connection.execute(
                    text(
                        "UPDATE graph_edges_v1 SET support_count = (SELECT count(*) FROM graph_edge_provenance_v1 p "
                        "WHERE p.edge_id = graph_edges_v1.id) WHERE id = ANY(:ids)"
                    ),
                    {"ids": list(edge_ids.values())},
                )
                await connection.execute(
                    text("UPDATE documents_v1 SET node_count = :nodes, edge_count = :edges WHERE id = :doc"),
                    {"nodes": len(node_ids), "edges": len(edge_ids), "doc": document_id},
                )
            except SQLAlchemyError as exc:
                await transaction.rollback()
                if _retryable(exc):
                    raise _Retryable() from exc
                raise DatabaseUnavailable("Database write failed before commit") from exc
            try:
                await transaction.commit()
            except SQLAlchemyError as exc:
                raise CommitOutcomeUnknown("COMMIT result not received") from exc
        return CommitResult(str(document_id), True, len(node_ids), len(edge_ids))

    async def retract_document(self, tenant_id: str, document_id: str) -> dict[str, int] | None:
        """Delete a document, its chunks and provenance, then any node or edge left without provenance."""
        async with self.engine.begin() as connection:
            affected = [
                int(row)
                for row in await connection.scalars(
                    text("SELECT DISTINCT node_id FROM graph_node_provenance_v1 WHERE document_id = :doc"),
                    {"doc": document_id},
                )
            ]
            deleted = await connection.scalar(
                text("DELETE FROM documents_v1 WHERE id = :doc AND tenant_id = :tenant RETURNING id"),
                {"doc": document_id, "tenant": tenant_id},
            )
            if deleted is None:
                return None
            orphan_edges = await connection.scalar(
                text(
                    "WITH gone AS (DELETE FROM graph_edges_v1 e WHERE e.tenant_id = :tenant AND NOT EXISTS "
                    "(SELECT 1 FROM graph_edge_provenance_v1 p WHERE p.edge_id = e.id) RETURNING 1) "
                    "SELECT count(*) FROM gone"
                ),
                {"tenant": tenant_id},
            )
            orphan_nodes = await connection.scalar(
                text(
                    "WITH gone AS (DELETE FROM graph_nodes_v1 n WHERE n.tenant_id = :tenant AND NOT EXISTS "
                    "(SELECT 1 FROM graph_node_provenance_v1 p WHERE p.node_id = n.id) RETURNING 1) "
                    "SELECT count(*) FROM gone"
                ),
                {"tenant": tenant_id},
            )
            if affected:
                await connection.execute(
                    text(
                        "UPDATE graph_nodes_v1 SET mention_count = (SELECT count(*) FROM graph_node_provenance_v1 p "
                        "WHERE p.node_id = graph_nodes_v1.id) WHERE id = ANY(:ids)"
                    ),
                    {"ids": affected},
                )
        return {"orphan_edges_removed": int(orphan_edges or 0), "orphan_nodes_removed": int(orphan_nodes or 0)}
