from app.extraction.base import EntityProposal, ExtractionProposal, RelationProposal
from app.extraction.validate import MAX_ENTITIES, ProposalValidator, canonical_key, squash

CHUNK = "Northwind Logistics uses PostgreSQL.  The Order Ledger depends on PostgreSQL."


def entity(name, kind="Organization", mention=None):
    return EntityProposal(name=name, entity_type=kind, mention=mention or name, description="")


def relation(source, predicate, target, evidence="Northwind Logistics uses PostgreSQL."):
    return RelationProposal(source=source, predicate=predicate, target=target, evidence=evidence)


def test_grounded_entities_and_relation_are_accepted():
    proposal = ExtractionProposal(
        entities=[entity("Northwind Logistics"), entity("PostgreSQL", "Technology")],
        relations=[relation("Northwind Logistics", "uses", "PostgreSQL")],
    )
    outcome = ProposalValidator().validate(proposal, CHUNK)
    assert {n.key for n in outcome.nodes} == {"northwind logistics", "postgresql"}
    assert [(e.source_key, e.predicate, e.target_key) for e in outcome.edges] == [
        ("northwind logistics", "uses", "postgresql")
    ]
    assert outcome.rejected_count == 0


def test_entity_absent_from_the_chunk_is_rejected_as_ungrounded():
    outcome = ProposalValidator().validate(ExtractionProposal(entities=[entity("Acme Quantum")]), CHUNK)
    assert outcome.nodes == [] and outcome.rejections == {"entity_ungrounded": 1}


def test_unknown_type_and_predicate_are_rejected():
    proposal = ExtractionProposal(
        entities=[entity("PostgreSQL", "Database")],
        relations=[relation("Northwind Logistics", "owns_all_of", "PostgreSQL")],
    )
    outcome = ProposalValidator().validate(proposal, CHUNK)
    assert outcome.rejections.get("entity_type_unknown") == 1
    assert outcome.rejections.get("relation_predicate_unknown") == 1


def test_relation_to_an_unproposed_entity_is_rejected():
    proposal = ExtractionProposal(
        entities=[entity("Northwind Logistics")],
        relations=[relation("Northwind Logistics", "uses", "PostgreSQL")],
    )
    assert ProposalValidator().validate(proposal, CHUNK).rejections == {"relation_endpoint_unknown": 1}


def test_evidence_must_be_a_quotation_from_the_chunk():
    proposal = ExtractionProposal(
        entities=[entity("Northwind Logistics"), entity("PostgreSQL", "Technology")],
        relations=[relation("Northwind Logistics", "owns", "PostgreSQL", evidence="Northwind owns PostgreSQL.")],
    )
    assert ProposalValidator().validate(proposal, CHUNK).rejections == {"relation_ungrounded": 1}


def test_self_loops_and_duplicate_triples_are_rejected():
    proposal = ExtractionProposal(
        entities=[entity("Northwind Logistics"), entity("PostgreSQL", "Technology")],
        relations=[
            relation("Northwind Logistics", "uses", "Northwind Logistics"),
            relation("Northwind Logistics", "uses", "PostgreSQL"),
            relation("northwind logistics", "uses", "postgresql"),
        ],
    )
    outcome = ProposalValidator().validate(proposal, CHUNK)
    assert outcome.rejections == {"relation_self_loop": 1, "relation_duplicate": 1}
    assert len(outcome.edges) == 1


def test_entity_limit_boundary_accepts_exactly_the_maximum():
    names = [f"Vendor {i:03d}" for i in range(MAX_ENTITIES + 1)]
    chunk = " ".join(names)
    proposal = ExtractionProposal(entities=[entity(name) for name in names])
    outcome = ProposalValidator().validate(proposal, chunk)
    assert len(outcome.nodes) == MAX_ENTITIES and outcome.rejections == {"entity_limit": 1}


def test_schema_rejections_from_the_adapter_are_counted_not_lost():
    outcome = ProposalValidator().validate(
        ExtractionProposal(schema_rejections=["entity_schema_invalid", "entity_schema_invalid"]), CHUNK
    )
    assert outcome.rejections == {"entity_schema_invalid": 2}


def test_canonical_key_normalises_unicode_case_and_whitespace():
    assert canonical_key("  Northwind  LOGISTICS. ") == "northwind logistics"
    assert squash("Ｐｏｓｔｇｒｅｓ") == "postgres"
