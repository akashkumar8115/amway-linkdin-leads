from fastapi.testclient import TestClient

from app.main import app


def test_system_status_is_registered_through_versioned_router():
    with TestClient(app) as client:
        response = client.get("/api/v1/system/status")

    assert response.status_code == 200
    assert response.json() == {
        "api": "online",
        "storage": "local_sqlite",
        "agent": "not_registered",
        "external_actions": "manual_user_controlled",
    }
