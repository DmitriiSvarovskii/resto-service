import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text


@pytest.mark.integration
async def test_ready_on_test_database(application: FastAPI, client: AsyncClient) -> None:
    async with application.state.sessions() as session:
        assert await session.scalar(text("SELECT current_database()")) == "resto_service_test_db"
    response = await client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
