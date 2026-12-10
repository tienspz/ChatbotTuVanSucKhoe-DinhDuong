import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_health_check_returns_application_status() -> None:
    settings = Settings(app_env="test", _env_file=None)
    transport = ASGITransport(app=create_app(settings))

    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": "test",
        "conversation_storage_contract": "cwd-independent-v1",
    }
