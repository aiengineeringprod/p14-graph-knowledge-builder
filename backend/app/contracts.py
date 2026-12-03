"""Versioned API and domain contracts. Extra request fields are rejected; model output is validated separately."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TENANT_PATTERN = r"^[A-Za-z0-9._-]+$"
MAX_TEXT_CHARS = 512 * 1024


class Classification(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


# Ordered from least to most sensitive. The index is the sensitivity rank stored with every node and edge.
CLASS_ORDER: tuple[Classification, ...] = tuple(Classification)

Role = Literal["reader", "contributor", "steward"]
ROLE_CLEARANCE: dict[str, Classification] = {
    "reader": Classification.INTERNAL,
    "contributor": Classification.CONFIDENTIAL,
    "steward": Classification.RESTRICTED,
}
WRITE_ROLES = frozenset({"contributor", "steward"})

# Closed vocabularies. Anything a model proposes outside these lists is rejected by the validator.
ENTITY_TYPES: tuple[str, ...] = (
    "Person",
    "Organization",
    "Product",
    "Technology",
    "Policy",
    "Location",
    "Concept",
)
PREDICATES: tuple[str, ...] = (
    "uses",
    "depends_on",
    "owns",
    "part_of",
    "works_for",
    "located_in",
    "governs",
    "related_to",
)
SIMULATIONS: tuple[str, ...] = ("none", "extractor_transient", "extractor_timeout", "commit_unknown")
RETRYABLE_CODES = frozenset({"DEPENDENCY_TIMEOUT", "DEPENDENCY_UNAVAILABLE"})


def at_most(clearance: Classification) -> list[str]:
    """Classification values a clearance may read (least sensitive first)."""
    return [c.value for c in CLASS_ORDER[: CLASS_ORDER.index(clearance) + 1]]


def sensitivity(value: str | Classification) -> int:
    return CLASS_ORDER.index(Classification(value))


def within_clearance(value: str | Classification, clearance: Classification) -> bool:
    return sensitivity(value) <= CLASS_ORDER.index(clearance)


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str, run_id: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.run_id = status, code, message, run_id


class PipelineFailure(Exception):
    """A stage failed with a stable code. status is the run's terminal state."""

    def __init__(self, code: str, message: str, status: str = "failed"):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    caller_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    role: Role


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: str
    run_id: str | None = Field(default=None, description="Set when a run was recorded before the failure.")


class DocumentSubmission(BaseModel):
    """Pasted document. Multipart uploads carry the same metadata as form fields."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "tenant_id": "learning-lab",
                    "caller_id": "local-engineer",
                    "purpose": "Build the vendor relationship graph",
                    "classification": "internal",
                    "filename": "vendor-register.md",
                    "text": "Northwind Logistics uses PostgreSQL for its order ledger.",
                    "simulate": "none",
                }
            ]
        },
    )
    tenant_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    caller_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    purpose: str = Field(min_length=5, max_length=200, description="Why this content is ingested.")
    classification: Classification = Classification.INTERNAL
    filename: str = Field(default="pasted-note.md", min_length=1, max_length=255)
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    simulate: Literal["none", "extractor_transient", "extractor_timeout", "commit_unknown"] = Field(
        default="none",
        description="Fault injection for learning and tests. Honoured only when FAULT_INJECTION_ENABLED=true.",
    )
    request_id: str | None = Field(default=None, max_length=64)

    @field_validator("text")
    @classmethod
    def no_nul(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("NUL characters are not accepted")
        return value


class RunStage(BaseModel):
    name: str
    status: Literal["pending", "running", "completed", "skipped", "failed"]
    duration_ms: int | None = None
    detail: str = ""


RunStatus = Literal["running", "completed", "failed", "timed_out", "unknown_outcome"]


class RunView(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "7b1c0e7e-3f1a-4d52-9d1e-2a0d5d1f8c11",
                    "status": "completed",
                    "outcome": "created",
                    "filename": "vendor-register.md",
                    "classification": "internal",
                    "node_count": 3,
                    "edge_count": 1,
                    "rejected_count": 0,
                    "extractor": "fixture-lexicon-v1",
                    "stages": [{"name": "load", "status": "completed", "duration_ms": 1, "detail": "70 bytes"}],
                }
            ]
        }
    )
    id: str
    tenant_id: str
    caller_id: str
    purpose: str
    filename: str
    classification: Classification
    status: RunStatus
    outcome: Literal["created", "unchanged"] | None = None
    document_id: str | None = None
    content_hash: str | None = None
    node_count: int = 0
    edge_count: int = 0
    rejected_count: int = 0
    extractor: str = ""
    embedding_model: str = ""
    error_code: str | None = None
    simulate: str = "none"
    stages: list[RunStage]
    trace_id: str
    created_at: datetime
    updated_at: datetime


class DocumentSummary(BaseModel):
    id: str
    filename: str
    version: int
    classification: Classification
    content_hash: str
    chunk_count: int
    node_count: int
    edge_count: int
    created_at: datetime


class ChunkPreview(BaseModel):
    chunk_index: int
    char_start: int
    char_end: int
    pii_kinds: list[str]
    preview: str = Field(description="First 160 characters of the redacted chunk text.")


class DocumentDetail(DocumentSummary):
    chunks: list[ChunkPreview]


class NodeView(BaseModel):
    id: str
    name: str
    entity_type: str
    description: str
    classification: Classification
    mention_count: int
    degree: int = 0


class EdgeView(BaseModel):
    id: str
    source_id: str
    target_id: str
    source_name: str
    target_name: str
    predicate: str
    classification: Classification
    support_count: int


class GraphView(BaseModel):
    clearance: Classification
    nodes: list[NodeView]
    edges: list[EdgeView]
    truncated: bool = Field(description="True when more visible nodes exist than the limit returned.")


class ProvenanceItem(BaseModel):
    document_id: str
    filename: str
    chunk_index: int
    evidence: str = Field(description="Grounded quotation from the redacted chunk, at most 240 characters.")
    extractor: str
    run_id: str | None
    classification: Classification
    created_at: datetime


class NodeDetail(NodeView):
    provenance: list[ProvenanceItem]


class EdgeDetail(EdgeView):
    provenance: list[ProvenanceItem]


class SearchRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"query": "Which systems depend on the ledger?", "top_k": 5}]},
    )
    query: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)


class NodeHit(BaseModel):
    node: NodeView
    score: float = Field(description="Cosine similarity between the query and the node embedding.")


class SearchResponse(BaseModel):
    clearance: Classification
    hits: list[NodeHit]
