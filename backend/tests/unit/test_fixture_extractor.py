import json

from app.extraction.fixture import FixtureExtractor
from app.extraction.validate import ProposalValidator
from app.ingestion.chunk import chunk_text
from app.ingestion.load import load_document
from app.ingestion.redact import redact


async def _graph_for(path) -> tuple[set[str], set[tuple[str, str, str]]]:
    loaded = load_document(path.name, path.read_bytes(), 512 * 1024)
    text = redact(loaded.text).text
    nodes: set[str] = set()
    edges: set[tuple[str, str, str]] = set()
    for chunk in chunk_text(text, 800):
        proposal = await FixtureExtractor().extract(chunk.text)
        outcome = ProposalValidator().validate(proposal, chunk.text)
        nodes |= {n.key for n in outcome.nodes}
        edges |= {(e.source_key, e.predicate, e.target_key) for e in outcome.edges}
    return nodes, edges


async def test_alias_resolves_to_canonical_node_and_relation_is_grounded(fixture_path):
    proposal = await FixtureExtractor().extract(
        "Postgres stores the Order Ledger. The Order Ledger depends on Postgres."
    )
    names = {entity.name for entity in proposal.entities}
    assert names == {"PostgreSQL", "Order Ledger"}
    assert any(r.predicate == "depends_on" and r.source == "Order Ledger" for r in proposal.relations)


async def test_unknown_names_are_not_invented(fixture_path):
    proposal = await FixtureExtractor().extract("Zenith Quantum uses Quasar Labs for everything.")
    assert proposal.entities == [] and proposal.relations == []


async def test_relation_phrase_far_from_both_mentions_is_not_claimed(fixture_path):
    long_gap = "Northwind Logistics " + ("and some unrelated filler words " * 4) + "uses PostgreSQL."
    proposal = await FixtureExtractor().extract(long_gap)
    assert proposal.relations == []


async def test_word_boundaries_prevent_partial_matches(fixture_path):
    proposal = await FixtureExtractor().extract("Provenances are discussed. Lyonnaise pastries are not a depot.")
    assert all(entity.name != "Provenance" for entity in proposal.entities)
    assert all(entity.name != "Lyon Depot" for entity in proposal.entities)


async def test_golden_regression_for_each_sample_document_matches(fixture_path):
    for name in ("vendor-register.md", "platform-architecture.md", "policy-handbook.txt"):
        golden = json.loads(fixture_path("expected", name.rsplit(".", 1)[0] + ".json").read_text())
        nodes, edges = await _graph_for(fixture_path("documents", name))
        assert sorted(nodes) == sorted(n["key"] for n in golden["nodes"]), name
        assert sorted(edges) == sorted((e["source"], e["predicate"], e["target"]) for e in golden["edges"]), name
