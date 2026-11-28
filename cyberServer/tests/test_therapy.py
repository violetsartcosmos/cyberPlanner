from contextlib import nullcontext
from datetime import date

import pytest
from fastapi import HTTPException

from app.therapy import get_therapy_sessions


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
