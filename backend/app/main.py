"""FastAPI entry point: authentication, roles, clearance, graph routes and OpenAPI metadata."""

import hashlib
import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, Header, Query, Request, Response, UploadFile
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from .config import Settings
from .contracts import (
    ROLE_CLEARANCE,
    TENANT_PATTERN,
    WRITE_ROLES,
    Classification,
    DocumentDetail,
    DocumentSubmission,
    DocumentSummary,
    DomainError,
    EdgeDetail,
    ErrorBody,
    ErrorResponse,
    GraphView,
    NodeDetail,
    PipelineFailure,
    Principal,
    RunView,
    SearchRequest,
    SearchResponse,
    at_most,
    within_clearance,
)
from .db import create_engine_for, initialize_schema, vector_extension_ready
from .extraction.validate import ProposalValidator
from .graph.reader import GraphReader
from .graph.writer import GraphWriter
from .ingestion.load import sanitize_filename
from .ingestion.pipeline import IngestionPipeline, PipelineSettings
from .providers import build_embedder, build_extractor
from .runs import RunStore
from .telemetry import configure_tracing

logger = logging.getLogger("p14")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
APP_ROOT = Path(__file__).resolve().parent
VERSION = "1.0.0"

# Allowlist for the Code Explained page. Nothing outside this map is readable.
CODE_MODULES: dict[str, str] = {
    "pipeline": "ingestion/pipeline.py",
    "load": "ingestion/load.py",
    "redact": "ingestion/redact.py",
    "chunk": "ingestion/chunk.py",
    "base": "extraction/base.py",
    "fixture": "extraction/fixture.py",
    "azure_chat": "extraction/azure_chat.py",
    "validate": "extraction/validate.py",
    "writer": "graph/writer.py",
    "reader": "graph/reader.py",
    "runs": "runs.py",
    "embed": "ingestion/embed.py",
    "api": "main.py",
}

# Failure codes map to HTTP status. Content problems are 4xx; dependency problems are 5xx.
FAILURE_HTTP: dict[str, int] = {
    "UNSUPPORTED_FILE_TYPE": 422,
    "FILENAME_INVALID": 422,
    "EMPTY_DOCUMENT": 422,
    "ENCODING_INVALID": 422,
    "BINARY_CONTENT_REJECTED": 422,
    "BUDGET_EXCEEDED": 422,
    "DOCUMENT_TOO_LARGE": 413,
    "EXTRACTION_INVALID_OUTPUT": 502,
    "EXTRACTION_REJECTED": 502,
    "EMBEDDING_REJECTED": 502,
    "EMBEDDING_CONTRACT_VIOLATION": 502,
    "DEPENDENCY_UNAVAILABLE": 502,
    "DATABASE_UNAVAILABLE": 503,
    "DEPENDENCY_TIMEOUT": 504,
    "DEADLINE_EXCEEDED": 504,
    "RUN_INTERRUPTED": 500,
    "INTERNAL_FAILURE": 500,
}
MESSAGES: dict[str, str] = {
    "UNSUPPORTED_FILE_TYPE": "Allowed types: .txt, .md, .markdown, .html, .htm",
    "BUDGET_EXCEEDED": "The document needs more extraction calls than the budget allows. Split it.",
    "DEADLINE_EXCEEDED": "The run hit its deadline before any graph write. Nothing was stored; retry later.",
    "DEPENDENCY_TIMEOUT": "The extraction or embedding dependency timed out after bounded retries. Nothing was stored.",
    "DEPENDENCY_UNAVAILABLE": "The extraction or embedding dependency failed after bounded retries. Nothing was stored.",
    "DATABASE_UNAVAILABLE": "The database write failed before COMMIT. Nothing was stored.",
    "COMMIT_OUTCOME_UNKNOWN": "COMMIT was sent but not confirmed. Re-submit the same content to reconcile.",
}


def preview(text: str, limit: int = 160) -> str:
    return text if len(text) <= limit else text[:limit] + "..."


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
OptionalIdempotencyKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$"),
]
SimulateField = Literal["none", "extractor_transient", "extractor_timeout", "commit_unknown"]


class Capacity:
    """Bounded concurrency. Submissions beyond the limit are refused, not queued."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.active = 0

    def try_acquire(self) -> bool:
        if self.active >= self.limit:
            return False
        self.active += 1
        return True

    def release(self) -> None:
        self.active -= 1


def check_identity(tenant_id: str, caller_id: str, principal: Principal) -> None:
    if tenant_id != principal.tenant_id or caller_id != principal.caller_id:
        raise DomainError(403, "IDENTITY_MISMATCH", "Tenant and caller must match the credential")


def require_writer(principal: Principal) -> None:
    if principal.role not in WRITE_ROLES:
        raise DomainError(403, "ROLE_REQUIRED", "This action requires contributor or steward role")


def classes_for(principal: Principal) -> list[str]:
    return at_most(ROLE_CLEARANCE[principal.role])


def fingerprint_of(tenant: str, filename: str, classification: str, data: bytes, simulate: str) -> str:
    digest = hashlib.sha256(data).hexdigest()
    return hashlib.sha256(f"{tenant}|{filename}|{classification}|{digest}|{simulate}".encode()).hexdigest()


def run_response(row: dict, *, created: bool, request: Request) -> JSONResponse:
    view = RunView.model_validate(row).model_dump(mode="json")
    status, outcome, code = row["status"], row.get("outcome"), row.get("error_code")
    if status == "completed":
        return JSONResponse(view, status_code=201 if created and outcome == "created" else 200)
    if status in ("running", "unknown_outcome"):
        return JSONResponse(view, status_code=202, headers={"Location": f"/api/v1/ingestions/{row['id']}"})
    http = FAILURE_HTTP.get(code or "", 500)
    body = ErrorResponse(
        error=ErrorBody(code=code or "INTERNAL_FAILURE", message=MESSAGES.get(code or "", "Run failed")),
        request_id=request.state.request_id,
        run_id=row["id"],
    )
    return JSONResponse(body.model_dump(mode="json"), status_code=http)


def create_app(settings: Settings | None = None, extractor=None, embedder=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        engine = create_engine_for(configured.database_url)
        active_embedder = embedder or build_embedder(configured)
        active_extractor = extractor or build_extractor(configured)
        writer = GraphWriter(engine, embedding_model=active_embedder.name)
        validator = ProposalValidator()
        pipeline = IngestionPipeline(
            writer=writer,
            extractor=active_extractor,
            embedder=active_embedder,
            validator=validator,
            settings=PipelineSettings(
                max_bytes=configured.max_document_bytes,
                max_chunks=configured.max_chunks,
                chunk_max_chars=configured.chunk_max_chars,
                deadline_seconds=configured.run_deadline_seconds,
                max_retries=configured.model_max_retries,
                backoff_seconds=configured.retry_backoff_seconds,
            ),
        )
        app.state.settings = configured
        app.state.engine = engine
        app.state.embedder = active_embedder
        app.state.extractor = active_extractor
        app.state.writer = writer
        app.state.reader = GraphReader(engine)
        app.state.runs = RunStore(engine)
        app.state.pipeline = pipeline
        app.state.capacity = Capacity(configured.max_concurrent_runs)
        tracing = configure_tracing()
        try:
            await initialize_schema(engine)
            reconciled = await app.state.runs.reconcile()
            if reconciled:
                logger.warning("reconciled_interrupted_runs count=%s", reconciled)
            yield
        finally:
            await engine.dispose()
            for component in (active_embedder, active_extractor):
                if hasattr(component, "aclose"):
                    await component.aclose()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P14 | Graph Knowledge Builder",
        version=VERSION,
        description=(
            "Extract entities and relations from governed documents into a tenant-scoped property graph. "
            "Every node and edge carries provenance: the document, the chunk and a grounded quotation. "
            "Model proposals are validated before any write, re-ingesting identical content is a no-op, and "
            "every request requires X-API-Key. Tenant, caller and role come from the credential; clearance "
            "limits which classifications a caller can ingest, read or delete."
        ),
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 413, 422, 429, 502, 503, 504)},
        swagger_ui_parameters={"persistAuthorization": False},
        openapi_tags=[
            {"name": "Documents", "description": "Ingest, list, inspect and retract documents."},
            {"name": "Runs", "description": "Ingestion run ledger: status, stage timings and error codes."},
            {"name": "Graph", "description": "Read the property graph and its provenance within clearance."},
            {"name": "Session", "description": "Identity, clearance and the active model adapter."},
            {"name": "Operations", "description": "Liveness, readiness and metrics."},
            {"name": "Learning", "description": "Allowlisted source for the Code Explained page."},
        ],
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str, run_id: str | None = None):
        body = ErrorResponse(
            error=ErrorBody(code=code, message=message),
            request_id=getattr(request.state, "request_id", str(uuid4())),
            run_id=run_id,
        )
        return JSONResponse(status_code=status, content=body.model_dump(mode="json"))

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message, exc.run_id)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request values: they can contain personal data.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        logger.warning("validation_rejected request_id=%s", request.state.request_id)
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database and pgvector readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            if not await vector_extension_ready(request.app.state.engine):
                raise DomainError(503, "VECTOR_EXTENSION_MISSING", "pgvector extension is not installed")
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready"}

    @app.get("/api/v1/session", tags=["Session"], summary="Identity, clearance and active model adapter")
    async def session(request: Request, principal: Identity) -> dict:
        return {
            **principal.model_dump(),
            "clearance": ROLE_CLEARANCE[principal.role].value,
            "provider": request.app.state.settings.provider,
            "extractor": request.app.state.extractor.name,
            "embedding_model": request.app.state.embedder.name,
            "embedding_dimension": request.app.state.embedder.dimension,
            "fault_injection": request.app.state.settings.fault_injection_enabled,
        }

    @app.get("/metrics", tags=["Operations"], summary="Steward-only Prometheus metrics")
    async def metrics(principal: Identity) -> Response:
        if principal.role != "steward":
            raise DomainError(403, "STEWARD_REQUIRED", "Metrics require a steward identity")
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.get("/api/v1/code/{module}", tags=["Learning"], summary="Allowlisted source for Code Explained")
    async def code(module: str, principal: Identity) -> dict[str, str]:
        relative = CODE_MODULES.get(module)
        if relative is None:
            raise DomainError(404, "MODULE_NOT_ALLOWED", "Module is not on the learning allowlist")
        return {
            "module": module,
            "path": f"backend/app/{relative}",
            "source": (APP_ROOT / relative).read_text(encoding="utf-8"),
        }

    async def accept(
        request: Request,
        response: Response,
        principal: Principal,
        *,
        tenant_id: str,
        caller_id: str,
        purpose: str,
        classification: Classification,
        filename: str,
        data: bytes,
        request_id: str,
        idempotency_key: str | None,
        simulate: str,
    ) -> JSONResponse:
        check_identity(tenant_id, caller_id, principal)
        require_writer(principal)
        if not within_clearance(classification, ROLE_CLEARANCE[principal.role]):
            raise DomainError(
                403,
                "CLASSIFICATION_NOT_PERMITTED",
                f"Role {principal.role} cannot ingest {classification.value} content",
            )
        settings_ = request.app.state.settings
        if len(data) > settings_.max_document_bytes:
            raise DomainError(413, "DOCUMENT_TOO_LARGE", f"Limit is {settings_.max_document_bytes} bytes")
        if simulate != "none" and not settings_.fault_injection_enabled:
            raise DomainError(422, "FAULT_INJECTION_DISABLED", "Set FAULT_INJECTION_ENABLED=true to simulate faults")
        try:
            safe_name = sanitize_filename(filename)
        except PipelineFailure as failure:
            raise DomainError(422, failure.code, failure.message) from failure

        capacity: Capacity = request.app.state.capacity
        if not capacity.try_acquire():
            raise DomainError(429, "CAPACITY_EXHAUSTED", "Too many ingestion runs are active. Retry shortly.")
        runs: RunStore = request.app.state.runs
        try:
            row, created = await runs.claim(
                tenant_id=principal.tenant_id,
                caller_id=principal.caller_id,
                purpose=purpose,
                filename=safe_name,
                classification=classification.value,
                fingerprint=fingerprint_of(principal.tenant_id, safe_name, classification.value, data, simulate),
                idempotency_key=idempotency_key,
                simulate=simulate,
                request_id=request_id,
                stages=[],
            )
            if not created:
                if row["fingerprint"] != fingerprint_of(
                    principal.tenant_id, safe_name, classification.value, data, simulate
                ):
                    raise DomainError(409, "IDEMPOTENCY_CONFLICT", "This Idempotency-Key was used for other content")
                return run_response(row, created=False, request=request)

            try:
                result = await request.app.state.pipeline.run(
                    tenant_id=principal.tenant_id,
                    caller_id=principal.caller_id,
                    run_id=row["id"],
                    filename=safe_name,
                    data=data,
                    classification=classification.value,
                    simulate=simulate,
                )
            except SQLAlchemyError:
                result = _crashed("DATABASE_UNAVAILABLE")
                row = await runs.finish(row["id"], result)
                return run_response(row, created=True, request=request)
            except Exception:
                row = await runs.finish(row["id"], _crashed("INTERNAL_FAILURE"))
                raise
            row = await runs.finish(row["id"], _as_dict(result))
            await runs.audit(
                tenant_id=principal.tenant_id,
                actor=principal.caller_id,
                action="ingest",
                resource=f"document:{row.get('document_id') or 'none'}",
                outcome=row["status"],
                request_id=request_id,
            )
            return run_response(row, created=True, request=request)
        finally:
            capacity.release()

    @app.post(
        "/api/v1/documents",
        response_model=RunView,
        status_code=201,
        tags=["Documents"],
        summary="Paste a document as text and run the graph pipeline",
        responses={
            200: {"model": RunView, "description": "Identical content was already stored (unchanged)."},
            202: {"model": RunView, "description": "Run still in progress, or COMMIT outcome unknown."},
        },
    )
    async def submit_text(
        body: DocumentSubmission,
        request: Request,
        response: Response,
        principal: Identity,
        idempotency_key: OptionalIdempotencyKey = None,
    ):
        return await accept(
            request,
            response,
            principal,
            tenant_id=body.tenant_id,
            caller_id=body.caller_id,
            purpose=body.purpose,
            classification=body.classification,
            filename=body.filename,
            data=body.text.encode("utf-8"),
            request_id=body.request_id or request.state.request_id,
            idempotency_key=idempotency_key,
            simulate=body.simulate,
        )

    @app.post(
        "/api/v1/documents/upload",
        response_model=RunView,
        status_code=201,
        tags=["Documents"],
        summary="Upload one UTF-8 file (.txt, .md, .html) and run the graph pipeline",
    )
    async def submit_upload(
        request: Request,
        response: Response,
        principal: Identity,
        file: Annotated[UploadFile, File(description="One .txt, .md, .markdown, .html or .htm file")],
        tenant_id: Annotated[str, Form(min_length=1, max_length=80, pattern=TENANT_PATTERN)],
        caller_id: Annotated[str, Form(min_length=1, max_length=80, pattern=TENANT_PATTERN)],
        purpose: Annotated[str, Form(min_length=5, max_length=200)],
        classification: Annotated[Classification, Form()] = Classification.INTERNAL,
        simulate: Annotated[SimulateField, Form()] = "none",
        idempotency_key: OptionalIdempotencyKey = None,
    ):
        limit = request.app.state.settings.max_document_bytes
        data = await file.read(limit + 1)
        return await accept(
            request,
            response,
            principal,
            tenant_id=tenant_id,
            caller_id=caller_id,
            purpose=purpose,
            classification=classification,
            filename=file.filename or "upload.md",
            data=data,
            request_id=request.state.request_id,
            idempotency_key=idempotency_key,
            simulate=simulate,
        )

    @app.get(
        "/api/v1/ingestions",
        response_model=list[RunView],
        tags=["Runs"],
        summary="Latest 50 ingestion runs in the authenticated tenant",
    )
    async def list_runs(request: Request, principal: Identity):
        rows = await request.app.state.runs.list_recent(principal.tenant_id)
        return [RunView.model_validate(row) for row in rows]

    @app.get(
        "/api/v1/ingestions/{run_id}",
        response_model=RunView,
        tags=["Runs"],
        summary="Run status with per-stage timings and error code",
    )
    async def get_run(run_id: str, request: Request, principal: Identity):
        row = await request.app.state.runs.get(principal.tenant_id, run_id)
        if row is None:
            raise DomainError(404, "RUN_NOT_FOUND", "No ingestion run with that ID")
        return RunView.model_validate(row)

    @app.get(
        "/api/v1/documents",
        response_model=list[DocumentSummary],
        tags=["Documents"],
        summary="Ingested documents within the caller's clearance",
    )
    async def list_documents(request: Request, principal: Identity):
        rows = await request.app.state.reader.list_documents(principal.tenant_id, classes_for(principal))
        return [DocumentSummary.model_validate(row) for row in rows]

    @app.get(
        "/api/v1/documents/{document_id}",
        response_model=DocumentDetail,
        tags=["Documents"],
        summary="Document with redacted chunk previews",
    )
    async def get_document(document_id: str, request: Request, principal: Identity):
        row = await request.app.state.reader.document_detail(principal.tenant_id, classes_for(principal), document_id)
        if row is None:
            raise DomainError(404, "DOCUMENT_NOT_FOUND", "No readable document with that ID")
        return DocumentDetail.model_validate(row)

    @app.delete(
        "/api/v1/documents/{document_id}",
        tags=["Documents"],
        summary="Retract a document, its chunks and provenance, and any orphaned nodes or edges",
    )
    async def delete_document(document_id: str, request: Request, principal: Identity) -> dict:
        require_writer(principal)
        visible = await request.app.state.reader.document_detail(
            principal.tenant_id, classes_for(principal), document_id
        )
        if visible is None:
            raise DomainError(404, "DOCUMENT_NOT_FOUND", "No readable document with that ID")
        counts = await request.app.state.writer.retract_document(principal.tenant_id, document_id)
        if counts is None:
            raise DomainError(404, "DOCUMENT_NOT_FOUND", "No readable document with that ID")
        await request.app.state.runs.audit(
            tenant_id=principal.tenant_id,
            actor=principal.caller_id,
            action="retract",
            resource=f"document:{document_id}",
            outcome="deleted",
            request_id=request.state.request_id,
        )
        return {"document_id": document_id, "deleted": True, **counts}

    @app.get(
        "/api/v1/graph",
        response_model=GraphView,
        tags=["Graph"],
        summary="Overview subgraph: most-mentioned visible nodes and the edges between them",
    )
    async def graph_overview(
        request: Request,
        principal: Identity,
        limit: Annotated[int, Query(ge=1, le=200)] = 60,
    ):
        limit = min(limit, request.app.state.settings.graph_overview_limit * 3)
        payload = await request.app.state.reader.overview(principal.tenant_id, classes_for(principal), limit)
        return GraphView.model_validate({"clearance": ROLE_CLEARANCE[principal.role], **payload})

    @app.get(
        "/api/v1/graph/nodes/{node_id}",
        response_model=NodeDetail,
        tags=["Graph"],
        summary="One node with its provenance: documents, chunks and grounded evidence",
    )
    async def get_node(node_id: Annotated[int, PathParam(ge=1)], request: Request, principal: Identity):
        row = await request.app.state.reader.node_detail(principal.tenant_id, classes_for(principal), node_id)
        if row is None:
            raise DomainError(404, "GRAPH_ITEM_NOT_FOUND", "No readable node with that ID")
        return NodeDetail.model_validate(row)

    @app.get(
        "/api/v1/graph/edges/{edge_id}",
        response_model=EdgeDetail,
        tags=["Graph"],
        summary="One relation with its provenance",
    )
    async def get_edge(edge_id: Annotated[int, PathParam(ge=1)], request: Request, principal: Identity):
        row = await request.app.state.reader.edge_detail(principal.tenant_id, classes_for(principal), edge_id)
        if row is None:
            raise DomainError(404, "GRAPH_ITEM_NOT_FOUND", "No readable edge with that ID")
        return EdgeDetail.model_validate(row)

    @app.post(
        "/api/v1/graph/search",
        response_model=SearchResponse,
        tags=["Graph"],
        summary="Semantic search over node embeddings, within tenant and clearance",
    )
    async def graph_search(body: SearchRequest, request: Request, principal: Identity):
        vector = (await request.app.state.embedder.embed([body.query]))[0]
        hits = await request.app.state.reader.search(principal.tenant_id, classes_for(principal), vector, body.top_k)
        return SearchResponse.model_validate({"clearance": ROLE_CLEARANCE[principal.role], "hits": hits})

    return app


def _as_dict(result) -> dict:
    return {
        "status": result.status,
        "outcome": result.outcome,
        "document_id": result.document_id,
        "content_hash": result.content_hash,
        "node_count": result.node_count,
        "edge_count": result.edge_count,
        "rejected_count": result.rejected_count,
        "extractor": result.extractor,
        "embedding_model": result.embedding_model,
        "error_code": result.error_code,
        "stages": result.stages,
    }


def _crashed(code: str) -> dict:
    return {"status": "failed", "error_code": code, "stages": []}
