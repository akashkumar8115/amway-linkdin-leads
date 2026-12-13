from fastapi.testclient import TestClient

from app.main import app
from app.storage import initialize_database


def test_health_and_workspace_crud(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORM_DATABASE_PATH", str(tmp_path / "test.sqlite3"))
    initialize_database()
    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "ok"
        created = client.post("/api/v1/workspaces", json={
            "name": "Test Workspace", "description": "Isolated test"
        })
        assert created.status_code == 201
        workspace_id = created.json()["id"]
        fetched = client.get(f"/api/v1/workspaces/{workspace_id}")
        assert fetched.status_code == 200
        assert fetched.json()["name"] == "Test Workspace"


def test_account_requires_existing_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORM_DATABASE_PATH", str(tmp_path / "test.sqlite3"))
    initialize_database()
    with TestClient(app) as client:
        response = client.post("/api/v1/accounts", json={
            "workspace_id": "missing", "label": "Personal LinkedIn"
        })
        assert response.status_code == 404


def test_frontend_cors_allows_delete_preflight():
    with TestClient(app) as client:
        response = client.options(
            "/api/v1/qualification-rules/example",
            headers={
                "Origin": "http://127.0.0.1:3000",
                "Access-Control-Request-Method": "DELETE",
                "Access-Control-Request-Headers": "content-type",
            },
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"
    assert "DELETE" in response.headers["access-control-allow-methods"]
