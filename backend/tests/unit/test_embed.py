import math

from app.ingestion.embed import EMBEDDING_DIMENSION, FixtureEmbedder, hash_embed


def test_fixture_vectors_have_fixed_width_and_unit_length():
    vector = hash_embed("Northwind uses PostgreSQL")
    assert len(vector) == EMBEDDING_DIMENSION
    assert math.isclose(math.sqrt(sum(v * v for v in vector)), 1.0, rel_tol=1e-9)


def test_fixture_vectors_are_deterministic_and_distinguish_texts():
    assert hash_embed("order ledger") == hash_embed("order ledger")
    assert hash_embed("order ledger") != hash_embed("customs broker")


def test_empty_text_still_yields_a_non_zero_vector():
    vector = hash_embed("")
    assert any(value != 0.0 for value in vector)


async def test_fixture_embedder_batches_and_reports_its_name():
    embedder = FixtureEmbedder()
    vectors = await embedder.embed(["a b", "c d"])
    assert len(vectors) == 2 and all(len(v) == 384 for v in vectors)
    assert embedder.name.startswith("fixture")
