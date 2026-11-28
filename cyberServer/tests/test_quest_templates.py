from contextlib import nullcontext
from uuid import UUID

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.database import get_connection
from app.main import app
from app.quest_templates import (
    accept_quest_template,
    list_accepted_template_ids,
    list_quest_templates,
)


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


def template_row(**changes):
    row = {
        "id": "learn-python",
        "track": "Growth",
        "kind": "main",
        "title": "Learn Python",
        "description": "Finish a Python lesson",
        "tier": "Rare",
        "points": 50,
        "position": 1,
    }
    row.update(changes)
    return row


class QuestTemplateConnection:
    def __init__(self, template=True, existing=False):
        self.template = template
        self.existing = existing
        self.queries = []

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=()):
        normalized_query = " ".join(query.split())
        self.queries.append((normalized_query, params))
        if normalized_query.startswith("SELECT * FROM quest_templates"):
            return FakeCursor(
                [
                    template_row(id="learn-python", track="Growth", position=1),
                    template_row(id="exercise", track="Health", position=2),
                ]
                if self.template
                else []
            )
        if normalized_query.startswith("SELECT template_id FROM quests"):
            return FakeCursor(
                [
                    {"template_id": "learn-python"},
                    {"template_id": "deleted-template"},
                ]
            )
        if normalized_query.startswith("SELECT id FROM quests"):
            return FakeCursor([{"id": "quest-1"}] if self.existing else [])
        if normalized_query.startswith("INSERT INTO quests"):
            return FakeCursor([])
        raise AssertionError(f"Unexpected query: {query}")


def test_list_quest_templates_returns_rows_in_track_and_position_order():
    connection = QuestTemplateConnection()

    templates = list_quest_templates(connection)

    assert [template["id"] for template in templates] == [
        "learn-python",
        "exercise",
    ]
    query, _params = connection.queries[0]
    assert query.endswith("ORDER BY track ASC, position ASC")


def test_list_accepted_template_ids_keeps_historical_acceptance():
    connection = QuestTemplateConnection()

    result = list_accepted_template_ids(connection)

    assert result == {
        "templateIds": ["learn-python", "deleted-template"]
    }
    query, _params = connection.queries[0]
    assert "WHERE template_id IS NOT NULL" in query
    assert "deleted" not in query


def test_accept_quest_template_copies_template_fields_and_generates_quest_id():
    connection = QuestTemplateConnection()

    result = accept_quest_template("learn-python", connection)

    assert result == {"ok": True}
    insert_query, insert_params = connection.queries[-1]
    assert insert_query.startswith("INSERT INTO quests")
    assert str(UUID(insert_params[0])) == insert_params[0]
    assert insert_params[1:] == (
        "learn-python",
        "Learn Python",
        "Finish a Python lesson",
        "main",
        "Rare",
        50,
    )


def test_accept_quest_template_rejects_missing_template():
    with pytest.raises(HTTPException) as missing_error:
        accept_quest_template(
            "missing",
            QuestTemplateConnection(template=False),
        )

    assert missing_error.value.status_code == 404
    assert (
        missing_error.value.detail
        == "That quest template no longer exists."
    )


def test_accept_quest_template_rejects_existing_acceptance():
    connection = QuestTemplateConnection(existing=True)

    with pytest.raises(HTTPException) as duplicate_error:
        accept_quest_template("learn-python", connection)

    assert duplicate_error.value.status_code == 409
    assert (
        duplicate_error.value.detail
        == "That quest is already in your quest list."
    )
    assert not any(
        query.startswith("INSERT INTO quests")
        for query, _params in connection.queries
    )


@pytest.mark.parametrize(
    ("connection", "status_code", "message"),
    [
        (
            QuestTemplateConnection(template=False),
            404,
            "That quest template no longer exists.",
        ),
        (
            QuestTemplateConnection(existing=True),
            409,
            "That quest is already in your quest list.",
        ),
    ],
)
def test_accept_quest_template_http_errors_match_node(
    connection, status_code, message
):
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        response = TestClient(app).post("/api/quest-templates/learn-python/accept")
    finally:
        app.dependency_overrides.pop(get_connection, None)

    assert response.status_code == status_code
    assert response.json() == {"error": message}
