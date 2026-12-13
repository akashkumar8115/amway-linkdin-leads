from fastapi.testclient import TestClient
from app.main import app
from app.storage import initialize_database

def client_for(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORM_DATABASE_PATH", str(tmp_path / "phase3.sqlite3"))
    initialize_database()
    return TestClient(app)

def test_contact_crud_duplicate_and_rule_scoring(tmp_path, monkeypatch):
    with client_for(tmp_path, monkeypatch) as client:
        ws=client.post("/api/v1/workspaces",json={"name":"Amway"}).json()
        camp=client.post("/api/v1/campaigns",json={"workspace_id":ws["id"],"name":"Experienced"}).json()
        client.post("/api/v1/qualification-rules",json={
            "campaign_id":camp["id"],"field":"experience_months",
            "operator":"greater_than_or_equal","value":12,"is_required":True,"weight":10
        })
        client.post("/api/v1/qualification-rules",json={
            "campaign_id":camp["id"],"field":"current_role",
            "operator":"contains","value":"manager","is_required":False,"weight":5
        })
        payload={"workspace_id":ws["id"],"campaign_id":camp["id"],"full_name":"Asha",
                 "profile_url":"https://www.linkedin.com/in/ASHA/?trk=abc",
                 "current_role":"Sales Manager","experience_months":24}
        created=client.post("/api/v1/contacts",json=payload)
        assert created.status_code==201
        contact=created.json()
        assert contact["qualification_status"]=="qualified"
        assert contact["qualification_score"]==100
        duplicate=client.post("/api/v1/contacts",json={**payload,"full_name":"Asha Duplicate"})
        assert duplicate.status_code==201
        assert duplicate.json()["duplicate"] is True
        assert duplicate.json()["id"]==contact["id"]
        patched=client.patch(f"/api/v1/contacts/{contact['id']}",json={"stage":"conversation","accepted_at":"2026-12-01"})
        assert patched.status_code==200
        assert patched.json()["stage"]=="conversation"
        filtered=client.get(f"/api/v1/contacts?workspace_id={ws['id']}&stage=conversation&accepted_from=2026-12-01")
        assert len(filtered.json())==1

def test_missing_required_data_needs_review_and_workspace_isolation(tmp_path, monkeypatch):
    with client_for(tmp_path, monkeypatch) as client:
        ws1=client.post("/api/v1/workspaces",json={"name":"One"}).json()
        ws2=client.post("/api/v1/workspaces",json={"name":"Two"}).json()
        camp=client.post("/api/v1/campaigns",json={"workspace_id":ws1["id"],"name":"Campaign"}).json()
        client.post("/api/v1/qualification-rules",json={
            "campaign_id":camp["id"],"field":"experience_months",
            "operator":"greater_than_or_equal","value":12,"is_required":True
        })
        created=client.post("/api/v1/contacts",json={"workspace_id":ws1["id"],"campaign_id":camp["id"],"full_name":"Unknown"})
        assert created.json()["qualification_status"]=="needs_review"
        wrong=client.post("/api/v1/contacts",json={"workspace_id":ws2["id"],"campaign_id":camp["id"],"full_name":"Wrong workspace"})
        assert wrong.status_code==400
        assert client.get(f"/api/v1/contacts?workspace_id={ws2['id']}").json()==[]
