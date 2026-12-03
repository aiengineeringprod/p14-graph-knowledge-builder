import pytest
from pydantic import ValidationError

from app.contracts import (
    ROLE_CLEARANCE,
    Classification,
    DocumentSubmission,
    Principal,
    at_most,
    sensitivity,
    within_clearance,
)


def test_clearance_is_ordered_least_to_most_sensitive():
    assert at_most(Classification.INTERNAL) == ["public", "internal"]
    assert at_most(Classification.RESTRICTED) == ["public", "internal", "confidential", "restricted"]
    assert sensitivity("restricted") == 3


def test_within_clearance_boundary_is_inclusive_and_strict_above():
    assert within_clearance("internal", ROLE_CLEARANCE["reader"]) is True
    assert within_clearance("confidential", ROLE_CLEARANCE["reader"]) is False
    assert within_clearance("restricted", ROLE_CLEARANCE["steward"]) is True


def test_principal_rejects_unknown_fields_and_bad_tenant_pattern():
    with pytest.raises(ValidationError):
        Principal(tenant_id="t", caller_id="c", role="reader", extra="x")
    with pytest.raises(ValidationError):
        Principal(tenant_id="bad tenant!", caller_id="c", role="reader")


def test_submission_accepts_valid_body_and_defaults_simulation_to_none():
    body = DocumentSubmission(tenant_id="lab", caller_id="eng", purpose="Load vendor notes", text="Hello world")
    assert body.simulate == "none" and body.classification == Classification.INTERNAL


def test_submission_rejects_nul_characters_and_unknown_simulation():
    with pytest.raises(ValidationError):
        DocumentSubmission(tenant_id="lab", caller_id="eng", purpose="Load vendor notes", text="a\x00b")
    with pytest.raises(ValidationError):
        DocumentSubmission(
            tenant_id="lab", caller_id="eng", purpose="Load vendor notes", text="ok", simulate="drop_tables"
        )


def test_submission_rejects_extra_fields_such_as_model_supplied_tenant():
    with pytest.raises(ValidationError):
        DocumentSubmission(
            tenant_id="lab", caller_id="eng", purpose="Load vendor notes", text="ok", tenant_override="other"
        )


def test_purpose_length_boundaries():
    DocumentSubmission(tenant_id="lab", caller_id="eng", purpose="abcde", text="ok")  # 5 is the minimum
    with pytest.raises(ValidationError):
        DocumentSubmission(tenant_id="lab", caller_id="eng", purpose="abcd", text="ok")
