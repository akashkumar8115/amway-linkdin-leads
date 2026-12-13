import logging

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


def test_request_logging_includes_method_path_status_and_request_id(caplog):
    request_id = "phase6-test-request"

    with caplog.at_level(logging.INFO, logger="api.access"):
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/system/status",
                params={"private_filter": "must-not-be-logged"},
                headers={"X-Request-ID": request_id},
            )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == request_id
    log_output = "\n".join(record.getMessage() for record in caplog.records)
    assert f"request_id={request_id}" in log_output
    assert "method=GET" in log_output
    assert "path=/api/v1/system/status" in log_output
    assert "status=200" in log_output
    assert "duration_ms=" in log_output
    assert "private_filter" not in log_output
    assert "must-not-be-logged" not in log_output
