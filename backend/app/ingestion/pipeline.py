"""The ingestion run: load -> redact -> chunk -> extract -> validate -> embed -> store.

Controls applied to every run:
- Deadline: load through embed run under one asyncio deadline. Nothing is written before the store stage, so a
  deadline cannot leave partial graph state. The store stage starts only if the deadline has not expired.
- Budget: a document that needs more than max_chunks extraction calls is rejected before any model call.
- Retries: transient extractor and embedder faults (timeout, unavailable) are retried with exponential backoff,
  at most max_retries times. Structural faults are never retried.
- Idempotency: a document whose content hash is already stored short-circuits to "unchanged". No model calls.
- Unknown outcome: if COMMIT is sent but its result is lost, the run is reported as unknown_outcome. Re-submitting
  the same content reconciles it, because the content hash is the natural key.

Fault injection (simulate=...) exists only so these behaviours can be demonstrated. The API refuses it unless
FAULT_INJECTION_ENABLED=true.
"""

import asyncio
import hashlib
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from time import perf_counter

from opentelemetry.trace import Status, StatusCode

from ..contracts import RETRYABLE_CODES, PipelineFailure
from ..extraction.base import ExtractionProposal, Extractor
from ..extraction.validate import ProposalValidator, ValidatedExtraction
from ..graph.writer import ChunkRow, CommitOutcomeUnknown, DatabaseUnavailable, EdgeWrite, GraphWriter, NodeWrite
from ..telemetry import extraction_rejections, runs_finished, stage_seconds, tracer
from .chunk import Chunk, chunk_text
from .embed import Embedder
from .load import load_document
from .redact import redact

STAGES = ("load", "redact", "chunk", "extract", "validate", "embed", "store")
TIMEOUT_CODES = frozenset({"DEPENDENCY_TIMEOUT", "DEADLINE_EXCEEDED"})
_SENTENCE_END = re.compile(r"[.!?\n]")


@dataclass(frozen=True)
class PipelineSettings:
    max_bytes: int = 512 * 1024
    max_chunks: int = 40
    chunk_max_chars: int = 800
    deadline_seconds: float = 20.0
    max_retries: int = 2
    backoff_seconds: float = 0.5


@dataclass
class PipelineResult:
    status: str = "running"
    outcome: str | None = None
    document_id: str | None = None
    content_hash: str | None = None
    node_count: int = 0
    edge_count: int = 0
    rejected_count: int = 0
    extractor: str = ""
    embedding_model: str = ""
    error_code: str | None = None
    stages: list[dict] = field(default_factory=list)


@dataclass
class StageLog:
    items: dict[str, dict] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in STAGES:
            self.items[name] = {"name": name, "status": "pending", "duration_ms": None, "detail": ""}

    def snapshot(self) -> list[dict]:
        return [dict(self.items[name]) for name in STAGES]

    def skip(self, name: str, detail: str) -> None:
        self.items[name].update(status="skipped", detail=detail)

    @contextmanager
    def run(self, name: str) -> Iterator[dict]:
        item = self.items[name]
        item["status"] = "running"
        started = perf_counter()
        try:
            with tracer.start_as_current_span(f"p14.{name}"):
                yield item
        except BaseException:
            item["status"] = "failed"
            raise
        else:
            item["status"] = "completed"
        finally:
            elapsed = perf_counter() - started
            item["duration_ms"] = int(elapsed * 1000)
            stage_seconds.labels(name).observe(elapsed)


def _evidence_for(chunk_text: str, mention: str) -> str:
    """The sentence containing the mention, clamped to 240 characters. Falls back to the chunk head."""
    found = re.search(re.escape(mention), chunk_text, re.IGNORECASE) if mention else None
    if found is None:
        return chunk_text[:240].strip()
    start = found.start()
    while start > 0 and not _SENTENCE_END.match(chunk_text[start - 1]):
        start -= 1
    end = found.end()
    while end < len(chunk_text) and not _SENTENCE_END.match(chunk_text[end]):
        end += 1
    return chunk_text[start : min(end + 1, len(chunk_text))].strip()[:240]


def _writes(validated: list[tuple[Chunk, ValidatedExtraction]], vectors: dict[str, list[float]]):
    nodes: list[NodeWrite] = []
    edges: list[EdgeWrite] = []
    for chunk, outcome in validated:
        for node in outcome.nodes:
            nodes.append(
                NodeWrite(
                    key=node.key,
                    name=node.name,
                    entity_type=node.entity_type,
                    description=node.description,
                    chunk_index=chunk.index,
                    evidence=_evidence_for(chunk.text, node.name),
                    embedding=vectors[node.key],
                )
            )
        for edge in outcome.edges:
            edges.append(
                EdgeWrite(
                    source_key=edge.source_key,
                    predicate=edge.predicate,
                    target_key=edge.target_key,
                    chunk_index=chunk.index,
                    evidence=edge.evidence[:240],
                )
            )
    return nodes, edges


class IngestionPipeline:
    def __init__(
        self,
        *,
        writer: GraphWriter,
        extractor: Extractor,
        embedder: Embedder,
        validator: ProposalValidator,
        settings: PipelineSettings,
    ) -> None:
        self.writer = writer
        self.extractor = extractor
        self.embedder = embedder
        self.validator = validator
        self.settings = settings

    async def run(
        self,
        *,
        tenant_id: str,
        caller_id: str,
        run_id: str,
        filename: str,
        data: bytes,
        classification: str,
        simulate: str = "none",
    ) -> PipelineResult:
        log = StageLog()
        result = PipelineResult(extractor=self.extractor.name, embedding_model=self.embedder.name)
        content_hash = hashlib.sha256(data).hexdigest()
        result.content_hash = content_hash
        current = "load"
        try:
            async with asyncio.timeout(self.settings.deadline_seconds):
                with log.run("load") as item:
                    document = load_document(filename, data, self.settings.max_bytes)
                    item["detail"] = f"{len(data)} bytes, {document.kind}"
                current = "redact"
                with log.run("redact") as item:
                    redaction = redact(document.text)
                    item["detail"] = f"PII kinds: {', '.join(redaction.kinds) or 'none'}"
                current = "chunk"
                with log.run("chunk") as item:
                    chunks = chunk_text(redaction.text, self.settings.chunk_max_chars)
                    if not chunks:
                        raise PipelineFailure("EMPTY_DOCUMENT", "Document has no text after normalisation")
                    if len(chunks) > self.settings.max_chunks:
                        raise PipelineFailure(
                            "BUDGET_EXCEEDED",
                            f"Document has {len(chunks)} chunks; limit is {self.settings.max_chunks}",
                        )
                    item["detail"] = f"{len(chunks)} chunks"

                existing = await self.writer.find_document(tenant_id, content_hash)
                if existing is not None:
                    for name in ("extract", "validate", "embed", "store"):
                        log.skip(name, "content already stored")
                    return self._finish(
                        result,
                        log,
                        status="completed",
                        outcome="unchanged",
                        document_id=existing["id"],
                        node_count=existing["node_count"],
                        edge_count=existing["edge_count"],
                    )

                current = "extract"
                with log.run("extract") as item:
                    proposals, retries = await self._extract(chunks, simulate)
                    item["detail"] = f"{len(chunks)} calls, {retries} retries"

                current = "validate"
                with log.run("validate") as item:
                    validated: list[tuple[Chunk, ValidatedExtraction]] = []
                    for chunk, proposal in proposals:
                        outcome = self.validator.validate(proposal, chunk.text)
                        for reason, count in outcome.rejections.items():
                            extraction_rejections.labels(reason).inc(count)
                            result.rejected_count += count
                        validated.append((chunk, outcome))
                    item["detail"] = f"{result.rejected_count} proposals rejected"

                current = "embed"
                with log.run("embed") as item:
                    unique: dict[str, str] = {}
                    for _, outcome in validated:
                        for node in outcome.nodes:
                            unique.setdefault(node.key, f"{node.name}. {node.entity_type}. {node.description}")
                    vectors: dict[str, list[float]] = {}
                    if unique:
                        embedded = await self.embedder.embed(list(unique.values()))
                        vectors = dict(zip(unique.keys(), embedded, strict=True))
                    item["detail"] = f"{len(vectors)} node vectors"
        except TimeoutError:
            return self._fail(result, log, current, "timed_out", "DEADLINE_EXCEEDED")
        except PipelineFailure as failure:
            status = "timed_out" if failure.code in TIMEOUT_CODES else failure.status
            return self._fail(result, log, current, status, failure.code)

        # Store runs outside the deadline so that a timeout can never interrupt a transaction after COMMIT is sent.
        chunk_rows = [
            ChunkRow(
                index=chunk.index,
                start=chunk.start,
                end=chunk.end,
                content_hash=hashlib.sha256(chunk.text.encode()).hexdigest(),
                preview=chunk.text[:160],
                pii_kinds=redaction.kinds if chunk.index == 0 else [],
            )
            for chunk in chunks
        ]
        node_writes, edge_writes = _writes(validated, vectors)
        try:
            with log.run("store") as item:
                committed = await self.writer.commit(
                    tenant_id=tenant_id,
                    caller_id=caller_id,
                    run_id=run_id,
                    filename=document.filename,
                    content_hash=content_hash,
                    classification=classification,
                    chunks=chunk_rows,
                    nodes=node_writes,
                    edges=edge_writes,
                    extractor=self.extractor.name,
                )
                if simulate == "commit_unknown":
                    raise CommitOutcomeUnknown("Simulated: COMMIT succeeded but the response was lost")
                item["detail"] = "one transaction" if committed.created else "already stored"
        except CommitOutcomeUnknown:
            return self._fail(result, log, "store", "unknown_outcome", "COMMIT_OUTCOME_UNKNOWN")
        except DatabaseUnavailable:
            return self._fail(result, log, "store", "failed", "DATABASE_UNAVAILABLE")

        outcome = "created" if committed.created else "unchanged"
        return self._finish(
            result,
            log,
            status="completed",
            outcome=outcome,
            document_id=committed.document_id,
            node_count=committed.node_count,
            edge_count=committed.edge_count,
        )

    async def _extract(self, chunks: list[Chunk], simulate: str) -> tuple[list[tuple[Chunk, ExtractionProposal]], int]:
        proposals: list[tuple[Chunk, ExtractionProposal]] = []
        retries = 0
        for chunk in chunks:
            attempt = 0
            while True:
                try:
                    if simulate == "extractor_timeout":
                        raise PipelineFailure("DEPENDENCY_TIMEOUT", "Simulated extractor timeout")
                    if simulate == "extractor_transient" and chunk.index == 0 and attempt == 0:
                        raise PipelineFailure("DEPENDENCY_UNAVAILABLE", "Simulated transient extractor fault")
                    proposal = await self.extractor.extract(chunk.text)
                    break
                except PipelineFailure as failure:
                    if failure.code not in RETRYABLE_CODES or attempt >= self.settings.max_retries:
                        raise
                    attempt += 1
                    retries += 1
                    await asyncio.sleep(self.settings.backoff_seconds * (2 ** (attempt - 1)))
            proposals.append((chunk, proposal))
        return proposals, retries

    def _finish(self, result: PipelineResult, log: StageLog, **fields) -> PipelineResult:
        for key, value in fields.items():
            setattr(result, key, value)
        result.stages = log.snapshot()
        runs_finished.labels(result.status, result.outcome or "none").inc()
        return result

    def _fail(self, result: PipelineResult, log: StageLog, current: str, status: str, code: str) -> PipelineResult:
        item = log.items[current]
        if item["status"] == "running":
            item["status"] = "failed"
        item["detail"] = code
        for name in STAGES:
            if log.items[name]["status"] == "pending":
                log.items[name]["status"] = "skipped"
        result.status = status
        result.error_code = code
        result.stages = log.snapshot()
        runs_finished.labels(status, "none").inc()
        span = tracer.start_span("p14.run.failure")
        span.set_status(Status(StatusCode.ERROR, code))
        span.end()
        return result
