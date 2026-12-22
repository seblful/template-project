"""Tests for the health check."""

import httpx2
import pytest
from fastapi.testclient import TestClient

from demo_proj import __version__
from demo_proj.app import create_app


def test_health_endpoint_reports_the_running_version() -> None:
    """`GET /api/health` answers 200 with the installed version."""
    response = TestClient(create_app()).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


@pytest.mark.anyio
async def test_health_endpoint_answers_an_async_client() -> None:
    """The example of an async test, for one that awaits other code beside the API."""
    transport = httpx2.ASGITransport(app=create_app())
    async with httpx2.AsyncClient(transport=transport, base_url="http://api") as client:
        response = await client.get("/api/health")

    assert response.status_code == 200
