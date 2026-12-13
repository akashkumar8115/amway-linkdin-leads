from fastapi.testclient import TestClient

from app.main import app
from app.storage import initialize_database


def setup_client(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORM_DATABASE_PATH", str(tmp_path / "phase2.sqlite3"))
    initialize_database()
    return TestClient(app)


def test_workspace_account_campaign_and_rule_flow(tmp_path, monkeypatch):
    with setup_client(tmp_path, monkeypatch) as client:
        workspace = client.post("/api/v1/workspaces", json={"name": "Amway"}).json()
        account_response = client.post("/api/v1/accounts", json={
            "workspace_id": workspace["id"],
            "label": "Personal LinkedIn",
            "profile_identifier": "https://www.linkedin.com/in/example",
        })
        assert account_response.status_code == 201
        account = account_response.json()

        campaign_response = client.post("/api/v1/campaigns", json={
            "workspace_id": workspace["id"],
            "account_id": account["id"],
            "name": "Experienced professionals",
            "daily_review_target": 12,
            "configuration": {"external_actions": "manual_only"},
        })
        assert campaign_response.status_code == 201
        campaign = campaign_response.json()

        rule_response = client.post("/api/v1/qualification-rules", json={
            "campaign_id": campaign["id"],
            "field": "experience_months",
            "operator": "greater_than_or_equal",
            "value": 12,
            "is_required": True,
            "weight": 5,
        })
        assert rule_response.status_code == 201
        rule = rule_response.json()
        assert rule["value"] == 12
        assert rule["is_required"] is True

        patch_response = client.patch(
            f"/api/v1/qualification-rules/{rule['id']}",
            json={"is_enabled": False},
        )
        assert patch_response.status_code == 200
        assert patch_response.json()["is_enabled"] is False

        assert client.delete(f"/api/v1/qualification-rules/{rule['id']}").status_code == 204


def test_campaign_cannot_use_account_from_another_workspace(tmp_path, monkeypatch):
    with setup_client(tmp_path, monkeypatch) as client:
        first = client.post("/api/v1/workspaces", json={"name": "First"}).json()
        second = client.post("/api/v1/workspaces", json={"name": "Second"}).json()
        account = client.post("/api/v1/accounts", json={
            "workspace_id": first["id"], "label": "LinkedIn"
        }).json()
        response = client.post("/api/v1/campaigns", json={
            "workspace_id": second["id"], "account_id": account["id"],
            "name": "Wrong workspace",
        })
        assert response.status_code == 400
