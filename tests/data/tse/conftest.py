"""Fixtures for the TSE tests."""

from collections.abc import Iterator

import pytest

from mcp_brasil._shared.rate_limiter import RateLimiter
from mcp_brasil.data.tse import client


@pytest.fixture(autouse=True)
def _rate_limiter_sem_espera(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fresh, generous rate limiter per test.

    The module limiter (30 req/min) is shared across the whole session, so
    ``resultado_todos_estados`` (27 requests) used to make the suite wait ~60 s.
    """
    monkeypatch.setattr(client, "_rate_limiter", RateLimiter(max_requests=10_000, period=60.0))
    monkeypatch.setattr(client, "_name_cache", {})
    yield
