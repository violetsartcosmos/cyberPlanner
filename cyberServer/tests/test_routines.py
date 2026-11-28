from contextlib import nullcontext

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import routines
from app.database import get_connection
from app.routines import RoutineCompletionUpdate, router as routines_router


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class RoutineConnection:
    def __init__(self):
        self.routines = [
            {"id": 8, "list": "night", "weekday": "sunday", "title": "Wind down", "kind": "main", "points": 50},
            {"id": 6, "list": "daily", "weekday": "monday", "title": "Plan week", "kind": "side", "points": 10},
            {"id": 4, "list": "daily", "weekday": "friday", "title": "Review", "kind": "side", "points": 10},
            {"id": 2, "list": "daily", "weekday": None, "title": "Hydrate", "kind": "side", "points": 10},
        ]
        self.groups = [
            {"id": 3, "weekday": "wednesday", "title": "Midweek", "message": "Keep going"},
            {"id": 1, "weekday": "monday", "title": "Start", "message": "Begin"},
        ]
        self.queries = []
        self.commits = 0

    def execute(self, query, params=()):
        self.queries.append((query, params))
        if query.lstrip().startswith("SELECT routine.id, routine.list"):
            return FakeCursor(self.routines)
        if query.startswith("SELECT id, weekday, title, message"):
            return FakeCursor(self.groups)
        if query.startswith("UPDATE routine_tasks"):
            kind, points, routine_id = params
            if routine_id == 42:
                return FakeCursor([{"id": routine_id, "kind": kind}])
            return FakeCursor([])
        raise AssertionError(f"Unexpected query: {query}")

    def commit(self):
        self.commits += 1


def create_routines_client(connection):
    test_app = FastAPI()
    test_app.include_router(routines_router)
    test_app.dependency_overrides[get_connection] = lambda: connection
    return TestClient(test_app)


def test_list_routines_returns_stable_weekday_and_group_order():
    connection = RoutineConnection()
    with create_routines_client(connection) as client:
        response = client.get("/api/routines")

    assert response.status_code == 200
    assert response.json() == {
        "routines": [
            {"id": 2, "list": "daily", "weekday": None, "title": "Hydrate", "kind": "side", "points": 10},
            {"id": 6, "list": "daily", "weekday": "monday", "title": "Plan week", "kind": "side", "points": 10},
            {"id": 4, "list": "daily", "weekday": "friday", "title": "Review", "kind": "side", "points": 10},
            {"id": 8, "list": "night", "weekday": "sunday", "title": "Wind down", "kind": "main", "points": 50},
        ],
        "routineGroups": [
            {"id": 1, "weekday": "monday", "title": "Start", "message": "Begin"},
            {"id": 3, "weekday": "wednesday", "title": "Midweek", "message": "Keep going"},
        ],
    }


def test_update_routine_kind_assigns_points_and_commits():
    connection = RoutineConnection()
    with create_routines_client(connection) as client:
        response = client.patch("/api/routines/42", json={"kind": "boss"})

    assert response.status_code == 200
    assert response.json() == {"id": 42, "kind": "boss"}
    assert connection.queries[-1][1] == ("boss", 150, 42)
    assert connection.commits == 1


def test_completion_uses_checked_rows_for_day_streak(monkeypatch):
    connection = CompletionConnection(
        completion_changed=True,
        checked_task_ids=[],
    )
    streak_updates = []
    monkeypatch.setattr(
        routines,
        "advance_streak_achievements",
        lambda _connection, _day, _completed, task_ids: streak_updates.append(task_ids)
        or [],
    )

    result = routines.set_routine_completion(
        "42",
        "2098-01-06",
        RoutineCompletionUpdate(completed=True),
        connection,
    )

    assert result["checkedTaskIds"] == ["42"]
    assert streak_updates == [["42", None]]
    assert sum(
        query.lstrip().startswith("SELECT points")
        for query, _params in connection.queries
    ) == 1
    assert sum(
        query.startswith("SELECT task_id FROM routine_task_completions")
        for query, _params in connection.queries
    ) == 1
    assert not any(
        "WITH changed AS" in query for query, _params in connection.queries
    )


def test_unchecking_last_routine_updates_both_streaks(monkeypatch):
    connection = CompletionConnection(
        completion_changed=True,
        checked_task_ids=[42],
    )
    streak_updates = []
    monkeypatch.setattr(
        routines,
        "advance_streak_achievements",
        lambda _connection, _day, _completed, task_ids: streak_updates.append(task_ids)
        or [],
    )

    result = routines.set_routine_completion(
        "42",
        "2098-01-06",
        RoutineCompletionUpdate(completed=False),
        connection,
    )

    assert result["checkedTaskIds"] == []
    assert streak_updates == [["42", None]]


class CompletionConnection:
    def __init__(self, completion_changed: bool, checked_task_ids: list[int]):
        self.completion_changed = completion_changed
        self.checked_task_ids = checked_task_ids
        self.queries = []

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=()):
        self.queries.append((query, params))
        if query.lstrip().startswith("SELECT points"):
            return FakeCursor([{"points": 50}])
        if query.startswith("INSERT INTO routine_task_completions"):
            if self.completion_changed:
                self.checked_task_ids = sorted([*self.checked_task_ids, 42])
            return FakeCursor(
                [{"task_id": 42}] if self.completion_changed else []
            )
        if query.startswith("DELETE FROM routine_task_completions"):
            if self.completion_changed:
                self.checked_task_ids.remove(42)
            return FakeCursor(
                [{"task_id": 42}] if self.completion_changed else []
            )
        if query.startswith("SELECT task_id FROM routine_task_completions"):
            return FakeCursor(
                [{"task_id": task_id} for task_id in self.checked_task_ids]
            )
        if query.lstrip().startswith("INSERT INTO point_ledger"):
            return FakeCursor([])
        raise AssertionError(f"Unexpected query: {query}")
