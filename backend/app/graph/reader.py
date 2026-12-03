"""Read side of the graph. Every query is filtered by tenant AND by the caller's clearance.

An edge is visible only when its own sensitivity and both endpoints are visible, so a reader never sees a
relationship whose endpoints they are not allowed to see. Vector search uses the HNSW index.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .writer import vector_literal

_NODE_COLUMNS = (
    "n.id, n.name, n.entity_type, n.description, n.classification, n.mention_count, "
    "(SELECT count(*) FROM graph_edges_v1 e WHERE e.source_id = n.id OR e.target_id = n.id) AS degree"
)


def _node(row) -> dict:
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "entity_type": row["entity_type"],
        "description": row["description"],
        "classification": row["classification"],
        "mention_count": row["mention_count"],
        "degree": row["degree"],
    }


class GraphReader:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def overview(self, tenant_id: str, classes: list[str], limit: int) -> dict:
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            f"SELECT {_NODE_COLUMNS} FROM graph_nodes_v1 n WHERE n.tenant_id = :tenant "
                            "AND n.classification = ANY(:classes) "
                            "ORDER BY n.mention_count DESC, n.id ASC LIMIT :limit"
                        ),
                        {"tenant": tenant_id, "classes": classes, "limit": limit + 1},
                    )
                )
                .mappings()
                .all()
            )
            truncated = len(rows) > limit
            rows = rows[:limit]
            ids = [row["id"] for row in rows]
            edges = []
            if ids:
                edges = (
                    (
                        await connection.execute(
                            text(
                                "SELECT e.id, e.source_id, e.target_id, s.name AS source_name, t.name AS target_name, "
                                "e.predicate, e.classification, e.support_count FROM graph_edges_v1 e "
                                "JOIN graph_nodes_v1 s ON s.id = e.source_id "
                                "JOIN graph_nodes_v1 t ON t.id = e.target_id "
                                "WHERE e.tenant_id = :tenant AND e.classification = ANY(:classes) "
                                "AND e.source_id = ANY(:ids) AND e.target_id = ANY(:ids) "
                                "AND s.classification = ANY(:classes) AND t.classification = ANY(:classes) "
                                "ORDER BY e.support_count DESC, e.id ASC"
                            ),
                            {"tenant": tenant_id, "classes": classes, "ids": ids},
                        )
                    )
                    .mappings()
                    .all()
                )
        return {
            "nodes": [_node(row) for row in rows],
            "edges": [_edge(row) for row in edges],
            "truncated": truncated,
        }

    async def node_detail(self, tenant_id: str, classes: list[str], node_id: int) -> dict | None:
        async with self.engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text(
                            f"SELECT {_NODE_COLUMNS} FROM graph_nodes_v1 n WHERE n.tenant_id = :tenant "
                            "AND n.id = :id AND n.classification = ANY(:classes)"
                        ),
                        {"tenant": tenant_id, "id": node_id, "classes": classes},
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            provenance = await self._provenance(
                connection, "graph_node_provenance_v1", "node_id", node_id, tenant_id, classes
            )
        return {**_node(row), "provenance": provenance}

    async def edge_detail(self, tenant_id: str, classes: list[str], edge_id: int) -> dict | None:
        async with self.engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text(
                            "SELECT e.id, e.source_id, e.target_id, s.name AS source_name, t.name AS target_name, "
                            "e.predicate, e.classification, e.support_count FROM graph_edges_v1 e "
                            "JOIN graph_nodes_v1 s ON s.id = e.source_id JOIN graph_nodes_v1 t ON t.id = e.target_id "
                            "WHERE e.tenant_id = :tenant AND e.id = :id AND e.classification = ANY(:classes) "
                            "AND s.classification = ANY(:classes) AND t.classification = ANY(:classes)"
                        ),
                        {"tenant": tenant_id, "id": edge_id, "classes": classes},
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            provenance = await self._provenance(
                connection, "graph_edge_provenance_v1", "edge_id", edge_id, tenant_id, classes
            )
        return {**_edge(row), "provenance": provenance}

    async def _provenance(self, connection, table: str, column: str, subject_id: int, tenant_id: str, classes):
        rows = (
            (
                await connection.execute(
                    text(
                        f"SELECT p.document_id, d.filename, p.chunk_index, p.evidence, p.extractor, p.run_id, "
                        f"p.classification, p.created_at FROM {table} p JOIN documents_v1 d ON d.id = p.document_id "
                        f"WHERE p.{column} = :id AND d.tenant_id = :tenant AND p.classification = ANY(:classes) "
                        "ORDER BY d.filename, p.chunk_index LIMIT 100"
                    ),
                    {"id": subject_id, "tenant": tenant_id, "classes": classes},
                )
            )
            .mappings()
            .all()
        )
        return [
            {
                "document_id": str(row["document_id"]),
                "filename": row["filename"],
                "chunk_index": row["chunk_index"],
                "evidence": row["evidence"],
                "extractor": row["extractor"],
                "run_id": str(row["run_id"]) if row["run_id"] else None,
                "classification": row["classification"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    async def search(self, tenant_id: str, classes: list[str], vector: list[float], top_k: int) -> list[dict]:
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            f"SELECT {_NODE_COLUMNS}, 1 - (n.embedding <=> CAST(:vector AS vector)) AS score "
                            "FROM graph_nodes_v1 n WHERE n.tenant_id = :tenant AND n.classification = ANY(:classes) "
                            "ORDER BY n.embedding <=> CAST(:vector AS vector) LIMIT :k"
                        ),
                        {"tenant": tenant_id, "classes": classes, "vector": vector_literal(vector), "k": top_k},
                    )
                )
                .mappings()
                .all()
            )
        return [{"node": _node(row), "score": float(row["score"])} for row in rows]

    async def explain_search(self, vector: list[float], top_k: int) -> str:
        """Plan for the search query with sequential scans disabled, to prove the HNSW index is usable."""
        async with self.engine.connect() as connection:
            transaction = await connection.begin()
            await connection.execute(text("SET LOCAL enable_seqscan = off"))
            rows = await connection.execute(
                text("EXPLAIN SELECT id FROM graph_nodes_v1 ORDER BY embedding <=> CAST(:vector AS vector) LIMIT :k"),
                {"vector": vector_literal(vector), "k": top_k},
            )
            plan = "\n".join(row[0] for row in rows)
            await transaction.rollback()
        return plan

    async def list_documents(self, tenant_id: str, classes: list[str]) -> list[dict]:
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            "SELECT id, filename, version, classification, content_hash, chunk_count, node_count, "
                            "edge_count, created_at FROM documents_v1 WHERE tenant_id = :tenant "
                            "AND classification = ANY(:classes) ORDER BY created_at DESC LIMIT 100"
                        ),
                        {"tenant": tenant_id, "classes": classes},
                    )
                )
                .mappings()
                .all()
            )
        return [{**row, "id": str(row["id"])} for row in rows]

    async def document_detail(self, tenant_id: str, classes: list[str], document_id: str) -> dict | None:
        async with self.engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text(
                            "SELECT id, filename, version, classification, content_hash, chunk_count, node_count, "
                            "edge_count, created_at FROM documents_v1 WHERE tenant_id = :tenant AND id = CAST(:id AS uuid) "
                            "AND classification = ANY(:classes)"
                        ),
                        {"tenant": tenant_id, "id": document_id, "classes": classes},
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            chunks = (
                (
                    await connection.execute(
                        text(
                            "SELECT chunk_index, char_start, char_end, preview, pii_kinds FROM chunks_v1 "
                            "WHERE document_id = CAST(:id AS uuid) ORDER BY chunk_index"
                        ),
                        {"id": document_id},
                    )
                )
                .mappings()
                .all()
            )
        return {
            **row,
            "id": str(row["id"]),
            "chunks": [
                {
                    "chunk_index": chunk["chunk_index"],
                    "char_start": chunk["char_start"],
                    "char_end": chunk["char_end"],
                    "pii_kinds": list(chunk["pii_kinds"]),
                    "preview": chunk["preview"],
                }
                for chunk in chunks
            ],
        }


def _edge(row) -> dict:
    return {
        "id": str(row["id"]),
        "source_id": str(row["source_id"]),
        "target_id": str(row["target_id"]),
        "source_name": row["source_name"],
        "target_name": row["target_name"],
        "predicate": row["predicate"],
        "classification": row["classification"],
        "support_count": row["support_count"],
    }
