from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint() -> None:
    client = TestClient(app)
    response = client.get("/api/v1/health")
    assert response.status_code in (200, 503)
    data = response.json()
    assert data["app_name"] == "OmniDesk"
    assert data["integration_mode"] in ("mock", "real")
    assert data["database"] in ("connected", "disconnected")
