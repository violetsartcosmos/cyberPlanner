from contextlib import nullcontext
from datetime import date

import psycopg
import pytest
from fastapi import HTTPException

from app.therapy import (
    TherapyCompletionUpdate,
    get_therapy_sessions,
    set_therapy_completion,
)


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class TherapyConnection:
    def __init__(self):
        self.queries = []
        self.sessions = [
            {
                "id": "am",
                "label": "Morning",
                "title": "Wake up",
                "exercises": [
                    {
                        "id": "ta",
                        "name": "Belly breathing",
                        "prescription": "10 reps",
                        "instructions": "Breathe slowly.",
                        "purpose": "Core control",
                        "points": 10,
                        "completed": True,
                    }
                ],
            }
        ]

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=()):
        self.queries.append((query, params))
        if "SET TRANSACTION ISOLATION LEVEL" in query:
            return FakeCursor([])
        if "FROM therapy_sessions AS therapy_session" in query:
            return FakeCursor(self.sessions)
        if "FROM point_ledger" in query:
            return FakeCursor([{"amount": 10}])
        raise AssertionError(f"Unexpected query: {query}")


class TherapyCompletionConnection:
    def __init__(self, assignment=True, award=True):
        self.assignment = assignment
        self.award = award
        self.queries = []
        self.committed_state = False

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=()):
        normalized_query = " ".join(query.split())
        self.queries.append((normalized_query, params))
        if "SET TRANSACTION ISOLATION LEVEL" in normalized_query:
            return FakeCursor([])
        if normalized_query.startswith("SELECT points"):
            rows = [{"points": 10}] if self.assignment else []
            return FakeCursor(rows)
        if normalized_query.startswith("INSERT INTO therapy_completions"):
            self.committed_state = True
            return FakeCursor([])
        if normalized_query.startswith("INSERT INTO point_ledger"):
            return FakeCursor([{"id": 1}] if self.award else [])
        if normalized_query.startswith("DELETE FROM therapy_completions"):
            self.committed_state = False
            return FakeCursor([])
        raise AssertionError(f"Unexpected query: {query}")


class SerializationRetryConnection(TherapyCompletionConnection):
    def __init__(self):
        super().__init__()
        self.transaction_attempts = 0

    def execute(self, query, params=()):
        if "SET TRANSACTION ISOLATION LEVEL" in query:
            self.transaction_attempts += 1
            if self.transaction_attempts == 1:
                raise psycopg.errors.SerializationFailure("serialization conflict")
        return super().execute(query, params)


def test_get_therapy_sessions_returns_ordered_plan_and_daily_awards():
    connection = TherapyConnection()

    result = get_therapy_sessions("2098-01-06", connection)

    assert result == {"therapySessions": connection.sessions, "earnedPoints": 10}
    assert len(connection.queries) == 3
    session_query, session_params = connection.queries[1]
    assert "ORDER BY assignment.position" in session_query
    assert "LEFT JOIN therapy_completions AS completion" in session_query
    assert session_params == (date(2098, 1, 6),)
    assert connection.queries[2][1] == (
        date(2098, 1, 6),
        "pt:2098-01-06:%",
    )


@pytest.mark.parametrize(
    "value",
    [None, "", "2098-1-06", "2098-02-29", "0000-01-01", "0099-01-01"],
)
def test_get_therapy_sessions_rejects_node_invalid_dates(value):
    connection = TherapyConnection()

    with pytest.raises(HTTPException) as error:
        get_therapy_sessions(value, connection)

    assert error.value.status_code == 400
    assert error.value.detail == "That planner date is invalid."
    assert connection.queries == []


def test_set_therapy_completion_awards_and_advances_achievements(monkeypatch):
    connection = TherapyCompletionConnection()
    achievement_updates = []
    monkeypatch.setattr(
        "app.therapy.advance_point_achievements",
        lambda _connection, amount: achievement_updates.append(amount)
        or [{"id": "points", "title": "Points", "icon": "award", "xp": 25}],
    )

    result = set_therapy_completion(
        "am",
        "ta",
        "2098-01-06",
        TherapyCompletionUpdate(completed=True),
        connection,
    )

    assert result == {
        "date": "2098-01-06",
        "sessionId": "am",
        "exerciseId": "ta",
        "completed": True,
        "earnedAchievements": [
            {"id": "points", "title": "Points", "icon": "award", "xp": 25}
        ],
    }
    assert connection.committed_state is True
    assert achievement_updates == [10]
    ledger_query = next(
        (query, params)
        for query, params in connection.queries
        if query.startswith("INSERT INTO point_ledger")
    )
    assert ledger_query[1] == (
        10,
        "pt:2098-01-06:am:ta",
        date(2098, 1, 6),
    )


def test_set_therapy_completion_retry_does_not_repeat_achievements(monkeypatch):
    connection = TherapyCompletionConnection(award=False)
    achievement_updates = []
    monkeypatch.setattr(
        "app.therapy.advance_point_achievements",
        lambda _connection, amount: achievement_updates.append(amount) or [],
    )

    result = set_therapy_completion(
        "am",
        "ta",
        "2098-01-06",
        TherapyCompletionUpdate(completed=True),
        connection,
    )

    assert result["earnedAchievements"] == []
    assert achievement_updates == []


def test_set_therapy_completion_retries_serialization_failure(monkeypatch):
    connection = SerializationRetryConnection()
    achievement_updates = []
    sleeps = []
    monkeypatch.setattr(
        "app.therapy.advance_point_achievements",
        lambda _connection, amount: achievement_updates.append(amount) or [],
    )
    monkeypatch.setattr("app.therapy.time.sleep", sleeps.append)

    result = set_therapy_completion(
        "am",
        "ta",
        "2098-01-06",
        TherapyCompletionUpdate(completed=True),
        connection,
    )

    assert result["completed"] is True
    assert connection.transaction_attempts == 2
    assert sleeps == [0.01]
    assert achievement_updates == [10]


def test_set_therapy_completion_unchecks_without_awarding(monkeypatch):
    connection = TherapyCompletionConnection()
    monkeypatch.setattr(
        "app.therapy.advance_point_achievements",
        lambda *_args: pytest.fail("Unchecking must not update achievements"),
    )

    result = set_therapy_completion(
        "am",
        "ta",
        "2098-01-06",
        TherapyCompletionUpdate(completed=False),
        connection,
    )

    assert result["completed"] is False
    assert result["earnedAchievements"] == []
    assert connection.committed_state is False
    assert not any(
        query.startswith("INSERT INTO point_ledger")
        for query, _params in connection.queries
    )


def test_set_therapy_completion_returns_node_not_found_error():
    connection = TherapyCompletionConnection(assignment=False)

    with pytest.raises(HTTPException) as error:
        set_therapy_completion(
            "am",
            "missing",
            "2098-01-06",
            TherapyCompletionUpdate(completed=True),
            connection,
        )

    assert error.value.status_code == 404
    assert error.value.detail == "That physical therapy exercise is invalid."


@pytest.mark.parametrize(
    ("session_id", "exercise_id", "selected_date"),
    [
        ("AM", "ta", "2098-01-06"),
        ("am", "bad/id", "2098-01-06"),
        ("am", "ta", "not-a-date"),
    ],
)
def test_set_therapy_completion_rejects_invalid_input(
    session_id, exercise_id, selected_date
):
    connection = TherapyCompletionConnection()

    with pytest.raises(HTTPException) as error:
        set_therapy_completion(
            session_id,
            exercise_id,
            selected_date,
            TherapyCompletionUpdate(completed=True),
            connection,
        )

    assert error.value.status_code == 400
    assert (
        error.value.detail
        == "That physical therapy exercise or state is invalid."
    )
    assert connection.queries == []
