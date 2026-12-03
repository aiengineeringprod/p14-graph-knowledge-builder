"""API contract, authorisation, tenant isolation, idempotency and failure behaviour.

Requires TEST_DATABASE_URL pointing at an isolated PostgreSQL database named p14_test*.
"""

import pytest

from app.extraction.base import ExtractionProposal
from tests.helpers import CONTRIB, OTHER, READER, STEWARD, ScriptedExtractor, running_app

VENDOR = "Northwind Logistics uses PostgreSQL for the Order Ledger.\n\nBlue Harbor Tools owns the Warehouse Console.\n"


def body(text=VENDOR, filename="vendor.md", classification="internal", **extra):
    return {
        "tenant_id": None,
        "caller_id": None,
        "purpose": "Build the vendor graph",
        "text": text,
        "filename": filename,
        "classification": classification,
        **extra,
    }


def submit(http, tenant, key, payload, headers=None):
    data = {
        **payload,
        "tenant_id": tenant,
        "caller_id": "engineer"
        if key == STEWARD
        else ("contrib" if key == CONTRIB else ("viewer" if key == READER else "other")),
    }
    return http.post("/api/v1/documents", json=data, headers={"X-API-Key": key, **(headers or {})})


def auth(key):
    return {"X-API-Key": key}


async def test_missing_or_wrong_key_is_401_and_error_envelope_has_request_id():
    async with running_app() as (http, _, _):
        missing = await http.get("/api/v1/session")
        wrong = await http.get("/api/v1/session", headers=auth("wrong-" + "x" * 40))
    assert missing.status_code == 401 and wrong.status_code == 401
    assert missing.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert missing.json()["request_id"]


async def test_session_reports_role_clearance_and_active_adapter():
    async with running_app() as (http, _, tenant):
        session = (await http.get("/api/v1/session", headers=auth(CONTRIB))).json()
    assert session["tenant_id"] == tenant and session["clearance"] == "confidential"
    assert session["provider"] == "fixture" and session["extractor"] == "fixture-lexicon-v1"


async def test_identity_mismatch_and_reader_role_are_refused():
    async with running_app() as (http, _, tenant):
        mismatch = await http.post(
            "/api/v1/documents",
            headers=auth(STEWARD),
            json={**body(), "tenant_id": "someone-else", "caller_id": "engineer"},
        )
        reader = await submit(http, tenant, READER, body())
    assert mismatch.status_code == 403 and mismatch.json()["error"]["code"] == "IDENTITY_MISMATCH"
    assert reader.status_code == 403 and reader.json()["error"]["code"] == "ROLE_REQUIRED"


async def test_contributor_cannot_ingest_above_clearance():
    async with running_app() as (http, _, tenant):
        response = await submit(http, tenant, CONTRIB, body(classification="restricted"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CLASSIFICATION_NOT_PERMITTED"


async def test_ingest_creates_a_graph_then_identical_content_is_unchanged():
    async with running_app() as (http, _, tenant):
        created = await submit(http, tenant, STEWARD, body())
        again = await submit(http, tenant, STEWARD, body())
    assert created.status_code == 201 and created.json()["outcome"] == "created"
    assert created.json()["node_count"] == 5 and created.json()["edge_count"] == 2
    assert again.status_code == 200 and again.json()["outcome"] == "unchanged"
    assert again.json()["document_id"] == created.json()["document_id"]


async def test_idempotency_key_replays_the_stored_run_and_rejects_different_content():
    async with running_app() as (http, _, tenant):
        first = await submit(http, tenant, STEWARD, body(), headers={"Idempotency-Key": "run-42"})
        replay = await submit(http, tenant, STEWARD, body(), headers={"Idempotency-Key": "run-42"})
        conflict = await submit(
            http, tenant, STEWARD, body(text="Different text entirely."), headers={"Idempotency-Key": "run-42"}
        )
    assert replay.json()["id"] == first.json()["id"] and replay.status_code == 200
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_provenance_points_at_a_grounded_quotation_in_the_source_document():
    async with running_app() as (http, _, tenant):
        await submit(http, tenant, STEWARD, body())
        overview = (await http.get("/api/v1/graph", headers=auth(STEWARD))).json()
        edge = next(e for e in overview["edges"] if e["predicate"] == "uses")
        detail = (await http.get(f"/api/v1/graph/edges/{edge['id']}", headers=auth(STEWARD))).json()
    assert detail["source_name"] == "Northwind Logistics" and detail["target_name"] == "PostgreSQL"
    evidence = detail["provenance"][0]
    assert evidence["filename"] == "vendor.md"
    assert evidence["evidence"] in VENDOR


async def test_clearance_hides_restricted_graph_items_from_lower_roles():
    async with running_app() as (http, _, tenant):
        await submit(
            http,
            tenant,
            STEWARD,
            body(text="Maria Chen works for Northwind Logistics.", filename="x.md", classification="restricted"),
        )
        steward = (await http.get("/api/v1/graph", headers=auth(STEWARD))).json()
        reader = (await http.get("/api/v1/graph", headers=auth(READER))).json()
    assert any(n["name"] == "Maria Chen" for n in steward["nodes"])
    assert all(n["name"] != "Maria Chen" for n in reader["nodes"])
    assert all(n["classification"] != "restricted" for n in reader["nodes"])


async def test_other_tenant_sees_nothing_and_cannot_delete_or_read_runs():
    async with running_app() as (http, _, tenant):
        created = (await submit(http, tenant, STEWARD, body())).json()
        node_id = (await http.get("/api/v1/graph", headers=auth(STEWARD))).json()["nodes"][0]["id"]
        other_graph = (await http.get("/api/v1/graph", headers=auth(OTHER))).json()
        other_node = await http.get(f"/api/v1/graph/nodes/{node_id}", headers=auth(OTHER))
        other_delete = await http.delete(f"/api/v1/documents/{created['document_id']}", headers=auth(OTHER))
        other_run = await http.get(f"/api/v1/ingestions/{created['id']}", headers=auth(OTHER))
        still_there = await http.get(f"/api/v1/documents/{created['document_id']}", headers=auth(STEWARD))
    assert other_graph["nodes"] == []
    assert other_node.status_code == 404 and other_node.json()["error"]["code"] == "GRAPH_ITEM_NOT_FOUND"
    assert other_delete.status_code == 404 and other_run.status_code == 404
    assert still_there.status_code == 200


async def test_same_idempotency_key_in_another_tenant_is_an_independent_run():
    async with running_app() as (http, app, tenant):
        mine = await submit(http, tenant, STEWARD, body(), headers={"Idempotency-Key": "shared-key"})
        other = await submit(http, f"other-{tenant}", OTHER, body(), headers={"Idempotency-Key": "shared-key"})
    assert mine.status_code == 201 and other.status_code == 201 and mine.json()["id"] != other.json()["id"]


async def test_retraction_removes_the_document_and_its_orphaned_graph_items():
    async with running_app() as (http, _, tenant):
        created = (await submit(http, tenant, STEWARD, body())).json()
        deleted = await http.delete(f"/api/v1/documents/{created['document_id']}", headers=auth(STEWARD))
        overview = (await http.get("/api/v1/graph", headers=auth(STEWARD))).json()
        gone = await http.get(f"/api/v1/documents/{created['document_id']}", headers=auth(STEWARD))
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert overview["nodes"] == [] and gone.status_code == 404


async def test_reader_cannot_retract():
    async with running_app() as (http, _, tenant):
        created = (await submit(http, tenant, STEWARD, body())).json()
        response = await http.delete(f"/api/v1/documents/{created['document_id']}", headers=auth(READER))
    assert response.status_code == 403 and response.json()["error"]["code"] == "ROLE_REQUIRED"


async def test_fault_injection_is_refused_unless_enabled():
    async with running_app(fault_injection_enabled=False) as (http, _, tenant):
        response = await submit(http, tenant, STEWARD, body(simulate="extractor_timeout"))
    assert response.status_code == 422 and response.json()["error"]["code"] == "FAULT_INJECTION_DISABLED"


async def test_transient_extractor_fault_is_retried_and_the_run_completes():
    async with running_app() as (http, _, tenant):
        response = await submit(http, tenant, STEWARD, body(simulate="extractor_transient"))
    assert response.status_code == 201
    assert "1 retries" in next(s for s in response.json()["stages"] if s["name"] == "extract")["detail"]


async def test_timeout_after_bounded_retries_is_504_with_run_id_and_nothing_stored():
    async with running_app() as (http, _, tenant):
        response = await submit(http, tenant, STEWARD, body(simulate="extractor_timeout"))
        run = await http.get(f"/api/v1/ingestions/{response.json()['run_id']}", headers=auth(STEWARD))
        overview = (await http.get("/api/v1/graph", headers=auth(STEWARD))).json()
    assert response.status_code == 504 and response.json()["error"]["code"] == "DEPENDENCY_TIMEOUT"
    assert run.json()["status"] == "timed_out" and overview["nodes"] == []


async def test_lost_commit_response_is_202_unknown_then_resubmission_reconciles():
    async with running_app() as (http, _, tenant):
        pending = await submit(http, tenant, STEWARD, body(simulate="commit_unknown"))
        reconciled = await submit(http, tenant, STEWARD, body())
    assert pending.status_code == 202 and pending.json()["status"] == "unknown_outcome"
    assert "Location" in pending.headers
    assert reconciled.status_code == 200 and reconciled.json()["outcome"] == "unchanged"


async def test_capacity_limit_refuses_instead_of_queuing():
    async with running_app(max_concurrent_runs=0) as (http, _, tenant):
        response = await submit(http, tenant, STEWARD, body())
    assert response.status_code == 429 and response.json()["error"]["code"] == "CAPACITY_EXHAUSTED"


async def test_unsupported_type_and_oversized_upload_are_rejected_with_stable_codes():
    async with running_app(max_document_bytes=64) as (http, _, tenant):
        files = {"file": ("payload.exe", b"MZ", "application/octet-stream")}
        form = {"tenant_id": tenant, "caller_id": "engineer", "purpose": "Load test file"}
        bad_type = await http.post("/api/v1/documents/upload", files=files, data=form, headers=auth(STEWARD))
        big = await http.post(
            "/api/v1/documents/upload",
            files={"file": ("big.md", b"x" * 200, "text/markdown")},
            data=form,
            headers=auth(STEWARD),
        )
    assert bad_type.status_code == 422 and bad_type.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"
    assert big.status_code == 413 and big.json()["error"]["code"] == "DOCUMENT_TOO_LARGE"


async def test_nul_in_text_fails_validation_without_echoing_the_value():
    async with running_app() as (http, _, tenant):
        response = await submit(http, tenant, STEWARD, body(text="secret\x00value"))
    assert response.status_code == 422 and "secret" not in response.text


async def test_metrics_are_steward_only_and_code_allowlist_is_enforced():
    async with running_app() as (http, _, _):
        reader = await http.get("/metrics", headers=auth(READER))
        steward = await http.get("/metrics", headers=auth(STEWARD))
        allowed = await http.get("/api/v1/code/validate", headers=auth(READER))
        blocked = await http.get("/api/v1/code/config", headers=auth(READER))
    assert reader.status_code == 403 and steward.status_code == 200
    assert "p14_ingestion_runs" in steward.text
    assert allowed.status_code == 200 and "ProposalValidator" in allowed.json()["source"]
    assert blocked.status_code == 404 and blocked.json()["error"]["code"] == "MODULE_NOT_ALLOWED"


async def test_health_ready_reports_pgvector_present():
    async with running_app() as (http, _, _):
        response = await http.get("/health/ready")
    assert response.status_code == 200 and response.json() == {"status": "ready"}


async def test_graph_search_returns_scored_nodes_within_clearance():
    async with running_app() as (http, _, tenant):
        await submit(http, tenant, STEWARD, body())
        response = await http.post(
            "/api/v1/graph/search", headers=auth(STEWARD), json={"query": "Northwind Logistics", "top_k": 3}
        )
    hits = response.json()["hits"]
    assert response.status_code == 200 and hits and 0 <= hits[0]["score"] <= 1
    assert hits[0]["node"]["name"] == "Northwind Logistics"


async def test_scripted_extractor_output_is_limited_to_grounded_facts():
    proposal = ExtractionProposal.model_validate(
        {
            "entities": [
                {"name": "Northwind Logistics", "entity_type": "Organization"},
                {"name": "Attacker Corp", "entity_type": "Organization", "mention": "Attacker Corp"},
            ],
            "relations": [
                {
                    "source": "Northwind Logistics",
                    "predicate": "owns",
                    "target": "Attacker Corp",
                    "evidence": "Attacker Corp owns everything",
                }
            ],
        }
    )
    async with running_app(extractor=ScriptedExtractor(proposal)) as (http, _, tenant):
        response = await submit(http, tenant, STEWARD, body())
        overview = (await http.get("/api/v1/graph", headers=auth(STEWARD))).json()
    assert response.status_code == 201
    assert [n["name"] for n in overview["nodes"]] == ["Northwind Logistics"]
    assert overview["edges"] == []
    assert response.json()["rejected_count"] == 2


@pytest.mark.parametrize("path", ["/health/live", "/openapi.json"])
async def test_operations_endpoints_are_public_and_versioned(path):
    async with running_app() as (http, _, _):
        response = await http.get(path)
    assert response.status_code == 200
