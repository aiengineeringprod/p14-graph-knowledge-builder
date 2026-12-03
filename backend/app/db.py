"""Engine construction and schema. Vector DDL and graph constraints are explicit SQL, not generated ORM metadata.

Graph model: nodes and edges are tenant-scoped and carry a sensitivity rank (the highest classification of any
document that supports them). Provenance rows tie every node and edge to a document, a chunk and a grounded
evidence quotation, so a reader can always ask "why does this edge exist?".
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

CLASSES = "('public','internal','confidential','restricted')"

# Each statement runs separately (asyncpg rejects multi-statement prepared SQL).
SCHEMA_STATEMENTS: tuple[str, ...] = (
    "CREATE EXTENSION IF NOT EXISTS vector",
    f"""
    CREATE TABLE IF NOT EXISTS documents_v1 (
      id uuid PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      filename varchar(255) NOT NULL,
      version integer NOT NULL CHECK (version >= 1),
      content_hash char(64) NOT NULL,
      classification varchar(16) NOT NULL CHECK (classification IN {CLASSES}),
      sensitivity smallint NOT NULL CHECK (sensitivity BETWEEN 0 AND 3),
      chunk_count integer NOT NULL DEFAULT 0 CHECK (chunk_count >= 0),
      node_count integer NOT NULL DEFAULT 0 CHECK (node_count >= 0),
      edge_count integer NOT NULL DEFAULT 0 CHECK (edge_count >= 0),
      created_at timestamptz NOT NULL,
      CONSTRAINT uq_document_tenant_hash UNIQUE (tenant_id, content_hash)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chunks_v1 (
      document_id uuid NOT NULL REFERENCES documents_v1(id) ON DELETE CASCADE,
      tenant_id varchar(80) NOT NULL,
      chunk_index integer NOT NULL CHECK (chunk_index >= 0),
      char_start integer NOT NULL CHECK (char_start >= 0),
      char_end integer NOT NULL CHECK (char_end >= char_start),
      content_hash char(64) NOT NULL,
      preview varchar(160) NOT NULL,
      pii_kinds text[] NOT NULL DEFAULT '{}',
      PRIMARY KEY (document_id, chunk_index)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS graph_nodes_v1 (
      id bigserial PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      canonical_key varchar(120) NOT NULL,
      name varchar(120) NOT NULL,
      entity_type varchar(32) NOT NULL,
      description varchar(240) NOT NULL DEFAULT '',
      classification varchar(16) NOT NULL CHECK (classification IN {CLASSES}),
      sensitivity smallint NOT NULL CHECK (sensitivity BETWEEN 0 AND 3),
      mention_count integer NOT NULL DEFAULT 0 CHECK (mention_count >= 0),
      embedding vector(384) NOT NULL,
      embedding_model varchar(80) NOT NULL,
      created_at timestamptz NOT NULL,
      updated_at timestamptz NOT NULL,
      CONSTRAINT uq_node_tenant_key UNIQUE (tenant_id, canonical_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS graph_nodes_embedding_hnsw ON graph_nodes_v1 "
    "USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)",
    "CREATE INDEX IF NOT EXISTS graph_nodes_tenant_class_idx ON graph_nodes_v1 (tenant_id, classification)",
    f"""
    CREATE TABLE IF NOT EXISTS graph_edges_v1 (
      id bigserial PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      source_id bigint NOT NULL REFERENCES graph_nodes_v1(id) ON DELETE CASCADE,
      target_id bigint NOT NULL REFERENCES graph_nodes_v1(id) ON DELETE CASCADE,
      predicate varchar(32) NOT NULL,
      classification varchar(16) NOT NULL CHECK (classification IN {CLASSES}),
      sensitivity smallint NOT NULL CHECK (sensitivity BETWEEN 0 AND 3),
      support_count integer NOT NULL DEFAULT 0 CHECK (support_count >= 0),
      created_at timestamptz NOT NULL,
      updated_at timestamptz NOT NULL,
      CONSTRAINT uq_edge_triple UNIQUE (tenant_id, source_id, predicate, target_id),
      CONSTRAINT ck_edge_not_loop CHECK (source_id <> target_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS graph_node_provenance_v1 (
      id bigserial PRIMARY KEY,
      node_id bigint NOT NULL REFERENCES graph_nodes_v1(id) ON DELETE CASCADE,
      document_id uuid NOT NULL REFERENCES documents_v1(id) ON DELETE CASCADE,
      chunk_index integer NOT NULL,
      classification varchar(16) NOT NULL,
      evidence varchar(240) NOT NULL,
      extractor varchar(80) NOT NULL,
      run_id uuid,
      created_at timestamptz NOT NULL,
      CONSTRAINT uq_node_provenance UNIQUE (node_id, document_id, chunk_index)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS graph_edge_provenance_v1 (
      id bigserial PRIMARY KEY,
      edge_id bigint NOT NULL REFERENCES graph_edges_v1(id) ON DELETE CASCADE,
      document_id uuid NOT NULL REFERENCES documents_v1(id) ON DELETE CASCADE,
      chunk_index integer NOT NULL,
      classification varchar(16) NOT NULL,
      evidence varchar(240) NOT NULL,
      extractor varchar(80) NOT NULL,
      run_id uuid,
      created_at timestamptz NOT NULL,
      CONSTRAINT uq_edge_provenance UNIQUE (edge_id, document_id, chunk_index)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ingestion_runs_v1 (
      id uuid PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      purpose varchar(200) NOT NULL,
      filename varchar(255) NOT NULL,
      classification varchar(16) NOT NULL,
      status varchar(32) NOT NULL,
      outcome varchar(16),
      idempotency_key varchar(128),
      fingerprint char(64) NOT NULL,
      content_hash char(64),
      document_id uuid,
      node_count integer NOT NULL DEFAULT 0,
      edge_count integer NOT NULL DEFAULT 0,
      rejected_count integer NOT NULL DEFAULT 0,
      extractor varchar(80) NOT NULL DEFAULT '',
      embedding_model varchar(80) NOT NULL DEFAULT '',
      error_code varchar(64),
      simulate varchar(32) NOT NULL DEFAULT 'none',
      stages jsonb NOT NULL,
      trace_id char(32) NOT NULL,
      request_id varchar(64),
      created_at timestamptz NOT NULL,
      updated_at timestamptz NOT NULL,
      CONSTRAINT uq_run_idempotency UNIQUE (tenant_id, idempotency_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ingestion_runs_status_idx ON ingestion_runs_v1 (status)",
    """
    CREATE TABLE IF NOT EXISTS audit_events_v1 (
      id bigserial PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      actor varchar(80) NOT NULL,
      action varchar(64) NOT NULL,
      resource varchar(120) NOT NULL,
      outcome varchar(32) NOT NULL,
      policy_version varchar(16) NOT NULL,
      request_id varchar(64),
      created_at timestamptz NOT NULL
    )
    """,
)


def create_engine_for(database_url: str) -> AsyncEngine:
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_timeout=5,
        connect_args={"timeout": 5, "command_timeout": 10},
    )


async def initialize_schema(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        for statement in SCHEMA_STATEMENTS:
            await connection.execute(text(statement))


async def vector_extension_ready(engine: AsyncEngine) -> bool:
    async with engine.connect() as connection:
        found = await connection.scalar(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))
    return found is not None
