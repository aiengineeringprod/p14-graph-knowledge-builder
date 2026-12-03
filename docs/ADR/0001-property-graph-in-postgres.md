# ADR 0001: Store the property graph in PostgreSQL, not a graph database

Status: accepted for this learning project.

## Context
The PRD asks for nodes, edges and provenance with clearance-filtered reads and pgvector embeddings on nodes.
The platform already runs PostgreSQL with pgvector (P11), and tenant isolation, transactions and constraints
are needed for idempotent writes.

## Decision
Use three relational tables for the graph (`graph_nodes_v1`, `graph_edges_v1`, and per-subject provenance tables),
enforce uniqueness and referential rules in SQL, and keep vector search on `graph_nodes_v1.embedding` with HNSW.

## Consequences
- One transaction per document gives all-or-nothing writes and simple idempotency on the content hash.
- Multi-hop traversal is not optimised. Overview and neighbourhood queries are bounded (`limit`), and deeper
  traversal would need recursive CTEs or a graph engine. That is deferred.
- No new operational dependency. The trade-off is accepted for a single-replica learning slice.
