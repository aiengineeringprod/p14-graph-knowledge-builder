"""Helpers for API-level tests: a running app against an isolated database, and scripted extractors."""

import os
from contextlib import asynccontextmanager
from uuid import uuid4

from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.contracts import Principal
from app.extraction.base import ExtractionProposal
from app.extraction.fixture import FixtureExtractor
from app.ingestion.embed import FixtureEmbedder
from app.main import create_app

STEWARD = "test-steward-" + "a" * 40
CONTRIB = "test-contrib-" + "b" * 40
READER = "test-reader-" + "c" * 40
OTHER = "test-other-" + "d" * 40


class ScriptedExtractor:
    """Returns a fixed proposal. Used to play the part of a hostile or faulty model."""

    name = "scripted-test"

    def __init__(self, proposal: ExtractionProposal):
        self.proposal = proposal

    async def extract(self, chunk_text: str) -> ExtractionProposal:
        return self.proposal


@asynccontextmanager
async def running_app(extractor=None, database_url=None, **overrides):
    url = database_url or os.environ.get("TEST_DATABASE_URL", "")
    if not url or not url.rsplit("/", 1)[-1].startswith("p14_test"):
        raise RuntimeError("Set TEST_DATABASE_URL to an isolated PostgreSQL database named p14_test*")
    tenant = f"test-{uuid4().hex[:12]}"
    keys = {
        STEWARD: Principal(tenant_id=tenant, caller_id="engineer", role="steward"),
        CONTRIB: Principal(tenant_id=tenant, caller_id="contrib", role="contributor"),
        READER: Principal(tenant_id=tenant, caller_id="viewer", role="reader"),
        OTHER: Principal(tenant_id=f"other-{tenant}", caller_id="other", role="steward"),
    }
    settings_args = dict(
        database_url=url,
        auth_keys=keys,
        fault_injection_enabled=True,
        retry_backoff_seconds=0.0,
        run_deadline_seconds=10.0,
        model_max_retries=2,
    )
    settings_args.update(overrides)
    settings = Settings(**settings_args)
    app = create_app(settings, extractor=extractor or FixtureExtractor(), embedder=FixtureEmbedder())
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            yield http, app, tenant
