"""Writer and reader against a real PostgreSQL with pgvector. Requires TEST_DATABASE_URL (p14_test*)."""

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import create_engine_for, initialize_schema
from app.graph.reader import GraphReader
from app.graph.writer import ChunkRow, CommitOutcomeUnknown, DatabaseUnavailable, EdgeWrite, GraphWriter, NodeWrite
from app.ingestion.embed import hash_embed

MODEL = "fixture-feature-hash-384"


@pytest.fixture
async def store(test_database_url):
    engine = create_engine_for(test_database_url)
    await initialize_schema(engine)
    yield GraphWriter(engine, embedding_model=MODEL), GraphReader(engine), engine
    await engine.dispose()


def node(name, kind="Organization", chunk=0, evidence=None):
    key = name.casefold()
    return NodeWrite(key, name, kind, "", chunk, evidence or f"{name} is mentioned.", hash_embed(name))


def chunk(index=0, digest=None):
    return ChunkRow(index=index, start=0, end=10, content_hash=digest or "a" * 64, preview="p", pii_kinds=[])


async def commit(writer, tenant, digest, nodes, edges=(), classification="internal", filename="a.md"):
    return await writer.commit(
        tenant_id=tenant,
        caller_id="engineer",
        run_id=str(uuid4()),
        filename=filename,
        content_hash=digest,
        classification=classification,
        chunks=[chunk()],
        nodes=list(nodes),
        edges=list(edges),
        extractor="test",
    )


async def test_node_embedding_is_a_384_vector_with_an_hnsw_index(store):
    _, _, engine = store
    async with engine.connect() as connection:
        column = await connection.scalar(
            text(
                "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                "WHERE attrelid = 'graph_nodes_v1'::regclass AND attname = 'embedding'"
            )
        )
        index = await connection.scalar(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'graph_nodes_embedding_hnsw'")
        )
    assert column == "vector(384)" and "USING hnsw" in index and "vector_cosine_ops" in index


async def test_search_plan_uses_the_hnsw_index(store):
    _, reader, _ = store
    plan = await reader.explain_search(hash_embed("ledger"), top_k=3)
    assert "graph_nodes_embedding_hnsw" in plan


async def test_same_content_twice_is_one_document_and_one_set_of_rows(store):
    writer, _, engine = store
    tenant, digest = f"pg-{uuid4().hex[:8]}", "b" * 64
    nodes = [node("Northwind Logistics"), node("PostgreSQL", "Technology")]
    first = await commit(writer, tenant, digest, nodes)
    second = await commit(writer, tenant, digest, nodes)
    assert first.created is True and second.created is False and first.document_id == second.document_id
    async with engine.connect() as connection:
        provenance = await connection.scalar(
            text(
                "SELECT count(*) FROM graph_node_provenance_v1 p JOIN documents_v1 d ON d.id = p.document_id "
                "WHERE d.tenant_id = :t"
            ),
            {"t": tenant},
        )
    assert provenance == 2


async def test_shared_entity_is_one_node_with_two_provenance_rows_and_recounted_mentions(store):
    writer, reader, _ = store
    tenant = f"pg-{uuid4().hex[:8]}"
    await commit(writer, tenant, "c" * 64, [node("Northwind Logistics")], filename="one.md")
    await commit(writer, tenant, "d" * 64, [node("Northwind Logistics")], filename="two.md")
    overview = await reader.overview(tenant, ["public", "internal"], 10)
    assert len(overview["nodes"]) == 1
    assert overview["nodes"][0]["mention_count"] == 2
    detail = await reader.node_detail(tenant, ["public", "internal"], int(overview["nodes"][0]["id"]))
    assert {p["filename"] for p in detail["provenance"]} == {"one.md", "two.md"}


async def test_sensitivity_only_rises_when_a_more_sensitive_document_mentions_a_node(store):
    writer, reader, _ = store
    tenant = f"pg-{uuid4().hex[:8]}"
    await commit(writer, tenant, "e" * 64, [node("Project Orion")], classification="restricted", filename="r.md")
    await commit(writer, tenant, "f" * 64, [node("Project Orion")], classification="public", filename="p.md")
    overview = await reader.overview(tenant, ["public", "internal", "confidential", "restricted"], 10)
    assert overview["nodes"][0]["classification"] == "restricted"
    assert (await reader.overview(tenant, ["public", "internal"], 10))["nodes"] == []


async def test_edges_are_unique_per_triple_and_counted_from_provenance(store):
    writer, reader, _ = store
    tenant = f"pg-{uuid4().hex[:8]}"
    nodes = [node("Northwind Logistics"), node("PostgreSQL", "Technology")]
    edge = EdgeWrite("northwind logistics", "uses", "postgresql", 0, "Northwind Logistics uses PostgreSQL.")
    await commit(writer, tenant, "1" * 64, nodes, [edge, edge], filename="x.md")
    await commit(writer, tenant, "2" * 64, nodes, [edge], filename="y.md")
    overview = await reader.overview(tenant, ["public", "internal"], 10)
    assert len(overview["edges"]) == 1 and overview["edges"][0]["support_count"] == 2


async def test_failed_write_leaves_no_partial_document(store):
    writer, _, engine = store
    tenant = f"pg-{uuid4().hex[:8]}"
    bad = NodeWrite("bad", "Bad", "Concept", "", 0, "Bad.", [0.1, 0.2, 0.3])  # wrong dimension
    with pytest.raises(DatabaseUnavailable):
        await commit(writer, tenant, "3" * 64, [bad], filename="bad.md")
    assert await writer.find_document(tenant, "3" * 64) is None


async def test_retraction_removes_orphans_but_keeps_nodes_still_supported(store):
    writer, reader, _ = store
    tenant = f"pg-{uuid4().hex[:8]}"
    shared = node("Northwind Logistics")
    doc_a = await commit(writer, tenant, "4" * 64, [shared, node("Lyon Depot", "Location")], filename="a.md")
    await commit(writer, tenant, "5" * 64, [shared], filename="b.md")
    counts = await writer.retract_document(tenant, doc_a.document_id)
    assert counts == {"orphan_edges_removed": 0, "orphan_nodes_removed": 1}
    names = [n["name"] for n in (await reader.overview(tenant, ["public", "internal"], 10))["nodes"]]
    assert names == ["Northwind Logistics"]


async def test_retract_of_another_tenants_document_is_a_no_op(store):
    writer, _, _ = store
    tenant, other = f"pg-{uuid4().hex[:8]}", f"pg-{uuid4().hex[:8]}"
    created = await commit(writer, tenant, "6" * 64, [node("Vendor Q")], filename="q.md")
    assert await writer.retract_document(other, created.document_id) is None


async def test_search_is_nearest_first_and_filtered_by_tenant_and_clearance(store):
    writer, reader, _ = store
    tenant, other = f"pg-{uuid4().hex[:8]}", f"pg-{uuid4().hex[:8]}"
    await commit(writer, tenant, "7" * 64, [node("Order Ledger", "Product"), node("Lyon Depot", "Location")])
    await commit(
        writer, tenant, "8" * 64, [node("Secret Payroll", "Concept")], classification="restricted", filename="s.md"
    )
    hits = await reader.search(tenant, ["public", "internal"], hash_embed("Order Ledger"), 5)
    assert hits[0]["node"]["name"] == "Order Ledger" and hits[0]["score"] > 0.99
    assert all(h["node"]["name"] != "Secret Payroll" for h in hits)
    assert (
        await reader.search(other, ["public", "internal", "confidential", "restricted"], hash_embed("Order Ledger"), 5)
        == []
    )


async def test_commit_outcome_unknown_is_a_distinct_error_type():
    assert not issubclass(CommitOutcomeUnknown, DatabaseUnavailable)


async def test_concurrent_documents_sharing_entities_commit_without_deadlock(store):
    """Six writers touch the same nodes in different orders. Sorted upserts plus bounded retries keep all of them."""
    import asyncio

    writer, reader, _ = store
    tenant = f"pg-{uuid4().hex[:8]}"
    shared = ["Northwind Logistics", "PostgreSQL", "Order Ledger", "pgvector", "Blue Harbor Tools"]
    writes = []
    for i in range(6):
        order = shared[i % len(shared):] + shared[: i % len(shared)]
        nodes = [node(name, chunk=0) for name in (order if i % 2 else list(reversed(order)))]
        writes.append(commit(writer, tenant, f"{i:x}" * 64, nodes, filename=f"c{i}.md"))
    results = await asyncio.gather(*writes)
    assert all(result.created for result in results)
    overview = await reader.overview(tenant, ["public", "internal"], 20)
    assert len(overview["nodes"]) == len(shared)
    assert all(n["mention_count"] == 6 for n in overview["nodes"])
