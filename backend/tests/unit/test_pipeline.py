"""Pipeline state transitions with an in-memory writer. No database, no network."""

import asyncio
from dataclasses import dataclass, field

from app.contracts import PipelineFailure
from app.extraction.base import ExtractionProposal
from app.extraction.fixture import FixtureExtractor
from app.extraction.validate import ProposalValidator
from app.graph.writer import CommitOutcomeUnknown, CommitResult
from app.ingestion.embed import FixtureEmbedder
from app.ingestion.pipeline import IngestionPipeline, PipelineSettings

DOC = b"Northwind Logistics uses PostgreSQL for the Order Ledger.\n\nThe Order Ledger depends on PostgreSQL.\n"


@dataclass
class MemoryWriter:
    embedding_model: str = "fixture"
    documents: dict[str, dict] = field(default_factory=dict)
    commits: int = 0
    unknown_after_commit: bool = False

    async def find_document(self, tenant_id, content_hash):
        return self.documents.get(content_hash)

    async def commit(self, *, content_hash, chunks, nodes, edges, **_):
        self.commits += 1
        node_keys = {n.key for n in nodes}
        edge_keys = {(e.source_key, e.predicate, e.target_key) for e in edges}
        doc_id = f"doc-{self.commits}"
        self.documents[content_hash] = {"id": doc_id, "node_count": len(node_keys), "edge_count": len(edge_keys)}
        if self.unknown_after_commit:
            raise CommitOutcomeUnknown("lost response")
        return CommitResult(doc_id, True, len(node_keys), len(edge_keys))


class FlakyExtractor(FixtureExtractor):
    def __init__(self, failures: int, code: str = "DEPENDENCY_UNAVAILABLE"):
        self.failures, self.code, self.calls = failures, code, 0

    async def extract(self, chunk_text: str) -> ExtractionProposal:
        self.calls += 1
        if self.failures > 0:
            self.failures -= 1
            raise PipelineFailure(self.code, "transient")
        return await super().extract(chunk_text)


def pipeline(writer=None, extractor=None, **settings) -> IngestionPipeline:
    base = dict(
        max_bytes=512 * 1024,
        max_chunks=40,
        chunk_max_chars=800,
        deadline_seconds=5.0,
        max_retries=2,
        backoff_seconds=0.0,
    )
    base.update(settings)
    return IngestionPipeline(
        writer=writer or MemoryWriter(),
        extractor=extractor or FixtureExtractor(),
        embedder=FixtureEmbedder(),
        validator=ProposalValidator(),
        settings=PipelineSettings(**base),
    )


async def run(p, data=DOC, simulate="none", filename="vendor.md", classification="internal"):
    return await p.run(
        tenant_id="lab",
        caller_id="eng",
        run_id="00000000-0000-4000-8000-000000000001",
        filename=filename,
        data=data,
        classification=classification,
        simulate=simulate,
    )


def stage(result, name):
    return next(item for item in result.stages if item["name"] == name)


async def test_new_document_completes_created_with_all_stages_recorded():
    result = await run(pipeline())
    assert result.status == "completed" and result.outcome == "created"
    assert result.node_count == 3 and result.edge_count == 2
    assert [s["name"] for s in result.stages] == ["load", "redact", "chunk", "extract", "validate", "embed", "store"]
    assert all(s["status"] == "completed" for s in result.stages)


async def test_identical_resubmission_is_unchanged_and_skips_model_calls():
    writer = MemoryWriter()
    extractor = FlakyExtractor(0)
    p = pipeline(writer, extractor)
    await run(p)
    calls_after_first = extractor.calls
    second = await run(p)
    assert second.status == "completed" and second.outcome == "unchanged"
    assert extractor.calls == calls_after_first
    assert stage(second, "extract")["status"] == "skipped"


async def test_chunk_budget_is_enforced_before_any_model_call():
    extractor = FlakyExtractor(0)
    big = ("Northwind Logistics uses PostgreSQL. " * 60 + "\n\n").encode() * 3
    result = await run(pipeline(extractor=extractor, max_chunks=2, chunk_max_chars=200), data=big)
    assert result.status == "failed" and result.error_code == "BUDGET_EXCEEDED"
    assert extractor.calls == 0


async def test_transient_extractor_fault_is_retried_within_the_bound():
    extractor = FlakyExtractor(failures=2)
    result = await run(pipeline(extractor=extractor, max_retries=2))
    assert result.status == "completed"
    assert "2 retries" in stage(result, "extract")["detail"]


async def test_retry_bound_exhausted_reports_timed_out_for_timeouts_and_stores_nothing():
    writer = MemoryWriter()
    result = await run(pipeline(writer, FlakyExtractor(failures=10, code="DEPENDENCY_TIMEOUT"), max_retries=2))
    assert result.status == "timed_out" and result.error_code == "DEPENDENCY_TIMEOUT"
    assert writer.commits == 0
    assert stage(result, "store")["status"] == "skipped"


async def test_structural_failure_is_not_retried():
    extractor = FlakyExtractor(failures=10, code="EXTRACTION_INVALID_OUTPUT")
    result = await run(pipeline(extractor=extractor, max_retries=5))
    assert result.status == "failed" and extractor.calls == 1


async def test_deadline_stops_the_run_before_any_write():
    class SlowExtractor(FixtureExtractor):
        async def extract(self, chunk_text):
            await asyncio.sleep(1.0)
            return await super().extract(chunk_text)

    writer = MemoryWriter()
    result = await run(pipeline(writer, SlowExtractor(), deadline_seconds=0.05))
    assert result.status == "timed_out" and result.error_code == "DEADLINE_EXCEEDED"
    assert writer.commits == 0


async def test_lost_commit_response_is_reported_as_unknown_outcome():
    writer = MemoryWriter(unknown_after_commit=True)
    result = await run(pipeline(writer), simulate="commit_unknown")
    assert result.status == "unknown_outcome" and result.error_code == "COMMIT_OUTCOME_UNKNOWN"
    assert stage(result, "store")["status"] == "failed"


async def test_unsupported_type_and_empty_input_fail_at_load_with_no_writes():
    writer = MemoryWriter()
    bad_type = await run(pipeline(writer), filename="payload.exe")
    assert bad_type.status == "failed" and bad_type.error_code == "UNSUPPORTED_FILE_TYPE"
    assert stage(bad_type, "load")["status"] == "failed"
    empty = await run(pipeline(writer), data=b"   \n")
    assert empty.error_code == "EMPTY_DOCUMENT"
    assert writer.commits == 0


async def test_pii_is_redacted_before_extraction_and_recorded_in_the_redact_stage():
    seen = []

    class Recording(FixtureExtractor):
        async def extract(self, chunk_text):
            seen.append(chunk_text)
            return await super().extract(chunk_text)

    result = await run(pipeline(extractor=Recording()), data=b"Mail ana@example.com about Northwind Logistics.\n")
    assert "PII kinds: EMAIL" in stage(result, "redact")["detail"]
    assert all("ana@example.com" not in text for text in seen)
