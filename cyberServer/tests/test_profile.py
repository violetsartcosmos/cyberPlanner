from contextlib import nullcontext
from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

from app.database import get_connection
from app.main import app
from app.session import require_sign_in


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class ProfileConnection:
    def __init__(self):
        self.queries = []

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=()):
        normalized_query = " ".join(query.split())
        self.queries.append((normalized_query, params))
        if normalized_query.startswith("SET TRANSACTION"):
            return FakeCursor([])
        if "FROM routine_task_completions" in normalized_query:
            return FakeCursor([{
                "checks": {
                    "2026-11-28": ["2", "8"],
                    "2026-12-02": ["2"],
                }
            }])
        if normalized_query.startswith("SELECT * FROM achievements"):
            return FakeCursor([
                {
                    "id": "achievement-1",
                    "title": "Hydration",
                    "description": "Drink water",
                    "category": "Health & Mind",
                    "tier": "Common",
                    "xp": 25,
                    "target": 10,
                    "current": 3,
                    "icon": "drop",
                    "tracking": "streak",
                    "task_id": "2",
                    "milestone_interval": 10,
                    "best_streak": 3,
                    "last_completed_day": date(2026, 11, 28),
                    "reward": "",
                    "unlocked_at": datetime(
                        2026, 11, 28, 18, 30, tzinfo=timezone.utc
                    ),
                    "awarded_xp": 25,
                    "deleted": False,
                    "created_at": datetime(
                        2026, 11, 20, 12, tzinfo=timezone.utc
                    ),
                }
            ])
        if "AS task_xp" in normalized_query:
            return FakeCursor([{"task_xp": 175, "achievement_xp": 25}])
        if normalized_query.startswith("SELECT routine.id, routine.list"):
            return FakeCursor([
                {
                    "id": 2,
                    "list": "daily",
                    "weekday": None,
                    "title": "Hydrate",
                    "kind": "side",
                    "points": 10,
                },
                {
                    "id": 8,
                    "list": "night",
                    "weekday": "sunday",
                    "title": "Wind down",
                    "kind": "main",
                    "points": 50,
                },
            ])
        if normalized_query.startswith("SELECT id, weekday, title, message"):
            return FakeCursor([
                {
                    "id": 7,
                    "weekday": "sunday",
                    "title": "Sunday reset",
                    "message": "Prepare for the week",
                }
            ])
        raise AssertionError(f"Unexpected query: {normalized_query}")


def signed_in_email():
    return "planner@example.test"


def test_profile_matches_node_contract_without_unrelated_resources():
    connection = ProfileConnection()
    app.dependency_overrides[get_connection] = lambda: connection
    app.dependency_overrides[require_sign_in] = signed_in_email
    try:
        response = TestClient(app).get("/api/profile")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "checks": {
            "2026-11-28": ["2", "8"],
            "2026-12-02": ["2"],
        },
        "routines": [
            {
                "id": 2,
                "list": "daily",
                "weekday": None,
                "title": "Hydrate",
                "kind": "side",
                "points": 10,
            },
            {
                "id": 8,
                "list": "night",
                "weekday": "sunday",
                "title": "Wind down",
                "kind": "main",
                "points": 50,
            },
        ],
        "routineGroups": [
            {
                "id": 7,
                "weekday": "sunday",
                "title": "Sunday reset",
                "message": "Prepare for the week",
            }
        ],
        "achievements": [
            {
                "id": "achievement-1",
                "title": "Hydration",
                "description": "Drink water",
                "category": "Health & Mind",
                "tier": "Common",
                "xp": 25,
                "target": 10,
                "current": 3,
                "icon": "drop",
                "tracking": "streak",
                "taskId": "2",
                "milestoneInterval": 10,
                "bestStreak": 3,
                "lastCompletedDay": "2026-11-28",
                "reward": "",
                "earnedAt": "2026-11-28T18:30:00+00:00",
                "awardedXp": 25,
                "deleted": False,
                "createdAt": "2026-11-20T12:00:00+00:00",
            }
        ],
        "totalXp": 200,
    }
    assert all(
        "quests" not in query and "external_tasks" not in query
        for query, _params in connection.queries
    )


def test_profile_requires_sign_in_and_returns_node_error_shape():
    response = TestClient(app).get("/api/profile")

    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "error": "Sign in with your configured Google account first."
    }


def test_profile_returns_documented_error_for_database_failures():
    class FailingConnection:
        def transaction(self):
            raise RuntimeError("database unavailable")

    app.dependency_overrides[get_connection] = lambda: FailingConnection()
    app.dependency_overrides[require_sign_in] = signed_in_email
    try:
        response = TestClient(app, raise_server_exceptions=False).get("/api/profile")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"error": "Could not load profile."}
