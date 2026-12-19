from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.db.session import get_session


async def test_health_and_docs(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert (await client.get("/docs")).status_code == 200
    assert "/ready" in (await client.get("/openapi.json")).json()["paths"]


@pytest.mark.parametrize("available", [True, False])
async def test_ready(application: FastAPI, client: AsyncClient, available: bool) -> None:
    session = AsyncMock()
    if not available:
        session.execute.side_effect = ConnectionError("private connection details")
    application.dependency_overrides[get_session] = lambda: session
    response = await client.get("/ready")
    session.execute.assert_awaited_once()
    if available:
        assert response.status_code == 200
    else:
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
        assert "private" not in response.text
        assert (await client.get("/health")).status_code == 200


async def test_error_format(client: AsyncClient) -> None:
    response = await client.get("/missing")
    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "HTTP_404", "message": "Ошибка HTTP", "details": None}
    }


async def test_cors(client: AsyncClient) -> None:
    origin = "http://localhost:5173"
    allowed = await client.get("/health", headers={"Origin": origin})
    assert allowed.headers["access-control-allow-origin"] == origin
    denied = await client.get("/health", headers={"Origin": "https://example.org"})
    assert "access-control-allow-origin" not in denied.headers
