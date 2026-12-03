"""Shared test helpers. Integration tests need TEST_DATABASE_URL pointing at an isolated p14_test* database."""

import os
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def fixture_path():
    def resolve(*parts: str) -> Path:
        return FIXTURES.joinpath(*parts)

    return resolve


@pytest.fixture
def test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url or not url.rsplit("/", 1)[-1].startswith("p14_test"):
        pytest.fail("Set TEST_DATABASE_URL to an isolated PostgreSQL database named p14_test*")
    return url
