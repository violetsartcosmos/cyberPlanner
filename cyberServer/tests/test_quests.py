from contextlib import nullcontext
from datetime import date, datetime, timezone

import pytest
from fastapi import HTTPException

from app.quests import (
    QuestInput,
    complete_quest,
    create_quest,
    delete_quest,
    get_quest,
    list_quests,
    update_quest,
)


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


def quest_row(**changes):
    row = {
        "id": "quest-1",
        "title": "Learn",
        "description": "Practice Python",
        "kind": "main",
        "tier": "Rare",
        "points": 50,
        "template_id": None,
        "deleted": False,
        "completed_at": None,
        "created_at": datetime(2098, 1, 6, 12, 30, tzinfo=timezone.utc),
    }
    row.update(changes)
    return row


class QuestConnection:
    def __init__(self, existing=True):
        self.existing = existing
        self.queries = []
        self.updated_values = None

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=()):
        normalized_query = " ".join(query.split())
        self.queries.append((normalized_query, params))
        if "SET TRANSACTION ISOLATION LEVEL" in normalized_query:
            return FakeCursor([])
        if normalized_query.startswith("SELECT") and "FROM quests" in normalized_query:
            if "ORDER BY created_at DESC" in normalized_query:
                return FakeCursor([quest_row(), quest_row(id="quest-2")])
            if normalized_query.startswith("SELECT points, deleted, completed_at"):
                return FakeCursor(
                    [{"points": 50, "deleted": False, "completed_at": None}]
                    if self.existing
                    else []
                )
            return FakeCursor([quest_row()] if self.existing else [])
        if normalized_query.startswith("INSERT INTO quests"):
            return FakeCursor([quest_row(id=params[0])])
        if normalized_query.startswith("UPDATE quests") and normalized_query.endswith(
            "RETURNING id"
        ):
            return FakeCursor([{"id": "quest-1"}] if self.existing else [])
        if normalized_query.startswith("UPDATE quests") and "RETURNING *" in normalized_query:
            self.updated_values = params
            return FakeCursor([quest_row(title=params[0])] if self.existing else [])
        if normalized_query.startswith("UPDATE quests SET completed_at"):
            return FakeCursor([])
        raise AssertionError(f"Unexpected query: {query}")


def test_quest_reads_match_node_shape_and_order():
    connection = QuestConnection()

    quests = list_quests(connection)
    quest = get_quest("quest-1", connection)

    assert [item["id"] for item in quests] == ["quest-1", "quest-2"]
    assert quest["completed_at"] is None
    assert quest["created_at"] == quest_row()["created_at"]
    assert "template_id" in quest
    assert connection.queries[0][0].endswith("ORDER BY created_at DESC")


def test_create_quest_trims_fields_and_generates_uuid():
    connection = QuestConnection()
    body = QuestInput(
        title=" Learn ",
        description=" Practice ",
        kind=" main ",
        tier=" Rare ",
        points=50,
    )

    quest = create_quest(body, connection)

    params = connection.queries[0][1]
    assert params[0] == quest["id"]
    assert params[1:] == ("Learn", "Practice", "main", "Rare", 50)


def test_update_quest_changes_only_supplied_fields():
    connection = QuestConnection()

    quest = update_quest("quest-1", {"title": " Learn more "}, connection)

    assert quest["title"] == "Learn more"
    update_query, update_params = connection.queries[-1]
    assert "SET title = %s" in update_query
    assert update_params == (
        "Learn more",
        "Practice Python",
        "main",
        "Rare",
        50,
        "quest-1",
    )


def test_update_quest_requires_a_field_and_existing_quest():
    with pytest.raises(HTTPException) as missing_field_error:
        update_quest("quest-1", {}, QuestConnection())
    assert missing_field_error.value.status_code == 400
    assert (
        missing_field_error.value.detail
        == "Provide at least one quest field."
    )

    with pytest.raises(HTTPException) as missing_quest_error:
        update_quest("missing", {"title": "Missing"}, QuestConnection(existing=False))
    assert missing_quest_error.value.status_code == 404
    assert (
        missing_quest_error.value.detail == "That quest no longer exists."
    )


def test_delete_quest_soft_deletes_and_returns_empty_204():
    connection = QuestConnection()

    response = delete_quest("quest-1", connection)

    assert response.status_code == 204
    assert response.body == b""
    query, params = connection.queries[0]
    assert "SET deleted = TRUE" in query
    assert "deleted IS FALSE" in query
    assert params == ("quest-1",)


def test_complete_quest_updates_and_awards_in_one_transaction(monkeypatch):
    connection = QuestConnection()
    awards = []
    monkeypatch.setattr(
        "app.quests.award_points",
        lambda **kwargs: awards.append(kwargs)
        or {"awarded": True, "earnedAchievements": []},
    )

    result = complete_quest("quest-1", connection)

    assert result == {"ok": True}
    assert awards == [
        {
            "task_key": "quest:quest-1",
            "points": 50,
            "selected_date": date.today(),
            "connection": connection,
        }
    ]
    assert any(
        query.startswith("UPDATE quests SET completed_at = NOW()")
        for query, _params in connection.queries
    )


def test_complete_quest_rejects_missing_or_completed_quest(monkeypatch):
    with pytest.raises(HTTPException) as missing_error:
        complete_quest("missing", QuestConnection(existing=False))
    assert missing_error.value.status_code == 404
    assert missing_error.value.detail == "That quest no longer exists."

    class CompletedConnection(QuestConnection):
        def execute(self, query, params=()):
            if "SELECT points, deleted, completed_at" in query:
                self.queries.append((" ".join(query.split()), params))
                return FakeCursor(
                    [{
                        "points": 50,
                        "deleted": False,
                        "completed_at": datetime.now(timezone.utc),
                    }]
                )
            return super().execute(query, params)

    monkeypatch.setattr(
        "app.quests.award_points",
        lambda **_kwargs: pytest.fail("Completed quests must not earn again"),
    )
    with pytest.raises(HTTPException) as completed_error:
        complete_quest("quest-1", CompletedConnection())
    assert completed_error.value.status_code == 409
    assert (
        completed_error.value.detail == "That quest is already complete."
    )
