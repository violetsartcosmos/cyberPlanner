from fastapi.testclient import TestClient

from app.main import app
from app.session import require_sign_in


# Override medication authentication with an allowed local test account.
# @returns The configured test email.
def signed_in_email() -> str:
    return "planner@example.test"


def test_medication_skeleton_requires_sign_in():
    response = TestClient(app).get("/api/medications")

    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


def test_medication_skeleton_preserves_every_node_route():
    expected_routes = {
        ("GET", "/api/medications"),
        ("PATCH", "/api/medications/{medication_id}"),
        ("DELETE", "/api/medications/{medication_id}"),
        ("POST", "/api/medications/schedules"),
        ("PATCH", "/api/medications/schedules/{schedule_id}"),
        ("DELETE", "/api/medications/schedules/{schedule_id}"),
        ("POST", "/api/medications/schedules/{schedule_id}/google"),
        ("GET", "/api/medications/reminders"),
        ("POST", "/api/medications/{medication_id}/doses"),
        ("PATCH", "/api/medications/occurrences/{occurrence_id}"),
        ("POST", "/api/medications/occurrences/{occurrence_id}/deliveries"),
    }
    actual_routes = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }

    assert expected_routes <= actual_routes


def test_medication_skeleton_reports_unimplemented_parity():
    app.dependency_overrides[require_sign_in] = signed_in_email
    try:
        response = TestClient(app).get("/api/medications")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 501
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "error": "Medication parity is not implemented."
    }
